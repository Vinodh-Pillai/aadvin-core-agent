import test from 'node:test';
import assert from 'node:assert/strict';

import { normalizeProjectCreatePayload } from './projectPayload.js';

test('normalizeProjectCreatePayload builds complete minimal payload', () => {
  const payload = normalizeProjectCreatePayload({ name: 'Quick Start', goal: 'Ship quickly' });

  assert.deepEqual(payload, {
    name: 'Quick Start',
    goal: 'Ship quickly',
    description: '',
    business_context: {},
    technical_preferences: {},
    architecture_preferences: {},
    deployment_preferences: {},
    provider_preferences: {},
    permission_posture: 'autonomous',
    advanced_policy_json: {},
  });
});

test('normalizeProjectCreatePayload maps advanced and nested preferences', () => {
  const payload = normalizeProjectCreatePayload({
    name: 'Rich',
    goal: 'Goal',
    description: 'Detailed',
    businessContextSummary: 'Retail optimization',
    backendLanguage: 'python',
    backendFramework: 'fastapi',
    frontendFramework: 'react',
    database: 'postgres',
    messageQueue: 'kafka',
    testingFramework: 'pytest',
    linting: 'ruff',
    buildTool: 'poetry',
    auth: 'oidc',
    observability: 'otel',
    technicalNotes: 'Strong CI/CD',
    architectureStyle: 'layered',
    systemShape: 'modular-monolith',
    eventDriven: 'partial',
    apiStyle: 'rest',
    architectureNotes: 'domain boundaries',
    deploymentTarget: 'kubernetes',
    hosting: 'aws',
    environments: 'dev/stage/prod',
    deploymentNotes: 'blue-green',
    preferredProvider: 'openai',
    preferredModel: 'gpt-5',
    optimizationGoal: 'quality',
    providerNotes: 'high confidence output',
    permissionPosture: 'restricted',
    advancedTouched: true,
    allowWorkspaceWrites: true,
    allowWorkspaceDeletes: false,
    allowDependencyInstallProjectEnv: true,
    maxAutoDeleteFileCount: '20',
    protectedPaths: 'src/core\nsrc/runtime',
    allowedCommandPrefixes: 'npm\npytest',
    blockedCommandPatterns: 'rm -rf\ngit push --force',
    allowedNetworkDomains: 'pypi.org\nnpmjs.org',
    requireApprovalForGitHistoryRewrite: true,
    requireApprovalForExternalMutation: true,
    requireQualitySignoff: true,
    allowRemotePush: true,
    allowPrCreation: true,
  });

  assert.equal(payload.business_context.summary, 'Retail optimization');
  assert.equal(payload.technical_preferences.backend.language, 'python');
  assert.equal(payload.technical_preferences.frontend.framework, 'react');
  assert.equal(payload.architecture_preferences.system_shape, 'modular-monolith');
  assert.equal(payload.deployment_preferences.hosting, 'aws');
  assert.equal(payload.provider_preferences.preferred_model, 'gpt-5');
  assert.equal(payload.permission_posture, 'restricted');
  assert.deepEqual(payload.advanced_policy_json.protected_paths, ['src/core', 'src/runtime']);
  assert.equal(payload.advanced_policy_json.max_auto_delete_file_count, 20);
});

test('normalizeProjectCreatePayload keeps advanced policy empty when untouched', () => {
  const payload = normalizeProjectCreatePayload({
    name: 'Simple',
    goal: 'Only required fields',
    permissionPosture: 'balanced',
  });

  assert.equal(payload.permission_posture, 'balanced');
  assert.deepEqual(payload.advanced_policy_json, {});
});
