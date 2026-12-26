# Getting Started

## What Agent Harness is

Agent Harness lets you build chatbots that answer from your own documents and put them on your website, on a standalone chat page, or behind an API. You set everything up in the Admin UI: which AI model answers, what the chatbot is told to do, and which documents it may use.

The main ideas:

- **Agent:** one chatbot. Each agent has its own model, prompts, knowledge, and ways to reach it.
- **Knowledge base:** a set of documents the chatbot answers from.
- **Deployment:** one way people reach an agent: a website widget, a standalone chat page, or the API for servers.
- **Setup Agent:** the assistant inside the Admin UI. It sets things up with you by chat and answers questions from this guide. See [13-setup-agent.md](13-setup-agent.md).

## Installing Agent Harness

*This part is for whoever runs the server.* Agent Harness runs with Docker Compose next to your own project.

1. In the `docker/` folder, copy `.env.example` to `.env`.
2. In `docker/.env`, set `DB_PASSWORD` and `REDIS_PASSWORD` to strong passwords. Optional values:
   - `HARNESS_SECRET_KEY`: the master key (at least 32 characters) that encrypts saved API keys. If you leave it empty, one is generated on first start and kept in the `harness-storage` volume.
   - `INIT_PASSWORD`: if set, the first-time setup screen asks for it before creating the owner.
   - `WEB_PORT` (default `3000`), the address for people, webhooks, and the server API, and `API_PORT` (default `5001`), which only the server itself can reach unless you set `API_BIND`.
