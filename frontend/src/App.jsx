import React, { useMemo, useState } from 'react';
import TaskGraph from './components/TaskGraph';
import HumanReviewModal from './components/HumanReviewModal';

const initialSettings = {
  apiBaseUrl: 'http://127.0.0.1:8000',
  provider: 'ollama',
  endpoint: 'http://localhost:11434',
  model: 'llama3.1:8b',
  approvalMode: 'auto',
  maxSteps: 80,
  maxRetries: 3,
  maxBacktracks: 2,
  llmTimeoutMs: 300000
};

const navItems = [
  { key: 'home', label: 'Home' },
  { key: 'activity', label: 'Activity Monitor' }
];

function nowStamp() {
  return new Date().toLocaleTimeString();
}

function createGoal(title, description) {
  const id = `goal-${Math.random().toString(36).slice(2, 8)}`;
  const stamp = nowStamp();
  return {
    id,
    backendId: null,
    title,
    description,
    status: 'queued',
    createdAt: stamp,
    nodes: [],
    edges: [],
    events: [`[${stamp}] Goal created`, `[${stamp}] Waiting for planner and LLM response`]
  };
}

function createActivityEntry(type, direction, message, payload) {
  return {
    id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
    timestamp: nowStamp(),
    type,
    direction,
    message,
    payload
  };
}

function buildMockPlan(goal) {
  const words = goal.title.split(' ').filter(Boolean);
  const tasks = [
    `Analyze goal: ${words.slice(0, 4).join(' ') || 'No title'}`,
    `Generate execution strategy for ${goal.title}`,
    `Execute and validate deliverables`
  ];

  const nodes = [
    { id: `goal-${goal.id}`, label: goal.title },
    ...tasks.map((task, index) => ({ id: `${goal.id}-task-${index + 1}`, label: task }))
  ];

  const edges = tasks.map((_, index) => ({
    source: index === 0 ? `goal-${goal.id}` : `${goal.id}-task-${index}`,
    target: `${goal.id}-task-${index + 1}`
  }));

  return {
    tasks,
    nodes,
    edges,
    command: `python backend/main.py --goal \"${goal.title}\"`
  };
}

function createActivityEntry(goalId, type, direction, message, payload) {
  return {
    id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
    goalId,
    timestamp: nowStamp(),
    type,
    direction,
    message,
    payload
  };
}

function buildMockPlan(goal) {
  const humanNodeId = `${goal.id}-human-review`;
  const task1 = `Analyze requirement: ${goal.title}`;
  const task2 = `Use description context: ${goal.description || 'No details provided'}`;
  const task3 = 'Execute and validate deliverables';

  return {
    tasks: [task1, task2, task3],
    nodes: [
      { id: `goal-${goal.id}`, label: goal.title },
      { id: `${goal.id}-task-1`, label: task1 },
      { id: `${goal.id}-task-2`, label: task2 },
      {
        id: humanNodeId,
        label: 'Human Review (Paused)',
        style: { background: '#3f1d1d', color: '#fff', border: '1px solid #f87171' },
        meta: {
          kind: 'human-review',
          explanation: 'LLM requested human validation before final command execution.'
        }
      },
      { id: `${goal.id}-task-3`, label: task3 }
    ],
    edges: [
      { source: `goal-${goal.id}`, target: `${goal.id}-task-1` },
      { source: `${goal.id}-task-1`, target: `${goal.id}-task-2` },
      { source: `${goal.id}-task-2`, target: humanNodeId },
      { source: humanNodeId, target: `${goal.id}-task-3` }
    ],
    humanNodeId,
    command: `python backend/main.py --goal \"${goal.title}\"`
  };
}

function buildPlanFromBackend(goal, backendEvents) {
  const llmResponseEvent = backendEvents.find((event) => event.event_type === 'LLM_RESPONSE_RECEIVED');
  const llmCommand = llmResponseEvent?.payload?.raw?.command || llmResponseEvent?.payload?.content || `python backend/main.py --goal \"${goal.title}\"`;
  const plan = buildMockPlan(goal);
  return { ...plan, command: llmCommand };
}

