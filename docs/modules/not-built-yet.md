# Not built yet

Planned work and known gaps, grouped by module. Nothing here has a date.

| Module | Planned or missing |
|---|---|
| Platform | Network-level isolation of outbound traffic, fair queues between workspaces, PostgreSQL row-level security, file storage on S3 |
| Accounts and workspaces | Email verification and reset links, invitations, several workspaces per account, sign-in with Google or GitHub, a default set of lent models for new sign-ups |
| Model providers | Several keys per provider with cooldown, fallback models, default chat and rerank models, prompt cache settings and statistics |
| Agents and chat | Files and images for the model, a shared conversation for a group, permissions per end user, agent avatars |
| Knowledge and RAG | PowerPoint files, syncing from outside sources, merging duplicate entities in the graph, Vietnamese word segmentation |
| Tools and MCP | Agents offered as MCP tools, MCP servers as local processes |
| Approvals and audit | Editing arguments before approving, cumulative limits |
| Deployments | Server SDKs, single sign-on, a standalone page for a workflow |
| Messaging channels | Zalo, Messenger, Slack |
| Workflows | Parallel branches and items, structured output through the model's native mode, filtering by document properties in the Knowledge step |
| Evaluation | Traces sent to Langfuse, more scoring libraries |
| Safety | Moderation of questions and answers, an injection classifier, scanning passages during indexing |

**Decided against for now:** choosing a model by question difficulty, until measurements show a need.
