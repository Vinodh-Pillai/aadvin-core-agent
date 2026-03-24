import React, { useEffect, useMemo, useState } from 'react';
import './App.css';
import TaskGraph from './components/TaskGraph';

const API_BASE = 'http://127.0.0.1:8000';

function statusClass(status) {
  if (status === 'completed') return 'status-progressing';
  if (status === 'in_progress') return 'status-running';
  if (status === 'paused-human-review') return 'status-timedout';
  return 'status-queued';
}

function parseGoalIdFromPath(pathname) {
  const parts = pathname.split('/').filter(Boolean);
  if (parts[0] === 'goal' && parts[1]) return parts[1];
  return null;
}

export default function App() {
  const [goals, setGoals] = useState([]);
  const [selectedGoalId, setSelectedGoalId] = useState(parseGoalIdFromPath(window.location.pathname));
  const [search, setSearch] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [eventStore, setEventStore] = useState({});
  const [goalDetail, setGoalDetail] = useState(null);

  const selectedGoal = useMemo(() => goals.find((g) => g.goal_id === selectedGoalId) || null, [goals, selectedGoalId]);
  const liveLogs = useMemo(() => (selectedGoalId ? (eventStore[selectedGoalId] || []) : []), [eventStore, selectedGoalId]);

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

  useEffect(() => {
    refreshGoals();
    const ws = new WebSocket('ws://127.0.0.1:8000/ws/logs');
    ws.onmessage = async (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (!msg.goal_id) return;
        setEventStore((prev) => ({ ...prev, [msg.goal_id]: [msg, ...(prev[msg.goal_id] || [])].slice(0, 500) }));
        setGoals((prev) => prev.map((g) => (g.goal_id === msg.goal_id && msg.payload?.status ? { ...g, status: msg.payload.status } : g)));
        if (msg.goal_id === selectedGoalId) {
          await loadGoalDetails(selectedGoalId);
        }
      } catch (_e) {
        // ignore malformed message
      }
    };
    return () => ws.close();
  }, [selectedGoalId]);

  useEffect(() => {
    const t = setTimeout(() => refreshGoals(search), 250);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    if (!selectedGoalId) return;
    window.history.replaceState({}, '', `/goal/${selectedGoalId}`);
    loadGoalDetails(selectedGoalId);
  }, [selectedGoalId]);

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
    setSelectedGoalId(created.goal_id);
  };

  const runGoal = async () => {
    if (!selectedGoal) return;
    await fetch(`${API_BASE}/api/goals/${selectedGoal.goal_id}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ goal_prompt: `${selectedGoal.title}\n${selectedGoal.description}` })
    });
  };

  const resolveHumanTask = async (task, resolution) => {
    if (!selectedGoalId) return;
    await fetch(`${API_BASE}/api/goals/${selectedGoalId}/human-tasks/${task.id}/resolve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(resolution)
    });
    await loadGoalDetails(selectedGoalId);
  };

  const deleteGoal = async (goalId) => {
    if (!window.confirm('Delete this goal permanently?')) return;
    const res = await fetch(`${API_BASE}/api/goals/${goalId}`, { method: 'DELETE' });
    if (!res.ok) return;
    if (selectedGoalId === goalId) {
      setSelectedGoalId(null);
      setGoalDetail(null);
      window.history.replaceState({}, '', '/');
    }
    await refreshGoals(search);
  };

  const dagNodes = (goalDetail?.goal?.dag?.tasks || []).map((t) => ({ id: t.task_id, label: `${t.task_id}: ${t.title}` }));
  const dagEdges = (goalDetail?.goal?.dag?.tasks || []).flatMap((t) => (t.depends_on || []).map((dep) => ({ source: dep, target: t.task_id })));

  return (
    <main className="app-shell">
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
                <div className="goal-item glossy-panel" style={{ padding: 10 }}>
                  <button className="btn-secondary" onClick={() => setSelectedGoalId(goal.goal_id)}>{goal.title}</button>
                  <span className={`status-pill ${statusClass(goal.status)}`}>{goal.status}</span>
                  <button onClick={() => deleteGoal(goal.goal_id)}>Delete</button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      </section>

      <section className="detail-layout">
        <section className="glossy-panel card">
          <h2>Goal Details /goal/:id</h2>
          {selectedGoal ? (
            <>
              <p><strong>{selectedGoal.title}</strong> — {selectedGoal.description}</p>
              <button className="btn" onClick={runGoal}>Run Goal</button>
              <h3>DAG visualization</h3>
              <TaskGraph nodes={dagNodes} edges={dagEdges} />

              <h3>Node detail / iterations</h3>
              <div className="event-log">
                <pre>{JSON.stringify(goalDetail?.node_iterations || {}, null, 2)}</pre>
              </div>

              <h3>Human task panel</h3>
              <div className="event-log">
                {(goalDetail?.goal?.human_tasks || []).length === 0 ? <p>No human tasks</p> : (goalDetail?.goal?.human_tasks || []).map((task) => (
                  <details key={task.id || `${task.node_id}-${task.reason}`}>
                    <summary>{task.type || 'FIX_COMMAND'} • {task.reason} • {task.status}</summary>
                    <pre>{JSON.stringify(task, null, 2)}</pre>
                    <div className="action-row">
                      <button onClick={() => resolveHumanTask(task, { type: 'FIX_COMMAND', command: prompt('Command override') || '' })}>Submit command</button>
                      <button onClick={() => resolveHumanTask(task, { type: 'APPROVE_PLAN', approve: true })}>Approve plan</button>
                      <button onClick={() => resolveHumanTask(task, { type: 'PROVIDE_INPUT', input_value: prompt('Missing input') || '' })}>Provide input</button>
                    </div>
                  </details>
                ))}
              </div>
            </>
          ) : <p className="muted">Select a goal.</p>}
        </section>

        <section className="glossy-panel card">
          <h2>Activity Timeline / Logs</h2>
          <h3>Realtime event stream</h3>
          <div className="event-log tall">
            {liveLogs.map((l, idx) => (
              <details key={`${idx}-${l.timestamp || ''}`}>
                <summary>{l.type || 'event'} @ {l.timestamp || 'n/a'}</summary>
                <pre>{JSON.stringify(l, null, 2)}</pre>
              </details>
            ))}
          </div>
          <h3>LLM request / response logs</h3>
          <div className="event-log">
            <pre>{JSON.stringify(goalDetail?.llm_logs || [], null, 2)}</pre>
          </div>
          <h3>Git commit timeline</h3>
          <div className="event-log">
            <pre>{JSON.stringify({ planning: goalDetail?.planning_git_timeline || [], code: goalDetail?.code_git_timeline || [] }, null, 2)}</pre>
          </div>
        </section>
      </section>
    </main>
  );
}
