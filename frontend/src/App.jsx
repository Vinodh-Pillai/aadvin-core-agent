import React, { useEffect, useMemo, useRef, useState } from 'react';
import TaskGraph from './components/TaskGraph';

const PROVIDER_OPTIONS = [
  { value: 'ollama', label: 'Ollama' },
  { value: 'openai_compatible', label: 'OpenAI Compatible' }
];

const initialSettings = {
  apiBaseUrl: 'http://127.0.0.1:8000',
  provider: 'ollama',
  endpoint: 'http://localhost:11434',
  model: 'llama3.1:8b',
  apiKey: '',
  approvalMode: 'auto',
  maxSteps: 80,
  maxRetries: 3,
  maxBacktracks: 2,
  llmTimeoutMs: 300000
};


function nowStamp() {
  return new Date().toLocaleTimeString();
}

function toBackendConfigPayload(settings) {
  return {
    llm: {
      provider_type: settings.provider,
      endpoint_url: settings.endpoint,
      model_name: settings.model,
      api_key: settings.apiKey || null,
      timeout: Math.max(1, Math.floor(settings.llmTimeoutMs / 1000)),
      retry_count: Math.max(0, settings.maxRetries)
    },
    execution: {
      max_steps_per_goal: settings.maxSteps,
      max_retries_per_task: settings.maxRetries,
      max_backtracks_per_task: settings.maxBacktracks
    }
  };
}

function fromBackendConfigPayload(apiBaseUrl, payload) {
  const llm = payload?.llm || {};
  const execution = payload?.execution || {};
  return {
    apiBaseUrl,
    provider: llm.provider_type || 'ollama',
    endpoint: llm.endpoint_url || 'http://localhost:11434',
    model: llm.model_name || 'llama3.1:8b',
    apiKey: llm.api_key || '',
    approvalMode: 'auto',
    maxSteps: Number(execution.max_steps_per_goal) || 80,
    maxRetries: Number(execution.max_retries_per_task) || 3,
    maxBacktracks: Number(execution.max_backtracks_per_task) || 2,
    llmTimeoutMs: (Number(llm.timeout) || 60) * 1000
  };
}

