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
  llmTimeoutMs: 300000,
  useMockLlm: false
};

const navItems = [
  { key: 'home', label: 'Home' },
  { key: 'config', label: 'Configuration' }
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
    pendingReview: null,
    events: [`[${stamp}] Goal created`, `[${stamp}] Waiting for planner and LLM response`],
    activity: [],
    stepCount: 0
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
  const contractEvent = backendEvents.find((event) => event.event_type === 'CONTRACT_VALID');
  const sentEvent = backendEvents.find((event) => event.event_type === 'LLM_REQUEST_SENT');
  const contract = contractEvent?.payload || {};
  const command = contract.command || llmResponseEvent?.payload?.raw?.command || llmResponseEvent?.payload?.content || `python backend/main.py --goal \"${goal.title}\"`;
  const commandSafety = contract.command_safety || 'unknown';
  const plan = buildMockPlan(goal);
  return { ...plan, command, commandSafety, llmRequest: sentEvent?.payload || null, contract, stepIncrement: 1 };
}

export default function App() {
  const [openReview, setOpenReview] = useState(false);
  const [settings, setSettings] = useState(initialSettings);
  const [goals, setGoals] = useState([]);
  const [page, setPage] = useState('home');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [selectedGoalId, setSelectedGoalId] = useState(null);

  const selectedGoal = useMemo(() => goals.find((goal) => goal.id === selectedGoalId) ?? null, [goals, selectedGoalId]);

  const markGoal = (goalId, patch) => {
    setGoals((previous) => previous.map((item) => (item.id === goalId ? { ...item, ...patch } : item)));
  };

  const appendGoalEvent = (goalId, message) => {
    setGoals((previous) =>
      previous.map((item) => (item.id === goalId ? { ...item, events: [...item.events, `[${nowStamp()}] ${message}`] } : item))
    );
  };

  const addActivity = (goalId, entry) => {
    setGoals((previous) => previous.map((item) => (item.id === goalId ? { ...item, activity: [entry, ...item.activity] } : item)));
  };

  const sendGoalToBackend = async (goal) => {
    const createRes = await fetch(`${settings.apiBaseUrl}/api/goals`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: goal.title, description: goal.description })
    });

    if (!createRes.ok) throw new Error(`Goal create failed: ${createRes.status}`);
    const created = await createRes.json();

    const responseFormat = {
      state_classification: 'progressing|blocked|retrying|backtracking|requires_human_review|completed',
      current_task_id: 'string',
      command: 'string',
      command_safety: 'safe|caution|dangerous|unknown',
      task_status: 'pending|ready|in_progress|blocked|retrying|backtracking|completed|failed',
      goal_status: 'active|requires_human_review|completed|failed'
    };

    const goalPrompt = `Title: ${goal.title}\nDescription: ${goal.description}\nReturn strict JSON in this schema: ${JSON.stringify(responseFormat)}`;
    const curlPreview = `curl -X POST ${settings.apiBaseUrl}/api/goals/${created.goal_id}/run -H "Content-Type: application/json" -d '${JSON.stringify({ goal_prompt: goalPrompt, provider_type: settings.provider, endpoint_url: settings.endpoint, model_name: settings.model, timeout: Math.floor(settings.llmTimeoutMs / 1000), max_steps_per_goal: settings.maxSteps, max_retries_per_task: settings.maxRetries, max_backtracks_per_task: settings.maxBacktracks })}'`;
    addActivity(goal.id, createActivityEntry(goal.id, 'LLM', 'request', 'Planner request sent to backend/LLM with explicit contract', { goalPrompt, responseFormat, curl: curlPreview }));

    const runRes = await fetch(`${settings.apiBaseUrl}/api/goals/${created.goal_id}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        goal_prompt: goalPrompt,
        provider_type: settings.provider,
        endpoint_url: settings.endpoint,
        model_name: settings.model,
        timeout: Math.floor(settings.llmTimeoutMs / 1000),
        max_steps_per_goal: settings.maxSteps,
        max_retries_per_task: settings.maxRetries,
        max_backtracks_per_task: settings.maxBacktracks
      })
    });

    if (!runRes.ok) throw new Error(`Goal run failed: ${runRes.status}`);
    const runData = await runRes.json();

    const eventsRes = await fetch(`${settings.apiBaseUrl}/api/goals/${created.goal_id}/events`);
    const eventsData = eventsRes.ok ? await eventsRes.json() : { events: [] };

    return { created, runData, backendEvents: eventsData.events || [] };
  };

  const runGoal = async (goal) => {
    markGoal(goal.id, { status: 'waiting-llm' });

    const timeoutWindow = settings.llmTimeoutMs;
    const execution = async () => {
      if (settings.useMockLlm) {
        await new Promise((resolve) => setTimeout(resolve, 1200));
        const plan = buildMockPlan(goal);
        addActivity(goal.id, createActivityEntry(goal.id, 'LLM', 'request', 'Testing-only mock planner request', {
          title: goal.title,
          description: goal.description,
          response_format: 'LLMExecutionResponse + DAG metadata'
        }));
        addActivity(goal.id, createActivityEntry(goal.id, 'LLM', 'response', 'Testing-only mock planner response', {
          command: plan.command,
          tasks: plan.tasks
        }));
        return { plan: { ...plan, stepIncrement: 1 }, backendSource: 'mock' };
      }

      const backendData = await sendGoalToBackend(goal);
      markGoal(goal.id, { backendId: backendData.created.goal_id });
      const plan = buildPlanFromBackend(goal, backendData.backendEvents);
      addActivity(goal.id, createActivityEntry(goal.id, 'LLM', 'response', 'LLM response received via backend', {
        goalId: backendData.created.goal_id,
        status: backendData.runData.status,
        backendEventCount: backendData.backendEvents.length,
        command: plan.command
      }));
      addActivity(goal.id, createActivityEntry(goal.id, 'Backend', 'response', 'Backend goal run completed', backendData.runData));
      return { plan, backendSource: 'backend' };
    };

    try {
      const timeoutPromise = new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), timeoutWindow));
      const { plan, backendSource } = await Promise.race([execution(), timeoutPromise]);

      const nextStepCount = (goal.stepCount || 0) + (plan.stepIncrement || 1);
      const thresholdReached = nextStepCount >= settings.maxSteps;
      const requiresReview = settings.approvalMode === 'confirm' || thresholdReached || plan.contract?.goal_status === 'requires_human_review';
      const nodes = requiresReview ? plan.nodes : (plan.nodes || []).filter((node) => node.id !== plan.humanNodeId);
      const edges = requiresReview
        ? plan.edges
        : [
            ...(plan.edges || []).filter((edge) => edge.source !== plan.humanNodeId && edge.target !== plan.humanNodeId),
            { source: `${goal.id}-task-2`, target: `${goal.id}-task-3` }
          ];
      markGoal(goal.id, {
        status: requiresReview ? 'paused-human-review' : 'progressing',
        nodes,
        edges,
        pendingReview: requiresReview
          ? {
              nodeId: plan.humanNodeId,
              explanation: thresholdReached
                ? `Step budget reached (${nextStepCount}/${settings.maxSteps}). Human approval required to continue.`
                : `Goal requires review before execution.`
            }
          : null,
        stepCount: nextStepCount
      });

      appendGoalEvent(goal.id, `Dynamic DAG generated from ${backendSource} response`);
      appendGoalEvent(goal.id, requiresReview ? 'Execution paused at Human Review node' : 'DAG execution started automatically (no human approval required)');
      addActivity(goal.id, createActivityEntry(goal.id, 'Backend', 'request', requiresReview ? 'Execution paused awaiting human decision' : 'Execution started without human approval', { command: plan.command, commandSafety: plan.commandSafety, stepCount: nextStepCount, maxSteps: settings.maxSteps }));
      if (plan.llmRequest) {
        addActivity(goal.id, createActivityEntry(goal.id, 'LLM', 'request', 'Provider request payload (curl included)', plan.llmRequest));
      }
    } catch (error) {
      const timedOut = String(error.message || '').includes('timeout');
      markGoal(goal.id, { status: timedOut ? 'timed-out' : 'failed' });
      appendGoalEvent(goal.id, timedOut ? `LLM request timed out after ${timeoutWindow / 1000}s` : `Execution failed: ${error.message}`);
      addActivity(goal.id, createActivityEntry(goal.id, 'Backend', 'response', 'Execution failed', { error: error.message }));
    }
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

  const handleNodeClick = (node) => {
    if (!selectedGoalId) return;
    if (node?.meta?.kind === 'human-review') {
      markGoal(selectedGoalId, {
        pendingReview: {
          nodeId: node.id,
          explanation: node.meta.explanation
        }
      });
      appendGoalEvent(selectedGoalId, 'Human Review node clicked for decision');
    }
  };

  const handleReviewDecision = (decision) => {
    if (!selectedGoal) return;
    const approved = decision === 'approve';

    markGoal(selectedGoal.id, {
      status: approved ? 'progressing' : 'rejected',
      pendingReview: null,
      stepCount: approved ? 0 : selectedGoal.stepCount,
      nodes: (selectedGoal.nodes || []).map((node) =>
        node.id === selectedGoal.pendingReview?.nodeId
          ? {
              ...node,
              label: approved ? 'Human Review (Approved)' : 'Human Review (Rejected)',
              style: {
                background: approved ? '#064e3b' : '#4c0519',
                color: '#fff',
                border: approved ? '1px solid #34d399' : '1px solid #fb7185'
              }
            }
          : node
      )
    });

    appendGoalEvent(selectedGoal.id, approved ? 'Human approved and resumed execution (step counter reset to 0)' : 'Human rejected execution');
    addActivity(
      selectedGoal.id,
      createActivityEntry(selectedGoal.id, 'Backend', 'response', approved ? 'Human approved execution' : 'Human rejected execution', {
        decision
      })
    );
  };

  const statusTone = (status) => {
    if (status === 'queued') return 'status-queued';
    if (status === 'waiting-llm') return 'status-running';
    if (status === 'timed-out' || status === 'rejected' || status === 'failed') return 'status-timedout';
    if (status === 'paused-human-review') return 'status-paused';
    return 'status-progressing';
  };

  const renderGoalDetail = () => {
    if (!selectedGoal) return <p className="empty-state">Select a goal to view details.</p>;

    return (
      <section className="detail-layout">
        <article className="glossy-panel card">
          <h2>{selectedGoal.title}</h2>
          <p>{selectedGoal.description || 'No extra details provided.'}</p>
          <div className="inline-stats">
            <span>Goal ID: {selectedGoal.id}</span>
            <span>Created: {selectedGoal.createdAt}</span>
            <span className={`status-pill ${statusTone(selectedGoal.status)}`}>{selectedGoal.status}</span>
            <span>Steps: {selectedGoal.stepCount}/{settings.maxSteps}</span>
          </div>

          <h3>Execution Timeline</h3>
          <div className="event-log">{selectedGoal.events.map((entry, index) => <p key={`${selectedGoal.id}-${index}`}>{entry}</p>)}</div>

          <h3>Activity Monitor (Goal Context)</h3>
          <div className="event-log tall">
            {selectedGoal.activity.length === 0 ? (
              <p className="empty-state">No request/response activity yet.</p>
            ) : (
              selectedGoal.activity.map((entry) => (
                <div key={entry.id} className="activity-item">
                  <p><strong>[{entry.timestamp}]</strong> {entry.type} {entry.direction} — {entry.message}</p>
                  <pre>{JSON.stringify(entry.payload, null, 2)}</pre>
                </div>
              ))
            )}
          </div>
        </article>

        <article className="glossy-panel card">
          <h3>Dynamic DAG (includes Human-in-the-loop)</h3>
          <TaskGraph nodes={selectedGoal.nodes} edges={selectedGoal.edges} onNodeClick={handleNodeClick} />
          {selectedGoal.pendingReview && (
            <div className="review-panel">
              <h4>Human Review Required</h4>
              <p>{selectedGoal.pendingReview.explanation}</p>
              <div className="hero-actions">
                <button className="btn" onClick={() => handleReviewDecision('approve')}>Approve</button>
                <button className="btn btn-secondary" onClick={() => handleReviewDecision('reject')}>Reject</button>
              </div>
            </div>
          )}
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
          <p className="muted">Home has only goals; each goal has details page with DAG and activity monitor.</p>
        </div>
        <div className="hero-actions">
          <button className="icon-btn" aria-label="Open configuration" onClick={() => setPage('config')}>⚙️</button>
          <button className="btn btn-secondary" onClick={() => setOpenReview(true)}>Open Human Review</button>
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
        <section className="grid-layout">
          <article className="glossy-panel card">
            <h2>Create Goal</h2>
            <form className="goal-form" onSubmit={handleCreateGoal}>
              <label>Goal title<input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
              <label>
                Goal details
                <textarea rows={4} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Context, constraints, acceptance criteria" />
              </label>
              <button className="btn" type="submit">Create Goal</button>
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
      )}

      {page.startsWith('goal:') && renderGoalDetail()}

      {page === 'config' && (
        <section className="glossy-panel card">
          <h2>Configuration</h2>
          <div className="settings-grid">
            <label>API Base URL<input value={settings.apiBaseUrl} onChange={(event) => setSettings((s) => ({ ...s, apiBaseUrl: event.target.value }))} /></label>
            <label>Use mock LLM<select value={String(settings.useMockLlm)} onChange={(event) => setSettings((s) => ({ ...s, useMockLlm: event.target.value === 'true' }))}><option value="true">true</option><option value="false">false</option></select></label>
            <label>Provider<select value={settings.provider} onChange={(event) => setSettings((s) => ({ ...s, provider: event.target.value }))}><option value="ollama">Ollama</option><option value="openai-compatible">OpenAI-compatible</option><option value="vllm">vLLM / LM Studio</option></select></label>
            <label>Endpoint<input value={settings.endpoint} onChange={(event) => setSettings((s) => ({ ...s, endpoint: event.target.value }))} /></label>
            <label>Model<input value={settings.model} onChange={(event) => setSettings((s) => ({ ...s, model: event.target.value }))} /></label>
            <label>Approval mode<select value={settings.approvalMode} onChange={(event) => setSettings((s) => ({ ...s, approvalMode: event.target.value }))}><option value="auto">auto</option><option value="confirm">confirm</option><option value="safe-only">safe-only</option></select></label>
            <label>LLM timeout (ms)<input type="number" min="1000" step="1000" value={settings.llmTimeoutMs} onChange={(event) => setSettings((s) => ({ ...s, llmTimeoutMs: Number(event.target.value) || 300000 }))} /></label>
            <label>Max steps<input type="number" min="1" value={settings.maxSteps} onChange={(event) => setSettings((s) => ({ ...s, maxSteps: Number(event.target.value) || 1 }))} /></label>
            <label>Max retries<input type="number" min="0" value={settings.maxRetries} onChange={(event) => setSettings((s) => ({ ...s, maxRetries: Number(event.target.value) || 0 }))} /></label>
            <label>Max backtracks<input type="number" min="0" value={settings.maxBacktracks} onChange={(event) => setSettings((s) => ({ ...s, maxBacktracks: Number(event.target.value) || 0 }))} /></label>
          </div>
        </section>
      )}

      <HumanReviewModal open={openReview} onClose={() => setOpenReview(false)} />
    </main>
  );
}