"""Repository layer for first-class factory domain entities.

This module is intentionally additive to preserve legacy goal/task paths while
providing explicit repositories for the production domain model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from aadvin_core_agent.persistence.factory_models import (
    AgentRecord,
    ArtifactRecord,
    EvidenceRecord,
    FactoryEventRecord,
    FactoryTaskDependencyRecord,
    FactoryTaskRecord,
    GoalRunRecord,
    PermissionRequestRecord,
    PersonaRecord,
    ProjectRecord,
    RuntimeSessionRecord,
    TeamRecord,
    WorkspaceRecord,
)

T = TypeVar("T")


@dataclass(slots=True)
class BaseRepository(Generic[T]):
    session_factory: sessionmaker
    model: type[T]

    def get(self, entity_id: Any) -> T | None:
        with self.session_factory() as db:
            return db.get(self.model, entity_id)

    def add(self, **values: Any) -> T:
        with self.session_factory() as db:
            entity = self.model(**values)
            db.add(entity)
            db.commit()
            db.refresh(entity)
            return entity

    def list(self, **filters: Any) -> list[T]:
        with self.session_factory() as db:
            stmt = select(self.model)
            for key, value in filters.items():
                stmt = stmt.where(getattr(self.model, key) == value)
            return list(db.scalars(stmt).all())


class ProjectRepository(BaseRepository[ProjectRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, ProjectRecord)


class GoalRunRepository(BaseRepository[GoalRunRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, GoalRunRecord)


class TeamRepository(BaseRepository[TeamRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, TeamRecord)


class AgentRepository(BaseRepository[AgentRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, AgentRecord)


class PersonaRepository(BaseRepository[PersonaRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, PersonaRecord)


class TaskRepository(BaseRepository[FactoryTaskRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, FactoryTaskRecord)


class TaskDependencyRepository(BaseRepository[FactoryTaskDependencyRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, FactoryTaskDependencyRecord)


class ArtifactRepository(BaseRepository[ArtifactRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, ArtifactRecord)


class EvidenceRepository(BaseRepository[EvidenceRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, EvidenceRecord)


class WorkspaceRepository(BaseRepository[WorkspaceRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, WorkspaceRecord)


class SessionRepository(BaseRepository[RuntimeSessionRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, RuntimeSessionRecord)


class PermissionRequestRepository(BaseRepository[PermissionRequestRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, PermissionRequestRecord)


class EventRepository(BaseRepository[FactoryEventRecord]):
    def __init__(self, session_factory: sessionmaker):
        super().__init__(session_factory, FactoryEventRecord)
