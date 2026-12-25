# Orbit team and project management

Orbit is a full-stack team/project management app with a FastAPI + PostgreSQL API and a Next.js/React frontend. It includes admin, project-manager, and developer roles; project/team/task management; review workflows; task details, comments, and activity; profile management; dashboard statistics and two charts; and search, filters, sorting, and pagination.

## Requirements

- Python 3.10+
- PostgreSQL 14+
- Node.js 18.17+
- npm
- Bash, `setsid`, `ps`, `curl`, and `tail` when using the launcher on Linux or WSL
- Docker Desktop is a convenient way to run PostgreSQL locally on Windows

The Python dependencies are pinned in `requirements.txt`; the Next.js, React, and Recharts dependencies are pinned in `frontend/package.json`. The service scripts use Linux process groups and are intended to run in Linux or WSL, not native PowerShell.

## Configure and start

1. Create a PostgreSQL database.
2. Copy `.env.example` to `.env`. Set `DATABASE_URL` to that database and replace `JWT_SECRET` with a private random value of at least 32 characters. Keep `.env` private.
3. Load the local settings, apply the schema, and install dependencies from the workspace root:

   ```bash
   set -a
   . ./.env
   set +a
   psql "$DATABASE_URL" -f backend/schema.sql
   python3 -m venv .venv
   . .venv/bin/activate
   python -m pip install -r requirements.txt
   npm --prefix frontend install
   ```

4. Start both services from the workspace root:

   ```bash
   bash ./start.sh
   ```

`start.sh` loads `.env`, checks configuration, Python/Node dependencies, database connectivity and schema, and local port availability. It starts the FastAPI API on `127.0.0.1:8000` and Next.js on `127.0.0.1:3000`, then waits for `/health` and the frontend page to respond. The launcher returns while both services continue running. Open **http://localhost:3000**; API documentation is at **http://localhost:8000/docs**.

The default CORS origin is `http://localhost:3000`, matching the browser URL. If you browse from another origin, set `FRONTEND_ORIGIN` to that exact origin in `.env`. `NEXT_PUBLIC_API_URL` controls the API URL used by the browser client and defaults to `http://localhost:8000`. The Next.js dev and start scripts bind to loopback only.

### Windows PowerShell setup

Run these commands from the project root. Start Docker Desktop first, then create a persistent local PostgreSQL container:

```powershell
docker run --name orbit-db `
  -e POSTGRES_DB=orbit `
  -e POSTGRES_USER=orbit_user `
  -e POSTGRES_PASSWORD=replace-with-a-private-password `
  -p 5432:5432 `
  -v orbit_pgdata:/var/lib/postgresql/data `
  -d postgres:16
```

Copy `.env.example` to `.env` and use the same database password in `DATABASE_URL`. Replace `JWT_SECRET` with a private value of at least 32 characters. Then initialize the database and install dependencies:

```powershell
Get-Content -Raw backend/schema.sql | docker exec -i orbit-db psql -U orbit_user -d orbit
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm --prefix frontend ci
```

Start the API in one PowerShell window. This loads the root `.env` into that window before launching Uvicorn:

