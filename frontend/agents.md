# TeamBrain – Development Rules

## 1. Existing Project – Do Not Rebuild

TeamBrain is an existing, developed and functional application.

Existing architecture:
- Frontend: React + Vite + JavaScript
- Backend: Python + FastAPI
- Database: SQLite + SQLAlchemy + Alembic
- Authentication: Supabase and existing TeamBrain sessions
- AI integration: Geniffy API
- MCP: Existing TeamBrain MCP server
- AI collaboration: Existing ChatGPT and Claude integration

Always extend the existing implementation. Never rebuild, redesign or replace working functionality unless explicitly requested.

## 2. Work Efficiently

- Prefer the smallest correct change.
- Do not turn small tasks into large development projects.
- Do not perform a complete architecture audit for a simple change.
- Do not repeatedly inspect unrelated files.
- Inspect only the target file and its direct dependencies when sufficient.
- Do not create unnecessary files, classes, services, APIs or database tables.
- Reuse existing functions, components, services and utilities.
- Do not introduce new dependencies unless genuinely necessary.
- Avoid unnecessary abstractions and overengineering.
- Do not generate extensive documentation for minor changes.

## 3. Planning Rules

Classify each task before starting:

SMALL TASK:
Examples: Fix a button, adjust styling, correct a condition, change a label, fix a small bug.

For small tasks:
- Do not write a lengthy implementation plan.
- Do not perform broad project analysis.
- Inspect the relevant code.
- Make the change directly.
- Run one relevant verification.
- Report the result briefly.

MEDIUM TASK:
Examples: Add a small component, add an API wrapper, extend an existing function.

For medium tasks:
- Briefly identify the affected files.
- Reuse existing architecture.
- Implement directly.
- Test the affected functionality.

LARGE TASK:
Examples: New integrated features, database migrations, authentication changes, architectural modifications.

For large tasks:
- Inspect relevant existing modules.
- Identify dependencies and risks.
- Provide a short implementation plan.
- Implement in focused steps.
- Run relevant regression tests.

Only perform planning proportional to the actual complexity of the task.

## 4. Strict Code Modification Rules

- Never rewrite an entire file to make a small change.
- Never replace an existing component when a targeted modification is sufficient.
- Preserve existing naming conventions and coding patterns.
- Preserve existing API contracts unless a change is explicitly required.
- Do not modify unrelated components.
- Do not reformat entire files unnecessarily.
- Do not delete existing features.
- Do not change environment variables or credentials unless requested.
- Do not create database migrations unless schema changes are genuinely needed.

Prefer minimal, focused diffs.

## 5. Preserve Existing Integrations

Never accidentally break:

- Supabase authentication.
- Google OAuth.
- Geniffy API.
- Geniffy MCP.
- TeamBrain MCP server.
- AI Collaboration Bridge.
- Existing human and agent authentication.
- Workspace permissions.
- Shared memories.
- Discussions and tasks.
- SQLite database and existing migrations.

Do not replace one integration with another.

## 6. Testing Rules

Use targeted testing.

For a minor frontend change:
- Run the frontend build if appropriate.
- Do not run every backend test.

For a minor backend change:
- Run the relevant backend tests.
- Do not rebuild unrelated frontend modules.

For changes involving authentication, permissions, database migrations, MCP or shared memory:
- Run the relevant security and regression tests.

Never claim a test passed unless it was actually executed.

Do not repeatedly run the same successful test without a reason.

## 7. Stop Unnecessary Iteration

- Do not make additional improvements that were not requested.
- Do not keep refactoring after the requested task works.
- Do not change working code just because a different design is possible.
- If the existing implementation already satisfies the request, say so instead of rewriting it.
- If a proposed change is risky or requires a bigger architectural decision, explain the issue before making unrelated modifications.

## 8. Reporting

Keep final reports proportional to the task.

For a small task, report only:
1. What was changed.
2. Which files were modified.
3. Whether verification passed.

For larger tasks, provide a concise summary of implementation, tests and remaining issues.

Do not generate lengthy reports repeating the project architecture.

## 9. Technology Restrictions

- Use JavaScript, not TypeScript, in the frontend.
- Preserve Python and FastAPI in the backend.
- Preserve SQLite.
- Preserve the existing project structure.
- Do not introduce alternative frameworks unnecessarily.

## 10. Main Development Principle

Make the smallest reliable change that solves the requested problem.

Understand the existing implementation before modifying it.

Work quickly on small tasks and carefully on high-impact tasks.

Do not confuse more planning, more files, more code or longer reports with better engineering.