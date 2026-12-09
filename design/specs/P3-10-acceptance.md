# P3-10: Acceptance

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Show P3 is done with the `send_email` scenario, automated and manual, and update the records. ([P3 step 10](../phases/P3.md#10-acceptance)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current Pydantic AI and MCP documentation before writing the full spec.

- Automated: an app with `send_email` sending to a local SMTP catcher (such as Mailpit); role `guest` cannot see or call it; role `staff` calls it, the run waits, an admin approves, the email is sent once even if the resume runs twice; rejection and timeout paths; every step in the audit log.
- Manual on the owner's stack with a real model: the same through the widget and the Admin UI inbox; one MCP server connected and a changed tool blocked.
- Update the roadmap, decision log, `PROJECT.md`, and the user guide.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
