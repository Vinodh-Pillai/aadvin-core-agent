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
  max_backtracks_per_task: 3,
  max_regenerations: 2,
  execute_local_command: false
};

function parseHash() {
  const hash = window.location.hash.replace(/^#/, '');
  if (!hash || hash === '/') return { page: 'home' };
  if (hash === '/settings') return { page: 'settings' };
  const goalMatch = hash.match(/^\/goals\/([^/]+)$/);
  if (goalMatch) return { page: 'goal', goalId: goalMatch[1] };
  return { page: 'home' };
}

function navigate(path) {
  window.location.hash = path;
}

function routeLabel(route) {
  if (route.page === 'settings') return 'Settings';
  if (route.page === 'goal') return `Goal: ${route.goalId}`;
  return 'Home';
}

export default function App() {
  const [route, setRoute] = useState(parseHash());
  const [goals, setGoals] = useState([]);
  const [goalDetails, setGoalDetails] = useState(null);
  const [events, setEvents] = useState([]);
  const [activeTag, setActiveTag] = useState('all');
  const [config, setConfig] = useState(defaultConfig);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [goalPrompt, setGoalPrompt] = useState('Decompose the goal into DAG tasks and propose the next command using strict JSON contract.');
  const [reviewOpen, setReviewOpen] = useState(false);
  const [banner, setBanner] = useState('');

  const selectedGoalId = route.page === 'goal' ? route.goalId : null;

  const filteredEvents = useMemo(
    () => (activeTag === 'all' ? events : events.filter((event) => (event.tags || []).includes(activeTag))),
    [events, activeTag]
  );

  const fetchGoals = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/goals`);
      if (!response.ok) throw new Error('Could not load goals');
      const payload = await response.json();
      setGoals(payload.goals || []);
      setBanner('Connected to backend API.');
    } catch {
      setBanner('Backend not reachable on :8000. Start backend to see goal pages and activity monitor data.');
    }
  };

  const fetchGoalDashboard = async (goalId) => {
    if (!goalId) return;
    try {
      const [goalResponse, eventResponse] = await Promise.all([
        fetch(`${API_BASE}/api/goals/${goalId}`),
        fetch(`${API_BASE}/api/goals/${goalId}/events`)
      ]);
      if (goalResponse.ok) setGoalDetails(await goalResponse.json());
      if (eventResponse.ok) {
        const payload = await eventResponse.json();
        setEvents(payload.events || []);
      }
    } catch {
      setGoalDetails(null);
      setEvents([]);
    }
  };

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener('hashchange', onHash);
    fetchGoals();
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    fetchGoals();
    if (selectedGoalId) fetchGoalDashboard(selectedGoalId);
  }, [selectedGoalId]);

  useEffect(() => {
    const ws = new WebSocket('ws://localhost:8000/ws/logs');
    ws.onmessage = () => {
      fetchGoals();
      if (selectedGoalId) fetchGoalDashboard(selectedGoalId);
    };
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
      setBanner('Failed to create goal.');
      return;
    }
    const created = await response.json();
    setTitle('');
    setDescription('');
    await fetchGoals();
    navigate(`/goals/${created.goal_id}`);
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
    setBanner('Goal execution started. Open goal page and monitor tagged activity events.');
    await fetchGoalDashboard(selectedGoalId);
    await fetchGoals();
  };

  const GoalLinks = ({ items, emptyText }) => (
    items.length === 0 ? <p className="empty-state">{emptyText}</p> : (
      <ul className="goal-list">
        {items.map((goal) => (
          <li key={goal.goal_id}>
            <button className="goal-item" onClick={() => navigate(`/goals/${goal.goal_id}`)}>
              <span>{goal.title}</span><span className="link-text">Open separate goal page</span>
            </button>
          </li>
        ))}
      </ul>
    )
  );

  const HomePage = () => {
    const inProgress = goals.filter((goal) => goal.status === 'in_progress');
    const completed = goals.filter((goal) => goal.status === 'completed');
    return (
      <section className="dashboard-grid">
        <aside className="glossy-panel card side-column">
          <h2>Create Goal</h2>
          <form className="goal-form" onSubmit={createGoal}>
            <input placeholder="Goal title" value={title} onChange={(event) => setTitle(event.target.value)} />
            <textarea rows={3} placeholder="Goal description" value={description} onChange={(event) => setDescription(event.target.value)} />
            <button className="btn" type="submit">Create goal</button>
          </form>
          <button className="btn btn-secondary" onClick={() => navigate('/settings')}>Open configuration page</button>
        </aside>

        <section className="glossy-panel card">
          <h2>Goals Dashboard</h2>
          <div className="split">
            <article>
              <h3>In Progress</h3>
              <GoalLinks items={inProgress} emptyText="No in-progress goals." />
            </article>
            <article>
              <h3>Completed</h3>
              <GoalLinks items={completed} emptyText="No completed goals." />
            </article>
          </div>
        </section>
      </section>
    );
  };

  const SettingsPage = () => (
    <section className="glossy-panel card settings-page">
      <h2>Configuration</h2>
      <p className="muted">Available from gear icon on every page. Update retries, max tasks and LLM configuration here.</p>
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
        <label>Contract regenerations<input type="number" value={config.max_regenerations} onChange={(e) => setConfig((s) => ({ ...s, max_regenerations: Number(e.target.value) }))} /></label>
        <label className="checkbox-row"><input type="checkbox" checked={config.execute_local_command} onChange={(e) => setConfig((s) => ({ ...s, execute_local_command: e.target.checked }))} /> Execute local command after valid contract</label>
      </div>
      <p className="priv-note">For installations or privileged commands, run backend under an account that has required OS permissions.</p>
    </section>
  );

  const GoalPage = () => (
    <section className="glossy-panel card goal-page">
      {!goalDetails ? (
        <p className="empty-state">Goal not found or backend unavailable.</p>
      ) : (
        <>
          <div className="goal-header">
            <div>
              <h2>{goalDetails.title}</h2>
              <p className="muted">{goalDetails.description || 'No description'}</p>
            </div>
            <span className={`status-pill ${goalDetails.status === 'completed' ? 'status-completed' : 'status-running'}`}>{goalDetails.status}</span>
          </div>

          <div className="run-box">
            <label>
              LLM goal prompt (explicit response format instruction is added by backend)
              <textarea rows={4} value={goalPrompt} onChange={(event) => setGoalPrompt(event.target.value)} />
            </label>
            <button className="btn" onClick={runGoal}>Run goal</button>
          </div>

          <div className="split">
            <article>
              <h3>Goal Execution DAG</h3>
              <TaskGraph nodes={goalDetails.dag?.nodes} edges={goalDetails.dag?.edges} />
            </article>
            <article>
              <h3>Activity Monitor</h3>
              <div className="tag-row">
                {['all', 'llm', 'backend', 'installation', 'command', 'other'].map((tag) => (
                  <button key={tag} className={`tag ${activeTag === tag ? 'active' : ''}`} onClick={() => setActiveTag(tag)}>{tag}</button>
                ))}
              </div>
              <div className="event-log">
                {filteredEvents.length === 0 ? (
                  <p>No events for selected tag.</p>
                ) : (
                  filteredEvents.map((entry) => (
                    <div key={entry.id} className="event-item">
                      <p>[{new Date(entry.timestamp).toLocaleTimeString()}] <strong>{entry.source}</strong> → <strong>{entry.target}</strong> | {entry.event_type}</p>
                      <div className="tag-list">{(entry.tags || []).map((tag) => <span key={tag} className="mini-tag">{tag}</span>)}</div>
                    </div>
                  ))
                )}
              </div>
            </article>
          </div>
        </>
      )}
    </section>
  );

  return (
    <main className="app-shell">
      <button className="floating-gear" title="Settings" onClick={() => navigate('/settings')}>⚙</button>

      <header className="hero glossy-panel">
        <div>
          <p className="eyebrow">AadVin Core Agent</p>
          <h1>Autonomous Goal Runtime</h1>
          <p className="muted">Page: {routeLabel(route)} | Each goal has its own page under #/goals/&lt;goal_id&gt;.</p>
        </div>
        <div className="hero-actions">
          <button className="icon-btn" title="Go to settings" onClick={() => navigate('/settings')}>⚙</button>
          <button className="btn btn-secondary" onClick={() => navigate('/')}>Home</button>
          {selectedGoalId && <button className="btn btn-secondary" onClick={() => navigate(`/goals/${selectedGoalId}`)}>Goal Page</button>}
          <button className="btn btn-secondary" onClick={() => setReviewOpen(true)}>Human Review</button>
        </div>
      </header>

      <p className="banner">{banner}</p>

      {route.page === 'settings' && <SettingsPage />}
      {route.page === 'goal' && <GoalPage />}
      {route.page === 'home' && <HomePage />}

      <HumanReviewModal open={reviewOpen} onClose={() => setReviewOpen(false)} />
    </main>
  );
}
