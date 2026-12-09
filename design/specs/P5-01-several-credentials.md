# P5-01: Several credentials per provider

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let a provider hold several named credentials, with one default, so keys can be balanced and rotated. ([P5 step 1](../phases/P5.md#1-several-credentials-per-provider)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- `GET/POST/PATCH/DELETE /console/api/providers/{provider}/credentials`: name, values (encrypted, masked), enabled, default.
- Migration: each existing provider credential becomes a credential named `default`, marked default.
- Deleting the default promotes another enabled one or leaves the provider not configured; deleting the last one behaves like today's provider delete.

## 3. Access and limits

- Owners and admins configure. Values are suggested defaults under operator ceilings where they apply.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
