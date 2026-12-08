# Getting Started

Beso Harness runs alongside your project using Docker Compose. Once started, you configure everything through the **Admin UI** (`http://localhost:3000`).

## 1. Starting Beso Harness with Docker

You only need Docker with Compose installed.

1. Copy the example environment file in `docker/`:

   ```bash
   cd docker
   cp .env.example .env
   ```

2. Open `docker/.env` and set the required passwords:
   - **`DB_PASSWORD`** and **`REDIS_PASSWORD`** (required): Choose any strong passwords.
   - **`BESO_SECRET_KEY`** (optional on first start): Master key (at least 32 characters) used to encrypt your provider API keys. If left blank, Beso Harness generates one automatically on first startup and stores it in the `harness-storage` Docker volume. *(Note: the older name `HARNESS_SECRET_KEY` is still accepted.)*
   - **`INIT_PASSWORD`** (optional): If set, the first-run setup screen will ask for this password before creating the owner account.
   - **`WEB_PORT`** (default `3000`) and **`API_PORT`** (default `5001`): Ports exposed on your machine.

   > **Important:** Back up the `harness-storage` volume together with your PostgreSQL database. If `BESO_SECRET_KEY` or the auto-generated key in `harness-storage` is lost, saved provider API keys cannot be decrypted and must be re-entered.

3. Start the services:

   ```bash
   docker compose up -d --build
   ```

   If you want the **devhost** test page (`http://localhost:8080`) to try embedding the widget and testing JWT login locally, include `--profile dev`:

   ```bash
   docker compose --profile dev up -d --build
   ```

4. Optional **OCR readers** for scanned PDFs (start only if you need OCR; these images are several GB):
   ```bash
   docker compose --profile unstructured up -d   # Best for scanned Vietnamese, English, Chinese, Japanese
   # or: docker compose --profile docling up -d
   ```
   Then add `UNSTRUCTURED_API_URL=http://unstructured:8000` (or `DOCLING_SERVE_URL=http://docling:5001`) to `docker/.env` and restart `api` and `worker`.

5. Check that all services are healthy:
   ```bash
   docker compose --profile dev ps
   ```

## 2. First-Run Setup in the Admin UI

1. Open `http://localhost:3000` in your browser.
2. When no owner exists yet, Beso Harness automatically opens **Set up the harness**.
3. Fill in:
   - **Workspace name**
   - **Your name**
   - **Email** (use a standard domain such as `@example.com`; reserved domains like `.test` or `.local` are rejected)
   - **Password** (at least 8 characters)
   - **Init password** (only shown/required if `INIT_PASSWORD` is set in `docker/.env`)
4. Submit to create the workspace and **owner** account, then sign in at `/sign-in`.

## 3. Navigation and Workspace Members

The top navigation bar gives you access to:
- **Apps:** Create and configure chatbots, roles, prompts, widget settings, and usage stats.
- **Knowledge:** Create Knowledge Bases, upload documents, manage chunks, configure External Knowledge APIs, and test retrieval.
- **Model providers:** Save and test API keys for LLM and embedding providers.
- **Members:** Manage workspace administrators.
- **Language switcher (`EN | VI`):** Switches the Admin UI between English and Vietnamese (and syncs with same-origin embedded widgets).
- **Theme:** Dark mode is enabled by default and saved in your browser.

### Adding or Removing Admins and Members
- Under **Members**, enter a name, email, initial password, and a role.
- **Owner** accounts add or remove **Admins**. The owner and admins add or remove **Members**.
- **Admins** can configure providers, apps, roles, prompts, and knowledge bases.
- **Members** are chat-only accounts, for example employees using an internal bot. They never see the Admin UI. After signing in they land on **Your chats** (`/my-chats`), which lists the private standalone pages whose **Role for members** gives them an app role.
- Workspace **Owner/Admin** accounts are strictly for configuring Beso Harness—they are separate from the **end-user roles** used inside your embedded chat widget.
