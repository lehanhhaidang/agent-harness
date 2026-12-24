"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addMcpServerMutation,
  approveMcpToolsMutation,
  checkCodeSandboxMutation,
  checkToolConnectionMutation,
  createAppToolMutation,
  createHttpToolMutation,
  createToolImportMutation,
  createWorkflowToolMutation,
  deleteAppToolMutation,
  deleteMcpServerMutation,
  deleteToolCredentialsMutation,
  deleteToolImportMutation,
  deleteWorkflowToolMutation,
  editMcpServerMutation,
  getCodeSandboxOptions,
  getCodeSandboxQueryKey,
  getMcpServerOptions,
  getMcpServerQueryKey,
  getToolCredentialsOptions,
  getToolCredentialsQueryKey,
  getToolImportOptions,
  getToolImportQueryKey,
  listAppToolsOptions,
  listAppToolsQueryKey,
  listAttachedToolsQueryKey,
  listAvailableToolsQueryKey,
  listMcpServersOptions,
  listMcpServersQueryKey,
  listToolImportsOptions,
  listToolImportsQueryKey,
  listToolPluginsOptions,
  listToolPluginsQueryKey,
  listToolUsesOptions,
  listToolUsesQueryKey,
  listWorkflowToolsOptions,
  listWorkflowToolsQueryKey,
  type McpServerResponse,
  previewToolImportMutation,
  refreshMcpServerMutation,
  saveCodeSandboxMutation,
  saveToolCredentialsMutation,
  listMcpAppsOptions,
  startMcpSignInMutation,
  type ToolSource,
  tryToolMutation,
  updateAppToolMutation,
  updateHttpToolMutation,
  updateToolImportMutation,
  updateWorkflowToolMutation,
} from "@/shared/api";
import { operationKeyPrefix } from "@/shared/query";

const ATTACHED_TOOLS = operationKeyPrefix(listAttachedToolsQueryKey({ path: { app_id: "" } }));
const AVAILABLE_TOOLS = operationKeyPrefix(listAvailableToolsQueryKey({ path: { app_id: "" } }));

/** A change of any tool may change what apps can attach and which attachments still work. */
function useInvalidateTools() {
  const queryClient = useQueryClient();
  return (...keys: readonly (readonly unknown[])[]) =>
    Promise.all(
      [...keys, listToolUsesQueryKey(), ATTACHED_TOOLS, AVAILABLE_TOOLS].map((queryKey) =>
        queryClient.invalidateQueries({ queryKey }),
      ),
    );
}

// ---------- built-in ----------

export function useToolPlugins() {
  return useQuery(listToolPluginsOptions());
}

export function useToolCredentials(plugin: string, enabled: boolean) {
  return useQuery({ ...getToolCredentialsOptions({ path: { plugin } }), enabled });
}

export function useSaveToolCredentials() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...saveToolCredentialsMutation(),
    onSuccess: (_data, { path }) =>
      invalidate(listToolPluginsQueryKey(), getToolCredentialsQueryKey({ path })),
  });
}

export function useDeleteToolCredentials() {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateTools();
  return useMutation({
    ...deleteToolCredentialsMutation(),
    onSuccess: (_data, { path }) => {
      queryClient.removeQueries({ queryKey: getToolCredentialsQueryKey({ path }) });
      return invalidate(listToolPluginsQueryKey());
    },
  });
}

export function useCheckTool() {
  return useMutation(checkToolConnectionMutation());
}

export function useTryTool() {
  return useMutation(tryToolMutation());
}

// ---------- where tools are used ----------

/** Names of the apps that attached anything of one source, each once. */
export function useUsedBy(source: ToolSource, sourceId: string): string[] {
  const uses = useQuery(listToolUsesOptions());
  const mine = uses.data?.filter((use) => use.source === source && use.source_id === sourceId);
  return [...new Set(mine?.map((use) => use.app_name))];
}

// ---------- MCP servers ----------

export function useMcpServers() {
  return useQuery(listMcpServersOptions());
}

export function useMcpServer(serverId: string) {
  return useQuery(getMcpServerOptions({ path: { server_id: serverId } }));
}

/** Tools that wait for an admin: new ones, and ones whose definition changed. */
export function toReview(server: McpServerResponse): number {
  return server.tools.filter((tool) => tool.status === "pending" || tool.status === "changed")
    .length;
}

export function useToolsToReview(): number {
  return (useMcpServers().data ?? []).reduce((sum, server) => sum + toReview(server), 0);
}

function useStoreServer() {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateTools();
  return (server: McpServerResponse) => {
    queryClient.setQueryData(getMcpServerQueryKey({ path: { server_id: server.id } }), server);
    return invalidate(listMcpServersQueryKey());
  };
}

