-- Purchase orders, invoices and the ledger for Swanvik Builders (fictional).
-- The workflows sign in as "intake", which can read invoices and call the three
-- functions below. It can't write to any table, so nothing reaches the ledger without these checks.

CREATE TABLE purchase_orders (
    po_number text PRIMARY KEY,
    supplier  text NOT NULL,
    amount    numeric(12, 2) NOT NULL CHECK (amount > 0),
    is_open   boolean NOT NULL DEFAULT true
);

CREATE TABLE invoices (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id     text NOT NULL,
    part_id        text NOT NULL,
    sender         text NOT NULL DEFAULT '',
    file_name      text NOT NULL DEFAULT '',
    status         text NOT NULL CHECK (status IN ('accepted', 'needs_review', 'rejected')),
    reasons        text[] NOT NULL DEFAULT '{}',
    supplier       text,
    invoice_number text,
    po_number      text,
    invoice_date   date,
    subtotal       numeric(12, 2),
    tax            numeric(12, 2),
    total          numeric(12, 2),
    lines          jsonb NOT NULL DEFAULT '[]',
    extractor      text NOT NULL DEFAULT '',
    review_token   uuid NOT NULL DEFAULT gen_random_uuid(),
    reviewed_by    text,
    reviewed_at    timestamptz,
    received_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (message_id, part_id)
);

