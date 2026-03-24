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

export default function App() {
  const [goals, setGoals] = useState([]);
  const [selectedGoalId, setSelectedGoalId] = useState(null);
  const [search, setSearch] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [logs, setLogs] = useState([]);

  const selectedGoal = useMemo(() => goals.find((g) => g.goal_id === selectedGoalId) || null, [goals, selectedGoalId]);

  const refreshGoals = async (q = '') => {
    const res = await fetch(`${API_BASE}/api/goals${q ? `?q=${encodeURIComponent(q)}` : ''}`);
    if (!res.ok) return;
    const data = await res.json();
    setGoals(data.goals || []);
    if (!selectedGoalId && data.goals?.length) setSelectedGoalId(data.goals[0].goal_id);
  };

  const loadGoal = async (goalId) => {
    const res = await fetch(`${API_BASE}/api/goals/${goalId}`);
    if (!res.ok) return null;
    return res.json();
  };

  useEffect(() => {
    refreshGoals();
    const ws = new WebSocket('ws://127.0.0.1:8000/ws/logs');
    ws.onmessage = async (event) => {
      try {
        const msg = JSON.parse(event.data);
        setLogs((prev) => [msg, ...prev].slice(0, 300));
        if (msg.goal_id) {
          await refreshGoals(search);
        }
      } catch (_e) {
        // ignore malformed message
      }
    };
    return () => ws.close();
  }, []);

  useEffect(() => {
    const t = setTimeout(() => refreshGoals(search), 250);
    return () => clearTimeout(t);
  }, [search]);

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
    await refreshGoals(search);
  };

  const deleteGoal = async (goalId) => {
    if (!window.confirm('Delete this goal permanently?')) return;
    const res = await fetch(`${API_BASE}/api/goals/${goalId}`, { method: 'DELETE' });
    if (!res.ok) return;
    if (selectedGoalId === goalId) setSelectedGoalId(null);
    await refreshGoals(search);
  };

  const [goalDetail, setGoalDetail] = useState(null);
  useEffect(() => {
    if (!selectedGoalId) return;
    loadGoal(selectedGoalId).then(setGoalDetail);
  }, [selectedGoalId, goals]);

  const dagNodes = (goalDetail?.dag?.tasks || []).map((t) => ({ id: t.task_id, label: `${t.task_id}: ${t.title}` }));
  const dagEdges = (goalDetail?.dag?.tasks || []).flatMap((t) => (t.depends_on || []).map((dep) => ({ source: dep, target: t.task_id })));

  return (
    <main className="app-shell">
      <section className="glossy-panel card">
        <h2>Create Goal</h2>
        <form className="goal-form" onSubmit={createGoal}>
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Goal title" />
          <textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Goal description" />
          <button className="btn" type="submit">Create</button>
        </form>
      </section>

      <section className="detail-layout">
        <div className="glossy-panel card">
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
        </div>

        <div className="glossy-panel card" style={{ maxWidth: 900 }}>
          <h2>Goal Detail</h2>
          {selectedGoal ? (
            <>
              <p><strong>{selectedGoal.title}</strong> — {selectedGoal.description}</p>
              <button className="btn" onClick={runGoal}>Run Goal</button>
              <h3>DAG</h3>
              <TaskGraph nodes={dagNodes} edges={dagEdges} />
              <h3>Human Tasks</h3>
              <div className="event-log" style={{ maxHeight: 120 }}>
                {(goalDetail?.human_tasks || []).length === 0 ? <p>No human tasks</p> : (goalDetail?.human_tasks || []).map((t) => <p key={t.id || `${t.node_id}-${t.reason}`}>{JSON.stringify(t)}</p>)}
              </div>
              <h3>Activity Timeline / Logs</h3>
              <div className="event-log tall">
                {logs.map((l, idx) => (
                  <details key={`${idx}-${l.timestamp || ''}`}>
                    <summary>{l.type || l.event || 'event'} @ {l.timestamp || 'n/a'}</summary>
                    <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(l, null, 2)}</pre>
                  </details>
                ))}
              </div>
            </>
          ) : <p className="muted">Select a goal.</p>}
        </div>
      </section>
    </main>
  );
}
