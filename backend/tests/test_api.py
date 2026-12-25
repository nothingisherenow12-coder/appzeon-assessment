import os
from uuid import uuid4

import pytest

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL or os.getenv(
    "DATABASE_URL", "postgresql://test:test@localhost/orbit_test"
)
os.environ.setdefault("JWT_SECRET", "test-only-secret-key-at-least-32-characters")

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from backend import main

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to a disposable PostgreSQL database with backend/schema.sql applied",
)


@pytest.fixture
def client():
    def override_db():
        with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row) as conn:
            yield conn

    main.app.dependency_overrides[main.db] = override_db
    with TestClient(main.app) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()


@pytest.fixture
def workspace():
    suffix = uuid4().hex
    accounts = {
        role: {
            "name": role.replace("_", " ").title(),
            "email": f"{role}-{suffix}@example.com",
            "password": "Correct-Horse-42!",
            "role": role,
        }
        for role in ("admin", "project_manager", "developer", "outsider")
    }
    with psycopg.connect(TEST_DATABASE_URL, row_factory=dict_row) as conn:
        for account in accounts.values():
            account["id"] = conn.execute(
                "INSERT INTO users (name, email, password_hash, role) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (
                    account["name"],
                    account["email"],
                    main.hasher.hash(account["password"]),
                    "developer" if account["role"] == "outsider" else account["role"],
                ),
            ).fetchone()["id"]
        project = conn.execute(
            "INSERT INTO projects (name, manager_id, status) VALUES (%s, %s, 'active') RETURNING id",
            (f"Test project {suffix}", accounts["project_manager"]["id"]),
        ).fetchone()
        conn.execute(
            "INSERT INTO project_members (project_id, user_id) VALUES (%s, %s), (%s, %s)",
            (
                project["id"],
                accounts["project_manager"]["id"],
                project["id"],
                accounts["developer"]["id"],
            ),
        )
        task = conn.execute(
            "INSERT INTO tasks (project_id, title, assignee_id) VALUES (%s, %s, %s) RETURNING id",
            (project["id"], f"Assigned task {suffix}", accounts["developer"]["id"]),
        ).fetchone()
        other_task = conn.execute(
            "INSERT INTO tasks (project_id, title) VALUES (%s, %s) RETURNING id",
            (project["id"], f"Unassigned task {suffix}"),
        ).fetchone()
        conn.commit()
    yield {
        "accounts": accounts,
        "project_id": project["id"],
        "task_id": task["id"],
        "other_task_id": other_task["id"],
    }
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute("DELETE FROM projects WHERE id = %s", (project["id"],))
        conn.execute(
            "DELETE FROM users WHERE email = ANY(%s)",
            ([account["email"] for account in accounts.values()],),
        )
        conn.commit()


