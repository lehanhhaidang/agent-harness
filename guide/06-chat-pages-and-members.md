# Chat Pages, Members, History, and the Admin UI Assistant

## Standalone chat pages

A standalone page is a full-page chat with a conversation list, at its own address (`/s/…`). Use it when you do not want to embed anything: share the link, or give it to your team.

1. In the app, open **Deployments**, click **Add deployment**, and choose **Standalone page**.
2. On **Identity & roles**, choose **Who may open this page**:
   - **Public (anyone with the link):** choose the **Role for public visitors**. Anyone with the address can chat with that role.
   - **Private (Agent Harness workspace accounts):** only people signed in to this workspace can open it. Choose the app role for each workspace role: **Role for the owner**, **Role for admins**, and **Role for members**. A workspace role without an app role cannot use the page.
3. On **Setup**, make sure **Turned on** is on.
4. On **Connect**, copy the **Page address** or click **Open**.

A public page needs no code and no allowed origin. Give its role only public knowledge.

## Chat-only members

Members are workspace accounts that can only chat. They are useful for an internal assistant, for example an HR bot for employees.

1. Add the person on **Members** with the role **Member** (see [01-getting-started.md](01-getting-started.md)).
2. Create a private standalone page and set its **Role for members**.
3. The member signs in and lands on **Your chats**, which lists every chat page that gives them a role. They never see the Admin UI.

If **Your chats** is empty, no private page gives members a role yet.

## Conversation history

On a deployment's **Setup** tab, **Allow users to view and reload past conversations** lets people reopen earlier chats:

- In the widget, the **History** button lists past conversations. They can reopen or delete one.
- On a standalone page, past conversations are in the sidebar.

History belongs to the person: an anonymous visitor's history is tied to their browser (clearing the site's data starts a new history), a signed-in user's follows their user id, and a member's follows their account. When history is off, each chat starts fresh and past conversations cannot be opened.

## The assistant inside the Admin UI

An app can serve as the chat assistant that admins see inside this Admin UI, for example a helper that answers questions about Agent Harness from this guide.

1. In the app, open **Deployments** and click **Set up** on the **Admin console** card.
2. Turn on **Show this app in the Admin console**.
3. Choose the **Role for workspace owners** and the **Role for workspace admins**. At least one is needed.

Only one app can be the Admin UI assistant at a time: turning it on for one app turns it off for any other. That other app's readiness checklist then says its console assistant is off. Members do not see the Admin UI, so they never see this assistant.

When the assistant answers that it is not set up, it links to the app's readiness checklist.