CREATE TABLE ledger (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id     integer NOT NULL UNIQUE REFERENCES invoices (id),
    supplier       text NOT NULL,
    invoice_number text NOT NULL,
    po_number      text,
    total          numeric(12, 2) NOT NULL CHECK (total > 0),
    posted_at      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ledger_once ON ledger (lower(supplier), lower(invoice_number));

-- Emails being worked on. A claim lasts five minutes, so overlapping runs don't handle an email
-- twice, and one whose run failed is picked up again.
CREATE TABLE email_claims (
    message_id text PRIMARY KEY,
    claimed_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION claim_emails(ids jsonb) RETURNS TABLE (id text)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
    INSERT INTO email_claims (message_id) SELECT jsonb_array_elements_text(ids)
    ON CONFLICT (message_id) DO UPDATE SET claimed_at = now()
        WHERE email_claims.claimed_at < now() - interval '5 minutes'
    RETURNING message_id;
$$;

-- Saves one attachment with its status. Takes the fields and the problems the workflow found,
-- adds what only the database can know (purchase order, duplicates) and posts a clean invoice.
-- Calling it again for the same attachment returns the saved invoice unchanged.
CREATE FUNCTION record_invoice(doc jsonb) RETURNS invoices
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    saved     invoices;
    earlier   invoices;
    po        purchase_orders;
    remaining numeric(12, 2);
    problems  text[] := ARRAY(SELECT jsonb_array_elements_text(doc -> 'problems'));
    result    text := 'accepted';
BEGIN
    -- One invoice at a time, so two can't both use the last of an order's balance.
    LOCK TABLE ledger IN SHARE ROW EXCLUSIVE MODE;

    SELECT * INTO saved FROM invoices
    WHERE message_id = doc ->> 'message_id' AND part_id = doc ->> 'part_id';
    IF FOUND THEN
        RETURN saved;
    END IF;

    SELECT * INTO earlier FROM invoices
    WHERE lower(supplier) = lower(doc ->> 'supplier')
      AND lower(invoice_number) = lower(doc ->> 'invoice_number')
      AND status <> 'rejected'
    ORDER BY (status = 'accepted') DESC, id LIMIT 1;

    IF (doc ->> 'no_attachment')::boolean IS TRUE THEN
        result := 'rejected';
    ELSIF earlier.status = 'accepted' THEN
        result := 'rejected';
        problems := ARRAY[format('Duplicate of invoice #%s, which is already in the ledger', earlier.id)];
    ELSE
        IF earlier.id IS NOT NULL THEN
            problems := problems || format('Invoice #%s with the same number is waiting for review', earlier.id);
        END IF;
        IF doc ->> 'po_number' IS NOT NULL THEN
            SELECT * INTO po FROM purchase_orders WHERE po_number = upper(doc ->> 'po_number');
            IF NOT FOUND THEN
                problems := problems || format('Purchase order %s does not exist', doc ->> 'po_number');
            ELSE
                SELECT po.amount - coalesce(sum(total), 0) INTO remaining
                FROM ledger WHERE po_number = po.po_number;
                IF NOT po.is_open THEN
                    problems := problems || format('Purchase order %s is closed', po.po_number);
                END IF;
                IF lower(po.supplier) IS DISTINCT FROM lower(doc ->> 'supplier') THEN
                    problems := problems || format('Purchase order %s belongs to %s', po.po_number, po.supplier);
                END IF;
                IF (doc ->> 'total')::numeric > remaining THEN
                    problems := problems || format('Total %s is more than the %s left on purchase order %s',
                                                   doc ->> 'total', remaining, po.po_number);
                END IF;
            END IF;
        END IF;
        IF cardinality(problems) > 0 THEN
            result := 'needs_review';
        END IF;
    END IF;

    INSERT INTO invoices (message_id, part_id, sender, file_name, status, reasons, supplier, invoice_number,
                          po_number, invoice_date, subtotal, tax, total, lines, extractor)
    VALUES (doc ->> 'message_id', doc ->> 'part_id', coalesce(doc ->> 'sender', ''),
            coalesce(doc ->> 'file_name', ''), result, problems, doc ->> 'supplier', doc ->> 'invoice_number',
            upper(doc ->> 'po_number'), (doc ->> 'invoice_date')::date, (doc ->> 'subtotal')::numeric,
            (doc ->> 'tax')::numeric, (doc ->> 'total')::numeric, coalesce(doc -> 'lines', '[]'),
            coalesce(doc ->> 'extractor', ''))
    RETURNING * INTO saved;

    IF result = 'accepted' THEN
        INSERT INTO ledger (invoice_id, supplier, invoice_number, po_number, total)
        VALUES (saved.id, saved.supplier, saved.invoice_number, saved.po_number, saved.total);
    END IF;
    RETURN saved;
END $$;

-- Applies a reviewer's decision once. The token comes from the link in the review email.
CREATE FUNCTION decide_invoice(token uuid, approve boolean, reviewer text)
RETURNS TABLE (outcome text, message text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    inv invoices;
BEGIN
    LOCK TABLE ledger IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO inv FROM invoices WHERE review_token = token FOR UPDATE;
    IF NOT FOUND THEN
        RETURN QUERY SELECT 'refused', 'This review link is not valid.';
        RETURN;
    END IF;
    IF inv.status <> 'needs_review' THEN
        RETURN QUERY SELECT 'refused', format('Invoice #%s was already decided: %s.', inv.id, inv.status);
        RETURN;
    END IF;
    IF approve THEN
        IF inv.supplier IS NULL OR inv.invoice_number IS NULL OR inv.total IS NULL OR inv.total <= 0 THEN
            RETURN QUERY SELECT 'refused',
                'This invoice has no supplier, number or total to post. Reject it and ask for a new copy.';
            RETURN;
        END IF;
        IF EXISTS (SELECT 1 FROM ledger l WHERE lower(l.supplier) = lower(inv.supplier)
                   AND lower(l.invoice_number) = lower(inv.invoice_number)) THEN
            RETURN QUERY SELECT 'refused', 'An invoice with this number is already in the ledger.';
            RETURN;
        END IF;
        INSERT INTO ledger (invoice_id, supplier, invoice_number, po_number, total)
        VALUES (inv.id, inv.supplier, inv.invoice_number, inv.po_number, inv.total);
    END IF;
    UPDATE invoices SET status = CASE WHEN approve THEN 'accepted' ELSE 'rejected' END,
                        reviewed_by = reviewer, reviewed_at = now()
    WHERE id = inv.id;
    RETURN QUERY SELECT 'done', format('Invoice #%s was %s.', inv.id,
                                       CASE WHEN approve THEN 'approved and posted to the ledger' ELSE 'rejected' END);
END $$;

REVOKE EXECUTE ON FUNCTION claim_emails(jsonb), record_invoice(jsonb), decide_invoice(uuid, boolean, text) FROM PUBLIC;
