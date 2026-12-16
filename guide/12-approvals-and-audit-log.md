# Approvals and the Audit Log

Some actions should not happen without a person's yes, such as sending an email or cancelling an order. Set the tool to **Needs approval** for a role, and the answer waits until someone decides.

## Deciding what needs approval

In the agent, open **Tools** and click **Edit** on a tool. For a role set to **Needs approval**, choose:

- **Every time:** every call waits.
- **Only when rules match:** for example, only when `amount` is greater than 100, or when `to` does not end with `@example.com`. If a value is missing, approval is required anyway.

Then choose:

- **Who approves:** an admin, or the user in the chat. Visitors who did not sign in cannot confirm.
- **Time to decide:** 24 hours for an admin and 30 minutes for the user, unless you set another time.
- **When nobody decides:** the call is rejected, unless you choose to approve it.

## Approving as an admin

A number on the **Approvals** menu item shows how many requests wait. Each request shows:

- the agent, the person who asked, and their role;
- exactly what will happen if you approve;
- the last messages of the conversation, so you can see why the call was made.

Click **Approve** or **Reject**. When you reject, you can add a note; the model reads it and may pass it on. The answer then continues by itself. The **Decided** tab shows who decided what, and when.

If two admins decide at the same time, the first decision counts.

A call is refused even after your approval when the tool was removed from the agent or blocked for the role in the meantime.

## Confirming as a user

When the user is the approver, the chat shows a card with the details and the buttons **Confirm** and **Cancel**. The user can ask something else while a request waits. The rest of the answer appears in the same message after the decision.

## Questions in the chat

An agent with **Ask the user**, and the Setup Agent, can ask the person chatting a question in the middle of an answer:

- **Yes or no:** the buttons **Yes** and **No**.
- **A choice:** one button per option, or tick boxes and **Send** when several may be chosen. **No, thanks** declines.
- **A short form:** fill in the fields and click **Send**.

The answer goes back and the reply continues in the same message. By default, nobody answering within 30 minutes counts as no answer. Visitors who did not sign in can answer questions too.

A form may ask for a key or a password only when Agent Harness itself asks, such as the Setup Agent's provider key form. That field opens its own window: what you type goes straight to the server, is never shown in the chat, and is never given to the AI.

## The audit log

**Audit log** records every tool call, every approval, and every change of a tool's settings: when, by whom, with which values, and how it ended. It never contains passwords or keys, and nobody can edit or delete events.

- Filter by agent, event, person, tool, or date.
- Open an event to see its details.
- **Export CSV** downloads the filtered events, up to 10,000 rows.

**Outcome unknown** means that a server stopped in the middle of a call. The action may or may not have happened. It is not repeated, so check the other system.

## Requests never expire or stay waiting

Expiry is applied by a service named `beat`. Ask the operator to check that it runs:

```bash
docker compose -f docker/docker-compose.yaml ps beat
```