3. Run `docker compose up -d --build` in `docker/`.
4. Open the Admin UI at `http://localhost:3000` (or your server's address).

Back up the `harness-storage` volume together with the database. Without the master key, saved provider keys cannot be read and must be entered again.

To read scanned PDFs, the operator can also start an OCR reader (`--profile unstructured` or `--profile docling`) and set `UNSTRUCTURED_API_URL` or `DOCLING_SERVE_URL` in `docker/.env`. See [08-knowledge-bases.md](08-knowledge-bases.md).

## First-time setup

The first time you open the Admin UI, it shows **Set up Agent Harness**:

1. Enter the **Workspace name**, your **Name**, **Email**, and **Password**. A password needs at least 8 characters, with an upper-case letter, a lower-case letter, and a number; this applies to every account.
2. If the server set `INIT_PASSWORD`, also enter it as the **Setup password**.
3. Click **Create owner**, then sign in.

Email addresses on reserved domains such as `.test` or `.local` are rejected.

After you sign in, the **Setup Agent** opens in the bottom-right corner. It first asks for an AI provider key, then can set up your first chatbot with you by chat. You can also skip it and set things up yourself; see [13-setup-agent.md](13-setup-agent.md).

## Finding your way around

The sidebar on the left is grouped by what the workspace holds:

- **Build**
  - **Agents:** your chatbots. Opening an agent shows its own menu: **Overview**, **Prompt**, **Model**, **Knowledge**, **Tools**, **Deployments**, **Usage**, and **Settings**.
  - **Knowledge:** knowledge bases and their documents, and **External connections**.
  - **Tools:** the tools agents can use. See [11-tools.md](11-tools.md).
  - **Connections:** bots on messaging platforms such as Telegram. See [14-connections.md](14-connections.md).
- **Operate**
  - **Evaluation:** scoring an agent on a list of questions, and comparing two prompts or models. See [15-evaluation.md](15-evaluation.md).
  - **Approvals:** tool calls that wait for an admin. See [12-approvals-and-audit-log.md](12-approvals-and-audit-log.md).
  - **Audit log:** every tool call and decision.
- **Workspace**
  - **Settings:** everything that is not about one agent, knowledge base, or workflow:
    - **My account:** your name and password, and the language and dark mode of the Admin UI in this browser. Changing the password signs you out on every other device.
    - **General:** the workspace's name, and the Setup Agent.
    - **Model providers:** the AI provider keys (OpenAI, OpenRouter).
    - **Members:** the people who can sign in to this workspace.
    - **Uploads:** the largest file and the file types the workspace accepts.
    - **Code sandbox:** where Python written by a model runs. See [11-tools.md](11-tools.md).

    - **Workspaces**, **Provider keys**, and **Sign-up**: only for the person who ran the first-time setup. See [Running a server for several workspaces](#running-a-server-for-several-workspaces).

At the bottom, your name opens **My account**, next to **Sign out**. Widgets on the same site follow the language you choose.

Most settings save on their own when you leave a field or change a choice.

## Members of the workspace

Open **Settings > Members** and click **Add member** to give someone an account. Enter their name, email, a first password (share it through a safe channel), and a role:

| Workspace role | What they can do |
|---|---|
| **Owner** | Everything. Only the owner adds or removes admins. |
| **Admin** | Configure providers, agents, knowledge, and deployments; add or remove members. |
| **Member** | Chat only, on the workspace's private chat pages. Members never see the Admin UI. See [06-chat-pages-and-members.md](06-chat-pages-and-members.md). |

Workspace roles (owner, admin, member) are about who may use Agent Harness itself. End users of your chatbots have no role: everyone who can chat with an agent gets the same prompt, knowledge, and tools.

### Forgotten passwords

- **A member or admin:** open **Settings > Members** and click **Reset password** next to them. Enter a new password and share it through a safe channel. They are signed out on every device. The owner can do this for admins and members, an admin only for members.
- **The owner:** whoever runs the server resets it there. Run this in `docker/`, with the owner's email, and type the new password when asked:

  ```bash
  docker compose exec api python -m scripts.reset_password owner@example.com
  ```

  It works for any account, and also ends a lockout after too many failed sign-ins.

If you know your password and only want another one, change it under **Settings > My account**.

## Running a server for several workspaces

Whoever ran the first-time setup is the *system admin*. They see a **System** group in **Settings** that nobody else sees.

**Sign-up.** By default only an admin adds accounts. Switch on **Anyone may create an account** and the sign-in page links to **Create an account**. The change works at once, without a restart.

- Everyone who signs up becomes the owner of a new, empty workspace. They cannot see or change anything in another workspace, and each workspace needs its own AI provider key unless you lend it models (below).
- One address may create 5 accounts per hour unless you change it (`0` means no limit).
- An email address belongs to one account. Email addresses are not verified.
- A new workspace may hold as much as it likes until you set limits (below).

Before you open sign-up to strangers, read [Workspaces and sign-up](09-access-and-security.md#workspaces-and-sign-up).

**Workspaces.** A list of every workspace with its owner, how many members, agents, and documents it has, and how much its files take. You do not see its documents, conversations, or keys.

**Lock** signs everyone in that workspace out and stops them from signing in again. Its chat pages, widgets, API keys, channels, schedules, and webhooks stop answering. Work already running finishes. Nothing is deleted, and **Unlock** brings it all back. You cannot lock the workspace you are signed in to.

**Provider keys and lent models.** A workspace can use models you pay for without ever getting your key.

1. In **Settings > Provider keys**, click **Add key**, choose the provider, and paste the key. It is encrypted like every other key.
2. In **Settings > Workspaces**, open a workspace and click **Add model**. Give the model the name the workspace will see (for example `Fast`), what it is used for (chat, embedding, or rerank), the key, and the model's name at the provider. **Test** makes one small call.
3. Set **Tokens of lent models per month** on the same page if you want a limit. It counts input and output tokens of all lent models together, per calendar month (UTC).

The workspace now has a provider named **Agent Harness** with exactly those models. Its people choose them like any other model. They cannot add, rename, or remove one, and they do not see the key, the provider, or the real model behind a name.

- **Change** swaps the key or the model behind a name. Everything that uses the name runs on the new model from its next call. An embedding model cannot be swapped while a knowledge base uses it, because its vectors would no longer match.
- **Remove** first tells you what still uses the model. If you remove it anyway, those agents, knowledge bases, and workflows stop working until they get another model. An embedding name that a knowledge base still uses cannot be lent again until the knowledge base has another model.
- When the monthly limit is reached, calls to lent models fail until the next month or until you raise it. A call that is already running finishes, so the total can pass the limit a little. Models the workspace uses with its own key are not limited.
- Rerank models do not report tokens, so they are not counted.

**Limits.** **Settings > Limits** holds what every workspace may have. Changes apply at once, without a restart.

- **What a workspace may hold**: agents, knowledge bases, documents, storage, and tokens of lent models per month. `0` means no limit, which is the default. To give one workspace other values, open it in **Settings > Workspaces**: an empty field follows the default, and `0` lifts the limit.
- **Highest rate limits**: the most a workspace may set on a deployment's **Limits** tab.
- **Other limits**: the largest file, how many deployments, API keys, channel connections, and MCP servers there may be, how long workflow runs are kept, and so on.

A lower limit deletes nothing. It stops additions, and values a workspace saved earlier are cut to it. Storage counts uploaded documents and workflow files; what the Setup Agent installs for itself does not count. Owners and admins see their own numbers in **Settings > Usage**.

These limits were variables in `docker/.env` before. Those variables no longer do anything, so set the values here once.

## What Agent Harness does not do yet

- There is no content moderation beyond the AI provider's own.
- An account belongs to one workspace; there is no switching between workspaces.
