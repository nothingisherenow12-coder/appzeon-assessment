CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name varchar(100) NOT NULL CHECK (length(trim(name)) > 0),
    email varchar(320) NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    role varchar(20) NOT NULL DEFAULT 'developer'
        CHECK (role IN ('admin', 'project_manager', 'developer')),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE projects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name varchar(160) NOT NULL CHECK (length(trim(name)) > 0),
    description text NOT NULL DEFAULT '',
    manager_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    start_date date,
    end_date date,
    status varchar(20) NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'active', 'on_hold', 'completed')),
    archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (start_date IS NULL OR end_date IS NULL OR end_date >= start_date)
);

CREATE TABLE project_members (
    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    joined_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, user_id)
);

CREATE TABLE tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title varchar(200) NOT NULL CHECK (length(trim(title)) > 0),
    description text NOT NULL DEFAULT '',
    assignee_id uuid REFERENCES users(id) ON DELETE SET NULL,
    priority varchar(10) NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    status varchar(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'in_progress', 'in_review', 'completed')),
    start_date date,
    due_date date,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (start_date IS NULL OR due_date IS NULL OR due_date >= start_date)
);

CREATE TABLE comments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    author_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    body varchar(4000) NOT NULL CHECK (length(trim(body)) > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE activity (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    project_id uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    task_id uuid REFERENCES tasks(id) ON DELETE SET NULL,
    action varchar(300) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX projects_manager_created_idx ON projects (manager_id, created_at DESC);
CREATE INDEX project_members_user_idx ON project_members (user_id, project_id);
CREATE INDEX tasks_project_created_idx ON tasks (project_id, created_at DESC);
CREATE INDEX tasks_assignee_status_idx ON tasks (assignee_id, status);
CREATE INDEX tasks_due_date_idx ON tasks (due_date) WHERE status <> 'completed';
CREATE INDEX comments_task_created_idx ON comments (task_id, created_at);
CREATE INDEX activity_project_created_idx ON activity (project_id, created_at DESC);
