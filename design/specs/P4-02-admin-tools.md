# P4-02: Admin tools

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Expose the Admin UI's use cases (providers, apps, roles, prompts, knowledge, deployments, readiness) as tools that act as the chatting admin, attachable only to apps reached through the `console` deployment. ([P4 step 2](../phases/P4.md#2-admin-tools)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- Each tool calls an existing use case with the chatting admin's `AdminCaller`; the same permission and validation errors as the Admin UI come back to the model.
- Attaching an admin tool to an app whose deployments include anything but `console` is refused (`422 admin_tool_console_only`); adding such a deployment later is refused while admin tools are attached.
- Destructive tools (delete app, delete knowledge base, remove member, rotate keys) always raise a `confirm` input request, whatever the tool policy says.
- Saving a provider key uses a `form` input request with a `secret` field (step 1).

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Which admin actions to expose first (proposed: everything the Setup Agent needs to reach a working chatbot, then the rest).
