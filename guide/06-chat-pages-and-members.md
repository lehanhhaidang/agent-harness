# Chat Pages, Members, and History

## Standalone chat pages

A standalone page is a full-page chat with a conversation list, at its own address (`/s/…`). Use it when you do not want to embed anything: share the link, or give it to your team.

1. In the agent, open **Deployments**, click **Add deployment**, and choose **Standalone page**.
2. On **Identity**, choose **Who may open this page**:
   - **Public (anyone with the link):** anyone with the address can chat.
   - **Private (Agent Harness workspace accounts):** only people signed in to this workspace can open it: the owner, admins, and members.
3. On **Setup**, make sure **Turned on** is on.
4. On **Connect**, copy the **Page address** or click **Open**.

A public page needs no code and no allowed origin. Attach only public knowledge to its agent.

## Chat-only members

Members are workspace accounts that can only chat. They are useful for an internal assistant, for example an HR bot for employees.

1. Add the person on **Members** with the role **Member** (see [01-getting-started.md](01-getting-started.md)).
2. Create a private standalone page for the agent they should use.
3. The member signs in and lands on **Your chats**, which lists every private chat page of the workspace. They never see the Admin UI.

If **Your chats** is empty, no private page is turned on yet.

## Conversation history

On a deployment's **Setup** tab, **Allow users to view and reload past conversations** lets people reopen earlier chats:

- In the widget, the **History** button lists past conversations. They can reopen or delete one.
- On a standalone page, past conversations are in the sidebar.

History belongs to the person: an anonymous visitor's history is tied to their browser (clearing the site's data starts a new history), a signed-in user's follows their user id, and a member's follows their account. When history is off, each chat starts fresh and past conversations cannot be opened.

## The assistant inside the Admin UI

The assistant in the Admin UI's corner is the Setup Agent. It is built in, so no agent has to be set up for it. See [13-setup-agent.md](13-setup-agent.md).
