# P4-01: Input requests

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Generalize P3's approval into one input request (confirm, choose, form) that any tool or the runtime can raise, with `secret` form fields that never pass through the model. ([P4 step 1](../phases/P4.md#1-input-requests)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- Kinds: `confirm` (yes/no), `choose` (options with labels), `form` (fields from a JSON Schema subset: string, number, boolean, enum, and `format: secret`).
- A run raising a request pauses like P3 approvals; event `input_required` carries the kind and schema; history reload shows it pending.
- `POST …/inputs/{request_id}` with the answer; secret fields are passed to the requesting tool's use case only and stored nowhere in messages, events, or logs; the model sees `{field: "provided"}`.
- Validation errors return `422 invalid_input` with the field; expiry follows the P3 timeout rule.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Check the current MCP elicitation spec (schema subset, accept/decline/cancel) and align field types with it.
