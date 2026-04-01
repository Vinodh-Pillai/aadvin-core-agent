"""Expanded persistence model for autonomous factory entities."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text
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


Index("ix_factory_tasks_run_status", FactoryTaskRecord.goal_run_id, FactoryTaskRecord.status)
Index("ix_factory_events_run_time", FactoryEventRecord.goal_run_id, FactoryEventRecord.emitted_at)
Index("ix_factory_dependency_task", FactoryTaskDependencyRecord.task_id, FactoryTaskDependencyRecord.depends_on_task_id)
