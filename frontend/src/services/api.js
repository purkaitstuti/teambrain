const BASE_URL = globalThis.location?.hostname === "teambrain-phi.vercel.app"
  ? ""
  : (import.meta.env.VITE_API_URL || import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

// Administrator session token (issued by POST /api/admin/login). Kept in
// sessionStorage only - never persisted beyond the browser session, and
// agent API keys are never stored here (they are shown once, at issuance).
const ADMIN_TOKEN_KEY = "teambrain_admin_token";
// Human user session token (issued by POST /api/auth/login)
const HUMAN_TOKEN_KEY = "teambrain_human_token";

export function getAdminToken() {
  try {
    return sessionStorage.getItem(ADMIN_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAdminToken(token) {
  try {
    if (token) sessionStorage.setItem(ADMIN_TOKEN_KEY, token);
    else sessionStorage.removeItem(ADMIN_TOKEN_KEY);
  } catch {
    // Storage unavailable (private mode etc.) - session simply won't persist.
  }
}

export function getHumanToken() {
  try {
    return sessionStorage.getItem(HUMAN_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setHumanToken(token) {
  try {
    if (token) sessionStorage.setItem(HUMAN_TOKEN_KEY, token);
    else sessionStorage.removeItem(HUMAN_TOKEN_KEY);
  } catch {
    // Storage unavailable (private mode etc.) - session simply won't persist.
  }
}

export class ApiError extends Error {
  constructor(message, { kind, status } = {}) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
  }
}

async function request(path, options = {}) {
  const url = `${BASE_URL}${path}`;
  const adminToken = getAdminToken();
  const humanToken = getHumanToken();
  const token = humanToken || adminToken;
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };
  const { timeoutMs, ...fetchOptions } = options;

  let response;
  try {
    let signal = fetchOptions.signal;
    let timeoutId;
    if (timeoutMs) {
      const controller = new AbortController();
      signal = controller.signal;
      timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    }
    try {
      response = await fetch(url, {
        ...fetchOptions,
        signal,
        headers,
      });
    } finally {
      if (timeoutId) clearTimeout(timeoutId);
    }
  } catch (err) {
    const isTimeout = err?.name === "AbortError";
    throw new ApiError(
      isTimeout ? "Request timed out" : `Network request failed: ${err.message}`,
      { kind: "network" }
    );
  }

  let data;
  const contentType = response.headers.get("content-type");
  if (contentType && contentType.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  } else {
    try {
      data = await response.text();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    let message;
    if (data && typeof data === "object") {
      message = data?.detail || data?.message;
    }
    if (!message) {
      message = `Request failed with status ${response.status}`;
    }
    const isProxyStyleError = !data || typeof data !== "object";
    throw new ApiError(message, {
      kind: isProxyStyleError ? "network" : "http",
      status: response.status,
    });
  }

  return data;
}

export async function checkHealth() {
  return request("/health", { timeoutMs: 8000 });
}

// -- human authentication --------------------------------------------------

export async function humanRegister(email, name, password) {
  const data = await request("/api/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, name, password }),
  });
  if (data.access_token) {
    setAdminToken(null);
    setHumanToken(data.access_token);
  }
  return data;
}

export async function humanLogin(email, password) {
  const data = await request("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  if (data.access_token) {
    setAdminToken(null);
    setHumanToken(data.access_token);
  }
  return data;
}

export async function humanGoogleLogin(accessToken) {
  const data = await request("/api/auth/google", {
    method: "POST",
    body: JSON.stringify({ access_token: accessToken }),
  });
  if (data.access_token) {
    setAdminToken(null);
    setHumanToken(data.access_token);
  }
  return data;
}

export async function humanLogout() {
  try {
    return await request("/api/auth/logout", { method: "POST" });
  } finally {
    setHumanToken(null);
  }
}

export async function humanMe() {
  return request("/api/auth/me");
}

export async function humanDeactivate() {
  return request("/api/auth/deactivate", { method: "POST" });
}

export async function searchUserProfiles(query, workspaceId = null, limit = 10) {
  const params = new URLSearchParams({ query, limit: String(limit) });
  if (workspaceId) params.set("workspace_id", workspaceId);
  const data = await request(`/api/auth/users/search?${params.toString()}`);
  return data.users || [];
}

// -- workspace management --------------------------------------------------

export async function createWorkspace(name, description = "") {
  return request("/api/workspaces", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

export async function listWorkspaces() {
  const data = await request("/api/workspaces");
  return data.workspaces || [];
}

export async function getWorkspace(workspaceId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}`);
}

export function listProjectFiles(workspaceId, offset) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/files?offset=${offset}`, { cache: "no-store" });
}

// XMLHttpRequest exposes actual upload progress, including on slow connections.
export function uploadProjectZip(workspaceId, file, progress, signal) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE_URL}/api/workspaces/${encodeURIComponent(workspaceId)}/files`);
    xhr.setRequestHeader("Content-Type", "application/zip");
    xhr.setRequestHeader("X-Archive-Name", encodeURIComponent(file.name));
    xhr.setRequestHeader("Authorization", `Bearer ${getHumanToken()}`);
    xhr.responseType = "json";
    xhr.timeout = 120000;
    xhr.upload.onprogress = e => progress(Math.floor(100 * e.loaded / file.size));
    xhr.upload.onload = () => progress(100);
    xhr.onload = () => {
      if (xhr.status === 202 && xhr.response?.files) resolve(xhr.response);
      else reject(new Error(xhr.response?.detail || "Import failed. Check your project access and ZIP file."));
    };
    xhr.onerror = xhr.ontimeout = () => reject(new Error("Upload interrupted. Check Project Files before retrying."));
    xhr.onabort = () => reject(new Error("Upload cancelled."));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(file);
  });
}

export async function updateWorkspace(workspaceId, updates) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "PATCH",
    body: JSON.stringify(updates),
  });
}

export async function listWorkspaceMembers(workspaceId) {
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/members`);
  return data.members || [];
}

export async function addWorkspaceMember(workspaceId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/members`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function updateWorkspaceMember(workspaceId, memberId, role) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/members/${memberId}`, {
    method: "PATCH",
    body: JSON.stringify({ role }),
  });
}

export async function removeWorkspaceMember(workspaceId, memberId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/members/${memberId}`, {
    method: "DELETE",
  });
}

export async function listWorkspaceInvites(workspaceId) {
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/invites`);
  return data.invites || [];
}

