# P4-03: Setup Agent

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Seed every workspace with a Setup Agent app, served as the Admin UI assistant, that sets up the workspace by chat: providers, a chatbot, its knowledge, roles, prompts, and a deployment. ([P4 step 3](../phases/P4.md#3-setup-agent)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis; check the current external documentation named there before writing the full spec.

- A new workspace gets the Setup Agent app with a prompt, admin tools, the guide as a knowledge base, and the `console` deployment turned on for owner and admins.
- No model configured: the assistant shows a fixed welcome (not model-generated) with a `form` to choose OpenAI or OpenRouter and enter the key (secret); after saving, the agent starts answering.
- The agent asks for missing information with input requests, confirms risky actions, and links to the readiness checklist.
- **Restore defaults** resets its prompt, tools, and knowledge to the shipped version; the admin's other changes elsewhere are untouched.
- The Setup Agent is a normal app: editable, with history and usage.

## 3. Access and limits

- Owners and admins configure; end users act only through their role's policy. Limits follow the phase plan's suggested defaults, under operator ceilings.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- Which model the Setup Agent uses before P5's workspace default exists (proposed: the first model the admin picks in the welcome form).
- None on turning it off: it can be turned off like any app, or replaced as the Admin UI assistant (settled 2026-12-09).
