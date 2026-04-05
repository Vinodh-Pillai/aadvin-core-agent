import React, { useEffect, useMemo, useState } from 'react';
import './App.css';
import { normalizeProjectCreatePayload } from './utils/projectPayload';

const API_BASE = 'http://127.0.0.1:8000';

function parseRoute(pathname) {
  const parts = pathname.split('/').filter(Boolean);
  if (parts[0] !== 'factory') return { page: 'factory-home' };
  if (parts.length === 1) return { page: 'factory-home' };
  if (parts[1] === 'projects' && parts[2] && parts[3] === 'runs' && parts[4]) {
    return { page: 'run', projectId: parts[2], runId: parts[4] };
  }
  if (parts[1] === 'projects' && parts[2]) return { page: 'project', projectId: parts[2] };
  return { page: 'factory-home' };
}

const initialFormState = {
  name: '',
  goal: '',
  description: '',
  businessContextSummary: '',
  backendLanguage: '',
  backendFramework: '',
  frontendFramework: '',
  database: '',
  messageQueue: '',
  testingFramework: '',
  linting: '',
  buildTool: '',
  auth: '',
  observability: '',
  technicalNotes: '',
  architectureStyle: '',
  systemShape: '',
  eventDriven: '',
  apiStyle: '',
  architectureNotes: '',
  deploymentTarget: '',
  hosting: '',
  environments: '',
  deploymentNotes: '',
  preferredProvider: '',
  preferredModel: '',
  optimizationGoal: '',
  providerNotes: '',
  permissionPosture: 'autonomous',
  advancedTouched: false,
  allowWorkspaceWrites: false,
  allowWorkspaceDeletes: false,
  allowDependencyInstallProjectEnv: false,
  maxAutoDeleteFileCount: '',
  protectedPaths: '',
  allowedCommandPrefixes: '',
  blockedCommandPatterns: '',
  allowedNetworkDomains: '',
  requireApprovalForGitHistoryRewrite: false,
  requireApprovalForExternalMutation: false,
  requireQualitySignoff: false,
  allowRemotePush: false,
  allowPrCreation: false,
};