export async function sendWorkspaceInvite(workspaceId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/invites`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function inviteToProjectByEmail(email, role = "member", workspaceId = null) {
  return request("/api/workspaces/invite-by-email", {
    method: "POST",
    body: JSON.stringify({
      email,
      role,
      ...(workspaceId ? { workspace_id: workspaceId } : {}),
    }),
  });
}

export async function revokeWorkspaceInvite(workspaceId, inviteId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/invites/${encodeURIComponent(inviteId)}`, {
    method: "DELETE",
  });
}

export async function listMyWorkspaceInvites() {
  const data = await request("/api/workspaces/invites/mine");
  return data.invites || [];
}

export async function respondToWorkspaceInvite(inviteId, decision) {
  return request(`/api/workspaces/invites/${encodeURIComponent(inviteId)}/respond`, {
    method: "POST",
    body: JSON.stringify({ decision }),
  });
}

// -- workspace tasks -------------------------------------------------------

export async function createWorkspaceTask(workspaceId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listWorkspaceTasks(workspaceId, params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null) searchParams.set(k, String(v));
  });
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks?${searchParams.toString()}`);
  return data.tasks || [];
}

export async function getWorkspaceTask(workspaceId, taskId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}`);
}

export async function updateWorkspaceTask(workspaceId, taskId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function assignWorkspaceTask(workspaceId, taskId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/assign`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function unassignWorkspaceTask(workspaceId, taskId, params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null) searchParams.set(k, String(v));
  });
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/assign?${searchParams.toString()}`, {
    method: "DELETE",
  });
}

