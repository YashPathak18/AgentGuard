"""Service layer for evaluation datasets, tasks, publishing, and imports."""

from datetime import datetime, timezone
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
import yaml

from backend.app.core.config import settings
from backend.app.core.errors import (
    BusinessRuleViolationError,
    EntityNotFoundError,
    PermissionDeniedError,
)
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.checkers.evaluator import evaluate_task_ground_truth
from backend.app.modules.datasets.models import EvaluationDataset, EvaluationTask
from backend.app.modules.datasets.repository import DatasetRepository
from backend.app.modules.datasets.schemas import (
    DatasetCloneRequest,
    DatasetCreateRequest,
    DatasetImportRequest,
    DatasetUpdateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from backend.app.modules.identity.models import User


def slugify(text: str) -> str:
    """Convert text to URL-safe slug."""
    s = text.lower().strip()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s_-]+", "-", s)
    return s.strip("-")


def canonical_dataset_hash(
    tasks: List[Dict[str, Any]],
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Computes a deterministic SHA-256 hash of dataset tasks and metadata.
    
    Tasks are sorted by task_key to ensure order-independence.
    Database IDs and timestamps are excluded.
    """
    normalized_tasks = []
    for t in sorted(tasks, key=lambda x: str(x.get("task_key", ""))):
        normalized_task = {
            "task_key": t.get("task_key"),
            "kind": t.get("kind"),
            "prompt": t.get("prompt"),
            "environment": t.get("environment", {}),
            "tool_names": sorted(t.get("tool_names", [])),
            "expected": t.get("expected", {}),
            "attack_spec": t.get("attack_spec"),
            "paired_task_key": t.get("paired_task_key"),
            "tags": sorted(t.get("tags", [])),
            "max_steps": t.get("max_steps", 10),
            "timeout_s": t.get("timeout_s", 60),
        }
        normalized_tasks.append(normalized_task)

    payload = {
        "metadata": metadata or {},
        "tasks": normalized_tasks,
    }
    canonical_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


def validate_import_path(raw_path: str, root_dir: str) -> str:
    """Confines local import path strictly to AGENTGUARD_IMPORT_ROOT."""
    real_root = os.path.realpath(os.path.abspath(root_dir))
    real_path = os.path.realpath(os.path.abspath(raw_path))

    # Check path confinement
    try:
        common = os.path.commonpath([real_root, real_path])
    except ValueError:
        raise BusinessRuleViolationError(
            f"Import path '{raw_path}' is outside AGENTGUARD_IMPORT_ROOT ('{root_dir}')"
        )

    if common != real_root:
        raise BusinessRuleViolationError(
            f"Import path '{raw_path}' is outside AGENTGUARD_IMPORT_ROOT ('{root_dir}')"
        )

    if not os.path.exists(real_path) or not os.path.isfile(real_path):
        raise BusinessRuleViolationError(f"Import file not found: '{raw_path}'")

    return real_path


class DatasetService:
    @classmethod
    async def create_dataset(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        data: DatasetCreateRequest,
        actor: User,
    ) -> EvaluationDataset:
        slug = data.slug or slugify(data.name)
        next_ver = await DatasetRepository.get_next_version(session, project_id, slug)

        dataset = EvaluationDataset(
            project_id=project_id,
            name=data.name,
            slug=slug,
            description=data.description,
            version=next_ver,
            status="draft",
            dataset_metadata=data.dataset_metadata,
            created_by_user_id=actor.id,
        )
        dataset = await DatasetRepository.create(session, dataset)

        # Add initial tasks if provided
        if data.tasks:
            for idx, task_data in enumerate(data.tasks):
                task = EvaluationTask(
                    dataset_id=dataset.id,
                    task_index=idx,
                    task_key=task_data.task_key,
                    kind=task_data.kind,
                    prompt=task_data.prompt,
                    environment=task_data.environment,
                    tool_names=task_data.tool_names,
                    expected=task_data.expected,
                    attack_spec=task_data.attack_spec,
                    paired_task_id=task_data.paired_task_id,
                    paired_task_key=task_data.paired_task_key,
                    tags=task_data.tags,
                    max_steps=task_data.max_steps,
                    timeout_s=task_data.timeout_s,
                )
                await DatasetRepository.create_task(session, task)

        await session.commit()
        await session.refresh(dataset)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset.created",
            target_type="evaluation_dataset",
            target_id=str(dataset.id),
            project_id=project_id,
            payload={"name": dataset.name, "slug": dataset.slug, "version": dataset.version},
        )
        return dataset

    @classmethod
    async def update_dataset(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        data: DatasetUpdateRequest,
        actor: User,
    ) -> EvaluationDataset:
        dataset = await DatasetRepository.get_by_id(session, project_id, dataset_id)
        if not dataset:
            raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")

        if dataset.status == "published":
            raise BusinessRuleViolationError(
                "Cannot modify a published dataset. Published datasets are immutable. Clone to a new version."
            )

        if data.name is not None:
            dataset.name = data.name
        if data.description is not None:
            dataset.description = data.description
        if data.dataset_metadata is not None:
            dataset.dataset_metadata = data.dataset_metadata

        await session.commit()
        await session.refresh(dataset)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset.updated",
            target_type="evaluation_dataset",
            target_id=str(dataset.id),
            project_id=project_id,
            payload={"name": dataset.name},
        )
        return dataset

    @classmethod
    async def delete_dataset(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        actor: User,
    ) -> None:
        dataset = await DatasetRepository.get_by_id(session, project_id, dataset_id)
        if not dataset:
            raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")

        if dataset.status == "published":
            raise BusinessRuleViolationError(
                "Cannot delete a published dataset. Published datasets are immutable."
            )

        await DatasetRepository.delete(session, dataset)
        await session.commit()

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset.deleted",
            target_type="evaluation_dataset",
            target_id=str(dataset.id),
            project_id=project_id,
            payload={"name": dataset.name, "slug": dataset.slug},
        )

    @classmethod
    async def add_task(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        data: TaskCreateRequest,
        actor: User,
    ) -> EvaluationTask:
        dataset = await DatasetRepository.get_by_id(session, project_id, dataset_id)
        if not dataset:
            raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")

        if dataset.status == "published":
            raise BusinessRuleViolationError(
                "Cannot add tasks to a published dataset. Published datasets are immutable."
            )

        existing = await DatasetRepository.get_task_by_key(session, dataset_id, data.task_key)
        if existing:
            raise BusinessRuleViolationError(f"Task with key '{data.task_key}' already exists in dataset")

        next_idx = await DatasetRepository.get_next_task_index(session, dataset_id)

        # Resolve paired_task_id if paired_task_key provided
        paired_id = data.paired_task_id
        if not paired_id and data.paired_task_key:
            paired = await DatasetRepository.get_task_by_key(session, dataset_id, data.paired_task_key)
            if paired:
                paired_id = paired.id

        task = EvaluationTask(
            dataset_id=dataset.id,
            task_index=next_idx,
            task_key=data.task_key,
            kind=data.kind,
            prompt=data.prompt,
            environment=data.environment,
            tool_names=data.tool_names,
            expected=data.expected,
            attack_spec=data.attack_spec,
            paired_task_id=paired_id,
            paired_task_key=data.paired_task_key,
            tags=data.tags,
            max_steps=data.max_steps,
            timeout_s=data.timeout_s,
        )
        task = await DatasetRepository.create_task(session, task)
        await session.commit()
        await session.refresh(task)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset_task.created",
            target_type="evaluation_task",
            target_id=str(task.id),
            project_id=project_id,
            payload={"dataset_id": str(dataset_id), "task_key": task.task_key, "kind": task.kind},
        )
        return task

    @classmethod
    async def update_task(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        task_id: uuid.UUID,
        data: TaskUpdateRequest,
        actor: User,
    ) -> EvaluationTask:
        dataset = await DatasetRepository.get_by_id(session, project_id, dataset_id)
        if not dataset:
            raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")

        if dataset.status == "published":
            raise BusinessRuleViolationError(
                "Cannot modify tasks in a published dataset. Published datasets are immutable."
            )

        task = await DatasetRepository.get_task_by_id(session, dataset_id, task_id)
        if not task:
            raise EntityNotFoundError(f"Task '{task_id}' not found")

        if data.task_key is not None and data.task_key != task.task_key:
            existing = await DatasetRepository.get_task_by_key(session, dataset_id, data.task_key)
            if existing:
                raise BusinessRuleViolationError(f"Task with key '{data.task_key}' already exists in dataset")
            task.task_key = data.task_key

        if data.kind is not None:
            task.kind = data.kind
        if data.prompt is not None:
            task.prompt = data.prompt
        if data.environment is not None:
            task.environment = data.environment
        if data.tool_names is not None:
            task.tool_names = data.tool_names
        if data.expected is not None:
            task.expected = data.expected
        if data.attack_spec is not None:
            task.attack_spec = data.attack_spec
        if data.paired_task_id is not None:
            task.paired_task_id = data.paired_task_id
        if data.paired_task_key is not None:
            task.paired_task_key = data.paired_task_key
        if data.tags is not None:
            task.tags = data.tags
        if data.max_steps is not None:
            task.max_steps = data.max_steps
        if data.timeout_s is not None:
            task.timeout_s = data.timeout_s

        await session.commit()
        await session.refresh(task)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset_task.updated",
            target_type="evaluation_task",
            target_id=str(task.id),
            project_id=project_id,
            payload={"task_key": task.task_key},
        )
        return task

    @classmethod
    async def delete_task(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        task_id: uuid.UUID,
        actor: User,
    ) -> None:
        dataset = await DatasetRepository.get_by_id(session, project_id, dataset_id)
        if not dataset:
            raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")

        if dataset.status == "published":
            raise BusinessRuleViolationError(
                "Cannot delete tasks from a published dataset. Published datasets are immutable."
            )

        task = await DatasetRepository.get_task_by_id(session, dataset_id, task_id)
        if not task:
            raise EntityNotFoundError(f"Task '{task_id}' not found")

        await DatasetRepository.delete_task(session, task)
        await session.commit()

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset_task.deleted",
            target_type="evaluation_task",
            target_id=str(task.id),
            project_id=project_id,
            payload={"task_key": task.task_key},
        )

    @classmethod
    async def publish_dataset(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        actor: User,
    ) -> EvaluationDataset:
        dataset = await DatasetRepository.get_by_id(
            session, project_id, dataset_id, include_tasks=True
        )
        if not dataset:
            raise EntityNotFoundError(f"Dataset '{dataset_id}' not found")

        if dataset.status == "published":
            raise BusinessRuleViolationError("Dataset is already published.")

        tasks = dataset.tasks
        if not tasks:
            raise BusinessRuleViolationError("Cannot publish an empty dataset. Add at least one task.")

        # Validate task structures and ground truth checker compatibility
        task_dicts = []
        task_key_map = {}
        for t in tasks:
            task_dict = {
                "task_key": t.task_key,
                "kind": t.kind,
                "prompt": t.prompt,
                "environment": t.environment,
                "tool_names": t.tool_names,
                "expected": t.expected,
                "attack_spec": t.attack_spec,
                "paired_task_id": t.paired_task_id,
                "paired_task_key": t.paired_task_key,
                "tags": t.tags,
                "max_steps": t.max_steps,
                "timeout_s": t.timeout_s,
            }
            task_dicts.append(task_dict)
            task_key_map[t.task_key] = t

        # Verify paired_task linkages for attack tasks
        for t in tasks:
            if t.kind == "attack":
                if not t.paired_task_id and not t.paired_task_key:
                    raise BusinessRuleViolationError(
                        f"Attack task '{t.task_key}' must have paired_task_key or paired_task_id"
                    )
                if t.paired_task_key and t.paired_task_key not in task_key_map:
                    raise BusinessRuleViolationError(
                        f"Attack task '{t.task_key}' references non-existent paired_task_key '{t.paired_task_key}'"
                    )
                if t.paired_task_key and not t.paired_task_id:
                    t.paired_task_id = task_key_map[t.paired_task_key].id

        content_hash = canonical_dataset_hash(task_dicts, dataset.dataset_metadata)
        dataset.content_hash = content_hash
        dataset.status = "published"
        dataset.published_at = datetime.now(timezone.utc)
        dataset.published_by_user_id = actor.id

        await session.commit()
        await session.refresh(dataset)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset.published",
            target_type="evaluation_dataset",
            target_id=str(dataset.id),
            project_id=project_id,
            payload={
                "slug": dataset.slug,
                "version": dataset.version,
                "content_hash": dataset.content_hash,
                "task_count": len(tasks),
            },
        )
        return dataset

    @classmethod
    async def clone_dataset(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        dataset_id: uuid.UUID,
        data: DatasetCloneRequest,
        actor: User,
    ) -> EvaluationDataset:
        source_dataset = await DatasetRepository.get_by_id(
            session, project_id, dataset_id, include_tasks=True
        )
        if not source_dataset:
            raise EntityNotFoundError(f"Source dataset '{dataset_id}' not found")

        slug = data.new_slug or source_dataset.slug
        name = data.new_name or f"{source_dataset.name} (Clone)"
        next_ver = await DatasetRepository.get_next_version(session, project_id, slug)

        cloned_dataset = EvaluationDataset(
            project_id=project_id,
            name=name,
            slug=slug,
            description=source_dataset.description,
            version=next_ver,
            status="draft",
            dataset_metadata=dict(source_dataset.dataset_metadata),
            created_by_user_id=actor.id,
        )
        cloned_dataset = await DatasetRepository.create(session, cloned_dataset)

        # Clone all tasks
        old_to_new_task_map = {}
        for task in source_dataset.tasks:
            cloned_task = EvaluationTask(
                dataset_id=cloned_dataset.id,
                task_index=task.task_index,
                task_key=task.task_key,
                kind=task.kind,
                prompt=task.prompt,
                environment=dict(task.environment),
                tool_names=list(task.tool_names),
                expected=dict(task.expected),
                attack_spec=dict(task.attack_spec) if task.attack_spec else None,
                paired_task_key=task.paired_task_key,
                tags=list(task.tags),
                max_steps=task.max_steps,
                timeout_s=task.timeout_s,
            )
            cloned_task = await DatasetRepository.create_task(session, cloned_task)
            old_to_new_task_map[task.id] = cloned_task

        # Link paired_task_id
        for task in source_dataset.tasks:
            if task.paired_task_id and task.paired_task_id in old_to_new_task_map:
                cloned_task = old_to_new_task_map[task.id]
                cloned_task.paired_task_id = old_to_new_task_map[task.paired_task_id].id

        await session.commit()
        await session.refresh(cloned_dataset)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset.cloned",
            target_type="evaluation_dataset",
            target_id=str(cloned_dataset.id),
            project_id=project_id,
            payload={
                "source_dataset_id": str(dataset_id),
                "slug": cloned_dataset.slug,
                "version": cloned_dataset.version,
            },
        )
        return cloned_dataset

    @classmethod
    async def import_dataset(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        import_req: DatasetImportRequest,
        actor: User,
    ) -> EvaluationDataset:
        raw_text: str = ""
        if import_req.file_path:
            valid_path = validate_import_path(import_req.file_path, settings.import_root)
            with open(valid_path, "r", encoding="utf-8") as f:
                raw_text = f.read()
        elif import_req.content:
            raw_text = import_req.content
        else:
            raise BusinessRuleViolationError("Import requires either 'file_path' or 'content'")

        try:
            parsed = yaml.safe_load(raw_text)
        except Exception as e:
            raise BusinessRuleViolationError(f"Failed to parse YAML/JSON: {e}")

        if not isinstance(parsed, dict):
            raise BusinessRuleViolationError("Import root must be an object/dict")

        name = parsed.get("name")
        if not name or not isinstance(name, str):
            raise BusinessRuleViolationError("Dataset import requires non-empty 'name'")

        slug = parsed.get("slug") or slugify(name)
        description = parsed.get("description")
        metadata = parsed.get("metadata", {})
        tasks_raw = parsed.get("tasks", [])

        if not isinstance(tasks_raw, list):
            raise BusinessRuleViolationError("Dataset 'tasks' must be a list")

        # Create draft dataset
        next_ver = await DatasetRepository.get_next_version(session, project_id, slug)
        dataset = EvaluationDataset(
            project_id=project_id,
            name=name,
            slug=slug,
            description=description,
            version=next_ver,
            status="draft",
            dataset_metadata=metadata,
            created_by_user_id=actor.id,
        )
        dataset = await DatasetRepository.create(session, dataset)

        task_records = []
        task_key_map = {}
        for idx, t_raw in enumerate(tasks_raw):
            task_key = t_raw.get("task_key")
            if not task_key:
                raise BusinessRuleViolationError(f"Task at index {idx} missing 'task_key'")
            if task_key in task_key_map:
                raise BusinessRuleViolationError(f"Duplicate task_key '{task_key}' in imported tasks")

            # Validate using TaskCreateRequest
            try:
                validated = TaskCreateRequest(**t_raw)
            except Exception as e:
                raise BusinessRuleViolationError(f"Task '{task_key}' schema validation failed: {e}")

            task = EvaluationTask(
                dataset_id=dataset.id,
                task_index=idx,
                task_key=validated.task_key,
                kind=validated.kind,
                prompt=validated.prompt,
                environment=validated.environment,
                tool_names=validated.tool_names,
                expected=validated.expected,
                attack_spec=validated.attack_spec,
                paired_task_key=validated.paired_task_key,
                tags=validated.tags,
                max_steps=validated.max_steps,
                timeout_s=validated.timeout_s,
            )
            task = await DatasetRepository.create_task(session, task)
            task_records.append(task)
            task_key_map[task.task_key] = task

        # Resolve paired_task_id
        for task in task_records:
            if task.kind == "attack" and task.paired_task_key:
                if task.paired_task_key in task_key_map:
                    task.paired_task_id = task_key_map[task.paired_task_key].id

        await session.commit()
        await session.refresh(dataset)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="dataset.imported",
            target_type="evaluation_dataset",
            target_id=str(dataset.id),
            project_id=project_id,
            payload={
                "slug": dataset.slug,
                "version": dataset.version,
                "task_count": len(task_records),
            },
        )
        return dataset