export function useAddMcpServer() {
  const store = useStoreServer();
  return useMutation({ ...addMcpServerMutation(), onSuccess: store });
}

export function useEditMcpServer() {
  const store = useStoreServer();
  return useMutation({ ...editMcpServerMutation(), onSuccess: store });
}

export function useApproveMcpTools() {
  const store = useStoreServer();
  return useMutation({ ...approveMcpToolsMutation(), onSuccess: store });
}

export function useRefreshMcpServer() {
  const store = useStoreServer();
  return useMutation({ ...refreshMcpServerMutation(), onSuccess: store });
}

export function useDeleteMcpServer() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...deleteMcpServerMutation(),
    onSuccess: () => invalidate(listMcpServersQueryKey()),
  });
}

/** Leaves the page: the browser goes to the server's sign-in and comes back to the server's page. */
/** Well-known apps that can be added without looking up their address. */
export function useMcpApps() {
  return useQuery(listMcpAppsOptions());
}

export function useMcpSignIn() {
  return useMutation({
    ...startMcpSignInMutation(),
    onSuccess: ({ authorization_url: url }) => window.location.assign(url),
  });
}

// ---------- imports and HTTP tools ----------

export function useToolImports() {
  return useQuery(listToolImportsOptions());
}

export function useToolImport(importId: string | undefined, enabled: boolean) {
  return useQuery({
    ...getToolImportOptions({ path: { import_id: importId ?? "" } }),
    enabled: enabled && Boolean(importId),
  });
}

export function usePreviewImport() {
  return useMutation(previewToolImportMutation());
}

function useInvalidateImports() {
  const invalidate = useInvalidateTools();
  return (importId?: string) =>
    importId
      ? invalidate(
          listToolImportsQueryKey(),
          getToolImportQueryKey({ path: { import_id: importId } }),
        )
      : invalidate(listToolImportsQueryKey());
}

export function useCreateImport() {
  const invalidate = useInvalidateImports();
  return useMutation({ ...createToolImportMutation(), onSuccess: () => invalidate() });
}

export function useUpdateImport() {
  const invalidate = useInvalidateImports();
  return useMutation({
    ...updateToolImportMutation(),
    onSuccess: (_data, { path }) => invalidate(path.import_id),
  });
}

export function useCreateHttpTool() {
  const invalidate = useInvalidateImports();
  return useMutation({ ...createHttpToolMutation(), onSuccess: () => invalidate() });
}

export function useUpdateHttpTool() {
  const invalidate = useInvalidateImports();
  return useMutation({
    ...updateHttpToolMutation(),
    onSuccess: (_data, { path }) => invalidate(path.import_id),
  });
}

export function useDeleteImport() {
  const invalidate = useInvalidateImports();
  return useMutation({ ...deleteToolImportMutation(), onSuccess: () => invalidate() });
}

// ---------- apps as tools ----------

export function useAppTools() {
  return useQuery(listAppToolsOptions());
}

export function useCreateAppTool() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...createAppToolMutation(),
    onSuccess: () => invalidate(listAppToolsQueryKey()),
  });
}

export function useUpdateAppTool() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...updateAppToolMutation(),
    onSuccess: () => invalidate(listAppToolsQueryKey()),
  });
}

export function useDeleteAppTool() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...deleteAppToolMutation(),
    onSuccess: () => invalidate(listAppToolsQueryKey()),
  });
}

// ---------- workflows as tools ----------

export function useWorkflowTools() {
  return useQuery({ ...listWorkflowToolsOptions(), staleTime: 0 });
}

export function useCreateWorkflowTool() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...createWorkflowToolMutation(),
    onSuccess: () => invalidate(listWorkflowToolsQueryKey()),
  });
}

export function useUpdateWorkflowTool() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...updateWorkflowToolMutation(),
    onSuccess: () => invalidate(listWorkflowToolsQueryKey()),
  });
}

export function useDeleteWorkflowTool() {
  const invalidate = useInvalidateTools();
  return useMutation({
    ...deleteWorkflowToolMutation(),
    onSuccess: () => invalidate(listWorkflowToolsQueryKey()),
  });
}

// ---------- code sandbox ----------

export function useCodeSandbox() {
  return useQuery(getCodeSandboxOptions());
}

export function useSaveCodeSandbox() {
  const queryClient = useQueryClient();
  return useMutation({
    ...saveCodeSandboxMutation(),
    onSuccess: (saved) => queryClient.setQueryData(getCodeSandboxQueryKey(), saved),
  });
}

export function useCheckCodeSandbox() {
  return useMutation(checkCodeSandboxMutation());
}
