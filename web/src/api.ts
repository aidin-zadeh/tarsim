import type {
  ChatMessage,
  ChatResult,
  IntakeFile,
  ProjectGroup,
  Placement,
  TarsimProject,
  WorkflowResult
} from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers }
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(payload?.detail ?? `${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  chatHistory: (projectId: string) =>
    request<ChatMessage[]>(`/api/v1/projects/${projectId}/chat`),
  chat: (projectId: string, turn: {
    text: string;
    placement: Placement;
    selected_id?: string;
    reference_preview?: string;
    live?: boolean;
    approve_preview?: string;
    formula_edit?: { element_id: string; latex: string; expected_preview: string };
    files?: IntakeFile[];
  }) => request<ChatResult>(`/api/v1/projects/${projectId}/chat`, {
    method: "POST", body: JSON.stringify(turn)
  }),
  listProjects: () => request<TarsimProject[]>("/api/v1/projects"),
  listGroups: () => request<ProjectGroup[]>("/api/v1/project-groups"),
  createGroup: (title: string) => request<ProjectGroup>("/api/v1/project-groups", {
    method: "POST", body: JSON.stringify({ title }),
  }),
  assignGroup: (projectId: string, group_id: string | null) =>
    request<TarsimProject>(`/api/v1/projects/${projectId}/group`, {
      method: "PUT", body: JSON.stringify({ group_id }),
    }),
  createProject: (intake: { title: string; prompt: string; files: IntakeFile[]; group_id?: string; placement: Placement }) =>
    request<TarsimProject>("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify(intake)
    }),
  getProject: (projectId: string) =>
    request<TarsimProject>(`/api/v1/projects/${projectId}`),
  renameProject: (projectId: string, title: string) =>
    request<TarsimProject>(`/api/v1/projects/${projectId}`, {
      method: "PATCH", body: JSON.stringify({ title }),
    }),
  getWorkflow: (projectId: string) =>
    request<WorkflowResult | null>(`/api/v1/projects/${projectId}/workflow`),
  assetUrl: (projectId: string, path: string) =>
    `/api/v1/projects/${projectId}/assets/${path}`
};
