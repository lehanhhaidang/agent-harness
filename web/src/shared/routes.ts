/** Canonical route builders and path matchers for the Admin UI, Standalone Chat, and Widget. */

export const ROUTES = {
  agents: "/agents",
  agent: (appId: string) => `/agents/${appId}`,
  agentPrompt: (appId: string) => `/agents/${appId}/prompt`,
  agentModel: (appId: string) => `/agents/${appId}/model`,
  agentKnowledge: (appId: string) => `/agents/${appId}/knowledge`,
  agentTools: (appId: string) => `/agents/${appId}/tools`,
  agentDeployments: (appId: string) => `/agents/${appId}/deployments`,
  agentConversations: (appId: string, conversationId?: string) =>
    conversationId
      ? `/agents/${appId}/conversations?conversation=${encodeURIComponent(conversationId)}`
      : `/agents/${appId}/conversations`,
  agentDeployment: (appId: string, deploymentId: string) =>
    `/agents/${appId}/deployments/${deploymentId}`,

  knowledge: "/knowledge",
  knowledgeNew: "/knowledge/new",
  knowledgeExternal: "/knowledge/external",
  knowledgeBase: (kbId: string) => `/knowledge/${kbId}`,
  knowledgeDocuments: (kbId: string) => `/knowledge/${kbId}/documents`,
  knowledgeDocument: (kbId: string, docId: string) => `/knowledge/${kbId}/documents/${docId}`,
  knowledgeSettings: (kbId: string) => `/knowledge/${kbId}/settings`,
  knowledgeTest: (kbId: string) => `/knowledge/${kbId}/test`,

  workflows: "/workflows",
  workflow: (workflowId: string) => `/workflows/${workflowId}`,
  workflowChat: (workflowId: string, deploymentId: string) =>
    `/workflows/${workflowId}/chats/${deploymentId}`,
  workflowRuns: (workflowId: string, runId?: string) =>
    runId ? `/workflows/${workflowId}/runs?run=${runId}` : `/workflows/${workflowId}/runs`,

  evaluations: "/evaluation",
  questionSets: "/evaluation?tab=sets",
  questionSet: (setId: string) => `/evaluation/question-sets/${setId}`,
  evaluationNew: "/evaluation/new",
  evaluation: (evaluationId: string) => `/evaluation/${evaluationId}`,

  tools: "/tools",
  mcpServer: (serverId: string) => `/tools/mcp/${serverId}`,

  connections: "/connections",
  approvals: "/approvals",
  auditLog: "/audit-log",

  settings: "/settings",
  settingsAccount: "/settings/account",
  settingsGeneral: "/settings/general",
  settingsUploads: "/settings/uploads",
  settingsSandbox: "/settings/sandbox",
  settingsUsage: "/settings/usage",
  systemLimits: "/settings/system/limits",
  systemSignUp: "/settings/system/sign-up",
  systemProviders: "/settings/system/providers",
  systemWorkspaces: "/settings/system/workspaces",
  systemWorkspace: (workspaceId: string) =>
    `/settings/system/workspaces/${encodeURIComponent(workspaceId)}`,
  providers: "/settings/providers",
  members: "/settings/members",

  myChats: "/my-chats",
  standaloneChat: (code: string) => `/s/${code}`,
  signIn: "/sign-in",
  signUp: "/sign-up",
  setup: "/setup",

  embedScript: "/embed.js",
  v1ChatMessages: "/v1/chat/messages",
} as const;

export const ROUTE_PATTERNS = {
  /** Pages that lay out the whole main area themselves. */
  appOrWorkflowDetail: /^\/agents\/[^/]+|^\/workflows\/[^/]+(\/runs)?$/,
  /** The workflow editor and its Runs tab. */
  workflowDetail: /^\/workflows\/[^/]+(\/runs)?$/,
  agentDeploymentId: /^\/agents\/[^/]+\/deployments\/([^/]+)/,
  knowledgeDocumentId: /^\/knowledge\/[^/]+\/documents\/([^/]+)/,
} as const;