export async function addTaskProgress(workspaceId, taskId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/progress`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listTaskProgress(workspaceId, taskId, limit = 50, offset = 0) {
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/progress?limit=${limit}&offset=${offset}`);
  return data.progress || [];
}

export async function addTaskKnowledgeRef(workspaceId, taskId, memoryId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/knowledge`, {
    method: "POST",
    body: JSON.stringify({ memory_id: memoryId }),
  });
}

export async function listTaskKnowledgeRefs(workspaceId, taskId) {
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/knowledge`);
  return data.knowledge_refs || [];
}

export async function removeTaskKnowledgeRef(workspaceId, taskId, memoryId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/tasks/${taskId}/knowledge/${memoryId}`, {
    method: "DELETE",
  });
}

// -- discussions -----------------------------------------------------------

export async function postDiscussion(workspaceId, body) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/discussions`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listDiscussions(workspaceId, params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null) searchParams.set(k, String(v));
  });
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/discussions?${searchParams.toString()}`);
  return data.messages || [];
}

export async function getDiscussion(workspaceId, messageId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/discussions/${messageId}`);
}

export async function updateDiscussion(workspaceId, messageId, content) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/discussions/${messageId}`, {
    method: "PATCH",
    body: JSON.stringify({ content }),
  });
}

export async function deleteDiscussion(workspaceId, messageId) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/discussions/${messageId}`, {
    method: "DELETE",
  });
}

// -- notifications ---------------------------------------------------------

