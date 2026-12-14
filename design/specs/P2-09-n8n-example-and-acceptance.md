# P2-09: n8n example and phase acceptance

## 1. Goal

Ship an importable n8n workflow that relays Telegram messages through the headless API. Then check that P2 is done ([P2 step 9](../phases/P2.md#9-n8n-example-and-phase-acceptance)): one app, with two roles and role-restricted knowledge bases, is served at the same time through `widget`, `console`, `standalone` (public and private), and `api` (`blocking` and `streaming`). Each surface keeps its own identity, permissions, and rate limits. Finally, record the result and update the roadmap, the decision log, and `PROJECT.md`.

## 2. Behavior

Sources:
- **n8n node names and parameters**, read in n8n's source on its `master` branch, in `packages/nodes-base/nodes/`:
  - The Telegram Trigger (`telegramTrigger`, `updates: ["message"]`) passes the Telegram Update through unchanged, so the item holds `message.text` and `message.chat.id` (`Telegram/TelegramTrigger.node.ts`).
  - The Telegram node (`telegram`) sends with resource `message`, operation `sendMessage`, and the required `chatId` and `text` (`Telegram/Telegram.node.ts`).
  - The HTTP Request node, version 4.x, takes `method`, `url`, `authentication: genericCredentialType` with `genericAuthType: httpHeaderAuth`, `sendBody`, `specifyBody: json`, `jsonBody`, and `options.timeout` in milliseconds (`HttpRequest/V3/HttpRequestV3.node.ts`).
- **Importing:** n8n's export-and-import docs say a workflow is saved and imported as JSON, and that an export includes credential names and IDs. The example therefore ships with no credential.
- **Update fields:** the Telegram Bot API's [Update](https://core.telegram.org/bots/api#update) object carries `message`, and a `Chat` has an integer `id`.
- **Acceptance:** the automated check follows P1's acceptance test (`tests/integration/acceptance/test_p1_acceptance.py`): real PostgreSQL and Redis, runs executed inline with a scripted model that records the prompt it saw.

### Normal path

1. **The n8n workflow**
   - *Input:* An operator imports `docs/examples/n8n-telegram/workflow.json` into n8n, then:
     - creates a Telegram credential for their bot;
     - creates a Header Auth credential with name `Authorization` and value `Bearer harness_sk_…`;
     - sets the Agent Harness address in the HTTP Request node.
   - *Result:* the workflow has three nodes.
     - **Telegram Trigger** (`updates: ["message"]`).
     - **Ask Agent Harness**: `POST {HARNESS_URL}/v1/chat/messages` with this body:
       ```json
       {
         "query": "{{ $json.message.text }}",
         "external_user_id": "tg-{{ $json.message.chat.id }}",
         "conversation_id": "latest",
         "response_mode": "blocking"
       }
       ```
       Its timeout is 150 000 ms, above the API's blocking timeout.
     - **Reply**: Telegram `sendMessage` to `chatId = {{ $('Telegram Trigger').item.json.message.chat.id }}`, with `text = {{ $json.answer }}`.
   - The API key and the bot token live only in n8n credentials. The JSON names neither and holds no credential IDs.
   - Each Telegram chat is its own end user (`external:tg-<chat id>`), so it keeps its own history and per-user rate limit.

2. **The guide next to the workflow**
   - *Input:* `docs/examples/n8n-telegram/README.md`.
   - *Result:* the steps to set it up:
     1. create an `api` deployment and a `fixed_roles` key (Admin UI → app → Deployments);
     2. create the two credentials;
     3. import the workflow;
     4. set the address;
     5. activate it.

     It also covers what the bot shows on errors: the HTTP status and the `code` from the API, and how to branch on them in n8n. It notes that Telegram limits a message to 4096 characters.

3. **Automated acceptance** (`tests/integration/acceptance/test_p2_acceptance.py`)
   - *Setup:* one app with roles `staff` and `guest`. Each role has its own knowledge base and a published prompt, and the owner's workspace also has a `member` account. The deployments:

     | Deployment | Who gets which role |
     |---|---|
     | `widget` | anonymous visitors get `guest`; a host-signed JWT gives `staff` |
     | `console` | the owner gets `staff` |
     | public `standalone` | visitors get `guest` |
     | private `standalone` | members get `staff` |
     | `api` with a fixed-roles key | `guest`, with `external_user_id` |
     | `api` with a verified-user key | the role comes from the host token |

   - *Result:* every caller asks the same question about both documents, and these hold:
     - **Permissions:** the prompt the model saw, and the stored sources, contain only the caller's role's document. `staff` callers see the staff document and never the guest document, and the other way round.
     - **Identity:** each surface creates its own end user. The same person reaching two surfaces does not see the other surface's conversations (listing conversations shows only that surface's).
     - **Rate limits:** with a per-end-user limit of 1 on one deployment, its second message gets `429`, while the same question on another deployment still works.
     - **API modes:** `blocking` returns JSON whose answer and sources match `streaming`'s events for the same question.
     - **The n8n example:** `workflow.json` parses as JSON. Its nodes are the three types above. Its HTTP body, after its expressions are replaced with sample values, is a valid `POST /v1/chat/messages` request. It holds no secret (`harness_sk_` or a credential ID).

4. **Manual acceptance**
   - *Input:* The owner runs the Docker stack, and before starting it runs `docker compose down` once, because #39 changed the compose network. Then they:
     - walk through the new Admin UI: sidebars, readiness, Deployments tabs, key generation, Token Inspector;
     - chat through each surface with a real provider key;
     - optionally import the n8n workflow with their own bot.
   - *Result:* recorded in an **Acceptance** section of `design/phases/P2.md`, as for P1, with pass or fail per check and any notes.

5. **Closing the phase**
   - *Result:*
     - `design/phases/P2.md` is marked done, with its acceptance section and a "Carried over" list. The list includes the P8 items already noted, plus anything acceptance finds.
     - `design/roadmap.md`, `design/decision-log.md`, and `PROJECT.md` are updated.

### Edge cases and errors

6. **API errors in the workflow**
   - *Input:* The API answers `429`, `401`, or `504`, or a model error such as `503`.
   - *Result:* the HTTP Request node fails and n8n stops the run (n8n's default). The README shows how to turn on the node's "Continue on fail" and add a reply node with a short apology on the error branch. The example itself stays at three nodes.

## 3. Access and limits

- **The example:** it needs an `api` deployment and a `fixed_roles` key. The key's per-key rate limit (default 60 per minute) and the per-end-user limit apply to each Telegram chat.
- **Secrets:** none in the repository. The automated check fails if `workflow.json` contains `harness_sk_`, a credential `id`, or a Telegram token pattern.

## 4. Not in this step

- A native Telegram connector inside Agent Harness (P6).
- Group chats and Telegram replies with files or markdown entities; the example sends plain text.
- Running n8n in CI.

## 5. Open questions

None.
