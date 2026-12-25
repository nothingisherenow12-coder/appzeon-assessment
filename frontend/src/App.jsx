"use client";

import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { api, jsonBody } from "./api.js";

const STATUSES = ["pending", "in_progress", "in_review", "completed"];
const STATUS_LABELS = {
  pending: "Pending", in_progress: "In progress", in_review: "In review", completed: "Completed",
};
const STATUS_COLORS = ["#9aa8bb", "#5488ff", "#ffb84d", "#38b98a"];
const ROLE_LABELS = { admin: "Admin", project_manager: "Project manager", developer: "Developer" };
const errorText = (error) => error?.message || "Something went wrong. Please try again.";

function AuthScreen({ onLogin }) {
  const [registering, setRegistering] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (registering) {
        await api("/auth/register", { method: "POST", body: jsonBody(form) });
      }
      await onLogin(form.email, form.password);
    } catch (problem) {
      setError(errorText(problem));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <form className="auth-card" onSubmit={submit}>
        <div className="brand-mark">O</div>
        <p className="eyebrow">ORBIT WORKSPACE</p>
        <h1>{registering ? "Create your account" : "Welcome back"}</h1>
        <p className="muted">Plan projects, coordinate teams, and ship work together.</p>
        {registering && <label>Name<input required maxLength="100" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>}
        <label>Email<input type="email" required autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
        <label>Password<span className="password-field"><input type={showPassword ? "text" : "password"} required minLength="8" maxLength="128" autoComplete={registering ? "new-password" : "current-password"} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /><button className="password-toggle" type="button" aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} title={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((visible) => !visible)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" />{!showPassword && <path d="m4 4 16 16" />}</svg></button></span></label>
        {error && <p className="error-message" role="alert">{error}</p>}
        <button className="primary full" disabled={busy}>{busy ? "Please wait…" : registering ? "Register" : "Sign in"}</button>
        <button className="text-button" type="button" onClick={() => { setError(""); setRegistering(!registering); }}>
          {registering ? "Already registered? Sign in" : "New here? Create an account"}
        </button>
        {registering && <small className="muted">New accounts receive the developer role. An administrator can update roles.</small>}
      </form>
    </main>
  );
}