export async function listNotifications(workspaceId, params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null) searchParams.set(k, String(v));
  });
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/notifications?${searchParams.toString()}`);
  return data.notifications || [];
}

export async function markNotificationsRead(workspaceId, notificationIds) {
  return request(`/api/workspaces/${encodeURIComponent(workspaceId)}/notifications/read`, {
    method: "POST",
    body: JSON.stringify({ notification_ids: notificationIds }),
  });
}

export async function listActivity(workspaceId, limit = 50, offset = 0) {
  const data = await request(`/api/workspaces/${encodeURIComponent(workspaceId)}/activity?limit=${limit}&offset=${offset}`);
  return data.activity || [];
}

// -- memory API (existing) ------------------------------------------------

export async function createMemory(text, title = null, agentId = null, workspaceId = null, options = {}) {
  const payload = {
    text,
    title,
    agent_id: agentId,
    workspace_id: workspaceId,
    ...(options.kind ? { kind: options.kind } : {}),
    ...(options.visibility ? { visibility: options.visibility } : {}),
    ...(options.metadata ? { metadata: options.metadata } : {}),
  };
  return request("/api/memories/", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function listMemories(kind = null, limit = 50, cursor = 0, agentId = null, syncStatus = null, workspaceId = null) {
  const params = new URLSearchParams();
  if (kind) params.set("kind", kind);
  params.set("limit", String(limit));
  params.set("cursor", String(cursor));
  if (agentId) params.set("agent_id", agentId);
  if (syncStatus) params.set("sync_status", syncStatus);
  if (workspaceId !== null && workspaceId !== undefined) params.set("workspace_id", String(workspaceId));
  return request(`/api/memories/?${params.toString()}`);
}

export async function getMemory(memoryId) {
  return request(`/api/memories/${memoryId}`);
}

export async function correctMemory(memoryId, text, agentId = null) {
  return request(`/api/memories/${memoryId}`, {
    method: "PATCH",
    body: JSON.stringify({ text, agent_id: agentId }),
  });
}

export async function retryMemorySync(memoryId) {
  return request(`/api/memories/${memoryId}/retry-sync`, {
    method: "POST",
  });
}

export async function deleteMemory(memoryId) {
  return request(`/api/memories/${memoryId}`, {
    method: "DELETE",
  });
}

export async function searchMemories(query, limit = 5, agentId = null, workspaceId = null) {
  const params = new URLSearchParams({ query });
  if (limit !== undefined) {
    params.set("limit", String(limit));
  }
  if (agentId) params.set("agent_id", agentId);
  if (workspaceId !== null && workspaceId !== undefined) params.set("workspace_id", String(workspaceId));
  return request(`/api/memories/search?${params.toString()}`);
}

export async function getContext(question, agentId = null, workspaceId = null) {
  const params = new URLSearchParams({ question });
  if (agentId) params.set("agent_id", agentId);
  if (workspaceId !== null && workspaceId !== undefined) params.set("workspace_id", String(workspaceId));
  return request(`/api/memories/context?${params.toString()}`);
}

export async function listAgents(activeOnly = false) {
  const params = new URLSearchParams();
  if (activeOnly) params.set("active_only", "true");
  return request(`/api/agents/?${params.toString()}`);
}

export async function getAgent(agentId) {
  return request(`/api/agents/${agentId}`);
}

export async function createAgent(agentId, name, type, description = "") {
  return request("/api/agents/", {
    method: "POST",
    body: JSON.stringify({ agent_id: agentId, name, type, description }),
  });
}

export async function updateAgent(agentId, updates) {
  return request(`/api/agents/${agentId}`, {
    method: "PATCH",
    body: JSON.stringify(updates),
  });
}

export async function deactivateAgent(agentId) {
  return request(`/api/agents/${agentId}`, {
    method: "DELETE",
  });
}

export async function getAgentLabels(agentId) {
  return request(`/api/agents/${agentId}/labels`);
}

// -- connected agents (multi-user / multi-platform) ------------------------

export async function listConnectedAgents(activeOnly = false) {
  const params = new URLSearchParams();
  if (activeOnly) params.set("active_only", "true");
  return request(`/api/agents/connected?${params.toString()}`);
}

export async function connectMyAgent({ name, platform = "chatgpt", agentId = null, description = "", workspaceIds = [] }) {
  const body = { name, platform, description, workspace_ids: workspaceIds };
  if (agentId) body.agent_id = agentId;
  return request("/api/agents/my", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function rotateMyAgentKey(agentId) {
  return request(`/api/agents/my/${encodeURIComponent(agentId)}/rotate-api-key`, { method: "POST" });
}

export async function revokeMyAgentKey(agentId) {
  return request(`/api/agents/my/${encodeURIComponent(agentId)}/revoke-api-key`, { method: "POST" });
}

export async function attachMyAgentWorkspace(agentId, workspaceId, role = "member") {
  return request(`/api/agents/my/${encodeURIComponent(agentId)}/workspaces`, {
    method: "POST",
    body: JSON.stringify({ workspace_id: Number(workspaceId), role }),
  });
}

export async function detachMyAgentWorkspace(agentId, workspaceId) {
  return request(`/api/agents/my/${encodeURIComponent(agentId)}/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "DELETE",
  });
}

export async function removeMyAgent(agentId) {
  return request(`/api/agents/my/${encodeURIComponent(agentId)}`, {
    method: "DELETE",
  });
}

// -- administrator authentication & agent credentials -----------------------

export async function adminLogin(username, password) {
  const data = await request("/api/admin/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  if (data.access_token) {
    setHumanToken(null);
    setAdminToken(data.access_token);
  }
  return data;
}

export async function adminLogout() {
  try {
    return await request("/api/admin/logout", { method: "POST" });
  } finally {
    setAdminToken(null);
  }
}

export async function getAdminMe() {
  return request("/api/admin/me");
}

export async function rotateAgentApiKey(agentId) {
  return request(`/api/agents/${agentId}/rotate-api-key`, { method: "POST" });
}

export async function revokeAgentApiKey(agentId) {
  return request(`/api/agents/${agentId}/revoke-api-key`, { method: "POST" });
}