def access_token(client, account):
    response = client.post(
        "/auth/login",
        json={"email": account["email"], "password": account["password"]},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_registration_always_uses_developer_role_and_rejects_role_input(client):
    suffix = uuid4().hex
    payload = {
        "name": "New User",
        "email": f"new-{suffix}@example.com",
        "password": "Valid-password-123",
    }
    rejected = client.post("/auth/register", json={**payload, "role": "admin"})
    assert rejected.status_code == 422
    registered = client.post("/auth/register", json=payload)
    assert registered.status_code == 201
    assert registered.json()["role"] == "developer"
    duplicate = client.post("/auth/register", json=payload)
    assert duplicate.status_code == 409
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute("DELETE FROM users WHERE email = %s", (payload["email"],))
        conn.commit()


def test_login_issues_token_and_rejects_invalid_password(client, workspace):
    account = workspace["accounts"]["developer"]
    good = client.post(
        "/auth/login",
        json={"email": account["email"], "password": account["password"]},
    )
    bad = client.post(
        "/auth/login",
        json={"email": account["email"], "password": "not-the-password"},
    )
    assert good.status_code == 200
    assert good.json()["token_type"] == "bearer"
    assert bad.status_code == 401


def test_user_can_update_own_profile_name_but_not_role(client, workspace):
    developer = access_token(client, workspace["accounts"]["developer"])
    headers = auth(developer)
    updated = client.patch("/auth/me", headers=headers, json={"name": "Updated Developer"})
    forbidden = client.patch(
        "/auth/me",
        headers=headers,
        json={"name": "Updated Developer", "role": "admin"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Developer"
    assert updated.json()["role"] == "developer"
    assert forbidden.status_code == 422


def test_rbac_limits_user_management_to_admin(client, workspace):
    developer_token = access_token(client, workspace["accounts"]["developer"])
    admin_token = access_token(client, workspace["accounts"]["admin"])
    denied = client.get("/users", headers=auth(developer_token))
    allowed = client.get("/users", headers=auth(admin_token))
    assert denied.status_code == 403
    assert allowed.status_code == 200


def test_idor_blocks_nonmembers_from_project_task_and_comments(client, workspace):
    outsider = access_token(client, workspace["accounts"]["outsider"])
    headers = auth(outsider)
    project_id = workspace["project_id"]
    task_id = workspace["task_id"]
    assert client.get(f"/projects/{project_id}", headers=headers).status_code == 404
    assert client.get(f"/projects/{project_id}/tasks", headers=headers).status_code == 404
    assert client.get(f"/tasks/{task_id}/comments", headers=headers).status_code == 404
    assert client.post(
        f"/tasks/{task_id}/comments",
        headers=headers,
        json={"body": "Should not be visible"},
    ).status_code == 404


def test_manager_can_create_update_and_delete_project_and_task(client, workspace):
    manager = access_token(client, workspace["accounts"]["project_manager"])
    headers = auth(manager)
    created = client.post(
        "/projects",
        headers=headers,
        json={
            "name": "New API project",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "status": "active",
        },
    )
    assert created.status_code == 201
    project_id = created.json()["id"]
    task = client.post(
        f"/projects/{project_id}/tasks",
        headers=headers,
        json={"title": "Review implementation", "priority": "critical", "start_date": "2026-12-20"},
    )
    assert task.status_code == 201
    task_id = task.json()["id"]
    updated = client.patch(
        f"/tasks/{task_id}",
        headers=headers,
        json={
            "title": "Review API implementation",
            "description": "Recheck the API contract before release.",
            "priority": "critical",
            "start_date": "2026-12-29",
            "due_date": "2026-12-30",
            "status": "completed",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Review API implementation"
    assert updated.json()["description"] == "Recheck the API contract before release."
    assert updated.json()["priority"] == "critical"
    assert updated.json()["start_date"] == "2026-12-29"
    assert updated.json()["due_date"] == "2026-12-30"
    assert updated.json()["status"] == "completed"
    assert client.delete(f"/tasks/{task_id}", headers=headers).status_code == 204
    assert client.delete(f"/projects/{project_id}", headers=headers).status_code == 204


def test_developer_can_submit_assigned_task_for_review_but_not_approve(client, workspace):
    developer = access_token(client, workspace["accounts"]["developer"])
    task_id = workspace["task_id"]
    headers = auth(developer)
    submitted = client.patch(
        f"/tasks/{task_id}",
        headers=headers,
        json={"status": "in_review"},
    )
    completed = client.patch(
        f"/tasks/{task_id}",
        headers=headers,
        json={"status": "completed"},
    )
    edit_details = client.patch(
        f"/tasks/{task_id}",
        headers=headers,
        json={"title": "Escalated edit"},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "in_review"
    assert completed.status_code == 403
    assert edit_details.status_code == 403


def test_developer_sees_only_assigned_tasks_and_personal_dashboard_counts(client, workspace):
    developer = access_token(client, workspace["accounts"]["developer"])
    headers = auth(developer)
    project_id = workspace["project_id"]
    task_list = client.get(f"/projects/{project_id}/tasks", headers=headers)
    hidden_task = client.get(
        f"/tasks/{workspace['other_task_id']}/comments",
        headers=headers,
    )
    dashboard = client.get("/dashboard", headers=headers)
    assert task_list.status_code == 200
    assert [task["id"] for task in task_list.json()["items"]] == [str(workspace["task_id"])]
    assert hidden_task.status_code == 404
    assert dashboard.status_code == 200
    assert dashboard.json()["stats"]["tasks"] == 1
    with psycopg.connect(TEST_DATABASE_URL) as conn:
        conn.execute(
            "UPDATE tasks SET due_date = current_date - 1 WHERE id = %s",
            (workspace["task_id"],),
        )
        conn.commit()
    dashboard = client.get("/dashboard", headers=headers)
    assert dashboard.json()["stats"]["overdue_tasks"] == 1
    assert dashboard.json()["stats"]["completion_percent"] == 0
    assert sum(row["count"] for row in dashboard.json()["charts"]["tasks_by_status"]) == 1


def test_invalid_task_values_and_project_date_range_are_rejected(client, workspace):
    manager = access_token(client, workspace["accounts"]["project_manager"])
    headers = auth(manager)
    project_id = workspace["project_id"]
    invalid_task = client.post(
        f"/projects/{project_id}/tasks",
        headers=headers,
        json={"title": "Bad priority", "priority": "urgent"},
    )
    invalid_task_dates = client.post(
        f"/projects/{project_id}/tasks",
        headers=headers,
        json={"title": "Bad task dates", "start_date": "2026-12-31", "due_date": "2026-01-01"},
    )
    invalid_project = client.post(
        "/projects",
        headers=headers,
        json={
            "name": "Invalid dates",
            "start_date": "2026-12-31",
            "end_date": "2026-01-01",
        },
    )
    invalid_update = client.patch(
        f"/tasks/{workspace['task_id']}",
        headers=headers,
        json={"title": "   "},
    )
    assert invalid_task.status_code == 422
    assert invalid_task_dates.status_code == 422
    assert invalid_project.status_code == 422
    assert invalid_update.status_code == 422


def test_developer_cannot_assign_work_to_another_user(client, workspace):
    developer = access_token(client, workspace["accounts"]["developer"])
    response = client.patch(
        f"/tasks/{workspace['task_id']}",
        headers=auth(developer),
        json={"assignee_id": str(workspace["accounts"]["outsider"]["id"])},
    )
    assert response.status_code == 403
