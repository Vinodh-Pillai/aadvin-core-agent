import React from 'react';
import { useState } from 'react';
import TaskGraph from './components/TaskGraph';
import HumanReviewModal from './components/HumanReviewModal';

const initialSettings = {
  provider: 'ollama',
  endpoint: 'http://localhost:11434',
  model: 'llama3.1:8b',
  approvalMode: 'auto',
  maxSteps: 80,
  maxRetries: 3,
  maxBacktracks: 2
};

function createGoal(title, description) {
  const id = `goal-${Math.random().toString(36).slice(2, 8)}`;
  const now = new Date().toLocaleTimeString();
  return {
    id,
    title,
    description,
    status: 'queued',
    createdAt: now,
    events: [`[${now}] Goal created`, `[${now}] Waiting for DAG generation`]
  };
}

export default function App() {
  const [openReview, setOpenReview] = useState(false);
  const [settings, setSettings] = useState(initialSettings);
  const [goals, setGoals] = useState([]);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [selectedGoalId, setSelectedGoalId] = useState(null);

  const selectedGoal = useMemo(
    () => goals.find((goal) => goal.id === selectedGoalId) ?? null,
    [goals, selectedGoalId]
  );

  const handleCreateGoal = (event) => {
    event.preventDefault();
    if (!title.trim()) return;

    const goal = createGoal(title.trim(), description.trim());
    setGoals((previous) => [goal, ...previous]);
    setSelectedGoalId(goal.id);
    setTitle('');
    setDescription('');

    setTimeout(() => {
      setGoals((previous) =>
        previous.map((item) =>
          item.id === goal.id
            ? {
                ...item,
                status: 'running',
                events: [...item.events, `[${new Date().toLocaleTimeString()}] DAG generated`, `[${new Date().toLocaleTimeString()}] Task 1 started`]
              }
            : item
        )
      );
    }, 900);

    setTimeout(() => {
      setGoals((previous) =>
        previous.map((item) =>
          item.id === goal.id
            ? {
                ...item,
                status: 'progressing',
                events: [...item.events, `[${new Date().toLocaleTimeString()}] Command proposed: python -m pip install fastapi`]
              }
            : item
        )
      );
    }, 1800);
  };

  const statusTone = (status) => {
    if (status === 'queued') return 'status-queued';
    if (status === 'running') return 'status-running';
    return 'status-progressing';
  };

  return (
    <main className="app-shell">
      <header className="hero glossy-panel">
        <div>
          <p className="eyebrow">AadVin Core Agent</p>
          <h1>Autonomous Runtime Dashboard</h1>
          <p className="muted">Create goals, configure execution, and track live agent behavior.</p>
        </div>
        <div className="hero-actions">
          <button className="btn btn-secondary" onClick={() => setOpenReview(true)}>
            Open Human Review
          </button>
          <button className="btn">Create goal below</button>
        </div>
      </header>

      <section className="grid-layout">
        <article className="glossy-panel card">
          <h2>Goal Starter</h2>
          <p className="muted">Define an outcome and optional context for the planner.</p>
          <form className="goal-form" onSubmit={handleCreateGoal}>
            <label>
              Goal title
              <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Example: Build API skeleton and run tests" />
            </label>
            <label>
              Goal details
              <textarea
                rows={4}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                placeholder="Optional context, constraints, and acceptance criteria"
              />
            </label>
            <button className="btn" type="submit">
              Create Goal
            </button>
          </form>
        </article>

        <article className="glossy-panel card">
          <h2>Settings & Configuration</h2>
          <p className="muted">Provider and guardrail controls for execution.</p>
          <div className="settings-grid">
            <label>
              Provider
              <select value={settings.provider} onChange={(event) => setSettings((s) => ({ ...s, provider: event.target.value }))}>
                <option value="ollama">Ollama</option>
                <option value="openai-compatible">OpenAI-compatible</option>
                <option value="vllm">vLLM / LM Studio</option>
              </select>
            </label>
            <label>
              Endpoint
              <input value={settings.endpoint} onChange={(event) => setSettings((s) => ({ ...s, endpoint: event.target.value }))} />
            </label>
            <label>
              Model
              <input value={settings.model} onChange={(event) => setSettings((s) => ({ ...s, model: event.target.value }))} />
            </label>
            <label>
              Approval mode
              <select value={settings.approvalMode} onChange={(event) => setSettings((s) => ({ ...s, approvalMode: event.target.value }))}>
                <option value="auto">auto</option>
                <option value="confirm">confirm</option>
                <option value="safe-only">safe-only</option>
              </select>
            </label>
          </div>
          <div className="inline-stats">
            <span>Max steps: {settings.maxSteps}</span>
            <span>Retries/task: {settings.maxRetries}</span>
            <span>Backtracks/task: {settings.maxBacktracks}</span>
          </div>
        </article>
      </section>

      <section className="grid-layout">
        <article className="glossy-panel card">
          <h2>Goals</h2>
          {goals.length === 0 ? (
            <p className="empty-state">No goals yet. Create your first goal to begin execution.</p>
          ) : (
            <ul className="goal-list">
              {goals.map((goal) => (
                <li key={goal.id}>
                  <button className={`goal-item ${selectedGoalId === goal.id ? 'active' : ''}`} onClick={() => setSelectedGoalId(goal.id)}>
                    <div>
                      <strong>{goal.title}</strong>
                      <p>{goal.description || 'No extra details provided.'}</p>
                    </div>
                    <span className={`status-pill ${statusTone(goal.status)}`}>{goal.status}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </article>

        <article className="glossy-panel card">
          <h2>Real-time Execution</h2>
          {!selectedGoal ? (
            <p className="empty-state">Select a goal to see live execution events.</p>
          ) : (
            <>
              <div className="inline-stats">
                <span>Goal ID: {selectedGoal.id}</span>
                <span>Status: {selectedGoal.status}</span>
              </div>
              <div className="event-log">
                {selectedGoal.events.map((entry, index) => (
                  <p key={`${selectedGoal.id}-${index}`}>{entry}</p>
                ))}
              </div>
              <h3>Task DAG Snapshot</h3>
              <TaskGraph />
            </>
          )}
        </article>
      </section>

      <HumanReviewModal open={openReview} onClose={() => setOpenReview(false)} />
    </main>
  );
}