```powershell
Get-Content .env | ForEach-Object {
    if ($_ -match '^([^#=]+)=(.*)$') {
        [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
    }
}
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Start the frontend from the project root in a second PowerShell window:

```powershell
npm --prefix frontend run dev
```

Open **http://localhost:3000**. The API health check is **http://localhost:8000/health** and Swagger is **http://localhost:8000/docs**. Keep both terminal windows open while using the app.

Runtime PID files and service logs are kept under the ignored `.runtime/` directory. To stop only the services launched by this app:

```bash
bash ./stop.sh
```

The stop script validates each saved PID against its process-group ID and service marker, sends termination only to that app-owned process group (including its children), escalates to a group kill if necessary, and removes the PID files. It does not search for or kill unrelated `python`, `npm`, or `node` processes. Logs remain in `.runtime/` for diagnostics.

## First administrator

There is no privileged seed account. Register the intended first administrator through the UI/API; public registration always creates a developer, and extra role fields are rejected. Using a trusted database administrator session, grant the first administrator role directly:

```sql
UPDATE users
SET role = 'admin'
WHERE email = lower('admin@example.com');
```

Verify the email and affected row count. The admin can then promote accounts to project manager and manage users from the People screen. Never expose a role selector in public registration.

## Roles and access

- **Admin:** workspace-wide dashboard, projects, teams, user roles, and active-state management.
- **Project manager:** manages projects they own, their project teams and tasks; edits task title, description, priority, due date, and assignment; reviews tasks and approves completion.
- **Developer:** sees projects they belong to, but only tasks assigned to them, including task-specific comments. Their task counts and both dashboard charts are limited to assigned tasks. They can update assigned task status and submit work for review, but cannot approve completion or edit task details/assignment.

Authenticated resource endpoints verify the active account and enforce project ownership/membership and object access. Project-manager mutations are restricted to owned projects. Cross-project and unassigned-task access is denied. Users can update only their own display name; email, role, and access state remain protected. Task status and assignment changes are recorded with actor and timestamp. Projects are permanently deleted by the project DELETE endpoint, cascading to associated tasks, comments, team rows, and activity.

## API outline

- `POST /auth/register`, `POST /auth/login`, `GET/PATCH /auth/me`
- `GET /users`, `PATCH /users/{user_id}` (admin only), `GET /team-directory` (admin/project manager)
- `GET/POST /projects`, `GET/PATCH/DELETE /projects/{project_id}`
- `GET/POST /projects/{project_id}/team`, `DELETE /projects/{project_id}/team/{member_id}`
- `GET/POST /projects/{project_id}/tasks`, `PATCH/DELETE /tasks/{task_id}`
- `GET/POST /tasks/{task_id}/comments`, `GET /projects/{project_id}/activity`
- `GET /dashboard`

List APIs use 1-based `page` and `limit` (maximum 100). The UI exposes search and pagination for projects, tasks, and admin user management. Projects support `search` and `archived`; tasks support `search`, `status`, `priority`, `assignee_id`, `sort_by`, and `sort_order`. Admins and project managers can edit task title, description, priority, assignee, start date, and due date; developers remain limited to status updates on assigned tasks. Tasks support low/medium/high/critical priority and pending/in-progress/in-review/completed status. Dashboard totals include scoped overdue tasks and task completion percentage. A task is overdue if its due date is before the database's current date and it is not completed.

## Database indexes

The schema indexes the common list and access paths: projects by manager and newest first; project membership by user and project; tasks by project and creation time, assignee and status, and non-completed due date; comments by task and creation time; and activity by project and creation time. The partial due-date index excludes completed work because completed tasks are not overdue.

## Tests

The integration tests use a disposable PostgreSQL database with `backend/schema.sql` applied. Set the test connection URL and run them from the workspace root:

```bash
export TEST_DATABASE_URL="postgresql://user:password@127.0.0.1:5432/orbit_test"
export JWT_SECRET="test-only-secret-key-at-least-32-characters"
python -m pytest backend/tests -q
```

On Windows PowerShell, set `$env:TEST_DATABASE_URL` and `$env:JWT_SECRET` in the current window, then run `python -m pytest backend/tests -q`. The latest recorded run is in [submission test results](docs/submission/test-results.md). Screenshots and the demo video are in `docs/submission/`.

The cases cover registration role restrictions, login, RBAC, IDOR across projects and tasks, manager project/task CRUD and detail edits, developer review permissions and assigned-task-only list/dashboard scopes, invalid input/date ranges, and unauthorized assignment changes. Tests use unique `@example.com` addresses so `EmailStr` performs normal validation; no email validation was relaxed. Use only a disposable test database.
