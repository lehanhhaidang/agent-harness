# Getting Started

## What Beso Harness is

Beso Harness lets you build chatbots that answer from your own documents and put them on your website, on a standalone chat page, or behind an API. You set everything up in the Admin UI: which AI model answers, what the chatbot is told to do, which documents it may use, and who may read which documents.

The main ideas:

- **App:** one chatbot. Each app has its own model, prompts, knowledge, and ways to reach it.
- **Role:** a type of end user of an app, such as `guest`, `customer`, or `staff`. Each role has its own prompt and can read only the knowledge you allow it to.
- **Knowledge base:** a set of documents the chatbot answers from.
- **Deployment:** one way people reach an app: a website widget, a standalone chat page, the API for servers, or the assistant inside the Admin UI.

## Installing Beso Harness

*This part is for whoever runs the server.* Beso Harness runs with Docker Compose next to your own project.

1. In the `docker/` folder, copy `.env.example` to `.env`.
2. In `docker/.env`, set `DB_PASSWORD` and `REDIS_PASSWORD` to strong passwords. Optional values:
   - `BESO_SECRET_KEY`: the master key (at least 32 characters) that encrypts saved API keys. If you leave it empty, one is generated on first start and kept in the `harness-storage` volume.
   - `INIT_PASSWORD`: if set, the first-time setup screen asks for it before creating the owner.
   - `WEB_PORT` (default `3000`) and `API_PORT` (default `5001`).
3. Run `docker compose up -d --build` in `docker/`.
4. Open the Admin UI at `http://localhost:3000` (or your server's address).

Back up the `harness-storage` volume together with the database. Without the master key, saved provider keys cannot be read and must be entered again.

To read scanned PDFs, the operator can also start an OCR reader (`--profile unstructured` or `--profile docling`) and set `UNSTRUCTURED_API_URL` or `DOCLING_SERVE_URL` in `docker/.env`. See [08-knowledge-bases.md](08-knowledge-bases.md).

## First-time setup

The first time you open the Admin UI, it shows **Set up Beso Harness**:

1. Enter the **Workspace name**, your **Name**, **Email**, and **Password** (at least 8 characters).
2. If the server set `INIT_PASSWORD`, also enter it as the **Setup password**.
3. Click **Create owner**, then sign in.

Email addresses on reserved domains such as `.test` or `.local` are rejected.

## Finding your way around

The sidebar on the left has:

- **Apps:** your chatbots. Opening an app shows its own menu: **Overview**, **Roles & prompts**, **Model**, **Knowledge**, **Deployments**, **Usage**, and **Settings**.
- **Knowledge:** knowledge bases and their documents, and **External connections**.
- **Model providers:** the AI provider keys (OpenAI, OpenRouter).
- **Members:** the people who can sign in to this workspace.
- **Language:** switches the Admin UI between English and Vietnamese. Widgets on the same site follow the same language.
- **Dark mode** and **Sign out**.

Most settings save on their own when you leave a field or change a choice.

## Members of the workspace

Open **Members** and click **Add member** to give someone an account. Enter their name, email, a first password (share it through a safe channel), and a role:

| Workspace role | What they can do |
|---|---|
| **Owner** | Everything. Only the owner adds or removes admins. |
| **Admin** | Configure providers, apps, knowledge, and deployments; add or remove members. |
| **Member** | Chat only, on private chat pages that give them a role. Members never see the Admin UI. See [06-chat-pages-and-members.md](06-chat-pages-and-members.md). |

Workspace roles (owner, admin, member) are about who may use Beso Harness itself. They are separate from the app roles (such as `guest` or `staff`) that end users of your chatbots get.

## What Beso Harness does not do yet

- Chatbots answer from knowledge bases but cannot call tools or take actions.
- There is no built-in evaluation screen yet for scoring a chatbot's answers.
- There is no content moderation beyond the AI provider's own.
- One installation serves one workspace; there is no sign-up for other teams.
