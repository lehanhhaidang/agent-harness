# P2-07: Workspace `member` role

## 1. Goal

Add a third workspace role, `member`, next to `owner` and `admin`. A member signs in with a Agent Harness account and chats only through private `standalone` pages whose mapping gives `member` an app role. A member never reaches the Admin UI or any other console endpoint ([P2 step 7](../phases/P2.md#7-workspace-member-role)).

## 2. Behavior

Sources:
- A chat-only workspace role: the reference platform's workspace roles are `owner`, `admin`, `editor`, `normal`, and `dataset_operator` (`api/enums/account.py`); `normal` is outside its editing roles (`is_editing_role`). Its web apps have an access mode `private_all`, described in its code as letting every member open the web app (`api/enums/__init__.py`, `controllers/openapi/app_webapp.py`).
- Settled with the owner on 2026-12-08: owners and admins add and remove members, while only the owner manages admins; a member who signs in without a link lands on a list of their chat pages; members use private standalone pages only, not the `console` deployment, so the P2 decision row changes accordingly.
- Separating "who is signed in" from "who may administer": our own split of the existing `AdminDep` into an account admission and an admin admission. It follows the role checks in the reference above.

### Normal path

1. **Adding a member**
   - *Input:* An `owner` or `admin` calls `POST /console/api/members` with `{ "email": "staff@example.com", "name": "Staff", "password": "…", "role": "member" }`.
   - *Result:*
     - `201` with `MemberResponse`, `role = "member"`.
     - `role` defaults to `"admin"`, which keeps the current behavior. `GET /console/api/members` lists members with their roles.
     - `DELETE /console/api/members/{account_id}` removes a member when called by an owner or an admin.

2. **Mapping `member` on a private standalone page**
   - *Input:* Admin calls `PUT /console/api/apps/{app_id}/deployments/standalone` with `{ "enabled": true, "access_mode": "private", "owner_role_id": "<R_internal>", "admin_role_id": "<R_internal>", "member_role_id": "<R_staff>" }`.
   - *Result:* The deployment's role mapping stores `"member" → R_staff` next to `owner` and `admin`. Enabling a private page needs at least one of the three mapped (`422` `invalid_role_mapping` otherwise).

3. **A member chats on a private standalone page**
   - *Input:* `staff@example.com` opens `/s/{code}`, is sent to `/sign-in?next=/s/{code}`, and signs in.
   - *Result:*
     - `POST /console/api/deployments/standalone/{code}/session` returns a session with `roles = ["staff"]`.
     - The end user is `account:<account id>`, as for owners and admins, so the member's history follows them across browsers.

4. **A member's landing page**
   - *Input:* A member signs in without `next`, or opens any Admin UI page.
   - *Result:*
     - The web app sends them to `/my-chats`.
     - The page calls `GET /console/api/me/chat-pages` and lists the enabled private standalone pages of the workspace that map `member` to a role. Each entry has the app name, the page name, and a link to `/s/{code}`.
     - With none, the page says so and offers sign-out.

### Edge cases and errors

5. **Members are refused everywhere else**
   - *Input:* A member's session calls any other `/console/api/*` endpoint: apps, roles, prompts, deployments, knowledge, providers, members, usage, API keys, the console deployment's active lookup, or its session.
   - *Result:* `403` with code `forbidden`. The endpoints a member may call are:
     - `POST /console/api/login`, `/refresh`, and `/logout`;
     - `GET /console/api/me` (with `role = "member"`);
     - `GET /console/api/me/chat-pages`;
     - `POST /console/api/deployments/standalone/{code}/session`.

6. **Unmapped member on a private page**
   - *Input:* A member opens a private standalone page whose mapping has no `member` entry.
   - *Result:* `403` `standalone_role_not_mapped`, shown on `/s/{code}` with a sign-out action, as for unmapped admins in P2-04.

7. **Who may manage whom**
   - *Input:*
     - An admin adds or removes an admin.
     - Anyone removes the owner.
     - A member calls the members endpoints.
     - A request has `role = "owner"` or an unknown role.
   - *Result:*
     - `403` `forbidden` for the first three.
     - `422` for the last, as FastAPI's request validation error (`detail`): the request schema accepts only `admin` and `member`.

8. **Members and the `console` deployment**
   - *Input:* Admin sends `member_role_id` to `PUT /console/api/apps/{app_id}/deployments/console`.
   - *Result:* The field is not part of that request and is ignored. Members never get a console session: they cannot reach the Admin UI, where the console assistant lives.

9. **Deleting the mapped role**
   - *Input:* Admin deletes `R_staff`.
   - *Result:* The `member` mapping is removed (`ON DELETE CASCADE`, as in P2-03). The page then refuses members with `standalone_role_not_mapped`, and `/my-chats` no longer lists it.

## 3. Access and limits

- **Adding or removing members:** `owner` or `admin`. Adding or removing admins: `owner` only (unchanged).
- **Endpoints a member may call:** the six listed in example 5. The API enforces this through two admissions: an account admission (any active member of the workspace) and an admin admission (`owner` or `admin`), which every other console endpoint uses.
- **Web app:** every Admin UI route redirects a member to `/my-chats`. `/s/{code}` and `/my-chats` work for members.
- **No new limits.** A member's chats use the deployment's rate limits from P2-05.

## 4. Not in this step

- Invitations by email (the owner or admin sets the first password, as for admins today).
- Members using the `console` deployment.
- Choosing specific members for a page. Today every member gets the mapped role, as with `private_all` on the reference platform.
- Editing a member's role in place (remove and add again).

## 5. Open questions

None. The three choices above were settled with the owner on 2026-12-08.
