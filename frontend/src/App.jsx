import React, { useEffect, useMemo, useState } from 'react';
import './App.css';
import TaskGraph from './components/TaskGraph';

const API_BASE = 'http://127.0.0.1:8000';

function parseRoute(pathname) {
  const parts = pathname.split('/').filter(Boolean);
  if (parts[0] === 'factory') return { page: 'factory', goalId: null };
  if (parts[0] === 'goals' && parts[1]) return { page: 'goalDetails', goalId: parts[1] };
  if (parts[0] === 'personas') return { page: 'personas', goalId: null };
  if (parts[0] === 'config') return { page: 'config', goalId: null };
  return { page: 'goals', goalId: null };
}

function statusClass(status) {
  if (status === 'completed') return 'status-progressing';
  if (status === 'in_progress') return 'status-running';
  if (status === 'paused-human-review') return 'status-timedout';
  return 'status-queued';
}

function stringifyCompact(value) {
  if (!value) return '';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value);
  } catch (_e) {
    return String(value);
  }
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
  const [configDraft, setConfigDraft] = useState(null);
  const [selectedNode, setSelectedNode] = useState(null);
  const [factoryProjects, setFactoryProjects] = useState([]);

  const selectedGoal = useMemo(() => goals.find((g) => g.goal_id === selectedGoalId) || null, [goals, selectedGoalId]);
  const liveLogs = useMemo(() => (selectedGoalId ? (eventStore[selectedGoalId] || []) : []), [eventStore, selectedGoalId]);

  const goTo = (nextPage, goalId = null) => {
    setPage(nextPage);
    setSelectedGoalId(goalId);
    if (nextPage === 'goalDetails' && goalId) window.history.replaceState({}, '', `/goals/${goalId}`);
    else if (nextPage === 'personas') window.history.replaceState({}, '', '/personas');
    else if (nextPage === 'factory') window.history.replaceState({}, '', '/factory');
    else if (nextPage === 'config') window.history.replaceState({}, '', '/config');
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

  const refreshConfig = async () => {
    const res = await fetch(`${API_BASE}/api/config`);
    if (!res.ok) return;
    setConfigDraft(await res.json());
  };

  const refreshFactoryProjects = async () => {
    const res = await fetch(`${API_BASE}/api/factory/projects`);
    if (!res.ok) return;
    const data = await res.json();
    setFactoryProjects(data.projects || []);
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
    refreshConfig();
    refreshFactoryProjects();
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
        await refreshGoals(search);
      } catch (_e) {
        // ignore malformed websocket message
      }
    };
    return () => ws.close();
  }, [selectedGoalId, activePersonaId, personaSearch, search]);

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

  const saveConfig = async () => {
    if (!configDraft) return;
    const res = await fetch(`${API_BASE}/api/config`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(configDraft)
    });
    if (!res.ok) return;
    setConfigDraft(await res.json());
  };

  const dagNodes = useMemo(() => {
    const tasks = goalDetail?.goal?.dag?.tasks || [];
    const events = goalDetail?.events || [];
    return tasks.map((t) => {
      const iterations = goalDetail?.node_iterations?.[t.task_id] || [];
      const latestIteration = iterations.length ? iterations[iterations.length - 1] : null;
      const latestEvent = [...events].reverse().find((e) => e.node_id === t.task_id);
      const evolutionHit = [...(goalDetail?.dag_evolution_log || [])].reverse().find((entry) => stringifyCompact(entry.reason).includes(t.task_id));
      const resultPaths = latestIteration?.result?.runtime_paths || {};
      return {
        id: t.task_id,
        data: {
          label: `${t.task_id}`,
          title: t.description || t.task_id,
          nodeType: t.title,
          agent: latestEvent?.payload?.active_role || latestEvent?.type || 'runtime',
          planSummary: `Plan: ${t.description}`,
          activitySummary: latestEvent?.payload?.summary || latestIteration?.validator?.reason || 'Awaiting execution',
          latestAction: latestIteration?.action?.payload?.command || latestIteration?.result?.status,
          changeReason: evolutionHit?.reason || null,
          status: latestIteration?.validator?.status || t.status,
          detail: {
            nodeId: t.task_id,
            objective: t.description,
            nodeType: t.title,
            currentActivity: latestEvent?.payload || latestIteration || null,
            subRoles: latestEvent?.payload?.active_roles || [latestEvent?.payload?.active_role].filter(Boolean),
            llmResponse: latestIteration?.action || null,
            backendOutput: latestIteration?.result || null,
            artifactRefs: resultPaths,
            whyExists: evolutionHit?.reason || 'Original plan node',
            changedReason: evolutionHit?.reason || null,
            validator: latestIteration?.validator || null
          }
        }
      };
    });
  }, [goalDetail]);

  const dagEdges = (goalDetail?.goal?.dag?.tasks || []).flatMap((t) => (t.depends_on || []).map((dep) => ({ source: dep, target: t.task_id })));

  return (
    <main className="app-shell">
      <header className="top-nav glossy-panel">
        <h1>AadVin Core Agent Runtime</h1>
        <nav className="nav-links" aria-label="Primary navigation">
          <button className="btn-secondary" onClick={() => goTo('goals')}>Home</button>
          <button className="btn-secondary" onClick={() => goTo('factory')}>Factory</button>
          <button className="btn-secondary" onClick={() => goTo('goals')}>Goals</button>
          <button className="btn-secondary" onClick={() => goTo('personas')}>Persona Management</button>
          <button className="btn-secondary" onClick={() => goTo('config')}>Configuration</button>
        </nav>
      </header>

      {page === 'factory' && (
        <section className="grid-layout with-header-offset">
          <section className="glossy-panel card">
            <h2>Factory Projects</h2>
            <p className="muted">Unified control-plane path for project and runtime session management.</p>
            <ul className="goal-list" style={{ marginTop: 10 }}>
              {factoryProjects.map((project) => (
                <li key={project.id}>
                  <div className="goal-item glossy-panel">
                    <div>
                      <strong>{project.name}</strong>
                      <p className="muted">{project.goal}</p>
                    </div>
                    <span className={`status-pill ${statusClass(project.status)}`}>{project.status}</span>
                    <span className="status-pill status-running">{project.permission_posture}</span>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </section>
      )}

      {page === 'goals' && (
        <section className="grid-layout with-header-offset">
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
                    <div>
                      <button className="btn-secondary" onClick={() => goTo('goalDetails', goal.goal_id)}>{goal.title}</button>
                      <p className="muted current-process">{goal.processing_summary || 'Awaiting execution.'}</p>
                    </div>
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
        <section className="detail-layout with-header-offset">
          <section className="glossy-panel card">
            <h2>/goals/:goalId</h2>
            {!selectedGoal ? <p className="muted">Select a goal.</p> : (
              <>
                <p><strong>{selectedGoal.title}</strong> — {selectedGoal.description}</p>
                <button className="btn" onClick={runGoal}>Run Goal</button>
                <h3>DAG</h3>
                <TaskGraph nodes={dagNodes} edges={dagEdges} onNodeClick={(node) => setSelectedNode(node.data?.detail || null)} />
                <h3>Node Introspection Feed</h3>
                <div className="event-log">
                  <pre>{JSON.stringify(goalDetail?.node_iterations || {}, null, 2)}</pre>
                </div>
                <h3>Checkpoint / Rollback</h3>
                <div className="event-log">
                  <pre>{JSON.stringify({ checkpoint: goalDetail?.goal?.checkpoint, rollbacks: goalDetail?.goal?.rollbacks || [] }, null, 2)}</pre>
                </div>
              </>
            )}
          </section>
          <section className="glossy-panel card">
            <h2>Node Detail</h2>
            {!selectedNode ? <p className="muted">Click a DAG node to inspect runtime details.</p> : (
              <div className="event-log tall">
                <p><strong>Node:</strong> {selectedNode.nodeId}</p>
                <p><strong>Purpose:</strong> {selectedNode.objective}</p>
                <p><strong>Type:</strong> {selectedNode.nodeType}</p>
                <p><strong>Current Activity:</strong> {stringifyCompact(selectedNode.currentActivity)}</p>
                <p><strong>Active Sub-roles:</strong> {stringifyCompact(selectedNode.subRoles)}</p>
                <p><strong>Latest LLM Response:</strong></p>
                <pre>{JSON.stringify(selectedNode.llmResponse, null, 2)}</pre>
                <p><strong>Latest Backend Output:</strong></p>
                <pre>{JSON.stringify(selectedNode.backendOutput, null, 2)}</pre>
                <p><strong>Related Artifacts/Paths:</strong></p>
                <pre>{JSON.stringify(selectedNode.artifactRefs, null, 2)}</pre>
                <p><strong>Why This Node Exists:</strong> {selectedNode.whyExists}</p>
                {selectedNode.changedReason ? <p><strong>Changes During Execution:</strong> {selectedNode.changedReason}</p> : null}
              </div>
            )}
            <h2>Runtime timeline</h2>
            <div className="event-log tall">
              {liveLogs.map((l, idx) => (
                <details key={`${idx}-${l.timestamp || ''}`}>
                  <summary>{l.type || 'event'} @ {l.timestamp || 'n/a'}</summary>
                  <pre>{JSON.stringify(l, null, 2)}</pre>
                </details>
              ))}
            </div>
            <h2>Human Task Panel</h2>
            <div className="event-log tall">
              <pre>{JSON.stringify(goalDetail?.goal?.human_tasks || [], null, 2)}</pre>
            </div>
            <h2>Artifact / Workspace Browser</h2>
            <div className="event-log tall">
              <pre>{JSON.stringify(goalDetail?.goal?.workspace_state || {}, null, 2)}</pre>
            </div>
          </section>
        </section>
      )}

      {page === 'personas' && (
        <section className="detail-layout with-header-offset">
          <section className="glossy-panel card">
            <h2>Persona Management</h2>
            <input placeholder="Search personas" value={personaSearch} onChange={(e) => setPersonaSearch(e.target.value)} />
            <ul className="goal-list" style={{ marginTop: 10 }}>
              {personas.map((persona) => (
                <li key={persona.agent_id}>
                  <div className="goal-item glossy-panel">
                    <button className="btn-secondary" onClick={() => loadPersona(persona.agent_id)}>{persona.display_name}</button>
                    <span className="status-pill status-running">v{persona.version}</span>
                    <span className="status-pill status-progressing">{persona.is_active ? 'active version' : 'historical'}</span>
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
                <p><strong>{activePersona.display_name}</strong> • {activePersona.agent_id} • v{activePersona.version}</p>
                <p className="muted">Status: {activePersona.status} • Tier: {activePersona.tier || 'n/a'} • Role: {activePersona.role_summary || 'n/a'}</p>
                <textarea className="editor" value={personaDraft} onChange={(e) => setPersonaDraft(e.target.value)} />
                <input placeholder="Change note" value={personaNote} onChange={(e) => setPersonaNote(e.target.value)} />
                <div className="action-row">
                  <button className="btn" onClick={savePersona}>Save New Version</button>
                </div>
                <h3>Version History / Rollback</h3>
                <div className="event-log">
                  {(activePersona.history || []).map((item) => (
                    <div key={`${item.version}-${item.created_at}`} className="activity-item">
                      <p>v{item.version} • {item.status} • {item.is_active ? 'active version' : 'historical'} • {item.change_note}</p>
                      <button onClick={() => rollbackPersona(item.version)}>Apply v{item.version}</button>
                    </div>
                  ))}
                </div>
              </>
            )}
          </section>
        </section>
      )}

      {page === 'config' && (
        <section className="grid-layout with-header-offset">
          <section className="glossy-panel card">
            <h2>Configuration</h2>
            {!configDraft ? <p className="muted">Loading configuration…</p> : (
              <div className="settings-grid">
                <label>Provider
                  <input value={configDraft.llm.provider_type} onChange={(e) => setConfigDraft((prev) => ({ ...prev, llm: { ...prev.llm, provider_type: e.target.value } }))} />
                </label>
                <label>Model
                  <input value={configDraft.llm.model_name} onChange={(e) => setConfigDraft((prev) => ({ ...prev, llm: { ...prev.llm, model_name: e.target.value } }))} />
                </label>
                <label>Endpoint URL
                  <input value={configDraft.llm.endpoint_url} onChange={(e) => setConfigDraft((prev) => ({ ...prev, llm: { ...prev.llm, endpoint_url: e.target.value } }))} />
                </label>
                <label>Timeout
                  <input type="number" value={configDraft.llm.timeout} onChange={(e) => setConfigDraft((prev) => ({ ...prev, llm: { ...prev.llm, timeout: Number(e.target.value) } }))} />
                </label>
                <label>Max retries per task
                  <input type="number" value={configDraft.execution.max_retries_per_task} onChange={(e) => setConfigDraft((prev) => ({ ...prev, execution: { ...prev.execution, max_retries_per_task: Number(e.target.value) } }))} />
                </label>
              </div>
            )}
            <div className="settings-actions">
              <button className="btn" onClick={saveConfig}>Save Configuration</button>
            </div>
          </section>
        </section>
      )}
    </main>
  );
}
