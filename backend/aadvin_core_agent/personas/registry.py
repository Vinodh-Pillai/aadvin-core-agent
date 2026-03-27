"""Persona registry with versioning, rollback, and audit logging."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

from aadvin_core_agent.persistence.database import PersonaAuditRecord, PersonaVersionRecord


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


REQUIRED_PERSONA_FIELDS = {
    "agent_id",
    "display_name",
    "tier",
    "role_summary",
    "authority_scope",
    "behavioral_constraints",
    "persona_prompt",
    "default_model_profile",
    "review_policy",
    "status",
}


def _persona_template(agent_id: str, display_name: str, tier: str, role_summary: str) -> dict[str, Any]:
    return {
        "agent_id": agent_id,
        "display_name": display_name,
        "tier": tier,
        "role_summary": role_summary,
        "authority_scope": {
            "can_read_artifacts": ["*"],
            "can_write_artifacts": [],
            "can_invoke_agents": [],
            "must_route_conflicts_to": "consensus_agent",
            "must_route_artifact_access_to": "artifact_retrieval_agent",
        },
        "behavioral_constraints": [
            "Use artifact references with explicit version identifiers.",
            "Never request HITL directly; route through ConsensusAgent.",
        ],
        "persona_prompt": f"You are {display_name}. Stay within scope and return structured outputs only.",
        "default_model_profile": "balanced",
        "review_policy": "new-runs-only",
        "status": "active",
    }


DEFAULT_PERSONAS: list[dict[str, Any]] = [
    _persona_template("global_orchestrator", "GlobalOrchestrator", "infrastructure", "Global workflow and runtime coordinator."),
    _persona_template("artifact_retrieval_agent", "ArtifactRetrievalAgent", "infrastructure", "Sole artifact read/write and git-backed memory access layer."),
    _persona_template("consensus_agent", "ConsensusAgent", "infrastructure", "Conflict resolver and only HITL escalation authority."),
    _persona_template("requirements_builder", "RequirementsBuilder", "discovery", "Builds structured requirements from brief and approved artifacts."),
    _persona_template("product_owner", "ProductOwner", "discovery", "Prioritizes scope and acceptance criteria."),
    _persona_template("solution_architect", "SolutionArchitect", "design", "Produces high-level architecture and constraints."),
    _persona_template("technical_architect", "TechnicalArchitect", "design", "Produces low-level design and integration details."),
    _persona_template("test_builder", "TestBuilder", "test_ux", "Defines test strategy and test cases."),
    _persona_template("uiux_builder", "UIUXBuilder", "test_ux", "Builds UX/UI strategy and interaction plans."),
    _persona_template("test_developer", "TestDeveloper", "test_ux", "Implements test automation."),
    _persona_template("planner", "Planner", "build_loop", "Creates incremental implementation plans."),
    _persona_template("executor", "Executor", "build_loop", "Executes host actions and writes implementation artifacts."),
    _persona_template("validator", "Validator", "build_loop", "Validates quality gates, tests, and contracts."),
    _persona_template("cicd_orchestrator", "CICDOrchestrator", "release", "Coordinates release pipeline and gating."),
    _persona_template("observability_agent", "ObservabilityAgent", "release", "Monitors signals and release health."),
    _persona_template("dependency_sentinel", "DependencySentinel", "additional", "Guards dependency graph and blast radius."),
    _persona_template("security_agent", "SecurityAgent", "additional", "Performs security reviews and policy checks."),
    _persona_template("documentation_agent", "DocumentationAgent", "additional", "Produces and validates documentation artifacts."),
    _persona_template("drift_monitor", "DriftMonitor", "additional", "Detects requirement/design/contract/runtime drift."),
]


class PersonaRegistry:
    def __init__(self, session_factory) -> None:
        self._session_factory = session_factory

    def ensure_defaults(self) -> None:
        with self._session_factory() as session:
            existing = {row[0] for row in session.query(PersonaVersionRecord.agent_id).distinct().all()}
            for persona in DEFAULT_PERSONAS:
                if persona["agent_id"] in existing:
                    continue
                session.add(
                    PersonaVersionRecord(
                        agent_id=persona["agent_id"],
                        version=1,
                        status="active",
                        payload_json=copy.deepcopy(persona),
                        change_note="bootstrap default persona",
                        is_active=True,
                        created_by="system",
                    )
                )
                session.add(
                    PersonaAuditRecord(
                        agent_id=persona["agent_id"],
                        action="bootstrap",
                        actor="system",
                        payload_json={"version": 1, "timestamp": _utc_now()},
                    )
                )
            session.commit()

    def list_personas(self, query: str = "") -> list[dict[str, Any]]:
        q = query.strip().lower()
        with self._session_factory() as session:
            rows = (
                session.query(PersonaVersionRecord)
                .filter(PersonaVersionRecord.is_active.is_(True))
                .order_by(PersonaVersionRecord.agent_id.asc())
                .all()
            )
            items = []
            for row in rows:
                payload = dict(row.payload_json or {})
                payload["version"] = row.version
                payload["updated_at"] = row.created_at.isoformat()
                if q and q not in payload.get("agent_id", "").lower() and q not in payload.get("display_name", "").lower():
                    continue
                items.append(payload)
            return items

    def get_persona(self, agent_id: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = (
                session.query(PersonaVersionRecord)
                .filter(PersonaVersionRecord.agent_id == agent_id, PersonaVersionRecord.is_active.is_(True))
                .one_or_none()
            )
            if row is None:
                return None
            payload = dict(row.payload_json or {})
            payload["version"] = row.version
            payload["updated_at"] = row.created_at.isoformat()
            payload["history"] = [
                {
                    "version": r.version,
                    "status": r.status,
                    "is_active": r.is_active,
                    "created_by": r.created_by,
                    "change_note": r.change_note,
                    "created_at": r.created_at.isoformat(),
                }
                for r in session.query(PersonaVersionRecord)
                .filter(PersonaVersionRecord.agent_id == agent_id)
                .order_by(PersonaVersionRecord.version.desc())
                .all()
            ]
            return payload

    def validate_payload(self, payload: dict[str, Any]) -> list[str]:
        missing = sorted(REQUIRED_PERSONA_FIELDS - set(payload.keys()))
        errors = [f"missing field: {field}" for field in missing]
        authority = payload.get("authority_scope")
        if not isinstance(authority, dict):
            errors.append("authority_scope must be an object")
        else:
            if authority.get("must_route_conflicts_to") != "consensus_agent":
                errors.append("must_route_conflicts_to must be consensus_agent")
            if authority.get("must_route_artifact_access_to") != "artifact_retrieval_agent":
                errors.append("must_route_artifact_access_to must be artifact_retrieval_agent")
        if payload.get("status") not in {"active", "disabled", "draft"}:
            errors.append("status must be active|disabled|draft")
        return errors

    def save_new_version(self, agent_id: str, payload: dict[str, Any], *, actor: str = "api", change_note: str = "") -> dict[str, Any]:
        errors = self.validate_payload(payload)
        if errors:
            return {"ok": False, "errors": errors}

        with self._session_factory() as session:
            versions = (
                session.query(PersonaVersionRecord)
                .filter(PersonaVersionRecord.agent_id == agent_id)
                .order_by(PersonaVersionRecord.version.desc())
                .all()
            )
            next_version = (versions[0].version + 1) if versions else 1
            make_active = payload.get("status") == "active"
            if make_active:
                for row in versions:
                    row.is_active = False
            row = PersonaVersionRecord(
                agent_id=agent_id,
                version=next_version,
                status=str(payload.get("status", "draft")),
                payload_json=copy.deepcopy(payload),
                change_note=change_note or "persona update",
                is_active=make_active or not versions,
                created_by=actor,
            )
            session.add(row)
            session.add(
                PersonaAuditRecord(
                    agent_id=agent_id,
                    action="version_created",
                    actor=actor,
                    payload_json={"version": next_version, "change_note": change_note, "timestamp": _utc_now()},
                )
            )
            session.commit()
            return {"ok": True, "agent_id": agent_id, "version": next_version, "is_active": row.is_active}

    def rollback(self, agent_id: str, target_version: int, *, actor: str = "api") -> dict[str, Any]:
        with self._session_factory() as session:
            versions = (
                session.query(PersonaVersionRecord)
                .filter(PersonaVersionRecord.agent_id == agent_id)
                .order_by(PersonaVersionRecord.version.asc())
                .all()
            )
            target = next((v for v in versions if v.version == target_version), None)
            if target is None:
                return {"ok": False, "error": "target version not found"}
            for row in versions:
                row.is_active = row.version == target_version
            session.add(
                PersonaAuditRecord(
                    agent_id=agent_id,
                    action="rollback",
                    actor=actor,
                    payload_json={"target_version": target_version, "timestamp": _utc_now()},
                )
            )
            session.commit()
            return {"ok": True, "agent_id": agent_id, "active_version": target_version}
