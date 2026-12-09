# P6-03: Invitations

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let owners and admins invite people by email with a role, replacing first passwords when SMTP is set. ([P6 step 3](../phases/P6.md#3-invitations)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- Invite with email and role; the email holds a link valid for `INVITE_EXPIRY_HOURS` (suggested 72).
- Accepting with an existing account adds the membership; without one, the person sets a name and password first.
- Expired, revoked, or used links are refused; pending invitations are listed and can be revoked or resent.
- Without SMTP, the P2 first-password flow stays.

## 3. Access and limits

- Owners invite admins and members; admins invite members (same rules as P2).

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None.
