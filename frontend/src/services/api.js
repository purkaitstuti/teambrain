const BASE_URL = "";

async function request(path, options = {}) {
  const url = `${BASE_URL}${path}`;
  const headers = {
    "Content-Type": "application/json",
    ...options.headers,
  };

  const response = await fetch(url, {
    ...options,
    headers,
  });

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
    const message = data?.detail || data?.message || data || response.statusText;
    throw new Error(message || `Request failed with status ${response.status}`);
  }

  return data;
}

export async function checkHealth() {
  return request("/health");
}

export async function createMemory(text, title = null, agentId = null) {
  return request("/api/memories/", {
    method: "POST",
    body: JSON.stringify({ text, title, agent_id: agentId }),
  });
}

export async function listMemories(kind = null, limit = 50, cursor = 0, agentId = null) {
  const params = new URLSearchParams();
  if (kind) params.set("kind", kind);
  params.set("limit", String(limit));
  params.set("cursor", String(cursor));
  if (agentId) params.set("agent_id", agentId);
  return request(`/api/memories/?${params.toString()}`);
}

export async function getMemory(memoryId) {
  return request(`/api/memories/${memoryId}`);
}

export async function correctMemory(memoryId, text) {
  return request(`/api/memories/${memoryId}`, {
    method: "PATCH",
    body: JSON.stringify({ text }),
  });
}

export async function deleteMemory(memoryId) {
  return request(`/api/memories/${memoryId}`, {
    method: "DELETE",
  });
}

export async function searchMemories(query, limit = 5, agentId = null) {
  const params = new URLSearchParams({ query });
  if (limit !== undefined) {
    params.set("limit", String(limit));
  }
  if (agentId) params.set("agent_id", agentId);
  return request(`/api/memories/search?${params.toString()}`);
}

export async function getContext(question, agentId = null) {
  const params = new URLSearchParams({ question });
  if (agentId) params.set("agent_id", agentId);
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