export default function App() {
  const route = parseRoute(window.location.pathname);
  const [projects, setProjects] = useState([]);
  const [events, setEvents] = useState([]);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [formState, setFormState] = useState(initialFormState);
  const [formError, setFormError] = useState('');

  const loadProjects = async () => {
    const res = await fetch(`${API_BASE}/api/factory/projects`);
    if (!res.ok) return;
    const data = await res.json();
    setProjects(data.projects || []);
  };

  const updateField = (key, value) => {
    setFormState((prev) => ({ ...prev, [key]: value }));
  };

  const updateAdvancedField = (key, value) => {
    setFormState((prev) => ({ ...prev, advancedTouched: true, [key]: value }));
  };

  const createProject = async (e) => {
    e.preventDefault();
    const payload = normalizeProjectCreatePayload(formState);
    if (!payload.name) {
      setFormError('Project name is required.');
      return;
    }
    if (!payload.goal) {
      setFormError('Goal is required.');
      return;
    }
    setFormError('');

    const res = await fetch(`${API_BASE}/api/factory/projects`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      setFormError('Failed to create project. Please try again.');
      return;
    }
    setFormState(initialFormState);
    setShowAdvanced(false);
    await loadProjects();
  };

  const createRun = async (projectId) => {
    const res = await fetch(`${API_BASE}/api/factory/projects/${projectId}/runs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ user_action: 'ui_run' }),
    });
    if (!res.ok) return;
    const data = await res.json();
    window.history.replaceState({}, '', `/factory/projects/${projectId}/runs/${data.run_id}`);
    window.location.reload();
  };

  useEffect(() => {
    loadProjects();
  }, []);

  useEffect(() => {
    const ws = new WebSocket('ws://127.0.0.1:8000/ws/factory/events');
    ws.onmessage = (msg) => {
      const parsed = JSON.parse(msg.data);
      if (parsed.type !== 'heartbeat') setEvents((prev) => [parsed, ...prev].slice(0, 100));
    };
    ws.onerror = () => {
      const es = new EventSource(`${API_BASE}/api/factory/events/stream`);
      es.onmessage = (msg) => {
        const parsed = JSON.parse(msg.data);
        setEvents((prev) => [parsed, ...prev].slice(0, 100));
      };
    };
    return () => ws.close();
  }, []);

  const runEvents = useMemo(() => {
    if (route.page !== 'run') return [];
    return events.filter((e) => e.run_id === route.runId);
  }, [events, route]);

  return (
    <main className="app-shell">
      <header className="top-nav glossy-panel">
        <h1>Factory Control Plane</h1>
      </header>

      <section className="grid-layout with-header-offset">
        <section className="card project-create-card">
          <h2>Create Factory Project</h2>
          <p className="create-subtitle">Quick start with name, goal, and permission posture. Add advanced configuration only if needed.</p>
          <form className="goal-form" onSubmit={createProject}>
            {formError && <p className="error-banner">{formError}</p>}

            <section className="create-section">
              <h3>Basic Information</h3>
              <div className="create-grid two-col">
                <label>Project Name
                  <input value={formState.name} onChange={(e) => updateField('name', e.target.value)} placeholder="Retail demand forecasting" />
                </label>
                <label>Goal
                  <textarea value={formState.goal} onChange={(e) => updateField('goal', e.target.value)} placeholder="Build and ship a production-ready forecasting platform." rows={3} />
                </label>
              </div>
              <label>Description (Optional)
                <textarea value={formState.description} onChange={(e) => updateField('description', e.target.value)} placeholder="Helpful background for the team." rows={2} />
              </label>
            </section>

            <section className="create-section">
              <h3>Business Context</h3>
              <label>Business / Domain Context
                <textarea value={formState.businessContextSummary} onChange={(e) => updateField('businessContextSummary', e.target.value)} placeholder="Key business constraints, user segments, and outcomes." rows={3} />
              </label>
              <p className="help-text">Additional context helps planning quality, but it is optional.</p>
            </section>

            <section className="create-section">
              <h3>Technical Preferences</h3>
              <div className="create-grid three-col">
                <label>Backend Language<input value={formState.backendLanguage} onChange={(e) => updateField('backendLanguage', e.target.value)} /></label>
                <label>Backend Framework<input value={formState.backendFramework} onChange={(e) => updateField('backendFramework', e.target.value)} /></label>
                <label>Frontend Framework<input value={formState.frontendFramework} onChange={(e) => updateField('frontendFramework', e.target.value)} /></label>
                <label>Database<input value={formState.database} onChange={(e) => updateField('database', e.target.value)} /></label>
                <label>Message Queue<input value={formState.messageQueue} onChange={(e) => updateField('messageQueue', e.target.value)} /></label>
                <label>Testing Framework<input value={formState.testingFramework} onChange={(e) => updateField('testingFramework', e.target.value)} /></label>
                <label>Lint / Static Analysis<input value={formState.linting} onChange={(e) => updateField('linting', e.target.value)} /></label>
                <label>Build Tool<input value={formState.buildTool} onChange={(e) => updateField('buildTool', e.target.value)} /></label>
                <label>Auth Preference<input value={formState.auth} onChange={(e) => updateField('auth', e.target.value)} /></label>
                <label>Observability Preference<input value={formState.observability} onChange={(e) => updateField('observability', e.target.value)} /></label>
              </div>
              <label>Additional Technical Notes
                <textarea value={formState.technicalNotes} onChange={(e) => updateField('technicalNotes', e.target.value)} rows={2} />
              </label>
            </section>

            <section className="create-section">
              <h3>Architecture Preferences</h3>
              <div className="create-grid two-col">
                <label>Architecture Style<input value={formState.architectureStyle} onChange={(e) => updateField('architectureStyle', e.target.value)} /></label>
                <label>Monolith / Microservices<input value={formState.systemShape} onChange={(e) => updateField('systemShape', e.target.value)} placeholder="modular-monolith" /></label>
                <label>Event-driven Preference<input value={formState.eventDriven} onChange={(e) => updateField('eventDriven', e.target.value)} placeholder="yes/no/partial" /></label>
                <label>API Style<input value={formState.apiStyle} onChange={(e) => updateField('apiStyle', e.target.value)} placeholder="REST/GraphQL/gRPC" /></label>
              </div>
              <label>Additional Architecture Notes<textarea value={formState.architectureNotes} onChange={(e) => updateField('architectureNotes', e.target.value)} rows={2} /></label>
            </section>

            <section className="create-section">
              <h3>Deployment Preferences</h3>
              <div className="create-grid two-col">
                <label>Deployment Target<input value={formState.deploymentTarget} onChange={(e) => updateField('deploymentTarget', e.target.value)} placeholder="Kubernetes" /></label>
                <label>Cloud / On-Prem<input value={formState.hosting} onChange={(e) => updateField('hosting', e.target.value)} placeholder="AWS" /></label>
                <label>Environment Expectations<input value={formState.environments} onChange={(e) => updateField('environments', e.target.value)} placeholder="dev/stage/prod" /></label>
              </div>
              <label>Additional Deployment Notes<textarea value={formState.deploymentNotes} onChange={(e) => updateField('deploymentNotes', e.target.value)} rows={2} /></label>
            </section>

            <section className="create-section">
              <h3>Provider Preferences</h3>
              <div className="create-grid two-col">
                <label>Preferred Provider<input value={formState.preferredProvider} onChange={(e) => updateField('preferredProvider', e.target.value)} /></label>
                <label>Preferred Model<input value={formState.preferredModel} onChange={(e) => updateField('preferredModel', e.target.value)} /></label>
                <label>Quality vs Cost<input value={formState.optimizationGoal} onChange={(e) => updateField('optimizationGoal', e.target.value)} placeholder="balanced-quality" /></label>
              </div>
              <label>Additional Provider Notes<textarea value={formState.providerNotes} onChange={(e) => updateField('providerNotes', e.target.value)} rows={2} /></label>
            </section>

            <section className="create-section">
              <h3>Permission Posture</h3>
              <p className="help-text">Autonomous: normal workspace-local actions. Balanced: safer defaults. Restricted: approval-heavy.</p>
              <div className="posture-group">
                {['autonomous', 'balanced', 'restricted'].map((posture) => (
                  <label key={posture} className="posture-option">
                    <input
                      type="radio"
                      name="permission-posture"
                      value={posture}
                      checked={formState.permissionPosture === posture}
                      onChange={(e) => updateField('permissionPosture', e.target.value)}
                    />
                    <span>{posture[0].toUpperCase() + posture.slice(1)}</span>
                  </label>
                ))}
              </div>
            </section>

            <section className="create-section">
              <button className="btn-secondary" type="button" onClick={() => setShowAdvanced((prev) => !prev)}>
                {showAdvanced ? 'Hide Advanced Policy' : 'Show Advanced Policy'}
              </button>
              {showAdvanced && (
                <div className="advanced-panel">
                  <h3>Advanced Policy</h3>
                  <div className="create-grid two-col">
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.allowWorkspaceWrites} onChange={(e) => updateAdvancedField('allowWorkspaceWrites', e.target.checked)} />Allow workspace writes</label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.allowWorkspaceDeletes} onChange={(e) => updateAdvancedField('allowWorkspaceDeletes', e.target.checked)} />Allow workspace deletes</label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.allowDependencyInstallProjectEnv} onChange={(e) => updateAdvancedField('allowDependencyInstallProjectEnv', e.target.checked)} />Allow dependency install in project environment</label>
                    <label>Max auto-delete file count<input type="number" min="0" value={formState.maxAutoDeleteFileCount} onChange={(e) => updateAdvancedField('maxAutoDeleteFileCount', e.target.value)} /></label>
                    <label>Protected paths (one per line)<textarea rows={3} value={formState.protectedPaths} onChange={(e) => updateAdvancedField('protectedPaths', e.target.value)} /></label>
                    <label>Allowed command prefixes (one per line)<textarea rows={3} value={formState.allowedCommandPrefixes} onChange={(e) => updateAdvancedField('allowedCommandPrefixes', e.target.value)} /></label>
                    <label>Blocked command patterns (one per line)<textarea rows={3} value={formState.blockedCommandPatterns} onChange={(e) => updateAdvancedField('blockedCommandPatterns', e.target.value)} /></label>
                    <label>Allowed network domains (one per line)<textarea rows={3} value={formState.allowedNetworkDomains} onChange={(e) => updateAdvancedField('allowedNetworkDomains', e.target.value)} /></label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.requireApprovalForGitHistoryRewrite} onChange={(e) => updateAdvancedField('requireApprovalForGitHistoryRewrite', e.target.checked)} />Require approval for git history rewrite</label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.requireApprovalForExternalMutation} onChange={(e) => updateAdvancedField('requireApprovalForExternalMutation', e.target.checked)} />Require approval for external mutation</label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.requireQualitySignoff} onChange={(e) => updateAdvancedField('requireQualitySignoff', e.target.checked)} />Require quality signoff</label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.allowRemotePush} onChange={(e) => updateAdvancedField('allowRemotePush', e.target.checked)} />Allow remote push</label>
                    <label className="inline-checkbox"><input type="checkbox" checked={formState.allowPrCreation} onChange={(e) => updateAdvancedField('allowPrCreation', e.target.checked)} />Allow PR creation</label>
                  </div>
                </div>
              )}
            </section>

            <div className="create-action-bar">
              <button className="btn" type="submit">Create Project</button>
            </div>
          </form>
        </section>

        <section className="glossy-panel card">
          <h2>Projects</h2>
          <ul className="goal-list" style={{ marginTop: 10 }}>
            {projects.map((project) => (
              <li key={project.id} className="goal-item glossy-panel">
                <div>
                  <strong>{project.name}</strong>
                  <p className="muted">{project.goal}</p>
                  <p className="muted">Policy: {project.permission_posture}</p>
                </div>
                <button className="btn-secondary" onClick={() => createRun(project.id)}>Start Run</button>
              </li>
            ))}
          </ul>
        </section>

        <section className="glossy-panel card">
          <h2>Run Dashboard</h2>
          <div className="stats-grid">
            <div className="stat-card"><h3>Status</h3><p>{route.page === 'run' ? 'active' : 'idle'}</p></div>
            <div className="stat-card"><h3>Confidence</h3><p>{runEvents.length > 3 ? 'rising' : 'warming up'}</p></div>
            <div className="stat-card"><h3>Risk</h3><p>{runEvents.some((e) => e.severity === 'error') ? 'elevated' : 'stable'}</p></div>
            <div className="stat-card"><h3>Evidence</h3><p>{runEvents.filter((e) => e.event_type?.includes('runtime.command')).length} items</p></div>
          </div>
          <h3>Tool Action Stream</h3>
          <table className="events-table">
            <thead><tr><th>Type</th><th>Severity</th><th>Task</th></tr></thead>
            <tbody>
              {(route.page === 'run' ? runEvents : events).slice(0, 12).map((event) => (
                <tr key={event.event_id || `${event.event_type}-${event.timestamp}`}>
                  <td>{event.event_type}</td><td>{event.severity || 'info'}</td><td>{event.task_id || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </section>
    </main>
  );
}
