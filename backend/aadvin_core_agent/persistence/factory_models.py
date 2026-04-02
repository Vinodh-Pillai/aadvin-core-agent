"""Expanded persistence model for autonomous factory entities."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from aadvin_core_agent.persistence.database import Base


class ProjectRecord(Base):
    __tablename__ = "factory_projects"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    goal: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    business_context: Mapped[dict] = mapped_column(JSON, default=dict)
    technical_preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    architecture_preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    deployment_preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    approval_policy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_policy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GoalRunRecord(Base):
    __tablename__ = "factory_goal_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("factory_projects.id"), index=True)
    root_goal_text: Mapped[str] = mapped_column(Text)
    triggering_user_action: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), index=True, default="created")
    current_phase: Mapped[str] = mapped_column(String(64), default="planning")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)
    budget_used: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    latest_compaction_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TeamRecord(Base):
    __tablename__ = "factory_teams"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("factory_projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    coordination_policy_json: Mapped[dict] = mapped_column(JSON, default=dict)
    shared_memory_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PersonaRecord(Base):
    __tablename__ = "factory_personas"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    purpose: Mapped[str] = mapped_column(Text, default="")
    behavior_style: Mapped[str] = mapped_column(String(128), default="balanced")
    operating_constraints_json: Mapped[dict] = mapped_column(JSON, default=dict)
    escalation_tendencies_json: Mapped[dict] = mapped_column(JSON, default=dict)
    artifact_expectations_json: Mapped[dict] = mapped_column(JSON, default=dict)
    quality_bar: Mapped[str] = mapped_column(String(64), default="standard")
    domain_specialization_json: Mapped[dict] = mapped_column(JSON, default=dict)
    examples_playbook_json: Mapped[dict] = mapped_column(JSON, default=dict)
    default_model_strategy_json: Mapped[dict] = mapped_column(JSON, default=dict)
    default_tool_strategy_json: Mapped[dict] = mapped_column(JSON, default=dict)
    editable: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AgentRecord(Base):
    __tablename__ = "factory_agents"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("factory_teams.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    persona_id: Mapped[str | None] = mapped_column(ForeignKey("factory_personas.id"), nullable=True)
    role: Mapped[str] = mapped_column(String(64), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    capabilities_json: Mapped[dict] = mapped_column(JSON, default=dict)
    allowed_tool_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    blocked_tool_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    provider_profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cost_profile_json: Mapped[dict] = mapped_column(JSON, default=dict)
    latency_profile_json: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence_profile_json: Mapped[dict] = mapped_column(JSON, default=dict)
    max_concurrency: Mapped[int] = mapped_column(Integer, default=1)
    scheduling_affinity_json: Mapped[dict] = mapped_column(JSON, default=dict)
    memory_scope_json: Mapped[dict] = mapped_column(JSON, default=dict)
    policy_scope_json: Mapped[dict] = mapped_column(JSON, default=dict)
    state: Mapped[str] = mapped_column(String(64), default="idle", index=True)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FactoryTaskRecord(Base):
    __tablename__ = "factory_tasks"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_run_id: Mapped[str] = mapped_column(String(64), index=True)
    team_id: Mapped[str] = mapped_column(String(64), index=True)
    parent_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    root_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    type: Mapped[str] = mapped_column(String(64), index=True)
    subtype: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    input_payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    acceptance_criteria_json: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_requirements_json: Mapped[dict] = mapped_column(JSON, default=dict)
    assigned_agent_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    complexity_score: Mapped[float] = mapped_column(Float, default=0.0)
    uncertainty_score: Mapped[float] = mapped_column(Float, default=0.0)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)
    model_strategy_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), index=True, default="draft")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    output_summary: Mapped[str] = mapped_column(Text, default="")
    output_artifact_ids: Mapped[list] = mapped_column(JSON, default=list)
    lineage_json: Mapped[dict] = mapped_column(JSON, default=dict)
    audit_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FactoryTaskDependencyRecord(Base):
    __tablename__ = "factory_task_dependencies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), index=True)
    depends_on_task_id: Mapped[str] = mapped_column(String(64), index=True)
    dependency_type: Mapped[str] = mapped_column(String(32), default="hard")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FactoryEventRecord(Base):
    __tablename__ = "factory_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_run_id: Mapped[str] = mapped_column(String(64), index=True)
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(128), index=True)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    emitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ArtifactRecord(Base):
    __tablename__ = "factory_artifacts"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_run_id: Mapped[str] = mapped_column(String(64), index=True)
    producer_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    artifact_type: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    storage_uri: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    content_hash: Mapped[str] = mapped_column(String(128), index=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    semantic_tags_json: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes_artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EvidenceRecord(Base):
    __tablename__ = "factory_evidence"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_run_id: Mapped[str] = mapped_column(String(64), index=True)
    task_id: Mapped[str] = mapped_column(String(64), index=True)
    evidence_type: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    source_artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    validator_name: Mapped[str] = mapped_column(String(128))
    summary: Mapped[str] = mapped_column(Text, default="")
    machine_readable_payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class WorkspaceRecord(Base):
    __tablename__ = "factory_workspaces"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    root_path: Mapped[str] = mapped_column(Text)
    execution_backend_type: Mapped[str] = mapped_column(String(64), default="local")
    current_branch: Mapped[str] = mapped_column(String(128), default="main")
    current_worktree_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    sandbox_mode: Mapped[str] = mapped_column(String(64), default="workspace-write")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class RuntimeSessionRecord(Base):
    __tablename__ = "factory_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_run_id: Mapped[str] = mapped_column(String(64), index=True)
    agent_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    session_type: Mapped[str] = mapped_column(String(64), default="shell")
    cwd: Mapped[str] = mapped_column(Text)
    environment_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), index=True, default="created")
    transcript_artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resumed_from_session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PermissionRequestRecord(Base):
    __tablename__ = "factory_permission_requests"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_run_id: Mapped[str] = mapped_column(String(64), index=True)
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    request_type: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(Text)
    urgency: Mapped[str] = mapped_column(String(32), default="normal")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    options_json: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_context_artifact_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), index=True, default="open")
    resolved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolution_payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FactoryTaskLeaseRecord(Base):
    __tablename__ = "factory_task_leases"
    lease_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64), index=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(32), index=True, default="active")


class NodeAgentRegistrationRecord(Base):
    __tablename__ = "factory_node_agents"
    node_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    capabilities_json: Mapped[dict] = mapped_column(JSON, default=dict)
    tools_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), index=True, default="offline")
    last_heartbeat: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    endpoint_url: Mapped[str] = mapped_column(Text, default="")
    auth_config_json: Mapped[dict] = mapped_column(JSON, default=dict)


class UnifiedEventRecord(Base):
    __tablename__ = "factory_unified_events"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    timestamp: Mapped[str] = mapped_column(String(40), index=True)
    source: Mapped[str] = mapped_column(String(128), index=True)
    project_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(128), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="info")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    trace_json: Mapped[dict] = mapped_column(JSON, default=dict)


Index("ix_factory_tasks_run_status", FactoryTaskRecord.goal_run_id, FactoryTaskRecord.status)
Index("ix_factory_events_run_time", FactoryEventRecord.goal_run_id, FactoryEventRecord.emitted_at)
Index("ix_factory_dependency_task", FactoryTaskDependencyRecord.task_id, FactoryTaskDependencyRecord.depends_on_task_id)
Index("ix_factory_artifacts_task_type", ArtifactRecord.project_id, ArtifactRecord.producer_task_id, ArtifactRecord.artifact_type)
Index("ix_factory_evidence_task_status", EvidenceRecord.task_id, EvidenceRecord.evidence_type, EvidenceRecord.status)
Index("ix_factory_permissions_unresolved", PermissionRequestRecord.status, PermissionRequestRecord.project_id, PermissionRequestRecord.goal_run_id)
Index("ix_factory_task_leases_run_status", FactoryTaskLeaseRecord.run_id, FactoryTaskLeaseRecord.status)
Index("ix_factory_unified_events_project_run_time", UnifiedEventRecord.project_id, UnifiedEventRecord.run_id, UnifiedEventRecord.timestamp)
