from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from aadvin_core_agent.persistence.factory_models import ArtifactRecord, EvidenceRecord, FactoryTaskRecord

DEFAULT_REQUIREMENTS: dict[str, list[str]] = {
    "implementation": ["tests", "lint"],
    "release_prep": ["integration", "security"],
}


@dataclass(slots=True)
class ValidationResult:
    satisfied: bool
    required: list[str]
    provided: list[str]


class ValidationService:
    def required_for(self, task: FactoryTaskRecord) -> list[str]:
        if task.evidence_requirements_json and task.evidence_requirements_json.get("required"):
            return list(task.evidence_requirements_json["required"])
        return DEFAULT_REQUIREMENTS.get(task.type, ["execution"])

    def validate(self, db: Session, *, task: FactoryTaskRecord, validator_outputs: dict[str, dict[str, Any]]) -> ValidationResult:
        required = self.required_for(task)
        provided: list[str] = []
        for evidence_type, payload in validator_outputs.items():
            status = "passed" if bool(payload.get("passed")) else "failed"
            artifact_id = f"artifact-{uuid.uuid4().hex[:10]}"
            content = str(payload)
            db.add(
                ArtifactRecord(
                    id=artifact_id,
                    project_id=task.project_id,
                    goal_run_id=task.goal_run_id,
                    producer_task_id=task.id,
                    artifact_type=f"validator_{evidence_type}",
                    title=f"{task.id}:{evidence_type}",
                    description="validator output",
                    storage_uri=f"inline://{artifact_id}",
                    content_hash=hashlib.sha256(content.encode()).hexdigest(),
                    metadata_json=payload,
                )
            )
            db.add(
                EvidenceRecord(
                    id=f"ev-{uuid.uuid4().hex[:12]}",
                    project_id=task.project_id,
                    goal_run_id=task.goal_run_id,
                    task_id=task.id,
                    evidence_type=evidence_type,
                    status=status,
                    source_artifact_id=artifact_id,
                    validator_name=payload.get("validator", "default_validator"),
                    summary=payload.get("summary", ""),
                    machine_readable_payload_json=payload,
                )
            )
            if status == "passed":
                provided.append(evidence_type)
        satisfied = all(req in provided for req in required)
        return ValidationResult(satisfied=satisfied, required=required, provided=provided)
