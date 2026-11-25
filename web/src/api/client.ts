export type Space = "dev" | "personal";
export type Category = "profile" | "episodic" | "procedural";
export type MemoryStatus = "active" | "pending_review" | "superseded" | "archived";

export interface MemoryItem {
  id: string;
  space: Space;
  category: Category;
  project: string | null;
  content: string;
  tags: string[];
  status: MemoryStatus;
  importance: number;
  pinned: boolean;
  access_count: number;
  source_client: string | null;
  created_at: string;
  updated_at: string;
}

export interface SearchResultItem {
  memory: MemoryItem;
  score: number;
  bm25_rank: number | null;
  vec_rank: number | null;
  rerank_score: number | null;
}

export interface MemoryVersion {
  id: string;
  memory_id: string;
  prev_content: string | null;
  new_content: string;
  action: string;
  reason: string | null;
  actor: string | null;
  changes: Record<string, { old: unknown; new: unknown }> | null;
  created_at: string;
}

export interface ClientInfo {
  id: string;
  name: string;
  can_read_dev: boolean;
  can_write_dev: boolean;
  can_read_personal: boolean;
  can_write_personal: boolean;
  auto_approve_dev: boolean;
  auto_approve_personal: boolean;
  is_admin: boolean;
  is_active: boolean;
  created_at: string;
}

export interface ClientCreated {
  client: ClientInfo;
  token: string;
}

export interface HealthInfo {
  status: string;
  db_path: string;
  embedding_provider: string;
  rerank_provider: string;
  llm_provider: string;
  active_memories: number;
  pending_review_memories: number;
  pending_governance_jobs: number;
}

export interface IngestResponse {
  status: "applied" | "queued_for_review" | "queued_background" | "skipped";
  action: "ADD" | "UPDATE" | "SUPERSEDE" | "NOOP" | null;
  memory: MemoryItem | null;
  reason: string | null;
}

export interface ExportResponse {
  export_dir: string;
  files_written: number;
  memories_exported: number;
}

export interface BatchActionResponse {
  action: string;
  processed: number;
  skipped: number;
}

const TOKEN_STORAGE_KEY = "mnemocore_token";

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

export function setStoredToken(token: string): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token.trim());
}

export function clearStoredToken(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-json errors
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthInfo>("/health"),
  me: () => request<ClientInfo>("/api/v1/clients/me"),

  listMemories: (params: {
    space?: Space | "";
    category?: Category | "";
    project?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.space) qs.set("space", params.space);
    if (params.category) qs.set("category", params.category);
    if (params.project) qs.set("project", params.project);
    qs.set("limit", String(params.limit ?? 80));
    return request<MemoryItem[]>(`/api/v1/memories?${qs.toString()}`);
  },

  searchMemories: (body: {
    query: string;
    spaces?: Space[];
    project?: string | null;
    category?: Category | null;
    top_k?: number;
  }) =>
    request<SearchResultItem[]>("/api/v1/memories/search", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  createMemory: (body: {
    content: string;
    space: Space;
    category: Category;
    project?: string | null;
    tags: string[];
    importance: number;
    pinned: boolean;
  }) =>
    request<MemoryItem>("/api/v1/memories", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  ingestMemory: (body: {
    raw_text: string;
    space: Space;
    project?: string | null;
    async_mode?: boolean;
  }) =>
    request<IngestResponse>("/api/v1/memories/ingest", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateMemory: (
    id: string,
    body: {
      content?: string;
      category?: Category;
      project?: string | null;
      tags?: string[];
      importance?: number;
      pinned?: boolean;
      reason?: string | null;
    }
  ) =>
    request<MemoryItem>(`/api/v1/memories/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteMemory: (id: string) =>
    request<void>(`/api/v1/memories/${id}`, { method: "DELETE" }),

  batchMemories: (action: "delete" | "pin" | "unpin", memory_ids: string[]) =>
    request<BatchActionResponse>("/api/v1/memories/batch", {
      method: "POST",
      body: JSON.stringify({ action, memory_ids }),
    }),

  listVersions: (id: string) =>
    request<MemoryVersion[]>(`/api/v1/memories/${id}/versions`),

  restoreVersion: (memoryId: string, versionId: string) =>
    request<MemoryItem>(`/api/v1/memories/${memoryId}/versions/${versionId}/restore`, {
      method: "POST",
    }),

  listInbox: (space?: Space | "") => {
    const qs = new URLSearchParams();
    if (space) qs.set("space", space);
    return request<MemoryItem[]>(`/api/v1/inbox?${qs.toString()}`);
  },

  batchInbox: (action: "approve" | "reject", memory_ids: string[], reason?: string) =>
    request<BatchActionResponse>("/api/v1/inbox/batch", {
      method: "POST",
      body: JSON.stringify({ action, memory_ids, reason: reason || null }),
    }),

  approveInbox: (id: string, edited_content?: string, reason?: string) =>
    request<MemoryItem>(`/api/v1/inbox/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({
        edited_content: edited_content || null,
        reason: reason || null,
      }),
    }),

  rejectInbox: (id: string, reason?: string) =>
    request<MemoryItem>(`/api/v1/inbox/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason: reason || null }),
    }),

  listClients: () => request<ClientInfo[]>("/api/v1/clients"),

  createClient: (body: {
    name: string;
    can_read_dev: boolean;
    can_write_dev: boolean;
    can_read_personal: boolean;
    can_write_personal: boolean;
    auto_approve_dev: boolean;
    auto_approve_personal: boolean;
    is_admin: boolean;
  }) =>
    request<ClientCreated>("/api/v1/clients", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateClient: (id: string, body: Partial<ClientInfo>) =>
    request<ClientInfo>(`/api/v1/clients/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteClient: (id: string) =>
    request<void>(`/api/v1/clients/${id}`, { method: "DELETE" }),

  exportMarkdown: () =>
    request<ExportResponse>("/api/v1/export/markdown", { method: "POST" }),
};
