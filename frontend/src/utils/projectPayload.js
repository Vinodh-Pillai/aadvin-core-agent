const NON_EMPTY_POSTURES = new Set(['autonomous', 'balanced', 'restricted']);

function trimString(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function splitLines(value) {
  return trimString(value)
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function isNonEmptyObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length > 0;
}

function compactObject(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  const next = {};
  Object.entries(value).forEach(([key, entry]) => {
    if (entry === undefined || entry === null) return;
    if (typeof entry === 'string') {
      const trimmed = entry.trim();
      if (trimmed) next[key] = trimmed;
      return;
    }
    if (Array.isArray(entry)) {
      if (entry.length > 0) next[key] = entry;
      return;
    }
    if (typeof entry === 'object') {
      const nested = compactObject(entry);
      if (Object.keys(nested).length > 0) next[key] = nested;
      return;
    }
    next[key] = entry;
  });
  return next;
}

export function normalizeProjectCreatePayload(formState) {
  const name = trimString(formState?.name);
  const goal = trimString(formState?.goal);
  const description = trimString(formState?.description);
  const permissionPosture = NON_EMPTY_POSTURES.has(formState?.permissionPosture)
    ? formState.permissionPosture
    : 'autonomous';

  const businessContext = compactObject({
    summary: formState?.businessContextSummary,
  });

  const technicalPreferences = compactObject({
    backend: {
      language: formState?.backendLanguage,
      framework: formState?.backendFramework,
    },
    frontend: {
      framework: formState?.frontendFramework,
    },
    database: formState?.database,
    message_queue: formState?.messageQueue,
    testing_framework: formState?.testingFramework,
    linting: formState?.linting,
    build_tool: formState?.buildTool,
    auth: formState?.auth,
    observability: formState?.observability,
    notes: formState?.technicalNotes,
  });

  const architecturePreferences = compactObject({
    style: formState?.architectureStyle,
    system_shape: formState?.systemShape,
    event_driven: formState?.eventDriven,
    api_style: formState?.apiStyle,
    notes: formState?.architectureNotes,
  });

  const deploymentPreferences = compactObject({
    target: formState?.deploymentTarget,
    hosting: formState?.hosting,
    environments: formState?.environments,
    notes: formState?.deploymentNotes,
  });

  const providerPreferences = compactObject({
    preferred_provider: formState?.preferredProvider,
    preferred_model: formState?.preferredModel,
    optimization_goal: formState?.optimizationGoal,
    notes: formState?.providerNotes,
  });

  let advancedPolicy = {};
  if (formState?.advancedTouched) {
    advancedPolicy = compactObject({
      allow_workspace_writes: Boolean(formState?.allowWorkspaceWrites),
      allow_workspace_deletes: Boolean(formState?.allowWorkspaceDeletes),
      allow_dependency_install_project_env: Boolean(formState?.allowDependencyInstallProjectEnv),
      max_auto_delete_file_count:
        formState?.maxAutoDeleteFileCount === '' || formState?.maxAutoDeleteFileCount === undefined
          ? undefined
          : Number(formState.maxAutoDeleteFileCount),
      protected_paths: splitLines(formState?.protectedPaths),
      allowed_command_prefixes: splitLines(formState?.allowedCommandPrefixes),
      blocked_command_patterns: splitLines(formState?.blockedCommandPatterns),
      allowed_network_domains: splitLines(formState?.allowedNetworkDomains),
      require_approval_for_git_history_rewrite: Boolean(formState?.requireApprovalForGitHistoryRewrite),
      require_approval_for_external_mutation: Boolean(formState?.requireApprovalForExternalMutation),
      require_quality_signoff: Boolean(formState?.requireQualitySignoff),
      allow_remote_push: Boolean(formState?.allowRemotePush),
      allow_pr_creation: Boolean(formState?.allowPrCreation),
    });
  }

  return {
    name,
    goal,
    description,
    business_context: businessContext,
    technical_preferences: technicalPreferences,
    architecture_preferences: architecturePreferences,
    deployment_preferences: deploymentPreferences,
    provider_preferences: providerPreferences,
    permission_posture: permissionPosture,
    advanced_policy_json: isNonEmptyObject(advancedPolicy) ? advancedPolicy : {},
  };
}