export default function App() {
  const [openReview, setOpenReview] = useState(false);
  const [openSettings, setOpenSettings] = useState(false);
  const [settings, setSettings] = useState(initialSettings);
  const [goals, setGoals] = useState([]);
  const [activityLog, setActivityLog] = useState([]);
  const [page, setPage] = useState('home');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [selectedGoalId, setSelectedGoalId] = useState(null);

  const selectedGoal = useMemo(() => goals.find((goal) => goal.id === selectedGoalId) ?? null, [goals, selectedGoalId]);

  const addActivity = (entry) => {
    setActivityLog((prev) => [entry, ...prev]);
  };

  const markGoal = (goalId, patch) => {
    setGoals((previous) => previous.map((item) => (item.id === goalId ? { ...item, ...patch } : item)));
  };

  const appendGoalEvent = (goalId, message) => {
    setGoals((previous) =>
      previous.map((item) =>
        item.id === goalId
          ? {
              ...item,
              events: [...item.events, `[${nowStamp()}] ${message}`]
            }
          : item
      )
    );
  };

  const runGoal = async (goal) => {
    markGoal(goal.id, { status: 'waiting-llm' });
    addActivity(
      createActivityEntry('LLM', 'request', 'Planner request sent to LLM', {
        goalId: goal.id,
        prompt: `Plan tasks and DAG for goal: ${goal.title}`
      })
    );

    const timeoutWindow = settings.llmTimeoutMs;
    const simulatedLatency = 1400;

    await new Promise((resolve) => setTimeout(resolve, simulatedLatency));

    if (simulatedLatency > timeoutWindow) {
      markGoal(goal.id, { status: 'timed-out' });
      appendGoalEvent(goal.id, `LLM request timed out after ${timeoutWindow / 1000}s`);
      addActivity(
        createActivityEntry('LLM', 'response', 'LLM timeout', {
          goalId: goal.id,
          timeoutMs: timeoutWindow
        })
      );
      return;
    }

    const plan = buildMockPlan(goal);

    addActivity(
      createActivityEntry('LLM', 'response', 'LLM returned dynamic plan and DAG', {
        goalId: goal.id,
        tasks: plan.tasks,
        command: plan.command
      })
    );

    markGoal(goal.id, {
      status: 'running',
      nodes: plan.nodes,
      edges: plan.edges
    });

    appendGoalEvent(goal.id, 'Dynamic DAG generated from LLM response');
    appendGoalEvent(goal.id, `Proposed command: ${plan.command}`);

    addActivity(
      createActivityEntry('Backend', 'request', 'Execution request sent to backend orchestrator', {
        goalId: goal.id,
        command: plan.command
      })
    );

    await new Promise((resolve) => setTimeout(resolve, 900));

    addActivity(
      createActivityEntry('Backend', 'response', 'Backend accepted plan and started execution', {
        goalId: goal.id,
        status: 'accepted'
      })
    );

    markGoal(goal.id, { status: 'progressing' });
    appendGoalEvent(goal.id, 'Backend execution started');
  };

  const handleCreateGoal = (event) => {
    event.preventDefault();
    if (!title.trim()) return;

    const goal = createGoal(title.trim(), description.trim());
    setGoals((previous) => [goal, ...previous]);
    setSelectedGoalId(goal.id);
    setPage(`goal:${goal.id}`);
    setTitle('');
    setDescription('');
    runGoal(goal);
  };

  const statusTone = (status) => {
    if (status === 'queued') return 'status-queued';
    if (status === 'waiting-llm') return 'status-running';
    if (status === 'timed-out') return 'status-timedout';
    if (status === 'running') return 'status-running';
    return 'status-progressing';
  };

  const renderGoalDetail = () => {
    if (!selectedGoal) {
      return <p className="empty-state">Select a goal to view details.</p>;
    }

    return (
      <section className="detail-layout">
        <article className="glossy-panel card">
          <h2>{selectedGoal.title}</h2>
          <p>{selectedGoal.description || 'No extra details provided.'}</p>
          <div className="inline-stats">
            <span>Goal ID: {selectedGoal.id}</span>
            <span>Created: {selectedGoal.createdAt}</span>
            <span className={`status-pill ${statusTone(selectedGoal.status)}`}>{selectedGoal.status}</span>
          </div>

          <h3>Execution Timeline</h3>
          <div className="event-log tall">
            {selectedGoal.events.map((entry, index) => (
              <p key={`${selectedGoal.id}-${index}`}>{entry}</p>
            ))}
          </div>
        </article>

        <article className="glossy-panel card">
          <h3>Dynamic DAG (from LLM response)</h3>
          <TaskGraph nodes={selectedGoal.nodes} edges={selectedGoal.edges} />
        </article>
      </section>
    );
  };

  return (
    <main className="app-shell">
      <header className="hero glossy-panel">
        <div>
          <p className="eyebrow">AadVin Core Agent</p>
          <h1>Autonomous Runtime Dashboard</h1>
          <p className="muted">Goals on home, dedicated goal pages, and full activity monitor for LLM + backend traffic.</p>
        </div>
        <div className="hero-actions">
          <button className="icon-btn" aria-label="Open settings" onClick={() => setOpenSettings(true)}>
            ⚙️
          </button>
          <button className="btn btn-secondary" onClick={() => setOpenReview(true)}>
            Open Human Review
          </button>
        </div>
      </header>

      <nav className="glossy-panel nav-panel">
        {navItems.map((item) => (
          <button key={item.key} className={`nav-btn ${page === item.key ? 'active' : ''}`} onClick={() => setPage(item.key)}>
            {item.label}
          </button>
        ))}
      </nav>

      {page === 'home' && (
        <>
          <section className="grid-layout">
            <article className="glossy-panel card">
              <h2>Create Goal</h2>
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
              <h2>Goals</h2>
              {goals.length === 0 ? (
                <p className="empty-state">No goals yet. Create your first goal.</p>
              ) : (
                <ul className="goal-list">
                  {goals.map((goal) => (
                    <li key={goal.id}>
                      <button
                        className="goal-item"
                        onClick={() => {
                          setSelectedGoalId(goal.id);
                          setPage(`goal:${goal.id}`);
                        }}
                      >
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
          </section>
        </>
      )}

      {page.startsWith('goal:') && renderGoalDetail()}

      {page === 'activity' && (
        <section className="glossy-panel card">
          <h2>Activity Monitor</h2>
          <p className="muted">Tracks request/response pairs for LLM and backend orchestrator.</p>
          {activityLog.length === 0 ? (
            <p className="empty-state">No activity yet. Create a goal to populate logs.</p>
          ) : (
            <div className="event-log tall">
              {activityLog.map((entry) => (
                <div key={entry.id} className="activity-item">
                  <p>
                    <strong>[{entry.timestamp}]</strong> {entry.type} {entry.direction} — {entry.message}
                  </p>
                  <pre>{JSON.stringify(entry.payload, null, 2)}</pre>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {openSettings && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <section className="glossy-panel card modal">
            <h2>Configuration</h2>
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
                LLM timeout (ms)
                <input
                  type="number"
                  min="1000"
                  step="1000"
                  value={settings.llmTimeoutMs}
                  onChange={(event) => setSettings((s) => ({ ...s, llmTimeoutMs: Number(event.target.value) || 300000 }))}
                />
              </label>
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setOpenSettings(false)}>
                Close
              </button>
            </div>
          </section>
        </div>
      )}

      <HumanReviewModal open={openReview} onClose={() => setOpenReview(false)} />
    </main>
  );
}