export async function listTasks(agentId = null, status = null, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (agentId) params.set("agent_id", agentId);
  if (status) params.set("status", status);
  return request(`/api/agent/tasks?${params.toString()}`);
}

export async function getTask(taskRef) {
  return request(`/api/agent/tasks/${encodeURIComponent(taskRef)}`);
}

export async function getMemoryRelationships(memoryId) {
  const data = await request(`/api/memories/${memoryId}/relationships`);
  return data.relationships || [];
}

export async function getReviewQueue() {
  return request("/api/admin/review-queue");
}

export async function reviewRelationship(relationshipId, decision, reason = null) {
  return request(`/api/admin/relationships/${relationshipId}/review`, {
    method: "POST",
    body: JSON.stringify({ decision, reason }),
  });
}

export async function reviewConsolidation(consolidationId, decision, reason = null) {
  return request(`/api/admin/consolidations/${consolidationId}/review`, {
    method: "POST",
    body: JSON.stringify({ decision, reason }),
  });
}

export async function listConsolidations(status = null, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (status) params.set("status", status);
  const data = await request(`/api/agent/consolidations?${params.toString()}`);
  return data.consolidations || [];
}

export async function createConsolidation(title, sourceMemoryIds) {
  return request("/api/agent/consolidations", {
    method: "POST",
    body: JSON.stringify({ title, source_memory_ids: sourceMemoryIds }),
  });
}

// -- AI collaboration (Phase 3 frontend) ------------------------------------

export async function fetchCollaborationProjects() {
  const data = await request("/api/collaboration/projects");
  return Array.isArray(data) ? data : [];
}

export async function fetchCollaborationContext(workspaceIdStr) {
  return request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/context`);
}

export async function fetchCollaborationMessages(workspaceIdStr, params = {}) {
  const searchParams = new URLSearchParams();
  if (params.thread_id !== undefined && params.thread_id !== null) searchParams.set("thread_id", String(params.thread_id));
  if (params.limit !== undefined && params.limit !== null) searchParams.set("limit", String(params.limit));
  if (params.offset !== undefined && params.offset !== null) searchParams.set("offset", String(params.offset));
  if (params.recipient_agent_id) searchParams.set("recipient_agent_id", params.recipient_agent_id);
  const data = await request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/messages?${searchParams.toString()}`);
  return {
    messages: Array.isArray(data.messages) ? data.messages : [],
    total: data.total ?? 0,
    limit: data.limit ?? 50,
    offset: data.offset ?? 0,
    workspace_id: data.workspace_id,
  };
}

export async function sendCollaborationMessage(workspaceIdStr, body) {
  return request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/messages`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function markCollaborationMessageRead(messageId, workspaceId) {
  const params = new URLSearchParams({ workspace_id: String(workspaceId) });
  return request(`/api/collaboration/messages/${encodeURIComponent(messageId)}/read?${params.toString()}`, {
    method: "POST",
  });
}

export async function fetchCollaborationHandoffs(params = {}) {
  const searchParams = new URLSearchParams();
  if (params.workspace_id !== undefined && params.workspace_id !== null) searchParams.set("workspace_id", String(params.workspace_id));
  if (params.status) searchParams.set("status", params.status);
  const data = await request(`/api/collaboration/handoffs?${searchParams.toString()}`);
  return Array.isArray(data) ? data : [];
}

export async function createCollaborationHandoff(workspaceIdStr, body) {
  return request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/handoffs`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function updateCollaborationHandoff(handoffId, body) {
  return request(`/api/collaboration/handoffs/${encodeURIComponent(handoffId)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function saveCollaborationMemory(workspaceIdStr, body) {
  return request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/memories`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function recordProjectDecision(workspaceIdStr, body) {
  return request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/decisions`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

// -- Unified AI Workspace: project context handoff & launch -----------------

export async function fetchProjectHandoffContext(workspaceIdStr, params = {}) {
  const searchParams = new URLSearchParams();
  if (params.agent_id) searchParams.set("agent_id", params.agent_id);
  if (params.focus) searchParams.set("focus", params.focus);
  if (params.limit !== undefined && params.limit !== null) searchParams.set("limit", String(params.limit));
  const qs = searchParams.toString();
  return request(
    `/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/handoff-context${qs ? `?${qs}` : ""}`
  );
}

export async function launchProjectInAi(workspaceIdStr, body) {
  return request(`/api/collaboration/workspaces/${encodeURIComponent(workspaceIdStr)}/launch`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

// -- AI orchestration (Phase 5 - autonomous AI-to-AI collaboration) ----------

export async function startCollaborationRun(body) {
  return request("/api/orchestration/runs", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listCollaborationRuns(params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null) searchParams.set(k, String(v));
  });
  const data = await request(`/api/orchestration/runs?${searchParams.toString()}`);
  return {
    runs: Array.isArray(data.runs) ? data.runs : [],
    total: data.total ?? 0,
    limit: data.limit ?? 50,
    offset: data.offset ?? 0,
  };
}

export async function getCollaborationRun(runId) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}`);
}

export async function assignCollaborationTask(runId, body) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/assign`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function invokeCollaborationTask(runId, assignmentId) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/assignments/${assignmentId}/invoke`, {
    method: "POST",
  });
}

