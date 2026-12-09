# P6-04: Workspace creation and switching

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let accounts create and switch workspaces, with membership checked on every request and an isolation test suite. ([P6 step 4](../phases/P6.md#4-workspace-creation-and-switching)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Create a workspace (when allowed): the creator becomes owner; a Setup Agent is seeded (P4).
- Switcher in the sidebar; the session stores the active workspace; each request re-checks membership and role.
- Isolation suite: two workspaces, every console, chat, `/v1`, and channel endpoint; cross-workspace ids answer `404`.

## 3. Access and limits

- Members of a workspace only.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