function App() {
  const [token, setToken] = useState("");
  const [tokenLoaded, setTokenLoaded] = useState(false);
  const [user, setUser] = useState(null);
  const [dashboard, setDashboard] = useState(null);
  const [projects, setProjects] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [project, setProject] = useState(null);
  const [team, setTeam] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [activity, setActivity] = useState([]);
  const [directory, setDirectory] = useState([]);
  const [users, setUsers] = useState([]);
  const [comments, setComments] = useState([]);
  const [selectedTask, setSelectedTask] = useState(null);
  const [tab, setTab] = useState("overview");
  const [search, setSearch] = useState("");
  const [projectSearch, setProjectSearch] = useState("");
  const [projectPage, setProjectPage] = useState(1);
  const [projectPageInfo, setProjectPageInfo] = useState({ page: 1, limit: 20, total: 0 });
  const [userSearch, setUserSearch] = useState("");
  const [userPage, setUserPage] = useState(1);
  const [userPageInfo, setUserPageInfo] = useState({ page: 1, limit: 20, total: 0 });
  const [taskPage, setTaskPage] = useState(1);
  const [taskPageInfo, setTaskPageInfo] = useState({ page: 1, limit: 20, total: 0 });
  const [statusFilter, setStatusFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const [newTask, setNewTask] = useState({ title: "", description: "", assignee_id: "", priority: "medium", start_date: "", due_date: "" });
  const [commentBody, setCommentBody] = useState("");
  const [memberId, setMemberId] = useState("");
  const [editingTaskId, setEditingTaskId] = useState("");
  const [taskForm, setTaskForm] = useState({ title: "", description: "", assignee_id: "", priority: "medium", start_date: "", due_date: "" });
  const [taskOriginal, setTaskOriginal] = useState(null);
  const [editingProject, setEditingProject] = useState(false);
  const [projectForm, setProjectForm] = useState({ name: "", description: "", manager_id: "", start_date: "", end_date: "", status: "planned" });
  const [profileName, setProfileName] = useState("");

  const refresh = useCallback(() => setVersion((value) => value + 1), []);
  const call = useCallback((path, options = {}) => api(path, { ...options, token }), [token]);
  const selectedProject = useMemo(() => projects.find((item) => item.id === selectedId), [projects, selectedId]);
  const isManager = user?.role === "admin" || user?.role === "project_manager";

  useEffect(() => {
    if (user) setProfileName(user.name);
  }, [user?.name]);

  useEffect(() => {
    setToken(window.localStorage.getItem("orbit-token") || "");
    setTokenLoaded(true);
  }, []);

  const login = async (email, password) => {
    const result = await api("/auth/login", { method: "POST", body: jsonBody({ email, password }) });
    localStorage.setItem("orbit-token", result.access_token);
    setToken(result.access_token);
  };

  function signOut() {
    localStorage.removeItem("orbit-token");
    setToken("");
    setUser(null);
    setDashboard(null);
    setSelectedId("");
    setError("");
  }

  useEffect(() => {
    if (!token) return;
    let active = true;
    setBusy(true);
    setError("");
    Promise.all([
      call("/auth/me"),
      call("/dashboard"),
      call(`/projects?${new URLSearchParams({ page: String(projectPage), limit: "20", search: projectSearch })}`),
    ]).then(async ([me, stats, projectPageResult]) => {
      if (!active) return;
      setUser(me);
      setDashboard(stats);
      setProjects(projectPageResult.items);
      setProjectPageInfo(projectPageResult);
      if (selectedId && !projectPageResult.items.some((item) => item.id === selectedId)) setSelectedId("");
      if (me.role === "admin") {
        const directoryRows = await call("/team-directory");
        if (active) {
          setDirectory(directoryRows);
        }
      } else if (me.role === "project_manager") {
        const directoryRows = await call("/team-directory");
        if (active) setDirectory(directoryRows);
      }
    }).catch((problem) => {
      if (active) {
        setError(errorText(problem));
        if (/token|authentication/i.test(errorText(problem))) signOut();
      }
    }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [token, version, projectPage, projectSearch, call]);

  useEffect(() => {
    if (!token || !selectedId) {
      setProject(null); setTeam([]); setTasks([]); setActivity([]);
      return;
    }
    let active = true;
    const query = new URLSearchParams({ limit: "20", page: String(taskPage), search, sort_by: sortBy, sort_order: "desc" });
    if (statusFilter) query.set("status", statusFilter);
    if (priorityFilter) query.set("priority", priorityFilter);
    Promise.all([
      call(`/projects/${selectedId}`),
      call(`/projects/${selectedId}/team`),
      call(`/projects/${selectedId}/tasks?${query}`),
      call(`/projects/${selectedId}/activity?limit=20`),
    ]).then(([projectRow, teamRows, taskPage, activityPage]) => {
      if (!active) return;
      setProject(projectRow);
      setTeam(teamRows);
      setTasks(taskPage.items);
      setTaskPageInfo(taskPage);
      setActivity(activityPage.items);
    }).catch((problem) => { if (active) setError(errorText(problem)); });
    return () => { active = false; };
  }, [token, selectedId, search, statusFilter, priorityFilter, sortBy, taskPage, version, call]);

  useEffect(() => {
    if (!token || user?.role !== "admin") return;
    call(`/users?${new URLSearchParams({ page: String(userPage), limit: "20", search: userSearch })}`)
      .then((result) => {
        setUsers(result.items);
        setUserPageInfo(result);
      })
      .catch((problem) => setError(errorText(problem)));
  }, [token, user?.role, version, userPage, userSearch, call]);

  async function perform(action) {
    setError("");
    try { await action(); refresh(); }
    catch (problem) { setError(errorText(problem)); }
  }

  async function createProject(event) {
    event.preventDefault();
    const payload = {
      ...projectForm,
      manager_id: user.role === "admin" ? (projectForm.manager_id || null) : null,
      start_date: projectForm.start_date || null,
      end_date: projectForm.end_date || null,
    };
    await perform(async () => {
      setProjectPage(1);
      const created = await call("/projects", { method: "POST", body: jsonBody(payload) });
      setSelectedId(created.id);
      setTab("projects");
      setProjectForm({ name: "", description: "", manager_id: "", start_date: "", end_date: "", status: "planned" });
    });
  }

  async function updateProjectField(field, value) {
    await perform(() => call(`/projects/${selectedId}`, { method: "PATCH", body: jsonBody({ [field]: value }) }));
  }

  function beginProjectEdit() {
    setProjectForm({
      name: project.name,
      description: project.description || "",
      manager_id: project.manager_id,
      start_date: project.start_date || "",
      end_date: project.end_date || "",
      status: project.status,
    });
    setEditingProject(true);
  }

  async function saveProject(event) {
    event.preventDefault();
    const changes = {
      name: projectForm.name,
      description: projectForm.description,
      start_date: projectForm.start_date || null,
      end_date: projectForm.end_date || null,
    };
    if (user.role === "admin") changes.manager_id = projectForm.manager_id;
    await perform(async () => {
      await call(`/projects/${selectedId}`, { method: "PATCH", body: jsonBody(changes) });
      setEditingProject(false);
    });
  }

  async function deleteProject() {
    if (!window.confirm("Permanently delete this project and its tasks, comments, and activity?")) return;
    await perform(async () => {
      await call(`/projects/${selectedId}`, { method: "DELETE" });
      setSelectedId("");
    });
  }

  async function createTask(event) {
    event.preventDefault();
    await perform(async () => {
      setTaskPage(1);
      await call(`/projects/${selectedId}/tasks`, {
        method: "POST",
        body: jsonBody({ ...newTask, assignee_id: newTask.assignee_id || null, start_date: newTask.start_date || null, due_date: newTask.due_date || null }),
      });
      setNewTask({ title: "", description: "", assignee_id: "", priority: "medium", start_date: "", due_date: "" });
    });
  }

  async function updateTaskStatus(task, nextStatus) {
    await perform(() => call(`/tasks/${task.id}`, { method: "PATCH", body: jsonBody({ status: nextStatus }) }));
  }

  function beginTaskEdit(task) {
    setEditingTaskId(task.id);
    const form = {
      title: task.title,
      description: task.description || "",
      assignee_id: task.assignee_id || "",
      priority: task.priority,
      start_date: task.start_date || "",
      due_date: task.due_date || "",
    };
    setTaskForm(form);
    setTaskOriginal(form);
  }

  async function saveTaskEdit(event) {
    event.preventDefault();
    setError("");
    const changes = {};
    for (const field of ["title", "description", "assignee_id", "priority", "start_date", "due_date"]) {
      if (taskForm[field] !== taskOriginal?.[field]) changes[field] = taskForm[field];
    }
    if (!Object.keys(changes).length) {
      setEditingTaskId("");
      return;
    }
    if ("assignee_id" in changes) changes.assignee_id = changes.assignee_id || null;
    if ("start_date" in changes) changes.start_date = changes.start_date || null;
    if ("due_date" in changes) changes.due_date = changes.due_date || null;
    try {
      await call(`/tasks/${editingTaskId}`, {
        method: "PATCH",
        body: jsonBody(changes),
      });
      setEditingTaskId("");
      setTaskOriginal(null);
      refresh();
    } catch (problem) {
      setError(errorText(problem));
    }
  }

  async function assignTask(task, assigneeId) {
    await perform(() => call(`/tasks/${task.id}`, { method: "PATCH", body: jsonBody({ assignee_id: assigneeId || null }) }));
  }

  async function openComments(task) {
    setSelectedTask(task);
    setComments([]);
    setCommentBody("");
    setError("");
    try { setComments(await call(`/tasks/${task.id}/comments`)); }
    catch (problem) { setError(errorText(problem)); }
  }

  async function addComment(event) {
    event.preventDefault();
    if (!selectedTask) return;
    await perform(async () => {
      await call(`/tasks/${selectedTask.id}/comments`, { method: "POST", body: jsonBody({ body: commentBody }) });
      setCommentBody("");
      setComments(await call(`/tasks/${selectedTask.id}/comments`));
    });
  }

  async function saveProfile(event) {
    event.preventDefault();
    setError("");
    try {
      const updated = await call("/auth/me", { method: "PATCH", body: jsonBody({ name: profileName }) });
      setUser(updated);
      refresh();
    } catch (problem) {
      setError(errorText(problem));
    }
  }

  if (!tokenLoaded) return <main className="center-state"><span className="spinner" /> Loading workspace…</main>;
  if (!token) return <AuthScreen onLogin={login} />;
  if (busy && !user) return <main className="center-state"><span className="spinner" /> Loading workspace…</main>;
  if (!user) return <main className="center-state"><p className="error-message">{error || "Unable to load your account."}</p><button className="primary" onClick={signOut}>Return to sign in</button></main>;

  const statusChart = (dashboard?.charts.tasks_by_status || []).map((row) => ({ ...row, label: STATUS_LABELS[row.status] || row.status }));

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); setTab("overview"); }}>◈ <span>orbit</span></a>
        <p className="side-label">WORKSPACE</p>
        <button className={`nav-item ${tab === "overview" ? "selected" : ""}`} onClick={() => setTab("overview")}>▦ <span>Overview</span></button>
        <button className={`nav-item ${tab === "projects" ? "selected" : ""}`} onClick={() => setTab("projects")}>◇ <span>Projects</span><b>{projectPageInfo.total}</b></button>
        {user.role === "admin" && <button className={`nav-item ${tab === "users" ? "selected" : ""}`} onClick={() => setTab("users")}>♙ <span>People</span></button>}
        <button className={`nav-item ${tab === "profile" ? "selected" : ""}`} title="Profile" onClick={() => setTab("profile")}>◎ <span>Profile</span></button>
        <div className="sidebar-bottom">
          <div className="avatar">{user.name?.slice(0, 1).toUpperCase()}</div>
          <div className="account-name"><strong>{user.name}</strong><small>{ROLE_LABELS[user.role]}</small></div>
          <button className="icon-button" title="Sign out" onClick={signOut}>↗</button>
        </div>
      </aside>
      <main className="main-content">
        <header className="topbar">
          <div><p className="eyebrow">YOUR WORKSPACE</p><h1>{tab === "overview" ? "Overview" : tab === "users" ? "People" : tab === "profile" ? "Profile" : selectedProject?.name || "Projects"}</h1></div>
          <div className="topbar-actions"><span className="role-pill">{ROLE_LABELS[user.role]}</span><button className="outline" onClick={refresh}>Refresh</button></div>
        </header>
        {error && <div className="alert" role="alert"><span>{error}</span><button aria-label="Dismiss error" onClick={() => setError("")}>×</button></div>}

        {tab === "overview" && <section className="content-grid">
          <div className="welcome-card"><div><p className="eyebrow">GOOD TO SEE YOU</p><h2>{user.name}</h2><p>Here’s what’s happening across your {user.role === "developer" ? "team projects" : "workspace"}.</p></div><div className="welcome-glyph">◈</div></div>
          <div className="stat-grid">
            {[["Projects", dashboard?.stats.projects], ["Tasks", dashboard?.stats.tasks], ["Open tasks", dashboard?.stats.open_tasks], ["Completed", dashboard?.stats.completed_tasks], ["Team members", dashboard?.stats.users]].map(([label, value]) => <article className="stat-card" key={label}><span>{label}</span><strong>{value ?? "—"}</strong><small>Based on your access</small></article>)}
          </div>
          <div className="stat-grid">
            <article className="stat-card"><span>Overdue tasks</span><strong>{dashboard?.stats.overdue_tasks ?? "—"}</strong><small>Not completed by the due date</small></article>
            <article className="stat-card"><span>Completion</span><strong>{dashboard?.stats.completion_percent ?? 0}%</strong><small>Completed tasks in your scope</small></article>
          </div>
          <div className="chart-grid">
            <article className="panel chart-panel"><div className="panel-heading"><div><h3>Tasks by status</h3><p className="muted">Current work distribution</p></div></div>
              {statusChart.length ? <ResponsiveContainer width="100%" height={230}><PieChart><Pie data={statusChart} dataKey="count" nameKey="label" innerRadius={55} outerRadius={83} paddingAngle={4}>{statusChart.map((entry, index) => <Cell key={entry.status} fill={STATUS_COLORS[index % STATUS_COLORS.length]} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer> : <EmptyState text="No task data yet" />}
              <div className="legend">{statusChart.map((entry, index) => <span key={entry.status}><i style={{ background: STATUS_COLORS[index % STATUS_COLORS.length] }} />{entry.label} <b>{entry.count}</b></span>)}</div>
            </article>
            <article className="panel chart-panel"><div className="panel-heading"><div><h3>Tasks created</h3><p className="muted">Last six months</p></div></div>
              {(dashboard?.charts.tasks_by_month || []).length ? <ResponsiveContainer width="100%" height={260}><BarChart data={dashboard.charts.tasks_by_month} margin={{ top: 10, right: 12, left: -20, bottom: 0 }}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="month" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="count" name="Tasks" fill="#5488ff" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer> : <EmptyState text="No tasks created in this period" />}
            </article>
          </div>
          <article className="panel"><div className="panel-heading"><div><h3>Recent projects</h3><p className="muted">Projects you can access</p></div><button className="text-button" onClick={() => setTab("projects")}>View all →</button></div>
            {projects.length ? <div className="project-preview">{projects.slice(0, 4).map((item) => <button key={item.id} className="preview-row" onClick={() => { setSelectedId(item.id); setTab("projects"); }}><span className="project-icon">◇</span><span className="preview-name"><strong>{item.name}</strong><small>{item.task_count} tasks · {item.team_size} members</small></span><StatusBadge value={item.status} /></button>)}</div> : <EmptyState text="No projects yet. Create one to get started." />}</article>
        </section>}

        {tab === "projects" && <section className="content-grid project-page">
          {isManager && <details className="panel create-project" open={!projects.length}><summary><strong>＋ Create a project</strong><span>Set up a project and its timeline</span></summary>
            <form className="form-grid" onSubmit={createProject}>
              <label>Project name<input required minLength="1" maxLength="160" value={projectForm.name} onChange={(e) => setProjectForm({ ...projectForm, name: e.target.value })} /></label>
              <label>Status<select value={projectForm.status} onChange={(e) => setProjectForm({ ...projectForm, status: e.target.value })}><option value="planned">Planned</option><option value="active">Active</option><option value="on_hold">On hold</option><option value="completed">Completed</option></select></label>
              <label>Start date<input type="date" value={projectForm.start_date} onChange={(e) => setProjectForm({ ...projectForm, start_date: e.target.value })} /></label>
              <label>End date<input type="date" value={projectForm.end_date} onChange={(e) => setProjectForm({ ...projectForm, end_date: e.target.value })} /></label>
              {user.role === "admin" && <label>Project manager<select required value={projectForm.manager_id} onChange={(e) => setProjectForm({ ...projectForm, manager_id: e.target.value })}><option value="">Select a project manager</option>{directory.filter((person) => person.role === "project_manager").map((person) => <option value={person.id} key={person.id}>{person.name}</option>)}</select></label>}
              <label className="span-two">Description<textarea maxLength="4000" rows="2" value={projectForm.description} onChange={(e) => setProjectForm({ ...projectForm, description: e.target.value })} /></label>
              <div className="span-two form-actions"><button className="primary">Create project</button></div>
            </form>
          </details>}
          <div className="project-columns">
            <article className="panel project-list-panel"><div className="panel-heading"><div><h3>Projects</h3><p className="muted">{projectPageInfo.total} projects available to you</p></div></div>
              <input className="project-search" aria-label="Search projects" placeholder="Search projects…" value={projectSearch} onChange={(e) => { setProjectSearch(e.target.value); setProjectPage(1); }} />
              {projects.length ? projects.map((item) => <button className={`project-list-row ${selectedId === item.id ? "active-row" : ""}`} key={item.id} onClick={() => { setSelectedId(item.id); setTaskPage(1); setSelectedTask(null); }}>
                <span className="project-icon">◇</span><span className="preview-name"><strong>{item.name}</strong><small>{item.task_count} tasks · {item.team_size} members</small></span><StatusBadge value={item.status} />
              </button>) : <EmptyState text="No projects match your search." />}
              <div className="pagination-controls">
                <span>{projectPageInfo.total} projects · page {projectPage} of {Math.max(1, Math.ceil(projectPageInfo.total / projectPageInfo.limit))}</span>
                <div><button className="outline" disabled={projectPage <= 1} onClick={() => setProjectPage((page) => page - 1)}>Previous</button><button className="outline" disabled={projectPage >= Math.max(1, Math.ceil(projectPageInfo.total / projectPageInfo.limit))} onClick={() => setProjectPage((page) => page + 1)}>Next</button></div>
              </div>
            </article>
            <div className="project-detail">
              {!selectedProject ? <article className="panel detail-empty"><div className="empty-icon">◇</div><h3>Select a project</h3><p>Choose a project to see its team, tasks, and activity.</p></article> : project && <>
                <article className="panel project-summary">
                  <div className="project-title"><div><p className="eyebrow">PROJECT DETAILS</p><h2>{project.name}</h2></div><StatusBadge value={project.status} /></div>
                  <p>{project.description || "No description provided."}</p>
                  <div className="project-meta"><span>Manager: <b>{projects.find((item) => item.id === project.id)?.manager_name || "Project manager"}</b></span><span>Start: <b>{project.start_date || "Not set"}</b></span><span>End: <b>{project.end_date || "Not set"}</b></span></div>
                  {isManager && (editingProject ? <form className="form-grid project-edit-form" onSubmit={saveProject}>
                    <label>Project name<input required maxLength="160" value={projectForm.name} onChange={(e) => setProjectForm({ ...projectForm, name: e.target.value })} /></label>
                    <label>Start date<input type="date" value={projectForm.start_date} onChange={(e) => setProjectForm({ ...projectForm, start_date: e.target.value })} /></label>
                    <label>End date<input type="date" value={projectForm.end_date} onChange={(e) => setProjectForm({ ...projectForm, end_date: e.target.value })} /></label>
                    {user.role === "admin" && <label>Project manager<select required value={projectForm.manager_id} onChange={(e) => setProjectForm({ ...projectForm, manager_id: e.target.value })}>{directory.filter((person) => person.role === "project_manager").map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}</select></label>}
                    <label className="span-two">Description<textarea maxLength="4000" rows="2" value={projectForm.description} onChange={(e) => setProjectForm({ ...projectForm, description: e.target.value })} /></label>
                    <div className="span-two form-actions"><button className="primary">Save changes</button><button type="button" className="outline" onClick={() => setEditingProject(false)}>Cancel</button></div>
                  </form> : <div className="inline-controls"><label>Project status<select value={project.status} onChange={(e) => updateProjectField("status", e.target.value)}><option value="planned">Planned</option><option value="active">Active</option><option value="on_hold">On hold</option><option value="completed">Completed</option></select></label><button className="outline" onClick={beginProjectEdit}>Edit details</button><button className="danger-outline" onClick={deleteProject}>Delete project</button></div>)}
                </article>
                <article className="panel"><div className="panel-heading"><div><h3>Team</h3><p className="muted">{team.length} active members</p></div></div>
                  <div className="member-list">{team.map((member) => <div className="member-row" key={member.id}><span className="avatar small-avatar">{member.name.slice(0, 1).toUpperCase()}</span><span className="preview-name"><strong>{member.name}</strong><small>{ROLE_LABELS[member.role]}</small></span>{isManager && member.id !== project.manager_id && <button className="text-button red-text" onClick={() => perform(() => call(`/projects/${project.id}/team/${member.id}`, { method: "DELETE" }))}>Remove</button>}</div>)}</div>
                  {isManager && <form className="add-member" onSubmit={(event) => { event.preventDefault(); perform(async () => { await call(`/projects/${project.id}/team`, { method: "POST", body: jsonBody({ user_id: memberId }) }); setMemberId(""); }); }}><select required value={memberId} onChange={(e) => setMemberId(e.target.value)}><option value="">Add an active team member…</option>{directory.filter((person) => !team.some((member) => member.id === person.id)).map((person) => <option key={person.id} value={person.id}>{person.name} · {ROLE_LABELS[person.role]}</option>)}</select><button className="outline" disabled={!memberId}>Add</button></form>}
                </article>
                {isManager && <article className="panel"><div className="panel-heading"><div><h3>New task</h3><p className="muted">Assign work to a project team member</p></div></div>
                  <form className="form-grid" onSubmit={createTask}>
                    <label>Title<input required maxLength="200" value={newTask.title} onChange={(e) => setNewTask({ ...newTask, title: e.target.value })} /></label>
                    <label>Assignee<select value={newTask.assignee_id} onChange={(e) => setNewTask({ ...newTask, assignee_id: e.target.value })}><option value="">Unassigned</option>{team.map((member) => <option key={member.id} value={member.id}>{member.name}</option>)}</select></label>
                    <label>Priority<select value={newTask.priority} onChange={(e) => setNewTask({ ...newTask, priority: e.target.value })}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="critical">Critical</option></select></label>
                    <label>Start date<input type="date" value={newTask.start_date} onChange={(e) => setNewTask({ ...newTask, start_date: e.target.value })} /></label>
                    <label>Due date<input type="date" value={newTask.due_date} onChange={(e) => setNewTask({ ...newTask, due_date: e.target.value })} /></label>
                    <label className="span-two">Description<textarea maxLength="8000" rows="2" value={newTask.description} onChange={(e) => setNewTask({ ...newTask, description: e.target.value })} /></label>
                    <div className="span-two form-actions"><button className="primary">Create task</button></div>
                  </form>
                </article>}
                <article className="panel tasks-panel"><div className="panel-heading"><div><h3>Tasks</h3><p className="muted">{taskPageInfo.total} matching tasks</p></div></div>
                  <div className="filters"><input aria-label="Search tasks" placeholder="Search tasks…" value={search} onChange={(e) => { setSearch(e.target.value); setTaskPage(1); }} /><select aria-label="Filter by status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setTaskPage(1); }}><option value="">All statuses</option>{STATUSES.map((value) => <option key={value} value={value}>{STATUS_LABELS[value]}</option>)}</select><select aria-label="Filter by priority" value={priorityFilter} onChange={(e) => { setPriorityFilter(e.target.value); setTaskPage(1); }}><option value="">All priorities</option>{["low", "medium", "high", "critical"].map((value) => <option key={value}>{value}</option>)}</select><select aria-label="Sort tasks" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setTaskPage(1); }}><option value="created_at">Newest</option><option value="updated_at">Recently updated</option><option value="due_date">Due date</option><option value="priority">Priority</option><option value="title">Title</option><option value="status">Status</option></select></div>
                  {tasks.length ? <div className="table-scroll"><table><thead><tr><th>Task</th><th>Assignee</th><th>Priority</th><th>Start</th><th>Due</th><th>Status</th><th /></tr></thead><tbody>{tasks.map((task) => <Fragment key={task.id}><tr>
                    <td><button className="task-link" aria-label={`Open details for ${task.title}`} onClick={() => openComments(task)}>{task.title}</button><small className="task-desc">{task.description || "No description"}</small></td>
                    <td>{isManager ? <select aria-label={`Assignee for ${task.title}`} value={task.assignee_id || ""} onChange={(e) => assignTask(task, e.target.value)}><option value="">Unassigned</option>{team.map((member) => <option key={member.id} value={member.id}>{member.name}</option>)}</select> : task.assignee_name || "Unassigned"}</td>
                    <td><span className={`priority priority-${task.priority}`}>{task.priority}</span></td>
                    <td>{task.start_date || "—"}</td>
                    <td><span className={task.is_overdue ? "overdue" : ""}>{task.due_date || "—"}{task.is_overdue ? " · overdue" : ""}</span></td>
                    <td><select aria-label={`Status for ${task.title}`} disabled={!isManager && task.status === "completed"} value={task.status} onChange={(e) => updateTaskStatus(task, e.target.value)}>{STATUSES.filter((value) => isManager || value !== "completed" || value === task.status).map((value) => <option key={value} value={value}>{STATUS_LABELS[value]}</option>)}</select></td>
                    <td><button className="text-button" onClick={() => openComments(task)}>Details</button>{isManager && <><button className="text-button" onClick={() => beginTaskEdit(task)}>Edit</button><button className="text-button red-text" onClick={() => perform(() => call(`/tasks/${task.id}`, { method: "DELETE" }))}>Delete</button></>}</td>
                  </tr>{editingTaskId === task.id && <tr className="task-editor-row"><td colSpan="7"><form className="task-edit-form" onSubmit={saveTaskEdit}>
                    <label>Title<input required maxLength="200" value={taskForm.title} onChange={(e) => setTaskForm({ ...taskForm, title: e.target.value })} /></label>
                    <label>Assignee<select value={taskForm.assignee_id} onChange={(e) => setTaskForm({ ...taskForm, assignee_id: e.target.value })}><option value="">Unassigned</option>{task.assignee_id && !team.some((member) => member.id === task.assignee_id) && <option value={task.assignee_id}>{task.assignee_name || "Previous assignee"}</option>}{team.map((member) => <option key={member.id} value={member.id}>{member.name}</option>)}</select></label>
                    <label>Priority<select value={taskForm.priority} onChange={(e) => setTaskForm({ ...taskForm, priority: e.target.value })}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="critical">Critical</option></select></label>
                    <label>Start date<input type="date" value={taskForm.start_date} onChange={(e) => setTaskForm({ ...taskForm, start_date: e.target.value })} /></label>
                    <label>Due date<input type="date" value={taskForm.due_date} onChange={(e) => setTaskForm({ ...taskForm, due_date: e.target.value })} /></label>
                    <label className="span-two">Description<textarea maxLength="8000" rows="3" value={taskForm.description} onChange={(e) => setTaskForm({ ...taskForm, description: e.target.value })} /></label>
                    <div className="span-two form-actions"><button className="primary">Save task</button><button type="button" className="outline" onClick={() => setEditingTaskId("")}>Cancel</button></div>
                  </form></td></tr>}</Fragment>)}</tbody></table></div> : <EmptyState text="No tasks match these filters." />}
                  <div className="pagination-controls">
                    <span>{taskPageInfo.total} tasks · page {taskPage} of {Math.max(1, Math.ceil(taskPageInfo.total / taskPageInfo.limit))}</span>
                    <div><button className="outline" disabled={taskPage <= 1} onClick={() => setTaskPage((page) => page - 1)}>Previous</button><button className="outline" disabled={taskPage >= Math.max(1, Math.ceil(taskPageInfo.total / taskPageInfo.limit))} onClick={() => setTaskPage((page) => page + 1)}>Next</button></div>
                  </div>
                </article>
                <article className="panel"><div className="panel-heading"><div><h3>Recent activity</h3><p className="muted">Project updates by your team</p></div></div>
                  {activity.length ? <div className="activity-list">{activity.map((item) => <div className="activity-row" key={item.id}><span className="activity-dot" /><div><p><b>{item.actor_name}</b> {item.action}</p><small>{new Date(item.created_at).toLocaleString()}</small></div></div>)}</div> : <EmptyState text="No activity recorded yet." />}
                </article>
              </>}
            </div>
          </div>
        </section>}

        {tab === "users" && user.role === "admin" && <section className="panel people-panel"><div className="panel-heading"><div><h3>Workspace people</h3><p className="muted">Change roles or deactivate accounts. New registrants are developers.</p></div></div>
          <div className="people-tools"><input aria-label="Search people" placeholder="Search name or email…" value={userSearch} onChange={(e) => { setUserSearch(e.target.value); setUserPage(1); }} /></div>
          {users.length ? <div className="table-scroll"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Access</th></tr></thead><tbody>{users.map((person) => <tr key={person.id}><td>{person.name}{person.id === user.id && <small className="muted"> · you</small>}</td><td>{person.email}</td><td><select value={person.role} disabled={person.id === user.id} onChange={(e) => perform(() => call(`/users/${person.id}`, { method: "PATCH", body: jsonBody({ role: e.target.value }) }))}>{Object.entries(ROLE_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></td><td><button className={person.active ? "text-button red-text" : "text-button"} disabled={person.id === user.id} onClick={() => perform(() => call(`/users/${person.id}`, { method: "PATCH", body: jsonBody({ active: !person.active }) }))}>{person.active ? "Deactivate" : "Reactivate"}</button></td></tr>)}</tbody></table></div> : <EmptyState text="No user accounts found." />}
          <div className="pagination-controls"><span>{userPageInfo.total} people · page {userPage} of {Math.max(1, Math.ceil(userPageInfo.total / userPageInfo.limit))}</span><div><button className="outline" disabled={userPage <= 1} onClick={() => setUserPage((page) => page - 1)}>Previous</button><button className="outline" disabled={userPage >= Math.max(1, Math.ceil(userPageInfo.total / userPageInfo.limit))} onClick={() => setUserPage((page) => page + 1)}>Next</button></div></div>
        </section>}

        {tab === "profile" && <section className="panel profile-panel">
          <div className="profile-heading"><div className="avatar profile-avatar">{user.name?.slice(0, 1).toUpperCase()}</div><div><p className="eyebrow">ACCOUNT PROFILE</p><h2>{user.name}</h2><span className="role-pill">{ROLE_LABELS[user.role]}</span></div></div>
          <form className="profile-form" onSubmit={saveProfile}>
            <label>Display name<input required minLength="1" maxLength="100" value={profileName} onChange={(event) => setProfileName(event.target.value)} /></label>
            <label>Email<input value={user.email} readOnly /></label>
            <label>Workspace role<input value={ROLE_LABELS[user.role]} readOnly /></label>
            <div className="form-actions"><button className="primary">Save profile</button></div>
          </form>
          <p className="muted profile-note">Your email and workspace role are managed by your administrator.</p>
          <button className="outline profile-signout" type="button" onClick={signOut}>Sign out</button>
        </section>}

        {selectedTask && <div className="dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelectedTask(null); }}>
          <section className="panel task-dialog" role="dialog" aria-modal="true" aria-labelledby="task-dialog-title">
            <div className="panel-heading"><div><p className="eyebrow">TASK DETAILS</p><h2 id="task-dialog-title">{selectedTask.title}</h2></div><button className="icon-button" aria-label="Close task details" onClick={() => setSelectedTask(null)}>×</button></div>
            <p className="task-dialog-description">{selectedTask.description || "No description provided."}</p>
            <div className="task-dialog-meta"><div><span>Project</span><b>{project?.name || "Project"}</b></div><div><span>Assignee</span><b>{selectedTask.assignee_name || "Unassigned"}</b></div><div><span>Priority</span><b className={`priority priority-${selectedTask.priority}`}>{selectedTask.priority}</b></div><div><span>Status</span><StatusBadge value={selectedTask.status} /></div><div><span>Start date</span><b>{selectedTask.start_date || "Not set"}</b></div><div><span>Due date</span><b className={selectedTask.is_overdue ? "overdue" : ""}>{selectedTask.due_date || "Not set"}{selectedTask.is_overdue ? " · overdue" : ""}</b></div><div><span>Created</span><b>{new Date(selectedTask.created_at).toLocaleDateString()}</b></div><div><span>Last updated</span><b>{new Date(selectedTask.updated_at).toLocaleDateString()}</b></div></div>
            <div className="comments-box"><div className="panel-heading"><div><h3>Comments</h3><p className="muted">Visible to project members</p></div></div>{comments.length ? comments.map((comment) => <div className="comment-row" key={comment.id}><b>{comment.author_name || user.name}</b><small>{new Date(comment.created_at).toLocaleString()}</small><p>{comment.body}</p></div>) : <p className="muted">No comments yet.</p>}<form className="add-member" onSubmit={addComment}><input required maxLength="4000" placeholder="Write a comment…" value={commentBody} onChange={(event) => setCommentBody(event.target.value)} /><button className="primary">Post</button></form></div>
          </section>
        </div>}
      </main>
    </div>
  );
}

function StatusBadge({ value }) {
  return <span className={`status-badge status-${value}`}>{(STATUS_LABELS[value] || value || "planned").replaceAll("_", " ")}</span>;
}

function EmptyState({ text }) {
  return <div className="empty-state"><span>◇</span><p>{text}</p></div>;
}

export default App;
