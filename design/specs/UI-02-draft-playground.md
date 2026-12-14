# UI-02: Playground for a role's draft prompt

## 1. Goal

Let an admin chat with a role's **draft** prompt on the Roles page before publishing it, with the app's real knowledge and tools, without the chat appearing anywhere else. Planned in the UI refactor plan v2, points 5 and 6.

## 2. Behavior

Sources: the draft playground of established prompt platforms (Dify's debug and preview, OpenAI's playground); the hidden-deployment pattern of our own app tools (P3-04).

### Normal path

1. **Starting a playground session**
   - *Input:* Admin calls `POST /console/api/apps/roles/{R1}/playground/session` for role `guest` of app `A1`.
   - *Result:* The first call creates `A1`'s hidden `playground` deployment (`history_enabled = false`, one per app, guarded by the partial unique index `uq_deployments_app_playground`). Responds `200 OK` with a chat session for the admin's account as role `guest` and `app_code`, the deployment's code. Later calls reuse the same deployment.
2. **Answers use the draft**
   - *Input:* The playground chat sends "Hello" while `guest` has published "Published words." and a draft of "Draft words.".
   - *Result:* The run's system prompt is "Draft words.". Knowledge and tools are the role's real ones. The stored message has no prompt version.
3. **No approval in the playground**
   - *Input:* The model calls a tool whose policy asks for approval.
   - *Result:* The call is refused as in a run that cannot wait; no approval request is created. A run without a prompt version never waits.
4. **Nothing is kept for later**
   - *Result:* `GET /widget/api/apps/{app_code}` reports `console_sign_in = true` and `history_enabled = false`; listing conversations fails with `403` (`history_disabled`). **New chat** starts a new conversation. The deployment never appears in deployment lists, readiness, or the deployment page.

### Edge cases and errors

5. Unknown role or another workspace's role: `404` (`role_not_found`).
6. A blank draft, or no model for the role or the app: the run ends with `not_configured`.
7. The public widget session endpoints refuse the playground code with `404` (`unknown_app`), as for `console`.

### Admin UI

8. The Roles page (the one-role view and each role's page) shows **Try it** beside the prompt editor on wide screens and below it on narrower ones: the usual chat widget mounted in the page, a **Chat as** role picker when the app has several roles, a note that answers use the saved draft, and **New chat**, which starts an empty conversation.

## 3. Access and limits

Workspace `owner` and `admin`. Playground messages count toward the deployment's rate limits and the app's usage like any chat.

## 4. Not in this step

Approvals inside the playground; comparing two prompt versions side by side (evaluation, P7); a mail tool.

## 5. Open questions

None.