export async function deliverCollaborationResult(assignmentId, body) {
  return request(`/api/orchestration/assignments/${assignmentId}/deliver`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function requestCollaborationReview(runId, body) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/review`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function advanceCollaborationStage(runId, body) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/continue`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function completeCollaborationRun(runId) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/complete`, {
    method: "POST",
  });
}

export async function pauseCollaborationRun(runId) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/pause`, {
    method: "POST",
  });
}

export async function cancelCollaborationRun(runId) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
  });
}

export async function recordCollaborationUsage(runId, body) {
  return request(`/api/orchestration/runs/${encodeURIComponent(runId)}/usage`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

// Shared project memories read via existing memory API (collaboration memories
// are stored as regular Memory records; decisions use kind="decision").
export async function fetchSharedProjectMemories(workspaceId, params = {}) {
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(params.limit ?? 50));
  searchParams.set("cursor", String(params.cursor ?? 0));
  const resolvedWorkspaceId = workspaceId ?? params.workspace_id;
  if (resolvedWorkspaceId !== undefined && resolvedWorkspaceId !== null) {
    searchParams.set("workspace_id", String(resolvedWorkspaceId));
  }
  if (params.kind) searchParams.set("kind", params.kind);
  if (params.agentId) searchParams.set("agent_id", params.agentId);
  const data = await request(`/api/memories/?${searchParams.toString()}`);
  return data.memories || [];
}

export async function fetchProjectDecisions(workspaceId, params = {}) {
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(params.limit ?? 50));
  searchParams.set("cursor", String(params.cursor ?? 0));
  const resolvedWorkspaceId = workspaceId ?? params.workspace_id;
  if (resolvedWorkspaceId !== undefined && resolvedWorkspaceId !== null) {
    searchParams.set("workspace_id", String(resolvedWorkspaceId));
  }
  const data = await request(`/api/memories/?${searchParams.toString()}`);
  const memories = Array.isArray(data.memories) ? data.memories : [];
  return memories.filter(
    (m) => m.kind === "decision" || m.metadata?.created_via === "decision"
  );
}

// -- reliability / diagnostics (Task 8, administrator only) ----------------

export async function getReliability() {
  return request("/api/admin/reliability");
}

export async function listJobs(status = null, limit = 50, offset = 0) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (status) params.set("status", status);
  const data = await request(`/api/admin/jobs?${params.toString()}`);
  return data.jobs || [];
}

export async function retryJob(jobId) {
  return request(`/api/admin/jobs/${jobId}/retry`, { method: "POST" });
}

export async function retryFailedSync() {
  return request("/api/admin/sync/retry-failed", { method: "POST" });
}

