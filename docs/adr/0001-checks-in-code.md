# 0001. Checks in code, never in the prompt
- Status: Accepted
- Date: 2026-12-20

## Context
An invoice is text from an outside party. A model can misread it, invent a value, or follow instructions printed on it.

## Decision
The reader (offline rules or a model) only suggests values. A code step then checks that the lines, subtotal, tax and total add up in whole cents, and that the supplier, numbers and total are printed on the invoice. Anything that fails goes to a person.

## Alternatives considered
- Ask the model to check the figures: it can be wrong or be talked out of it, and the result can't be tested.
- Trust a confidence score from the model: it says how sure the model sounds, not whether the figures add up.

## Consequences
Both readers go through the same checks, so changing the model can't loosen them. An invoice with rounding differences goes to a person even when the supplier is right.
