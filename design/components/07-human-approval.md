# 7. Human approval for tool actions

**Status:** decided (simple version). Hardening is deferred until evaluation can measure it.

**Requirement:** actions that affect the outside world (payments, refunds) need a human decision.

## Decisions

Approval works at the level of each tool call inside the agent loop:

1. **Approval policy per tool, set by the admin:** never, always, or when arguments match a condition (for example amount > X).
2. **When a call needs approval:** the run pauses, its state is stored in the database, and an approval request shows the tool name and arguments. After the decision, a Celery task resumes the run. With Pydantic AI this uses deferred tool requests and a serialized conversation.
3. **Who approves and through which channel:** configured per tool (Admin UI, email, chat or webhook, or the end user confirming in the widget).
4. **Timeout** and the outcome on timeout are admin settings (suggested default: reject).
5. **Idempotency key** for every tool call so retries never execute twice, and an **audit log** of every call and decision (who, when, which arguments).
6. Approvers can only **approve or reject** in the first version; editing arguments comes later.

## Deferred hardening (after evaluation exists)

1. Cumulative limits per user or conversation, so a large action cannot be split into small ones to avoid approval.
2. Bind a hash of the tool and arguments to the approval request; re-check policy and permissions when the run resumes.
3. Show the approver the conversation, retrieved chunks, and tool results that led to the call, including injection flags (component 6).
4. Warn in the Admin UI when end users may self-confirm a high-risk tool (self-confirmation stops indirect injection, not a malicious user).
5. Show the pending state when the user reopens the widget; block duplicate execution inside the harness when the downstream tool ignores idempotency keys.

**Moved into P3** (owner, 2026-12-09, spec [P3-07](../specs/P3-07-approval-idempotency-audit.md)): the arguments hash and the policy check on resume (item 2), and the pending state on reopening and blocking duplicate execution inside the harness (item 5).

## Research notes

- Pausing at each tool call is a common pattern in agent frameworks (n8n, Agno, Microsoft Agent Framework, Pydantic AI). In workflow-based platforms, human input is typically a workflow node, and agent tool calls run without pausing.
- Pydantic AI notes that tool approval is not an authorization boundary when a client can submit conversation history; the harness keeps conversations on the server.

## Sources

- https://docs.n8n.io/advanced-ai/human-in-the-loop-tools/index.md
- https://docs.agno.com/hitl/user-confirmation
- https://learn.microsoft.com/en-us/agent-framework/agents/tools/tool-approval
- https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/