function createGoal(id, title, description, createdAt) {
  const stamp = nowStamp();
  return {
    id,
    backendId: id,
    title,
    description,
    status: 'queued',
    createdAt: createdAt || stamp,
    nodes: [],
    edges: [],
    pendingReview: null,
    events: [`[${stamp}] Goal created`, `[${stamp}] Waiting for planner and LLM response`],
    activity: [],
    stepCount: 0,
    currentProcess: 'Goal created; waiting for planner'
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
  const currentProcess = contract.current_task_id
    ? `${contract.state_classification || 'progressing'} :: ${contract.current_task_id}`
    : 'Planner response received';
  return { ...plan, command, commandSafety, llmRequest: sentEvent?.payload || null, contract, stepIncrement: 1, currentProcess };
}

export default function App() {
  const [settings, setSettings] = useState(initialSettings);
  const [goals, setGoals] = useState([]);
  const [page, setPage] = useState('home');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [selectedGoalId, setSelectedGoalId] = useState(null);
  const [homeError, setHomeError] = useState('');
  const [settingsNotice, setSettingsNotice] = useState('');
  const configLoadedRef = useRef(false);

  const selectedGoal = useMemo(() => goals.find((goal) => goal.id === selectedGoalId) ?? null, [goals, selectedGoalId]);

  useEffect(() => {
    if (configLoadedRef.current) return;
    configLoadedRef.current = true;

    const loadRuntimeConfig = async () => {
      try {
        const configRes = await fetch(`${initialSettings.apiBaseUrl}/api/config`);
        if (!configRes.ok) throw new Error(`config status ${configRes.status}`);
        const configPayload = await configRes.json();
        setSettings(fromBackendConfigPayload(initialSettings.apiBaseUrl, configPayload));
      } catch (_error) {
        setSettingsNotice('Using local defaults. Backend configuration API unavailable.');
      }
    };

    loadRuntimeConfig();
  }, []);

  useEffect(() => {
    const loadGoals = async () => {
      try {
        const listRes = await fetch(`${settings.apiBaseUrl}/api/goals`);
        if (!listRes.ok) return;
        const data = await listRes.json();
        const hydrated = await Promise.all((data.goals || []).map(async (item) => {
          const eventsRes = await fetch(`${settings.apiBaseUrl}/api/goals/${item.goal_id}/events`);
          const eventsData = eventsRes.ok ? await eventsRes.json() : { events: [] };
          const base = createGoal(item.goal_id, item.title, item.description, item.created_at);
          const plan = buildPlanFromBackend(base, eventsData.events || []);
          const nextStepCount = Math.max(0, (eventsData.events || []).filter((event) => event.event_type === 'CONTRACT_VALID').length);
          const thresholdReached = nextStepCount >= settings.maxSteps;
          const requiresReview = thresholdReached;
          const nodes = requiresReview ? plan.nodes : (plan.nodes || []).filter((node) => node.id !== plan.humanNodeId);
          const edges = requiresReview
            ? plan.edges
            : [
                ...(plan.edges || []).filter((edge) => edge.source !== plan.humanNodeId && edge.target !== plan.humanNodeId),
                { source: `${base.id}-task-2`, target: `${base.id}-task-3` }
              ];
          const contractEvent = (eventsData.events || []).find((event) => event.event_type === 'CONTRACT_VALID');
          return {
            ...base,
            status: item.status,
            nodes,
            edges,
            events: (eventsData.events || []).map((event) => `[${new Date(event.timestamp).toLocaleTimeString()}] ${event.event_type}`),
            stepCount: nextStepCount,
            currentProcess: contractEvent?.payload?.current_task_id
              ? `${contractEvent.payload.state_classification || 'progressing'} :: ${contractEvent.payload.current_task_id}`
              : base.currentProcess,
            pendingReview: requiresReview ? { nodeId: plan.humanNodeId, explanation: `Step budget reached (${nextStepCount}/${settings.maxSteps}). Human approval required to continue.` } : null
          };
        }));
        setGoals(hydrated.sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt))));
      } catch {
        const demo = createGoal('demo-goal', 'Offline demo goal', 'Backend unavailable. Showing sample DAG for UI preview.');
        const plan = buildMockPlan(demo);
        setGoals([{ ...demo, status: 'progressing', nodes: plan.nodes.filter((node) => node.id !== plan.humanNodeId), edges: [...(plan.edges || []).filter((edge) => edge.source !== plan.humanNodeId && edge.target !== plan.humanNodeId), { source: `${demo.id}-task-2`, target: `${demo.id}-task-3` }], events: [...demo.events, `[${nowStamp()}] Backend unavailable - sample DAG loaded`] }]);
      }
    };
    loadGoals();
  }, [settings.apiBaseUrl, settings.maxSteps]);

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
    const responseFormat = {
      state_classification: 'progressing|blocked|retrying|backtracking|requires_human_review|completed',
      current_task_id: 'string',
      command: 'string',
      command_safety: 'safe|caution|dangerous|unknown',
      task_status: 'pending|ready|in_progress|blocked|retrying|backtracking|completed|failed',
      goal_status: 'active|requires_human_review|completed|failed'
    };

    const goalPrompt = `Title: ${goal.title}\nDescription: ${goal.description}\nReturn strict JSON in this schema: ${JSON.stringify(responseFormat)}`;
    const runPayload = {
      goal_prompt: goalPrompt,
      provider_type: settings.provider,
      endpoint_url: settings.endpoint,
      model_name: settings.model,
      timeout: Math.floor(settings.llmTimeoutMs / 1000),
      max_steps_per_goal: settings.maxSteps,
      max_retries_per_task: settings.maxRetries,
      max_backtracks_per_task: settings.maxBacktracks,
      ...(settings.provider === 'openai_compatible' && settings.apiKey ? { api_key: settings.apiKey } : {})
    };
    const curlPreview = `curl -X POST ${settings.apiBaseUrl}/api/goals/${goal.backendId}/run -H "Content-Type: application/json" -d '${JSON.stringify(runPayload)}'`;
    addActivity(goal.id, createActivityEntry(goal.id, 'LLM', 'request', 'Planner request sent to backend/LLM with explicit contract', { goalPrompt, responseFormat, curl: curlPreview }));

    const runRes = await fetch(`${settings.apiBaseUrl}/api/goals/${goal.backendId}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(runPayload)
    });

    if (!runRes.ok) throw new Error(`Goal run failed: ${runRes.status}`);
    const runData = await runRes.json();

    const eventsRes = await fetch(`${settings.apiBaseUrl}/api/goals/${goal.backendId}/events`);
    const eventsData = eventsRes.ok ? await eventsRes.json() : { events: [] };

    return { created: { goal_id: goal.backendId }, runData, backendEvents: eventsData.events || [] };
  };

  const runGoal = async (goal) => {
    markGoal(goal.id, { status: 'waiting-llm', currentProcess: 'Submitting request to backend/LLM' });

    const timeoutWindow = settings.llmTimeoutMs;
    const execution = async () => {
      const backendData = await sendGoalToBackend(goal);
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
      const requiresReview = thresholdReached;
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
        stepCount: nextStepCount,
        currentProcess: requiresReview ? 'Paused at human review gate' : plan.currentProcess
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

  const handleCreateGoal = async (event) => {
    event.preventDefault();
    if (!title.trim()) {
      setHomeError('Goal title is required.');
      return;
    }
    setHomeError('');

    const createGoalRequest = async () => {
      const createRes = await fetch(`${settings.apiBaseUrl}/api/goals`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: title.trim(), description: description.trim() })
      });
      if (!createRes.ok) throw new Error(`Goal create failed: ${createRes.status}`);
      return createRes.json();
    };

    try {
      const created = await createGoalRequest();
      const goal = createGoal(created.goal_id, title.trim(), description.trim(), created.created_at);
      setGoals((previous) => [goal, ...previous]);
      setSelectedGoalId(goal.id);
      setPage(`goal:${goal.id}`);
      runGoal(goal);
      setTitle('');
      setDescription('');
    } catch (error) {
      setHomeError(`Unable to create goal: ${error.message}`);
    }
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
          <div className="current-process">Current process: <strong>{selectedGoal.currentProcess}</strong></div>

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

          <h3>DAG Version History</h3>
          <div className="event-log">
            {selectedGoal.events.filter((entry) => entry.includes('DAG_UPDATED')).map((entry, idx) => <p key={`dag-${idx}`}>{entry}</p>)}
            {selectedGoal.events.filter((entry) => entry.includes('DAG_UPDATED')).length === 0 && <p className="empty-state">No DAG updates yet.</p>}
          </div>

          <h3>Human Task Panel</h3>
          <div className="event-log">
            {selectedGoal.events.filter((entry) => entry.includes('HUMAN_TASK_CREATED') || entry.includes('paused-human-review')).map((entry, idx) => <p key={`human-${idx}`}>{entry}</p>)}
            {selectedGoal.events.filter((entry) => entry.includes('HUMAN_TASK_CREATED') || entry.includes('paused-human-review')).length === 0 && <p className="empty-state">No human tasks.</p>}
          </div>

          <h3>Git Commit Timeline</h3>
          <div className="event-log">
            {selectedGoal.events.filter((entry) => entry.includes('GIT_COMMIT')).map((entry, idx) => <p key={`git-${idx}`}>{entry}</p>)}
            {selectedGoal.events.filter((entry) => entry.includes('GIT_COMMIT')).length === 0 && <p className="empty-state">No git commits streamed yet.</p>}
          </div>
        </article>
      </section>
    );
  };

  const handleSaveConfiguration = async () => {
    try {
      const response = await fetch(`${settings.apiBaseUrl}/api/config`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(toBackendConfigPayload(settings))
      });
      if (!response.ok) throw new Error(`status ${response.status}`);
      setSettingsNotice(`Configuration saved at ${nowStamp()}`);
    } catch (error) {
      setSettingsNotice(`Save failed: ${error.message}`);
    }
  };

  const renderSettings = () => (
    <section className="grid-layout">
      <article className="glossy-panel card">
        <h2>Runtime Settings</h2>
        <p className="muted">Configure API endpoint, model provider, and safety limits for new goal runs.</p>
        <div className="settings-grid">
          <label>API Base URL<input value={settings.apiBaseUrl} onChange={(event) => setSettings((prev) => ({ ...prev, apiBaseUrl: event.target.value }))} /></label>
          <label>Provider
            <select value={settings.provider} onChange={(event) => setSettings((prev) => ({ ...prev, provider: event.target.value }))}>
              {PROVIDER_OPTIONS.map((provider) => (
                <option key={provider.value} value={provider.value}>{provider.label}</option>
              ))}
            </select>
          </label>
          <label>Endpoint URL<input value={settings.endpoint} onChange={(event) => setSettings((prev) => ({ ...prev, endpoint: event.target.value }))} /></label>
          <label>Model<input value={settings.model} onChange={(event) => setSettings((prev) => ({ ...prev, model: event.target.value }))} /></label>
          {settings.provider === 'openai_compatible' && (
            <label>API Key<input type="password" value={settings.apiKey} onChange={(event) => setSettings((prev) => ({ ...prev, apiKey: event.target.value }))} placeholder="Optional bearer token" /></label>
          )}
          <label>Approval Mode
            <select value={settings.approvalMode} onChange={(event) => setSettings((prev) => ({ ...prev, approvalMode: event.target.value }))}>
              <option value="auto">auto</option>
              <option value="human_required">human_required</option>
            </select>
          </label>
          <label>LLM Timeout (ms)<input type="number" min="1000" step="1000" value={settings.llmTimeoutMs} onChange={(event) => setSettings((prev) => ({ ...prev, llmTimeoutMs: Number(event.target.value) || prev.llmTimeoutMs }))} /></label>
          <label>Max Steps<input type="number" min="1" value={settings.maxSteps} onChange={(event) => setSettings((prev) => ({ ...prev, maxSteps: Number(event.target.value) || prev.maxSteps }))} /></label>
          <label>Max Retries<input type="number" min="0" value={settings.maxRetries} onChange={(event) => setSettings((prev) => ({ ...prev, maxRetries: Number(event.target.value) || prev.maxRetries }))} /></label>
          <label>Max Backtracks<input type="number" min="0" value={settings.maxBacktracks} onChange={(event) => setSettings((prev) => ({ ...prev, maxBacktracks: Number(event.target.value) || prev.maxBacktracks }))} /></label>
        </div>
        <div className="settings-actions">
          <button className="btn" type="button" onClick={handleSaveConfiguration}>Save Configuration</button>
        </div>
        {settingsNotice && <p className="success-banner">{settingsNotice}</p>}
      </article>
    </section>
  );

  return (
    <main className="app-shell">
      <header className="hero glossy-panel">
        <div>
          <p className="eyebrow">AadVin Core Agent</p>
          <h1 className="title-with-home">
            <button className="home-icon-btn" onClick={() => setPage('home')} aria-label="Home">⌂</button>
            <span>Autonomous Runtime Dashboard</span>
          </h1>
          <p className="muted">Home has goals; each goal has details page with DAG and activity monitor.</p>
        </div>
        <div className="hero-actions">
          <button className="icon-btn" aria-label="Settings" onClick={() => setPage('settings')}>⚙️</button>
        </div>
      </header>

      {page === 'home' && (
        <section className="grid-layout">
          <article className="glossy-panel card">
            <h2>Create Goal</h2>
            {homeError && <p className="error-banner">{homeError}</p>}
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
      {page === 'settings' && renderSettings()}
    </main>
  );
}
