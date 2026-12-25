import os
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

import jwt
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from psycopg.rows import dict_row


DATABASE_URL = os.environ.get("DATABASE_URL", "")
JWT_SECRET = os.environ.get("JWT_SECRET", "")
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be set to at least 32 characters")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL must be set")

app = FastAPI(title="Team Project Management API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher()
TASK_STATUSES = ("pending", "in_progress", "in_review", "completed")


def nonblank(value: str | None):
    if value is None:
        return value
    value = value.strip()
    if not value:
        raise ValueError("Value must not be blank")
    return value


def db():
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(StrictModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class Registration(Credentials):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_is_not_blank(cls, value):
        return nonblank(value)


class ProjectCreate(StrictModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    manager_id: UUID | None = None
    start_date: date | None = None
    end_date: date | None = None
    status: Literal["planned", "active", "on_hold", "completed"] = "planned"

    @field_validator("name")
    @classmethod
    def name_is_not_blank(cls, value):
        return nonblank(value)


class ProjectUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    archived: bool | None = None
    manager_id: UUID | None = None
    start_date: date | None = None
    end_date: date | None = None
    status: Literal["planned", "active", "on_hold", "completed"] | None = None

    @field_validator("name")
    @classmethod
    def name_is_not_blank(cls, value):
        return nonblank(value)


class TeamMemberCreate(StrictModel):
    user_id: UUID


class TaskCreate(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=8000)
    assignee_id: UUID | None = None
    status: Literal["pending", "in_progress", "in_review", "completed"] = "pending"
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    start_date: date | None = None
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def title_is_not_blank(cls, value):
        return nonblank(value)


class TaskUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=8000)
    assignee_id: UUID | None = None
    status: Literal["pending", "in_progress", "in_review", "completed"] | None = None
    priority: Literal["low", "medium", "high", "critical"] | None = None
    start_date: date | None = None
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def title_is_not_blank(cls, value):
        return nonblank(value)


class CommentCreate(StrictModel):
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def body_is_not_blank(cls, value):
        return nonblank(value)


class UserUpdate(StrictModel):
    role: Literal["admin", "project_manager", "developer"] | None = None
    active: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_is_not_blank(cls, value):
        return nonblank(value)


class ProfileUpdate(StrictModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_is_not_blank(cls, value):
        return nonblank(value)


def fail(status_code: int, detail: str):
    raise HTTPException(status_code=status_code, detail=detail)


def require_role(user: dict, *roles: str):
    if user["role"] not in roles:
        fail(403, "Insufficient role")


def reject_null_fields(changes: dict, *fields: str):
    if any(field in changes and changes[field] is None for field in fields):
        fail(422, "Required fields cannot be null")


def current_user(
    auth: HTTPAuthorizationCredentials | None = Depends(bearer),
    conn=Depends(db),
):
    if auth is None:
        fail(401, "Authentication required")
    try:
        payload = jwt.decode(
            auth.credentials,
            JWT_SECRET,
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        fail(401, "Invalid token")
    user = conn.execute(
        "SELECT id, name, email, role FROM users WHERE id = %s AND active = true",
        (user_id,),
    ).fetchone()
    if not user:
        fail(401, "Invalid token")
    return user


def audit(conn, actor_id: UUID, project_id: UUID, action: str, task_id: UUID | None = None):
    conn.execute(
        "INSERT INTO activity (actor_id, project_id, task_id, action) VALUES (%s, %s, %s, %s)",
        (actor_id, project_id, task_id, action),
    )


def project_for_user(conn, project_id: UUID, user: dict, manage: bool = False):
    project = conn.execute(
        "SELECT p.* FROM projects p WHERE p.id = %s",
        (project_id,),
    ).fetchone()
    if not project:
        fail(404, "Project not found")
    if user["role"] == "admin":
        return project
    if manage:
        if user["role"] != "project_manager" or project["manager_id"] != user["id"]:
            fail(403, "Project management access required")
        return project
    if project["manager_id"] == user["id"]:
        return project
    member = conn.execute(
        "SELECT 1 FROM project_members WHERE project_id = %s AND user_id = %s",
        (project_id, user["id"]),
    ).fetchone()
    if not member:
        fail(404, "Project not found")
    return project


def task_for_user(conn, task_id: UUID, user: dict):
    task = conn.execute(
        "SELECT t.* FROM tasks t WHERE t.id = %s",
        (task_id,),
    ).fetchone()
    if not task:
        fail(404, "Task not found")
    project_for_user(conn, task["project_id"], user)
    if user["role"] == "developer" and task["assignee_id"] != user["id"]:
        fail(404, "Task not found")
    return task


def add_member(conn, project_id: UUID, user_id: UUID):
    person = conn.execute(
        "SELECT id FROM users WHERE id = %s AND active = true",
        (user_id,),
    ).fetchone()
    if not person:
        fail(404, "Active user not found")
    conn.execute(
        "INSERT INTO project_members (project_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (project_id, user_id),
    )


def task_assignee_is_member(conn, project_id: UUID, assignee_id: UUID | None):
    if assignee_id is None:
        return
    member = conn.execute(
        "SELECT 1 FROM project_members pm JOIN users u ON u.id = pm.user_id "
        "WHERE pm.project_id = %s AND pm.user_id = %s AND u.active = true",
        (project_id, assignee_id),
    ).fetchone()
    if not member:
        fail(422, "Assignee must be an active project team member")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(data: Registration, conn=Depends(db)):
    row = conn.execute(
        "INSERT INTO users (name, email, password_hash, role) "
        "VALUES (%s, %s, %s, 'developer') "
        "ON CONFLICT (email) DO NOTHING RETURNING id, name, email, role",
        (data.name.strip(), data.email.lower(), hasher.hash(data.password)),
    ).fetchone()
    if not row:
        fail(409, "Email already registered")
    conn.commit()
    return row


@app.post("/auth/login")
def login(data: Credentials, conn=Depends(db)):
    user = conn.execute(
        "SELECT id, password_hash, active FROM users WHERE email = %s",
        (data.email.lower(),),
    ).fetchone()
    if not user or not user["active"]:
        fail(401, "Invalid credentials")
    try:
        hasher.verify(user["password_hash"], data.password)
    except (VerifyMismatchError, InvalidHashError):
        fail(401, "Invalid credentials")
    token = jwt.encode(
        {
            "sub": str(user["id"]),
            "exp": datetime.now(timezone.utc) + timedelta(hours=8),
            "iat": datetime.now(timezone.utc),
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    return {"access_token": token, "token_type": "bearer"}


@app.get("/auth/me")
def me(user=Depends(current_user)):
    return user


@app.patch("/auth/me")
def update_profile(data: ProfileUpdate, user=Depends(current_user), conn=Depends(db)):
    updated = conn.execute(
        "UPDATE users SET name = %s WHERE id = %s AND active = true "
        "RETURNING id, name, email, role",
        (data.name.strip(), user["id"]),
    ).fetchone()
    if not updated:
        fail(404, "Active account not found")
    conn.commit()
    return updated


@app.get("/users")
def list_users(
    search: str = Query(default="", max_length=100),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user=Depends(current_user),
    conn=Depends(db),
):
    require_role(user, "admin")
    pattern = f"%{search.strip()}%"
    offset = (page - 1) * limit
    total = conn.execute(
        "SELECT count(*) AS total FROM users WHERE name ILIKE %s OR email ILIKE %s",
        (pattern, pattern),
    ).fetchone()["total"]
    rows = conn.execute(
        "SELECT id, name, email, role, active, created_at FROM users "
        "WHERE name ILIKE %s OR email ILIKE %s ORDER BY created_at DESC "
        "LIMIT %s OFFSET %s",
        (pattern, pattern, limit, offset),
    ).fetchall()
    return {"items": rows, "page": page, "limit": limit, "total": total}


@app.get("/team-directory")
def team_directory(user=Depends(current_user), conn=Depends(db)):
    require_role(user, "admin", "project_manager")
    rows = conn.execute(
        "SELECT id, name, email, role FROM users "
        "WHERE active = true AND role IN ('project_manager', 'developer') ORDER BY name"
    ).fetchall()
    return rows


@app.patch("/users/{user_id}")
def update_user(user_id: UUID, data: UserUpdate, user=Depends(current_user), conn=Depends(db)):
    require_role(user, "admin")
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        fail(422, "At least one field is required")
    reject_null_fields(changes, "role", "active")
    if user_id == user["id"] and (
        changes.get("active") is False
        or ("role" in changes and changes["role"] != "admin")
    ):
        fail(400, "You cannot deactivate or demote your own account")
    if "name" in changes:
        changes["name"] = changes["name"].strip()
    if "active" in changes and changes["active"] is False:
        assigned = conn.execute(
            "SELECT 1 FROM tasks WHERE assignee_id = %s AND status <> 'completed' LIMIT 1",
            (user_id,),
        ).fetchone()
        if assigned:
            fail(409, "Reassign the user's open tasks before deactivating the account")
    assignments = ", ".join(f"{key} = %s" for key in changes)
    row = conn.execute(
        f"UPDATE users SET {assignments} WHERE id = %s "
        "RETURNING id, name, email, role, active, created_at",
        (*changes.values(), user_id),
    ).fetchone()
    if not row:
        fail(404, "User not found")
    conn.commit()
    return row


@app.get("/projects")
def list_projects(
    search: str = Query(default="", max_length=160),
    archived: bool = False,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user=Depends(current_user),
    conn=Depends(db),
):
    conditions = ["p.archived = %s", "(p.name ILIKE %s OR p.description ILIKE %s)"]
    pattern = f"%{search.strip()}%"
    params: list = [archived, pattern, pattern]
    if user["role"] != "admin":
        conditions.append(
            "(p.manager_id = %s OR EXISTS "
            "(SELECT 1 FROM project_members pm WHERE pm.project_id = p.id AND pm.user_id = %s))"
        )
        params.extend([user["id"], user["id"]])
    where = " AND ".join(conditions)
    total = conn.execute(
        f"SELECT count(*) AS total FROM projects p WHERE {where}", params
    ).fetchone()["total"]
    offset = (page - 1) * limit
    task_count_sql = "count(DISTINCT t.id)"
    row_params = list(params)
    if user["role"] == "developer":
        task_count_sql += " FILTER (WHERE t.assignee_id = %s)"
        row_params.insert(0, user["id"])
    rows = conn.execute(
        "SELECT p.id, p.name, p.description, p.manager_id, p.archived, p.start_date, p.end_date, "
        "p.status, p.created_at, "
        "u.name AS manager_name, count(DISTINCT pm.user_id) AS team_size, "
        f"{task_count_sql} AS task_count "
        "FROM projects p JOIN users u ON u.id = p.manager_id "
        "LEFT JOIN project_members pm ON pm.project_id = p.id "
        "LEFT JOIN tasks t ON t.project_id = p.id "
        f"WHERE {where} GROUP BY p.id, u.name ORDER BY p.created_at DESC LIMIT %s OFFSET %s",
        (*row_params, limit, offset),
    ).fetchall()
    return {"items": rows, "page": page, "limit": limit, "total": total}


@app.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, user=Depends(current_user), conn=Depends(db)):
    require_role(user, "admin", "project_manager")
    if user["role"] != "admin" and data.manager_id is not None:
        fail(403, "Only admins may assign a project manager")
    manager_id = data.manager_id if user["role"] == "admin" else user["id"]
    if manager_id is None:
        fail(422, "An active project manager is required")
    if data.start_date and data.end_date and data.end_date < data.start_date:
        fail(422, "Project end date cannot be before its start date")
    manager = conn.execute(
        "SELECT id FROM users WHERE id = %s AND role = 'project_manager' AND active = true",
        (manager_id,),
    ).fetchone()
    if not manager:
        fail(422, "Project manager must be an active project manager")
    project = conn.execute(
        "INSERT INTO projects (name, description, manager_id, start_date, end_date, status) "
        "VALUES (%s, %s, %s, %s, %s, %s) "
        "RETURNING id, name, description, manager_id, archived, start_date, end_date, status, created_at",
        (data.name.strip(), data.description, manager_id, data.start_date, data.end_date, data.status),
    ).fetchone()
    add_member(conn, project["id"], manager_id)
    audit(conn, user["id"], project["id"], "created project")
    conn.commit()
    return project


@app.get("/projects/{project_id}")
def get_project(project_id: UUID, user=Depends(current_user), conn=Depends(db)):
    project = project_for_user(conn, project_id, user)
    return project


@app.patch("/projects/{project_id}")
def update_project(
    project_id: UUID,
    data: ProjectUpdate,
    user=Depends(current_user),
    conn=Depends(db),
):
    project_for_user(conn, project_id, user, manage=True)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        fail(422, "At least one field is required")
    reject_null_fields(changes, "name", "description", "archived", "status")
    if "manager_id" in changes:
        require_role(user, "admin")
        if changes["manager_id"] is None:
            fail(422, "Project manager cannot be empty")
        manager = conn.execute(
            "SELECT id FROM users WHERE id = %s AND role = 'project_manager' AND active = true",
            (changes["manager_id"],),
        ).fetchone()
        if not manager:
            fail(422, "Project manager must be an active project manager")
        add_member(conn, project_id, changes["manager_id"])
    if "name" in changes:
        changes["name"] = changes["name"].strip()
    existing_dates = conn.execute(
        "SELECT start_date, end_date FROM projects WHERE id = %s",
        (project_id,),
    ).fetchone()
    start_date = changes.get("start_date", existing_dates["start_date"])
    end_date = changes.get("end_date", existing_dates["end_date"])
    if start_date and end_date and end_date < start_date:
        fail(422, "Project end date cannot be before its start date")
    assignments = ", ".join(f"{key} = %s" for key in changes)
    project = conn.execute(
        f"UPDATE projects SET {assignments} WHERE id = %s "
        "RETURNING id, name, description, manager_id, archived, start_date, end_date, status, created_at",
        (*changes.values(), project_id),
    ).fetchone()
    if "status" in changes:
        audit(conn, user["id"], project_id, f"changed project status to {changes['status']}")
    if "manager_id" in changes:
        audit(conn, user["id"], project_id, "changed project manager")
    if set(changes) - {"status", "manager_id"}:
        audit(conn, user["id"], project_id, "updated project details")
    conn.commit()
    return project


@app.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: UUID, user=Depends(current_user), conn=Depends(db)):
    project_for_user(conn, project_id, user, manage=True)
    conn.execute("DELETE FROM projects WHERE id = %s", (project_id,))
    conn.commit()


@app.get("/projects/{project_id}/team")
def list_team(
    project_id: UUID,
    user=Depends(current_user),
    conn=Depends(db),
):
    project_for_user(conn, project_id, user)
    rows = conn.execute(
        "SELECT u.id, u.name, u.email, u.role FROM project_members pm "
        "JOIN users u ON u.id = pm.user_id WHERE pm.project_id = %s AND u.active = true "
        "ORDER BY u.name",
        (project_id,),
    ).fetchall()
    return rows


@app.post("/projects/{project_id}/team", status_code=status.HTTP_201_CREATED)
def join_team(
    project_id: UUID,
    data: TeamMemberCreate,
    user=Depends(current_user),
    conn=Depends(db),
):
    project_for_user(conn, project_id, user, manage=True)
    add_member(conn, project_id, data.user_id)
    audit(conn, user["id"], project_id, "added team member")
    conn.commit()
    return {"project_id": project_id, "user_id": data.user_id}


@app.delete("/projects/{project_id}/team/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_team_member(
    project_id: UUID,
    member_id: UUID,
    user=Depends(current_user),
    conn=Depends(db),
):
    project = project_for_user(conn, project_id, user, manage=True)
    if member_id == project["manager_id"]:
        fail(400, "The project manager must remain on the team")
    assigned_tasks = conn.execute(
        "SELECT 1 FROM tasks WHERE project_id = %s AND assignee_id = %s AND status <> 'completed' LIMIT 1",
        (project_id, member_id),
    ).fetchone()
    if assigned_tasks:
        fail(409, "Reassign the member's open tasks before removing them")
    removed = conn.execute(
        "DELETE FROM project_members WHERE project_id = %s AND user_id = %s RETURNING user_id",
        (project_id, member_id),
    ).fetchone()
    if not removed:
        fail(404, "Team member not found")
    audit(conn, user["id"], project_id, "removed team member")
    conn.commit()


@app.get("/projects/{project_id}/tasks")
def list_tasks(
    project_id: UUID,
    search: str = Query(default="", max_length=200),
    task_status: Literal["pending", "in_progress", "in_review", "completed"] | None = Query(default=None, alias="status"),
    priority: Literal["low", "medium", "high", "critical"] | None = None,
    assignee_id: UUID | None = None,
    sort_by: Literal["created_at", "updated_at", "due_date", "priority", "title", "status"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user=Depends(current_user),
    conn=Depends(db),
):
    project_for_user(conn, project_id, user)
    conditions = ["t.project_id = %s"]
    params: list = [project_id]
    if user["role"] == "developer":
        conditions.append("t.assignee_id = %s")
        params.append(user["id"])
    if search.strip():
        conditions.append("(t.title ILIKE %s OR t.description ILIKE %s)")
        pattern = f"%{search.strip()}%"
        params.extend([pattern, pattern])
    if task_status:
        conditions.append("t.status = %s")
        params.append(task_status)
    if priority:
        conditions.append("t.priority = %s")
        params.append(priority)
    if assignee_id:
        conditions.append("t.assignee_id = %s")
        params.append(assignee_id)
    where = " AND ".join(conditions)
    total = conn.execute(
        f"SELECT count(*) AS total FROM tasks t WHERE {where}", params
    ).fetchone()["total"]
    rows = conn.execute(
        "SELECT t.id, t.project_id, t.title, t.description, t.assignee_id, "
        "u.name AS assignee_name, t.status, t.priority, t.start_date, t.due_date, t.created_at, t.updated_at, "
        "COALESCE(t.due_date < current_date AND t.status <> 'completed', false) AS is_overdue "
        "FROM tasks t LEFT JOIN users u ON u.id = t.assignee_id "
        f"WHERE {where} ORDER BY t.{sort_by} {sort_order.upper()} NULLS LAST LIMIT %s OFFSET %s",
        (*params, limit, (page - 1) * limit),
    ).fetchall()
    return {"items": rows, "page": page, "limit": limit, "total": total}


@app.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    project_id: UUID,
    data: TaskCreate,
    user=Depends(current_user),
    conn=Depends(db),
):
    project_for_user(conn, project_id, user, manage=True)
    task_assignee_is_member(conn, project_id, data.assignee_id)
    if data.start_date and data.due_date and data.due_date < data.start_date:
        fail(422, "Task due date cannot be before its start date")
    task = conn.execute(
        "INSERT INTO tasks (project_id, title, description, assignee_id, status, priority, start_date, due_date) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
        "RETURNING id, project_id, title, description, assignee_id, status, priority, start_date, due_date, created_at, updated_at",
        (
            project_id,
            data.title.strip(),
            data.description,
            data.assignee_id,
            data.status,
            data.priority,
            data.start_date,
            data.due_date,
        ),
    ).fetchone()
    audit(conn, user["id"], project_id, "created task", task["id"])
    conn.commit()
    return task


@app.patch("/tasks/{task_id}")
def update_task(
    task_id: UUID,
    data: TaskUpdate,
    user=Depends(current_user),
    conn=Depends(db),
):
    task = task_for_user(conn, task_id, user)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        fail(422, "At least one field is required")
    reject_null_fields(changes, "title", "description", "status", "priority")
    if user["role"] == "developer":
        if task["assignee_id"] != user["id"]:
            fail(403, "Only the assigned developer may update this task")
        if set(changes) - {"status"}:
            fail(403, "Developers may only update task status")
        if changes.get("status") == "completed":
            fail(403, "Only a manager may approve task completion")
    else:
        project_for_user(conn, task["project_id"], user, manage=True)
        if "assignee_id" in changes:
            task_assignee_is_member(conn, task["project_id"], changes["assignee_id"])
    start_date = changes.get("start_date", task["start_date"])
    due_date = changes.get("due_date", task["due_date"])
    if start_date and due_date and due_date < start_date:
        fail(422, "Task due date cannot be before its start date")
    if "title" in changes:
        changes["title"] = changes["title"].strip()
    assignments = ", ".join(f"{key} = %s" for key in changes)
    updated = conn.execute(
        f"UPDATE tasks SET {assignments}, updated_at = now() WHERE id = %s "
        "RETURNING id, project_id, title, description, assignee_id, status, priority, start_date, due_date, created_at, updated_at",
        (*changes.values(), task_id),
    ).fetchone()
    if "status" in changes and changes["status"] != task["status"]:
        audit(
            conn,
            user["id"],
            task["project_id"],
            f"changed task status from {task['status']} to {changes['status']}",
            task_id,
        )
    if "assignee_id" in changes and changes["assignee_id"] != task["assignee_id"]:
        audit(conn, user["id"], task["project_id"], "changed task assignment", task_id)
    if set(changes) - {"status", "assignee_id"}:
        audit(conn, user["id"], task["project_id"], "updated task details", task_id)
    conn.commit()
    return updated


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: UUID, user=Depends(current_user), conn=Depends(db)):
    task = task_for_user(conn, task_id, user)
    project_for_user(conn, task["project_id"], user, manage=True)
    conn.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
    audit(conn, user["id"], task["project_id"], "deleted task", None)
    conn.commit()


@app.get("/tasks/{task_id}/comments")
def list_comments(task_id: UUID, user=Depends(current_user), conn=Depends(db)):
    task = task_for_user(conn, task_id, user)
    return conn.execute(
        "SELECT c.id, c.task_id, c.author_id, u.name AS author_name, c.body, c.created_at "
        "FROM comments c JOIN users u ON u.id = c.author_id "
        "WHERE c.task_id = %s ORDER BY c.created_at",
        (task["id"],),
    ).fetchall()


@app.post("/tasks/{task_id}/comments", status_code=status.HTTP_201_CREATED)
def create_comment(
    task_id: UUID,
    data: CommentCreate,
    user=Depends(current_user),
    conn=Depends(db),
):
    task = task_for_user(conn, task_id, user)
    comment = conn.execute(
        "INSERT INTO comments (task_id, author_id, body) VALUES (%s, %s, %s) "
        "RETURNING id, task_id, author_id, body, created_at",
        (task_id, user["id"], data.body.strip()),
    ).fetchone()
    audit(conn, user["id"], task["project_id"], "commented on task", task_id)
    conn.commit()
    return comment


@app.get("/projects/{project_id}/activity")
def list_activity(
    project_id: UUID,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user=Depends(current_user),
    conn=Depends(db),
):
    project_for_user(conn, project_id, user)
    conditions = ["a.project_id = %s"]
    params: list = [project_id]
    if user["role"] == "developer":
        conditions.append(
            "(a.task_id IS NULL OR EXISTS "
            "(SELECT 1 FROM tasks t WHERE t.id = a.task_id AND t.assignee_id = %s))"
        )
        params.append(user["id"])
    where = " AND ".join(conditions)
    rows = conn.execute(
        "SELECT a.id, a.project_id, a.task_id, a.action, a.created_at, "
        "u.id AS actor_id, u.name AS actor_name "
        "FROM activity a JOIN users u ON u.id = a.actor_id "
        f"WHERE {where} ORDER BY a.created_at DESC LIMIT %s OFFSET %s",
        (*params, limit, (page - 1) * limit),
    ).fetchall()
    total = conn.execute(
        f"SELECT count(*) AS total FROM activity a WHERE {where}",
        params,
    ).fetchone()["total"]
    return {"items": rows, "page": page, "limit": limit, "total": total}


@app.get("/dashboard")
def dashboard(user=Depends(current_user), conn=Depends(db)):
    project_scope = ""
    project_params: tuple = ()
    task_scope = ""
    task_params: tuple = ()
    if user["role"] == "project_manager":
        project_scope = " AND p.manager_id = %s"
        project_params = (user["id"],)
    elif user["role"] == "developer":
        project_scope = (
            " AND EXISTS (SELECT 1 FROM project_members scope_member "
            "WHERE scope_member.project_id = p.id AND scope_member.user_id = %s)"
        )
        project_params = (user["id"],)
        task_scope = " AND t.assignee_id = %s"
        task_params = (user["id"],)
    totals = conn.execute(
        "SELECT count(DISTINCT p.id) AS projects, count(DISTINCT t.id) AS tasks, "
        "count(DISTINCT t.id) FILTER (WHERE t.status = 'completed') AS completed_tasks, "
        "count(DISTINCT t.id) FILTER (WHERE t.status <> 'completed') AS open_tasks, "
        "count(DISTINCT t.id) FILTER (WHERE t.due_date < current_date "
        "AND t.status <> 'completed') AS overdue_tasks, "
        "COALESCE(round(100.0 * count(DISTINCT t.id) FILTER (WHERE t.status = 'completed') "
        "/ NULLIF(count(DISTINCT t.id), 0), 1), 0) AS completion_percent "
        "FROM projects p LEFT JOIN tasks t ON t.project_id = p.id"
        + task_scope
        + f" WHERE p.archived = false{project_scope}",
        task_params + project_params,
    ).fetchone()
    if user["role"] == "admin":
        totals["users"] = conn.execute(
            "SELECT count(*) AS total FROM users WHERE active = true"
        ).fetchone()["total"]
    else:
        totals["users"] = conn.execute(
            "SELECT count(DISTINCT pm.user_id) AS total FROM project_members pm "
            "JOIN projects p ON p.id = pm.project_id JOIN users u ON u.id = pm.user_id "
            f"WHERE p.archived = false AND u.active = true{project_scope}",
            project_params,
        ).fetchone()["total"]
    status_rows = conn.execute(
        "SELECT t.status, count(*) AS count FROM tasks t JOIN projects p ON p.id = t.project_id "
        "WHERE p.archived = false" + project_scope + task_scope + " GROUP BY t.status ORDER BY t.status",
        project_params + task_params,
    ).fetchall()
    monthly_rows = conn.execute(
        "SELECT to_char(date_trunc('month', t.created_at), 'YYYY-MM') AS month, count(*) AS count "
        "FROM tasks t JOIN projects p ON p.id = t.project_id "
        "WHERE p.archived = false AND t.created_at >= date_trunc('month', now()) - interval '5 months'"
        + project_scope
        + task_scope
        + " GROUP BY date_trunc('month', t.created_at) ORDER BY date_trunc('month', t.created_at)",
        project_params + task_params,
    ).fetchall()
    return {
        "role": user["role"],
        "stats": totals,
        "charts": {"tasks_by_status": status_rows, "tasks_by_month": monthly_rows},
    }
