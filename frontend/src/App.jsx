import React, { useEffect, useMemo, useState } from 'react';
import './App.css';

const API_BASE = 'http://127.0.0.1:8000';

function parseRoute(pathname) {
  const parts = pathname.split('/').filter(Boolean);
  if (parts[0] !== 'factory') return { page: 'factory-home' };
  if (parts.length === 1) return { page: 'factory-home' };
  if (parts[1] === 'projects' && parts[2] && parts[3] === 'runs' && parts[4]) {
    return { page: 'run', projectId: parts[2], runId: parts[4] };
  }
  if (parts[1] === 'projects' && parts[2]) return { page: 'project', projectId: parts[2] };
  return { page: 'factory-home' };
}

export default function App() {
  const route = parseRoute(window.location.pathname);
  const [projects, setProjects] = useState([]);
  const [events, setEvents] = useState([]);
  const [name, setName] = useState('');
  const [goal, setGoal] = useState('');
  const [permissionPosture, setPermissionPosture] = useState('autonomous');

  const loadProjects = async () => {
    const res = await fetch(`${API_BASE}/api/factory/projects`);
    if (!res.ok) return;
    const data = await res.json();
    setProjects(data.projects || []);
  };

  const createProject = async (e) => {
    e.preventDefault();
    const res = await fetch(`${API_BASE}/api/factory/projects`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, goal, permission_posture: permissionPosture })
    });
    if (!res.ok) return;
    setName('');
    setGoal('');
    await loadProjects();
  };

  const createRun = async (projectId) => {
    const res = await fetch(`${API_BASE}/api/factory/projects/${projectId}/runs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ user_action: 'ui_run' })
    });
    if (!res.ok) return;
    const data = await res.json();
    window.history.replaceState({}, '', `/factory/projects/${projectId}/runs/${data.run_id}`);
    window.location.reload();
  };

  useEffect(() => { loadProjects(); }, []);

  useEffect(() => {
    const ws = new WebSocket('ws://127.0.0.1:8000/ws/factory/events');
    ws.onmessage = (msg) => {
      const parsed = JSON.parse(msg.data);
      if (parsed.type !== 'heartbeat') setEvents((prev) => [parsed, ...prev].slice(0, 100));
    };
    ws.onerror = () => {
      const es = new EventSource(`${API_BASE}/api/factory/events/stream`);
      es.onmessage = (msg) => {
        const parsed = JSON.parse(msg.data);
        setEvents((prev) => [parsed, ...prev].slice(0, 100));
      };
    };
    return () => ws.close();
  }, []);

  const runEvents = useMemo(() => {
    if (route.page !== 'run') return [];
    return events.filter((e) => e.run_id === route.runId);
  }, [events, route]);

  return (
    <main className="app-shell">
      <header className="top-nav glossy-panel">
        <h1>Factory Control Plane</h1>
      </header>

      <section className="grid-layout with-header-offset">
        <section className="glossy-panel card">
          <h2>Project Wizard</h2>
          <form className="goal-form" onSubmit={createProject}>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Project name" />
            <textarea value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Primary goal" />
            <select value={permissionPosture} onChange={(e) => setPermissionPosture(e.target.value)}>
              <option value="autonomous">Autonomous</option>
              <option value="balanced">Balanced</option>
              <option value="restricted">Restricted</option>
            </select>
            <button className="btn" type="submit">Create project</button>
          </form>
        </section>

        <section className="glossy-panel card">
          <h2>Projects</h2>
          <ul className="goal-list" style={{ marginTop: 10 }}>
            {projects.map((project) => (
              <li key={project.id} className="goal-item glossy-panel">
                <div>
                  <strong>{project.name}</strong>
                  <p className="muted">{project.goal}</p>
                  <p className="muted">Policy: {project.permission_posture}</p>
                </div>
                <button className="btn-secondary" onClick={() => createRun(project.id)}>Start Run</button>
              </li>
            ))}
          </ul>
        </section>

        <section className="glossy-panel card">
          <h2>Run Dashboard</h2>
          <div className="stats-grid">
            <div className="stat-card"><h3>Status</h3><p>{route.page === 'run' ? 'active' : 'idle'}</p></div>
            <div className="stat-card"><h3>Confidence</h3><p>{runEvents.length > 3 ? 'rising' : 'warming up'}</p></div>
            <div className="stat-card"><h3>Risk</h3><p>{runEvents.some((e) => e.severity === 'error') ? 'elevated' : 'stable'}</p></div>
            <div className="stat-card"><h3>Evidence</h3><p>{runEvents.filter((e) => e.event_type?.includes('runtime.command')).length} items</p></div>
          </div>
          <h3>Tool Action Stream</h3>
          <table className="events-table">
            <thead><tr><th>Type</th><th>Severity</th><th>Task</th></tr></thead>
            <tbody>
              {(route.page === 'run' ? runEvents : events).slice(0, 12).map((event) => (
                <tr key={event.event_id || `${event.event_type}-${event.timestamp}`}>
                  <td>{event.event_type}</td><td>{event.severity || 'info'}</td><td>{event.task_id || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </section>
    </main>
  );
}
