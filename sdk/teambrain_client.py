"""Lightweight TeamBrain client for external AI agents and human users.

Standard-library only (urllib) - no third-party dependencies.
Configure the TeamBrain base URL and authenticate with:
- Agent API key (``Authorization: Bearer tb_agent_...``)
- Human user session token (``Authorization: Bearer <session>``)
- Admin session token (``Authorization: Bearer <admin_session>``)

Never log or print API keys or session tokens.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

__all__ = ["TeamBrainClient", "TeamBrainError", "TeamBrainConnectionError"]


class TeamBrainError(Exception):
    """The server returned an error response (or an unusable one)."""

    def __init__(self, message, status=None, detail=None):
        super().__init__(message)
        self.status = status
        self.detail = detail if detail is not None else message


class TeamBrainConnectionError(TeamBrainError):
    """TeamBrain could not be reached (network error or timeout)."""


class TeamBrainClient:
    def __init__(self, base_url="http://127.0.0.1:8000", timeout=30.0, api_key=None, admin_token=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Agent API key takes precedence; admin_token authenticates
        # administrator operations (registration, key rotation, ...).
        self._token = api_key or admin_token

    # -- transport -----------------------------------------------------
    def _request(self, method, path, body=None, params=None):
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(detail).get("detail", detail)
            except (ValueError, AttributeError):
                pass
            raise TeamBrainError(
                f"TeamBrain returned HTTP {error.code}: {detail}",
                status=error.code,
                detail=str(detail),
            ) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise TeamBrainConnectionError(
                f"Could not reach TeamBrain at {self.base_url}: {error}"
            ) from error
        try:
            return json.loads(raw) if raw else {}
        except ValueError as error:
            raise TeamBrainError("TeamBrain returned an invalid JSON response.") from error

    # -- agents (administrator operations require an admin token) -------
    def register_agent(self, agent_id, name, agent_type="ai", description=""):
        """Register an agent (administrator only); returns the agent dict.
        Raises TeamBrainError with status 409 if the agent_id exists, or
        401/403 without administrator authentication. Use
        register_agent_with_key to also capture the one-time API key."""
        body = {
            "agent_id": agent_id,
            "name": name,
            "type": agent_type,
            "description": description,
        }
        response = self._request("POST", "/api/agents/", body=body)
        return response.get("agent", response)

    def register_agent_with_key(self, agent_id, name, agent_type="ai", description=""):
        """Register an agent and return the full response, including the
        one-time ``api_key`` plaintext. Store it securely; it cannot be
        retrieved again (rotate to issue a replacement)."""
        body = {
            "agent_id": agent_id,
            "name": name,
            "type": agent_type,
            "description": description,
        }
        return self._request("POST", "/api/agents/", body=body)

    def rotate_api_key(self, agent_id):
        """Issue a replacement API key (administrator only). Returns the
        full response including the new one-time ``api_key``; the old key
        stops working immediately."""
        return self._request(
            "POST", f"/api/agents/{urllib.parse.quote(agent_id, safe='')}/rotate-api-key"
        )

    def revoke_api_key(self, agent_id):
        """Revoke an agent's API key (administrator only)."""
        return self._request(
            "POST", f"/api/agents/{urllib.parse.quote(agent_id, safe='')}/revoke-api-key"
        )

    def login_admin(self, username, password):
        """Log in as administrator; stores the session token on this
        client for subsequent administrator operations. Returns the
        login response."""
        response = self._request(
            "POST", "/api/admin/login", body={"username": username, "password": password}
        )
        token = response.get("access_token")
        if token:
            self._token = token
        return response

    def get_agent(self, agent_id):
        """Retrieve a registered agent's information by agent ID."""
        return self._request("GET", f"/api/agents/{urllib.parse.quote(agent_id, safe='')}")

    def list_connected_agents(self, active_only=False):
        """List connected agents visible to the authenticated principal."""
        params = {"active_only": "true"} if active_only else None
        return self._request("GET", "/api/agents/connected", params=params).get("agents", [])

    def connect_my_agent(self, name, platform="chatgpt", agent_id=None, description="", workspace_ids=None):
        """Connect a personal AI agent (requires human auth); returns {status, agent, api_key}."""
        body = {"name": name, "platform": platform, "description": description}
        if agent_id is not None:
            body["agent_id"] = agent_id
        if workspace_ids is not None:
            body["workspace_ids"] = workspace_ids
        return self._request("POST", "/api/agents/my", body=body)

    # -- human authentication ----------------------------------------------
    def register_human(self, email, name, password):
        """Register a new human user. Returns the registration response
        including the session token (shown once)."""
        response = self._request(
            "POST", "/api/auth/register", body={"email": email, "name": name, "password": password}
        )
        token = response.get("access_token")
        if token:
            self._token = token
        return response

    def login_human(self, email, password):
        """Log in as a human user. Returns the login response including
        the session token (shown once)."""
        response = self._request(
            "POST", "/api/auth/login", body={"email": email, "password": password}
        )
        token = response.get("access_token")
        if token:
            self._token = token
        return response

    def logout_human(self):
        """Log out the current human user session."""
        return self._request("POST", "/api/auth/logout")

    def get_human_me(self):
        """Get the current human user's profile."""
        return self._request("GET", "/api/auth/me")

    def deactivate_human(self):
        """Deactivate the current human user's account."""
        return self._request("POST", "/api/auth/deactivate")

    # -- workspace management ----------------------------------------------
    def create_workspace(self, name, description=""):
        """Create a new workspace (human user only). Returns the workspace."""
        return self._request("POST", "/api/workspaces/", body={"name": name, "description": description})

    def list_workspaces(self):
        """List workspaces the current human user is a member of."""
        response = self._request("GET", "/api/workspaces/")
        return response.get("workspaces", [])

    def get_workspace(self, workspace_id):
        """Get workspace details by workspace_id (e.g., 'wks_...')."""
        return self._request("GET", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}")

    def update_workspace(self, workspace_id, name=None, description=None, status=None):
        """Update workspace (requires admin/owner)."""
        body = {}
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        if status is not None:
            body["status"] = status
        return self._request("PATCH", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}", body=body)

    def list_workspace_members(self, workspace_id):
        """List members of a workspace."""
        response = self._request("GET", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/members")
        return response.get("members", [])

    def add_workspace_member(self, workspace_id, human_user_id=None, agent_id=None, role="member"):
        """Add a human or agent to a workspace (requires invite permission)."""
        body = {"role": role}
        if human_user_id:
            body["human_user_id"] = human_user_id
        if agent_id:
            body["agent_id"] = agent_id
        return self._request(
            "POST", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/members", body=body
        )

    def update_workspace_member(self, workspace_id, member_id, role):
        """Change a member's role (requires change_role permission)."""
        return self._request(
            "PATCH",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/members/{member_id}",
            body={"role": role},
        )

    def remove_workspace_member(self, workspace_id, member_id):
        """Remove a member from a workspace (requires remove permission)."""
        return self._request(
            "DELETE",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/members/{member_id}",
        )

    # -- workspace tasks ---------------------------------------------------
    def create_workspace_task(self, workspace_id, title, description="", priority="medium", agent_task_ref=None):
        """Create a task in a workspace (human user only)."""
        return self._request(
            "POST",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks",
            body={"title": title, "description": description, "priority": priority, "agent_task_ref": agent_task_ref},
        )

    def list_workspace_tasks(self, workspace_id, status=None, assignee_human_user_id=None,
                             assignee_agent_id=None, limit=50, offset=0):
        """List tasks in a workspace."""
        params = {"limit": limit, "offset": offset}
        if status:
            params["status"] = status
        if assignee_human_user_id:
            params["assignee_human_user_id"] = assignee_human_user_id
        if assignee_agent_id:
            params["assignee_agent_id"] = assignee_agent_id
        response = self._request(
            "GET", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks", params=params
        )
        return response.get("tasks", [])

    def get_workspace_task(self, workspace_id, task_id):
        """Get a workspace task with full details."""
        return self._request(
            "GET", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}"
        )

    def update_workspace_task(self, workspace_id, task_id, title=None, description=None,
                              status=None, priority=None):
        """Update a workspace task."""
        body = {}
        if title is not None:
            body["title"] = title
        if description is not None:
            body["description"] = description
        if status is not None:
            body["status"] = status
        if priority is not None:
            body["priority"] = priority
        return self._request(
            "PATCH", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}", body=body
        )

    def assign_workspace_task(self, workspace_id, task_id, human_user_id=None, agent_id=None):
        """Assign a human or agent to a task."""
        body = {}
        if human_user_id:
            body["human_user_id"] = human_user_id
        if agent_id:
            body["agent_id"] = agent_id
        return self._request(
            "POST", f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/assign", body=body
        )

    def unassign_workspace_task(self, workspace_id, task_id, human_user_id=None, agent_id=None):
        """Unassign a human or agent from a task."""
        params = {}
        if human_user_id:
            params["human_user_id"] = human_user_id
        if agent_id:
            params["agent_id"] = agent_id
        return self._request(
            "DELETE",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/assign",
            params=params,
        )

    def add_task_progress(self, workspace_id, task_id, content, new_status=None):
        """Add a progress update to a task."""
        return self._request(
            "POST",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/progress",
            body={"content": content, "new_status": new_status},
        )

    def list_task_progress(self, workspace_id, task_id, limit=50, offset=0):
        """List progress updates for a task."""
        params = {"limit": limit, "offset": offset}
        response = self._request(
            "GET",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/progress",
            params=params,
        )
        return response.get("progress", [])

    def add_task_knowledge_ref(self, workspace_id, task_id, memory_id):
        """Link a memory to a task."""
        return self._request(
            "POST",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/knowledge",
            body={"memory_id": memory_id},
        )

    def list_task_knowledge_refs(self, workspace_id, task_id):
        """List knowledge references for a task."""
        response = self._request(
            "GET",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/knowledge",
        )
        return response.get("knowledge_refs", [])

    def remove_task_knowledge_ref(self, workspace_id, task_id, memory_id):
        """Remove a knowledge reference from a task."""
        return self._request(
            "DELETE",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/tasks/{task_id}/knowledge/{memory_id}",
        )

    # -- discussions -------------------------------------------------------
    def post_discussion(self, workspace_id, content, thread_id=None,
                        referenced_memory_id=None, referenced_task_id=None):
        """Post a message in workspace discussions."""
        return self._request(
            "POST",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/discussions",
            body={
                "content": content,
                "thread_id": thread_id,
                "referenced_memory_id": referenced_memory_id,
                "referenced_task_id": referenced_task_id,
            },
        )

    def list_discussions(self, workspace_id, thread_id=None, limit=50, offset=0):
        """List discussion messages (top-level or replies to a thread)."""
        params = {"limit": limit, "offset": offset}
        if thread_id is not None:
            params["thread_id"] = thread_id
        response = self._request(
            "GET",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/discussions",
            params=params,
        )
        return response.get("messages", [])

    def get_discussion(self, workspace_id, message_id):
        """Get a discussion message with replies."""
        return self._request(
            "GET",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/discussions/{message_id}",
        )

    def update_discussion(self, workspace_id, message_id, content):
        """Edit a discussion message (author or admin/owner)."""
        return self._request(
            "PATCH",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/discussions/{message_id}",
            body={"content": content},
        )

    def delete_discussion(self, workspace_id, message_id):
        """Delete a discussion message (author or admin/owner)."""
        return self._request(
            "DELETE",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/discussions/{message_id}",
        )

    # -- notifications -----------------------------------------------------
    def list_notifications(self, workspace_id, unread_only=False, limit=50, offset=0):
        """List notifications for the current human user."""
        params = {"unread_only": "true" if unread_only else "false", "limit": limit, "offset": offset}
        response = self._request(
            "GET",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/notifications",
            params=params,
        )
        return response.get("notifications", [])

    def mark_notifications_read(self, workspace_id, notification_ids):
        """Mark notifications as read."""
        return self._request(
            "POST",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/notifications/read",
            body={"notification_ids": notification_ids},
        )

    def list_activity(self, workspace_id, limit=50, offset=0):
        """List workspace activity feed."""
        params = {"limit": limit, "offset": offset}
        response = self._request(
            "GET",
            f"/api/workspaces/{urllib.parse.quote(workspace_id, safe='')}/activity",
            params=params,
        )
        return response.get("activity", [])

    # -- standardized workflow -------------------------------------------
    def get_context(self, agent_id, task, project=None, metadata=None, limit=5, workspace_id=None):
        """Pre-task context retrieval. Returns the full response dict:
        {agent_id, task, project, context, memories} where memories are
        attributed shared-memory hits from all agents."""
        body = {"agent_id": agent_id, "task": task, "limit": limit}
        if project is not None:
            body["project"] = project
        if workspace_id is not None:
            body["workspace_id"] = workspace_id
        if metadata is not None:
            body["metadata"] = metadata
        return self._request("POST", "/api/agent/context", body=body)

    def search_memories(self, agent_id, query, limit=5, workspace_id=None):
        """Search shared memory independently of a task. Returns the list
        of memory result dicts (original author attribution preserved)."""
        params = {"agent_id": agent_id, "query": query, "limit": limit}
        if workspace_id is not None:
            params["workspace_id"] = workspace_id
        response = self._request(
            "GET",
            "/api/agent/search",
            params=params,
        )
        return response.get("results", [])

    def save_knowledge(
        self,
        agent_id,
        content,
        title=None,
        task_ref=None,
        category=None,
        metadata=None,
        allow_duplicate=False,
        supersedes_memory_id=None,
        updates_memory_id=None,
        derived_from_memory_ids=None,
        depends_on_memory_ids=None,
        workspace_id=None,
        visibility=None,
    ):
        """Post-task knowledge submission. Returns the creation response,
        including status (saved|sync_failed|duplicate), sync_status,
        duplicate_check and memory id. A sync_failed status means the
        record is stored locally and can be retried via the dashboard/API -
        it is never reported as saved. A duplicate status means a highly
        similar memory already exists (see existing_memory in the response);
        set allow_duplicate=True to store another copy anyway."""
        body = {"agent_id": agent_id, "content": content}
        if visibility is not None:
            body["visibility"] = visibility
        if title is not None:
            body["title"] = title
        if task_ref is not None:
            body["task_ref"] = task_ref
        if category is not None:
            body["category"] = category
        if metadata is not None:
            body["metadata"] = metadata
        if workspace_id is not None:
            body["workspace_id"] = workspace_id
        if allow_duplicate:
            body["allow_duplicate"] = True
        if supersedes_memory_id is not None:
            body["supersedes_memory_id"] = supersedes_memory_id
        if updates_memory_id is not None:
            body["updates_memory_id"] = updates_memory_id
        if derived_from_memory_ids is not None:
            body["derived_from_memory_ids"] = derived_from_memory_ids
        if depends_on_memory_ids is not None:
            body["depends_on_memory_ids"] = depends_on_memory_ids
        return self._request("POST", "/api/agent/knowledge", body=body)

    def record_failed_fix(
        self,
        agent_id,
        problem,
        failed_approach,
        why_failed,
        successful_alternative=None,
        task_ref=None,
        workspace_id=None,
        visibility="shared",
    ):
        """Record a failed fix/approach so other agents avoid repeating it."""
        lines = [
            f"Problem: {problem}",
            f"Failed approach: {failed_approach}",
            f"Why it failed: {why_failed}",
        ]
        if successful_alternative:
            lines.append(f"Successful alternative: {successful_alternative}")
        return self.save_knowledge(
            agent_id=agent_id,
            content="\n".join(lines),
            title=f"Failed fix: {problem[:120]}",
            task_ref=task_ref,
            category="failed_approach",
            metadata={
                "problem": problem,
                "failed_approach": failed_approach,
                "why_failed": why_failed,
                "successful_alternative": successful_alternative,
                "task_ref": task_ref,
            },
            workspace_id=workspace_id,
            visibility=visibility,
        )

    def report_changes(
        self,
        agent_id,
        summary,
        title="Implementation change report",
        files=None,
        task_ref=None,
        workspace_id=None,
        visibility="shared",
    ):
        """Report implementation changes to shared project memory."""
        content = summary
        if files:
            content = f"{summary}\n\nChanged files: {', '.join(files)}"
        return self.save_knowledge(
            agent_id=agent_id,
            content=content,
            title=title,
            task_ref=task_ref,
            category="implementation",
            metadata={"files": list(files or []), "task_ref": task_ref},
            workspace_id=workspace_id,
            visibility=visibility,
        )

    def mcp_call(self, method, params=None, req_id=1):
        """Call TeamBrain's MCP JSON-RPC 2.0 endpoint (/api/mcp)."""
        return self._request(
            "POST",
            "/api/mcp",
            body={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}},
        )

    # -- task lifecycle / automatic knowledge capture ----------------------
    # Entries may be plain strings or dicts with content/text/title/
    # category/metadata/allow_duplicate. TeamBrain captures only what is
    # explicitly supplied here; it does not observe agent internals.
    def start_task(self, agent_id, title, description="", project=None, metadata=None,
                   task_ref=None, capture_enabled=True, limit=5, workspace_id=None):
        """Start a tracked task and retrieve shared context. Creates no
        permanent knowledge. Returns {task, context, memories}; use
        task['task_ref'] for subsequent lifecycle calls."""
        body = {"agent_id": agent_id, "title": title, "description": description,
                "capture_enabled": capture_enabled, "limit": limit}
        if project is not None:
            body["project"] = project
        if workspace_id is not None:
            body["workspace_id"] = workspace_id
        if metadata is not None:
            body["metadata"] = metadata
        if task_ref is not None:
            body["task_ref"] = task_ref
        return self._request("POST", "/api/agent/tasks", body=body)

    def get_task(self, task_ref, agent_id=None):
        """Fetch one task (owner/admin). Includes sanitized capture_results."""
        params = {"agent_id": agent_id} if agent_id else None
        return self._request(
            "GET", f"/api/agent/tasks/{urllib.parse.quote(task_ref, safe='')}", params=params
        )

    def list_tasks(self, agent_id=None, status=None, limit=50, offset=0):
        """List tasks (agents see their own; admins see all)."""
        params = {"limit": limit, "offset": offset}
        if agent_id:
            params["agent_id"] = agent_id
        if status:
            params["status"] = status
        response = self._request("GET", "/api/agent/tasks", params=params)
        return response.get("tasks", [])

    def report_progress(self, agent_id, task_ref, summary=None, reusable_findings=None,
                        findings=None, metadata=None, capture_enabled=None):
        """Record a checkpoint. Permanent knowledge is captured only for
        explicitly supplied reusable findings."""
        body = {"agent_id": agent_id}
        if summary is not None:
            body["summary"] = summary
        if reusable_findings is not None:
            body["reusable_findings"] = reusable_findings
        if findings is not None:
            body["findings"] = findings
        if metadata is not None:
            body["metadata"] = metadata
        if capture_enabled is not None:
            body["capture_enabled"] = capture_enabled
        return self._request(
            "POST",
            f"/api/agent/tasks/{urllib.parse.quote(task_ref, safe='')}/progress",
            body=body,
        )

    def complete_task(self, agent_id, task_ref, summary=None, accomplished=None,
                      discoveries=None, decisions=None, problems_encountered=None,
                      solutions_implemented=None, lessons_learned=None,
                      known_limitations=None, unresolved_issues=None,
                      reusable_information=None, findings=None,
                      metadata=None, capture_enabled=None):
        """Submit a structured completion report. Each finding is captured
        with an honest per-entry outcome (saved|related|duplicate|
        skipped|failed). Repeating completion is idempotent."""
        body = {"agent_id": agent_id}
        for key, value in (
            ("summary", summary), ("accomplished", accomplished),
            ("discoveries", discoveries), ("decisions", decisions),
            ("problems_encountered", problems_encountered),
            ("solutions_implemented", solutions_implemented),
            ("lessons_learned", lessons_learned),
            ("known_limitations", known_limitations),
            ("unresolved_issues", unresolved_issues),
            ("reusable_information", reusable_information),
            ("findings", findings), ("metadata", metadata),
            ("capture_enabled", capture_enabled),
        ):
            if value is not None:
                body[key] = value
        return self._request(
            "POST",
            f"/api/agent/tasks/{urllib.parse.quote(task_ref, safe='')}/complete",
            body=body,
        )

    def fail_task(self, agent_id, task_ref, reason=None, error=None,
                  attempted_resolutions=None, findings=None,
                  metadata=None, capture_enabled=None):
        """Mark a task failed, capturing only explicitly supplied error
        information / attempted resolutions."""
        body = {"agent_id": agent_id}
        for key, value in (
            ("reason", reason), ("error", error), ("metadata", metadata),
            ("capture_enabled", capture_enabled),
        ):
            if value is not None:
                body[key] = value
        if attempted_resolutions is not None:
            body["attempted_resolutions"] = attempted_resolutions
        if findings is not None:
            body["findings"] = findings
        return self._request(
            "POST",
            f"/api/agent/tasks/{urllib.parse.quote(task_ref, safe='')}/fail",
            body=body,
        )

    def cancel_task(self, agent_id, task_ref, reason=None, reusable_findings=None,
                    findings=None, metadata=None, capture_enabled=None):
        """Cancel a task. No permanent knowledge is captured unless
        reusable findings are explicitly supplied."""
        body = {"agent_id": agent_id}
        if reason is not None:
            body["reason"] = reason
        if reusable_findings is not None:
            body["reusable_findings"] = reusable_findings
        if findings is not None:
            body["findings"] = findings
        if metadata is not None:
            body["metadata"] = metadata
        if capture_enabled is not None:
            body["capture_enabled"] = capture_enabled
        return self._request(
            "POST",
            f"/api/agent/tasks/{urllib.parse.quote(task_ref, safe='')}/cancel",
            body=body,
        )

    # -- memory intelligence (Task 6) --------------------------------------
    def get_memory_relationships(self, memory_id, include_rejected=False):
        """List relationships involving one memory (status, provenance,
        explanation/evidence, review state)."""
        params = {"include_rejected": "true"} if include_rejected else None
        response = self._request(
            "GET", f"/api/memories/{memory_id}/relationships", params=params
        )
        return response.get("relationships", [])

    def list_relationships(self, status=None, relationship_type=None, memory_id=None,
                           limit=50, offset=0):
        """List relationships (agents: own-created/involving own; admin: all)."""
        params = {"limit": limit, "offset": offset}
        if status:
            params["status"] = status
        if relationship_type:
            params["relationship_type"] = relationship_type
        if memory_id:
            params["memory_id"] = memory_id
        return self._request("GET", "/api/agent/relationships", params=params).get("relationships", [])

    def declare_relationship(self, agent_id, source_memory_id, target_memory_id,
                             relationship_type, explanation=None):
        """Explicitly declare a relationship. Explicit supersedes is
        confirmed and applied; contradicts is recorded as a review
        candidate. Returns the full response."""
        body = {"agent_id": agent_id, "source_memory_id": source_memory_id,
                "target_memory_id": target_memory_id, "relationship_type": relationship_type}
        if explanation is not None:
            body["explanation"] = explanation
        return self._request("POST", "/api/agent/relationships", body=body)

    def analyze_memory(self, memory_id):
        """Re-run relationship analysis for a memory (owner/admin)."""
        return self._request("POST", f"/api/agent/memories/{memory_id}/analyze")

    def create_consolidation(self, agent_id, title, source_memory_ids):
        """Create a candidate consolidation over source memories.
        Derived summaries require administrator approval to publish."""
        body = {"agent_id": agent_id, "title": title, "source_memory_ids": source_memory_ids}
        return self._request("POST", "/api/agent/consolidations", body=body)

    def list_consolidations(self, status=None, limit=50, offset=0):
        params = {"limit": limit, "offset": offset}
        if status:
            params["status"] = status
        return self._request(
            "GET", "/api/agent/consolidations", params=params
        ).get("consolidations", [])

    def get_consolidation(self, consolidation_id):
        return self._request("GET", f"/api/agent/consolidations/{consolidation_id}")

    def get_review_queue(self):
        """Administrator-only: pending relationships + consolidations."""
        return self._request("GET", "/api/admin/review-queue")

    def review_relationship(self, relationship_id, decision, reason=None):
        """Administrator only: approve|reject|resolve a relationship."""
        body = {"decision": decision}
        if reason is not None:
            body["reason"] = reason
        return self._request(
            "POST", f"/api/admin/relationships/{relationship_id}/review", body=body
        )

    def review_consolidation(self, consolidation_id, decision, reason=None):
        """Administrator only: approve (publish) or reject a consolidation."""
        body = {"decision": decision}
        if reason is not None:
            body["reason"] = reason
        return self._request(
            "POST", f"/api/admin/consolidations/{consolidation_id}/review", body=body
        )

    # -- reliability / diagnostics (Task 8, administrator only) -----------

    def get_reliability(self):
        """Administrator only: DB/Geniffy/sync/job health summary."""
        return self._request("GET", "/api/admin/reliability")

    def list_jobs(self, status=None, limit=50, offset=0):
        """Administrator only: background jobs, optionally filtered by status."""
        params = {"limit": limit, "offset": offset}
        if status:
            params["status"] = status
        return self._request("GET", "/api/admin/jobs", params=params)

    def retry_job(self, job_id):
        """Administrator only: requeue a failed background job."""
        return self._request("POST", f"/api/admin/jobs/{job_id}/retry")

    def retry_failed_sync(self):
        """Administrator only: enqueue Geniffy sync retries for pending/failed memories."""
        return self._request("POST", "/api/admin/sync/retry-failed")
