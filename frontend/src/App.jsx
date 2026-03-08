import React, { useEffect, useMemo, useState } from 'react';
import TaskGraph from './components/TaskGraph';
import HumanReviewModal from './components/HumanReviewModal';

const API_BASE = 'http://localhost:8000';

const defaultConfig = {
  provider_type: 'ollama',
  endpoint_url: 'http://localhost:11434',
  model_name: 'llama3.1:8b',
  api_key: '',
  timeout: 60,
  retry_count: 2,
  max_steps_per_goal: 50,
  max_retries_per_task: 3,
  max_backtracks_per_task: 3
};

export default function App() {
  const [goals, setGoals] = useState([]);
  const [selectedGoalId, setSelectedGoalId] = useState(null);
  const [events, setEvents] = useState([]);
  const [config, setConfig] = useState(defaultConfig);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [goalPrompt, setGoalPrompt] = useState('Break down this goal to a DAG and propose the next safe command.');
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [banner, setBanner] = useState('');

  const selectedGoal = useMemo(
    () => goals.find((goal) => goal.goal_id === selectedGoalId) ?? null,
    [goals, selectedGoalId]
  );

  const inProgressGoals = goals.filter((g) => g.status === 'in_progress');
  const completedGoals = goals.filter((g) => g.status === 'completed');

  const fetchGoals = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/goals`);
      if (!response.ok) throw new Error('Could not load goals');
      const payload = await response.json();
      setGoals(payload.goals || []);
      if (!selectedGoalId && payload.goals?.length) setSelectedGoalId(payload.goals[0].goal_id);
      setBanner('Connected to backend API');
    } catch {
      setBanner('Backend not reachable on :8000. Start backend to run real LLM activity.');
    }
  };

  const fetchEvents = async (goalId) => {
    if (!goalId) return;
    try {
      const response = await fetch(`${API_BASE}/api/goals/${goalId}/events`);
      if (!response.ok) throw new Error('Could not load events');
      const payload = await response.json();
      setEvents(payload.events || []);
    } catch {
      setEvents([]);
    }
  };

  useEffect(() => {
    fetchGoals();
  }, []);

  useEffect(() => {
    fetchEvents(selectedGoalId);
  }, [selectedGoalId]);

  useEffect(() => {
    const ws = new WebSocket('ws://localhost:8000/ws/logs');
    ws.onmessage = () => {
      fetchGoals();
      fetchEvents(selectedGoalId);
    };
    ws.onerror = () => {};
    return () => ws.close();
  }, [selectedGoalId]);

  const createGoal = async (event) => {
    event.preventDefault();
    if (!title.trim()) return;
    const response = await fetch(`${API_BASE}/api/goals`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: title.trim(), description: description.trim() })
    });
    if (!response.ok) {
      setBanner('Failed to create goal. Is backend running?');
      return;
    }
    const created = await response.json();
    setTitle('');
    setDescription('');
    await fetchGoals();
    setSelectedGoalId(created.goal_id);
    setBanner(`Goal created: ${created.goal_id}`);
  };

  const runGoal = async () => {
    if (!selectedGoalId) return;
    const response = await fetch(`${API_BASE}/api/goals/${selectedGoalId}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...config, goal_prompt: goalPrompt })
    });
    if (!response.ok) {
      const msg = await response.text();
      setBanner(`Run failed: ${msg}`);
      return;
    }
    setBanner('Goal execution request sent to backend/LLM.');
    await fetchGoals();
    await fetchEvents(selectedGoalId);
  };

  return (
    <main className="app-shell">
      <header className="hero glossy-panel">
        <div>
          <p className="eyebrow">AadVin Core Agent</p>
          <h1>Goals Control Center</h1>
          <p className="muted">Create goals, launch LLM execution, and inspect backend ⇄ LLM traffic in real time.</p>
        </div>
        <div className="hero-actions">
          <button className="icon-btn" onClick={() => setDrawerOpen(true)} title="Settings">
            ⚙
          </button>
          <button className="btn btn-secondary" onClick={() => setReviewOpen(true)}>
            Human Review
          </button>
        </div>
      </header>

      <p className="banner">{banner}</p>

      <section className="dashboard-grid">
        <aside className="glossy-panel card side-column">
          <h2>Create Goal</h2>
          <form className="goal-form" onSubmit={createGoal}>
            <input placeholder="Goal title" value={title} onChange={(event) => setTitle(event.target.value)} />
            <textarea rows={3} placeholder="Description" value={description} onChange={(event) => setDescription(event.target.value)} />
            <button className="btn" type="submit">Add goal</button>
          </form>

          <h3>In Progress</h3>
          {inProgressGoals.length === 0 ? <p className="empty-state">No goals in progress.</p> : (
            <ul className="goal-list">
              {inProgressGoals.map((goal) => (
                <li key={goal.goal_id}>
                  <button className="goal-item" onClick={() => setSelectedGoalId(goal.goal_id)}>
                    <span>{goal.title}</span>
                    <span className="link-text">Open dashboard</span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          <h3>Completed</h3>
          {completedGoals.length === 0 ? <p className="empty-state">No completed goals yet.</p> : (
            <ul className="goal-list">
              {completedGoals.map((goal) => (
                <li key={goal.goal_id}>
                  <button className="goal-item" onClick={() => setSelectedGoalId(goal.goal_id)}>
                    <span>{goal.title}</span>
                    <span className="link-text">Open dashboard</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="glossy-panel card main-column">
          {!selectedGoal ? (
            <p className="empty-state">No goals yet. Create one to start.</p>
          ) : (
            <>
              <div className="goal-header">
                <div>
                  <h2>{selectedGoal.title}</h2>
                  <p className="muted">{selectedGoal.description || 'No description.'}</p>
                </div>
                <span className={`status-pill ${selectedGoal.status === 'completed' ? 'status-completed' : 'status-running'}`}>
                  {selectedGoal.status}
                </span>
              </div>

              <div className="run-box">
                <label>
                  Goal prompt sent to LLM
                  <textarea rows={4} value={goalPrompt} onChange={(event) => setGoalPrompt(event.target.value)} />
                </label>
                <button className="btn" onClick={runGoal}>Run goal on backend</button>
              </div>

              <div className="split">
                <article>
                  <h3>Goal Dashboard (DAG)</h3>
                  <TaskGraph />
                </article>
                <article>
                  <h3>Activity Monitor (Backend ⇄ LLM)</h3>
                  <div className="event-log">
                    {events.length === 0 ? (
                      <p>No events yet.</p>
                    ) : (
                      events.map((entry) => (
                        <p key={entry.id}>
                          [{new Date(entry.timestamp).toLocaleTimeString()}] <strong>{entry.source}</strong> → <strong>{entry.target}</strong> | {entry.event_type}
                        </p>
                      ))
                    )}
                  </div>
                </article>
              </div>
            </>
          )}
        </section>
      </section>

      {drawerOpen && (
        <div className="drawer-backdrop" onClick={() => setDrawerOpen(false)}>
          <section className="drawer glossy-panel" onClick={(event) => event.stopPropagation()}>
            <h2>⚙ Runtime Settings</h2>
            <p className="muted">Provider + execution controls (including timeout).</p>
            <div className="settings-grid">
              <label>Provider<select value={config.provider_type} onChange={(e) => setConfig((s) => ({ ...s, provider_type: e.target.value }))}><option value="ollama">ollama</option><option value="openai_compatible">openai_compatible</option><option value="vllm">vllm</option></select></label>
              <label>Endpoint<input value={config.endpoint_url} onChange={(e) => setConfig((s) => ({ ...s, endpoint_url: e.target.value }))} /></label>
              <label>Model<input value={config.model_name} onChange={(e) => setConfig((s) => ({ ...s, model_name: e.target.value }))} /></label>
              <label>API key<input value={config.api_key} onChange={(e) => setConfig((s) => ({ ...s, api_key: e.target.value }))} /></label>
              <label>LLM timeout (sec)<input type="number" value={config.timeout} onChange={(e) => setConfig((s) => ({ ...s, timeout: Number(e.target.value) }))} /></label>
              <label>Retry count<input type="number" value={config.retry_count} onChange={(e) => setConfig((s) => ({ ...s, retry_count: Number(e.target.value) }))} /></label>
              <label>Max steps<input type="number" value={config.max_steps_per_goal} onChange={(e) => setConfig((s) => ({ ...s, max_steps_per_goal: Number(e.target.value) }))} /></label>
              <label>Max retries/task<input type="number" value={config.max_retries_per_task} onChange={(e) => setConfig((s) => ({ ...s, max_retries_per_task: Number(e.target.value) }))} /></label>
              <label>Max backtracks/task<input type="number" value={config.max_backtracks_per_task} onChange={(e) => setConfig((s) => ({ ...s, max_backtracks_per_task: Number(e.target.value) }))} /></label>
            </div>
            <p className="priv-note">To allow dependency installation and local command execution, start backend process with a user that has the required OS permissions.</p>
            <button className="btn" onClick={() => setDrawerOpen(false)}>Done</button>
          </section>
        </div>
      )}

      <HumanReviewModal open={reviewOpen} onClose={() => setReviewOpen(false)} />
    </main>
  );
}
