import React, { useEffect, useMemo, useState } from 'react';
import './App.css';
import TaskGraph from './components/TaskGraph';

const API_BASE = 'http://127.0.0.1:8000';

function parseRoute(pathname) {
  const parts = pathname.split('/').filter(Boolean);
  if (parts[0] === 'goals' && parts[1]) return { page: 'goalDetails', goalId: parts[1] };
  if (parts[0] === 'personas') return { page: 'personas', goalId: null };
  return { page: 'goals', goalId: null };
}

function statusClass(status) {
  if (status === 'completed') return 'status-progressing';
  if (status === 'in_progress') return 'status-running';
  if (status === 'paused-human-review') return 'status-timedout';
  return 'status-queued';
}

export default function App() {
  const route = parseRoute(window.location.pathname);
  const [page, setPage] = useState(route.page);
  const [selectedGoalId, setSelectedGoalId] = useState(route.goalId);
  const [goals, setGoals] = useState([]);
  const [goalDetail, setGoalDetail] = useState(null);
  const [search, setSearch] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [eventStore, setEventStore] = useState({});
  const [personas, setPersonas] = useState([]);
  const [personaSearch, setPersonaSearch] = useState('');
  const [activePersonaId, setActivePersonaId] = useState(null);
  const [activePersona, setActivePersona] = useState(null);
  const [personaDraft, setPersonaDraft] = useState('');
  const [personaNote, setPersonaNote] = useState('');

  const selectedGoal = useMemo(() => goals.find((g) => g.goal_id === selectedGoalId) || null, [goals, selectedGoalId]);
  const liveLogs = useMemo(() => (selectedGoalId ? (eventStore[selectedGoalId] || []) : []), [eventStore, selectedGoalId]);

  const goTo = (nextPage, goalId = null) => {
    setPage(nextPage);
    setSelectedGoalId(goalId);
    if (nextPage === 'goalDetails' && goalId) window.history.replaceState({}, '', `/goals/${goalId}`);
    else if (nextPage === 'personas') window.history.replaceState({}, '', '/personas');
    else window.history.replaceState({}, '', '/');
  };

  const refreshGoals = async (q = '') => {
    const res = await fetch(`${API_BASE}/api/goals${q ? `?q=${encodeURIComponent(q)}` : ''}`);
    if (!res.ok) return;
    const data = await res.json();
    setGoals(data.goals || []);
  };

  const loadGoalDetails = async (goalId) => {
    const res = await fetch(`${API_BASE}/api/goals/${goalId}/details`);
    if (!res.ok) return;
    setGoalDetail(await res.json());
  };

  const refreshPersonas = async (q = '') => {
    const res = await fetch(`${API_BASE}/api/personas${q ? `?q=${encodeURIComponent(q)}` : ''}`);
    if (!res.ok) return;
    const data = await res.json();
    setPersonas(data.personas || []);
  };

  const loadPersona = async (agentId) => {
    const res = await fetch(`${API_BASE}/api/personas/${agentId}`);
    if (!res.ok) return;
    const data = await res.json();
    setActivePersonaId(agentId);
    setActivePersona(data.persona);
    setPersonaDraft(JSON.stringify(data.persona, null, 2));
  };

  useEffect(() => {
    refreshGoals();
    refreshPersonas();
    if (route.goalId) loadGoalDetails(route.goalId);
  }, []);

  useEffect(() => {
    const ws = new WebSocket('ws://127.0.0.1:8000/ws/logs');
    ws.onmessage = async (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === 'PERSONA_UPDATED') {
          await refreshPersonas(personaSearch);
          if (activePersonaId) await loadPersona(activePersonaId);
        }
        if (!msg.goal_id) return;
        setEventStore((prev) => ({ ...prev, [msg.goal_id]: [msg, ...(prev[msg.goal_id] || [])].slice(0, 500) }));
        if (msg.goal_id === selectedGoalId) await loadGoalDetails(selectedGoalId);
        setGoals((prev) => prev.map((g) => (g.goal_id === msg.goal_id && msg.payload?.status ? { ...g, status: msg.payload.status } : g)));
      } catch (_e) {
        // ignore malformed websocket message
      }
    };
    return () => ws.close();
  }, [selectedGoalId, activePersonaId, personaSearch]);

  useEffect(() => {
    const t = setTimeout(() => refreshGoals(search), 250);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    const t = setTimeout(() => refreshPersonas(personaSearch), 250);
    return () => clearTimeout(t);
  }, [personaSearch]);

  const createGoal = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    const res = await fetch(`${API_BASE}/api/goals`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: title.trim(), description })
    });
    if (!res.ok) return;
    const created = await res.json();
    setTitle('');
    setDescription('');
    await refreshGoals(search);
    goTo('goalDetails', created.goal_id);
    await loadGoalDetails(created.goal_id);
  };

  const deleteGoal = async (goalId) => {
    if (!window.confirm('Delete this goal permanently?')) return;
    const res = await fetch(`${API_BASE}/api/goals/${goalId}`, { method: 'DELETE' });
    if (!res.ok) return;
    await refreshGoals(search);
    if (selectedGoalId === goalId) {
      setGoalDetail(null);
      goTo('goals');
    }
  };

  const runGoal = async () => {
    if (!selectedGoal) return;
    await fetch(`${API_BASE}/api/goals/${selectedGoal.goal_id}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ goal_prompt: `${selectedGoal.title}\n${selectedGoal.description}` })
    });
  };

  const savePersona = async () => {
    if (!activePersonaId) return;
    let parsed;
    try {
      parsed = JSON.parse(personaDraft);
    } catch (_e) {
      alert('Persona JSON is invalid.');
      return;
    }
    const res = await fetch(`${API_BASE}/api/personas/${activePersonaId}/versions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ payload: parsed, change_note: personaNote || 'UI update', actor: 'persona_ui' })
    });
    if (!res.ok) {
      alert('Save failed. Check required persona fields and authority routing constraints.');
      return;
    }
    setPersonaNote('');
    await loadPersona(activePersonaId);
    await refreshPersonas(personaSearch);
  };

  const rollbackPersona = async (version) => {
    if (!activePersonaId) return;
    const res = await fetch(`${API_BASE}/api/personas/${activePersonaId}/rollback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version, actor: 'persona_ui' })
    });
    if (!res.ok) return;
    await loadPersona(activePersonaId);
    await refreshPersonas(personaSearch);
  };

  const dagNodes = (goalDetail?.goal?.dag?.tasks || []).map((t) => ({ id: t.task_id, label: `${t.task_id}: ${t.title}` }));
  const dagEdges = (goalDetail?.goal?.dag?.tasks || []).flatMap((t) => (t.depends_on || []).map((dep) => ({ source: dep, target: t.task_id })));

  return (
    <main className="app-shell">
      <header className="top-nav glossy-panel">
        <h1>AadVin Core Agent Runtime</h1>
        <nav className="nav-links">
          <button className="btn-secondary" onClick={() => goTo('goals')}>Goals</button>
          <button className="btn-secondary" onClick={() => goTo('personas')}>Persona Management</button>
        </nav>
      </header>

      {page === 'goals' && (
        <section className="grid-layout">
          <section className="glossy-panel card">
            <h2>Create Goal</h2>
            <form className="goal-form" onSubmit={createGoal}>
              <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Goal title" />
              <textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Goal description" />
              <button className="btn" type="submit">Create</button>
            </form>
          </section>
          <section className="glossy-panel card">
            <h2>Goals</h2>
            <input placeholder="Search goals" value={search} onChange={(e) => setSearch(e.target.value)} />
            <ul className="goal-list" style={{ marginTop: 10 }}>
              {goals.map((goal) => (
                <li key={goal.goal_id}>
                  <div className="goal-item glossy-panel">
                    <button className="btn-secondary" onClick={() => goTo('goalDetails', goal.goal_id)}>{goal.title}</button>
                    <span className={`status-pill ${statusClass(goal.status)}`}>{goal.status}</span>
                    <button onClick={() => deleteGoal(goal.goal_id)}>Delete</button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </section>
      )}

      {page === 'goalDetails' && (
        <section className="detail-layout">
          <section className="glossy-panel card">
            <h2>/goals/:goalId</h2>
            {!selectedGoal ? <p className="muted">Select a goal.</p> : (
              <>
                <p><strong>{selectedGoal.title}</strong> — {selectedGoal.description}</p>
                <button className="btn" onClick={runGoal}>Run Goal</button>
                <h3>DAG</h3>
                <TaskGraph nodes={dagNodes} edges={dagEdges} />
                <h3>Node Introspection Feed</h3>
                <div className="event-log">
                  <pre>{JSON.stringify(goalDetail?.node_iterations || {}, null, 2)}</pre>
                </div>
              </>
            )}
          </section>
          <section className="glossy-panel card">
            <h2>Runtime timeline</h2>
            <div className="event-log tall">
              {liveLogs.map((l, idx) => (
                <details key={`${idx}-${l.timestamp || ''}`}>
                  <summary>{l.type || 'event'} @ {l.timestamp || 'n/a'}</summary>
                  <pre>{JSON.stringify(l, null, 2)}</pre>
                </details>
              ))}
            </div>
          </section>
        </section>
      )}

      {page === 'personas' && (
        <section className="detail-layout">
          <section className="glossy-panel card">
            <h2>Persona Management</h2>
            <input placeholder="Search personas" value={personaSearch} onChange={(e) => setPersonaSearch(e.target.value)} />
            <ul className="goal-list" style={{ marginTop: 10 }}>
              {personas.map((persona) => (
                <li key={persona.agent_id}>
                  <div className="goal-item glossy-panel">
                    <button className="btn-secondary" onClick={() => loadPersona(persona.agent_id)}>{persona.display_name}</button>
                    <span className="status-pill status-running">v{persona.version}</span>
                    <span className="muted">{persona.status}</span>
                  </div>
                </li>
              ))}
            </ul>
          </section>
          <section className="glossy-panel card">
            <h2>Persona Detail / Editor</h2>
            {!activePersona ? <p className="muted">Select a persona to inspect version history and edit fields.</p> : (
              <>
                <p><strong>{activePersona.display_name}</strong> • {activePersona.agent_id}</p>
                <textarea className="editor" value={personaDraft} onChange={(e) => setPersonaDraft(e.target.value)} />
                <input placeholder="Change note" value={personaNote} onChange={(e) => setPersonaNote(e.target.value)} />
                <div className="action-row">
                  <button className="btn" onClick={savePersona}>Save New Version</button>
                </div>
                <h3>Version History / Rollback</h3>
                <div className="event-log">
                  {(activePersona.history || []).map((item) => (
                    <div key={`${item.version}-${item.created_at}`} className="activity-item">
                      <p>v{item.version} • {item.status} • {item.is_active ? 'active' : 'inactive'} • {item.change_note}</p>
                      <button onClick={() => rollbackPersona(item.version)}>Rollback to v{item.version}</button>
                    </div>
                  ))}
                </div>
              </>
            )}
          </section>
        </section>
      )}
    </main>
  );
}
