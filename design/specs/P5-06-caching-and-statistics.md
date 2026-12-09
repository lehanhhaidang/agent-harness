# P5-06: Caching parameters and statistics

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Expose each provider's caching controls and show cache hit rate and savings. ([P5 step 6](../phases/P5.md#6-caching-parameters-and-statistics)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Plugins declare caching parameters in their manifest; the role and app model forms render them.
- Anthropic: `cache_control` automatic or per block, TTL 5 minutes or 1 hour. OpenAI: `prompt_cache_key` set per app and role.
- Usage page: cache read share of input tokens, and savings when the admin entered prices for the model.
- Prices per model (input, output, cache read, cache write per million tokens) entered by the admin; no built-in price list.

## 3. Access and limits

- Owners and admins configure. Values are suggested defaults under operator ceilings where they apply.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None (admin-entered prices, settled 2026-12-09). Anthropic caching is implemented but tested live only when a key exists.
