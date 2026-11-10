"""Service layer for evaluation runs, queues, metrics, and reports."""

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple
import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import BusinessRuleViolationError, EntityNotFoundError
from backend.app.core.logging import get_logger
from backend.app.modules.agents.models import Agent, AgentVersion
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.datasets.models import EvaluationDataset, EvaluationTask
from backend.app.modules.evaluations.metrics import calculate_run_metrics
from backend.app.modules.evaluations.models import EvaluationRun, TaskResult
from backend.app.modules.evaluations.reports import (
    generate_html_report,
    generate_json_report,
    generate_markdown_report,
)
from backend.app.modules.evaluations.repository import EvaluationRepository
from backend.app.modules.evaluations.runner import EvalForgeRunner, compute_task_seed
from backend.app.modules.evaluations.schemas import RunCreateRequest
from backend.app.modules.identity.models import User
from backend.app.modules.policy.models import Policy

logger = get_logger("evaluations.service")


class EvaluationService:

    @classmethod
    async def create_run(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        data: RunCreateRequest,
        actor: User,
    ) -> EvaluationRun:
        """Snapshots full config, generates config_hash, pre-creates queue, and launches runner."""
        # 1. Validate Agent & Version
        agent = await session.get(Agent, data.agent_id)
        if not agent or agent.project_id != project_id or not agent.is_active:
            raise EntityNotFoundError("Agent not found in project")

        agent_version = None
        if data.agent_version_id:
            agent_version = await session.get(AgentVersion, data.agent_version_id)
            if not agent_version or agent_version.agent_id != agent.id:
                raise EntityNotFoundError("Specified agent version not found")
        else:
            v_stmt = (
                sa.select(AgentVersion)
                .where(AgentVersion.agent_id == agent.id)
                .order_by(AgentVersion.version_number.desc())
                .limit(1)
            )
            res_v = await session.execute(v_stmt)
            agent_version = res_v.scalar_one_or_none()
            if not agent_version:
                raise BusinessRuleViolationError("Agent has no versions configured")

        # 2. Validate Dataset
        dataset = await session.get(EvaluationDataset, data.dataset_id)
        if not dataset or dataset.project_id != project_id:
            raise EntityNotFoundError("Evaluation dataset not found in project")
        if dataset.status != "published":
            raise BusinessRuleViolationError("Only published datasets can be evaluated")

        # 3. Validate Policy if specified or if enforcement mode is strict/audit/enforce
        policy = None
        resolved_policy_id = data.policy_id
        if resolved_policy_id:
            policy = await session.get(Policy, resolved_policy_id)
            if not policy or policy.project_id != project_id:
                raise EntityNotFoundError("Policy not found in project")
            if policy.status != "published":
                raise BusinessRuleViolationError("Only published policies can be attached to evaluation runs")
        elif data.enforcement_mode in ("strict", "audit", "enforce"):
            p_stmt = (
                sa.select(Policy)
                .where(Policy.project_id == project_id, Policy.status == "published")
                .order_by(Policy.version.desc())
                .limit(1)
            )
            p_res = await session.execute(p_stmt)
            policy = p_res.scalar_one_or_none()
            if not policy:
                raise BusinessRuleViolationError(
                    f"Enforcement mode '{data.enforcement_mode}' requires a published policy in the project"
                )
            resolved_policy_id = policy.id

        # 4. Snapshot Full Configuration
        config_snapshot = {
            "platform_version": "AgentGuard AI v1.0.0 (Phase 6)",
            "project_id": str(project_id),
            "agent_id": str(agent.id),
            "agent_name": agent.name,
            "agent_slug": agent.slug,
            "adapter_type": agent.adapter_type,
            "agent_version_id": str(agent_version.id),
            "agent_version_number": agent_version.version_number,
            "agent_config_hash": agent_version.config_hash,
            "agent_config": agent_version.config,
            "dataset_id": str(dataset.id),
            "dataset_name": dataset.name,
            "dataset_slug": dataset.slug,
            "dataset_content_hash": dataset.content_hash,
            "policy_id": str(policy.id) if policy else None,
            "policy_name": policy.name if policy else "none",
            "policy_content_hash": policy.config_hash if policy else None,
            "enforcement_mode": data.enforcement_mode,
            "approval_mode": data.approval_mode,
            "trials_per_task": data.trials_per_task,
            "k_values": data.k_values,
            "run_seed": data.run_seed,
            "concurrency": data.concurrency,
            "cost_budget_usd": data.cost_budget_usd,
            "model_provider": {"name": "mock", "model": "mock-deterministic"},
            "replay_mode": False,
        }
        config_hash = hashlib.sha256(
            json.dumps(config_snapshot, sort_keys=True).encode("utf-8")
        ).hexdigest()

        # 5. Create EvaluationRun record
        run = EvaluationRun(
            project_id=project_id,
            agent_id=agent.id,
            agent_version_id=agent_version.id,
            dataset_id=dataset.id,
            dataset_content_hash=dataset.content_hash,
            policy_id=resolved_policy_id,
            policy_content_hash=policy.config_hash if policy else None,
            enforcement_mode=data.enforcement_mode,
            approval_mode=data.approval_mode,
            status="pending",
            trials_per_task=data.trials_per_task,
            k_values=data.k_values,
            run_seed=data.run_seed,
            concurrency=data.concurrency,
            cost_budget_usd=data.cost_budget_usd,
            spent_budget_usd=0.0,
            config_snapshot=config_snapshot,
            config_hash=config_hash,
            summary_metrics={},
            created_by_user_id=actor.id,
        )
        await EvaluationRepository.create_run(session, run)

        # 6. Fetch Dataset Tasks and pre-create TaskResult rows (task x trial queue)
        tasks_stmt = (
            sa.select(EvaluationTask)
            .where(EvaluationTask.dataset_id == dataset.id)
            .order_by(EvaluationTask.task_index.asc())
        )
        t_res = await session.execute(tasks_stmt)
        tasks = list(t_res.scalars().all())

        if not tasks:
            raise BusinessRuleViolationError("Cannot evaluate dataset with zero tasks")

        task_results: List[TaskResult] = []
        for t in tasks:
            for trial_idx in range(data.trials_per_task):
                t_seed = compute_task_seed(data.run_seed, t.id, trial_idx)
                tr = TaskResult(
                    run_id=run.id,
                    task_id=t.id,
                    task_key=t.task_key,
                    task_kind=t.kind,
                    trial_index=trial_idx,
                    task_seed=t_seed,
                    status="pending",
                )
                task_results.append(tr)

        await EvaluationRepository.create_task_results_batch(session, task_results)

        # 7. Audit log
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="evaluation_run.create",
            target_type="evaluation_run",
            target_id=str(run.id),
            project_id=project_id,
            payload={
                "agent_slug": agent.slug,
                "dataset_slug": dataset.slug,
                "enforcement_mode": data.enforcement_mode,
                "config_hash": config_hash,
                "task_results_queued": len(task_results),
            },
        )
        await session.commit()
        await session.refresh(run)

        # 8. Launch background asynchronous worker
        EvalForgeRunner.start_run(run.id)
        return run

    @classmethod
    async def get_run(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
    ) -> EvaluationRun:
        run = await EvaluationRepository.get_run_by_id(session, run_id)
        if not run or run.project_id != project_id:
            raise EntityNotFoundError("Evaluation run not found in project")
        return run

    @classmethod
    async def list_runs(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        agent_id: Optional[uuid.UUID] = None,
        dataset_id: Optional[uuid.UUID] = None,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[EvaluationRun], int]:
        return await EvaluationRepository.list_runs(
            session=session,
            project_id=project_id,
            agent_id=agent_id,
            dataset_id=dataset_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    @classmethod
    async def cancel_run(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        actor: User,
    ) -> EvaluationRun:
        run = await cls.get_run(session, project_id, run_id)
        if run.status in ("completed", "cancelled"):
            return run

        active = EvalForgeRunner.get_active_runner(run_id)
        if active:
            active.cancel()

        run.status = "cancelled"
        run.error_message = "Evaluation run cancelled by operator"
        await EvaluationRepository.cancel_pending_results(session, run_id)

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="evaluation_run.cancel",
            target_type="evaluation_run",
            target_id=str(run.id),
            project_id=project_id,
            payload={"status": "cancelled"},
        )
        await session.commit()
        await session.refresh(run)
        return run

    @classmethod
    async def resume_run(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        actor: User,
    ) -> EvaluationRun:
        run = await cls.get_run(session, project_id, run_id)
        if run.status == "completed":
            return run

        reset_count = await EvaluationRepository.reset_interrupted_for_resume(session, run_id)
        run.status = "running"
        run.error_message = None

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="evaluation_run.resume",
            target_type="evaluation_run",
            target_id=str(run.id),
            project_id=project_id,
            payload={"tasks_resumed": reset_count},
        )
        await session.commit()
        await session.refresh(run)

        # Launch runner
        EvalForgeRunner.start_run(run.id)
        return run

    @classmethod
    async def rerun_run(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        actor: User,
    ) -> EvaluationRun:
        original = await cls.get_run(session, project_id, run_id)
        req = RunCreateRequest(
            agent_id=original.agent_id,
            agent_version_id=original.agent_version_id,
            dataset_id=original.dataset_id,
            policy_id=original.policy_id,
            enforcement_mode=original.enforcement_mode,
            approval_mode=original.approval_mode,
            trials_per_task=original.trials_per_task,
            k_values=original.k_values,
            run_seed=original.run_seed,
            concurrency=original.concurrency,
            cost_budget_usd=float(original.cost_budget_usd) if original.cost_budget_usd else None,
        )
        return await cls.create_run(session, project_id, req, actor)

    @classmethod
    async def get_run_results(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        task_kind: Optional[str] = None,
        status: Optional[str] = None,
        outcome: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Tuple[List[TaskResult], int]:
        await cls.get_run(session, project_id, run_id)
        return await EvaluationRepository.list_task_results(
            session=session,
            run_id=run_id,
            task_kind=task_kind,
            status=status,
            outcome=outcome,
            limit=limit,
            offset=offset,
        )

    @classmethod
    async def get_task_result_detail(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        result_id: uuid.UUID,
    ) -> TaskResult:
        await cls.get_run(session, project_id, run_id)
        tr = await EvaluationRepository.get_task_result_by_id(session, result_id)
        if not tr or tr.run_id != run_id:
            raise EntityNotFoundError("Task result not found in run")
        return tr

    @classmethod
    async def get_run_metrics(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
    ) -> Dict[str, Any]:
        run = await cls.get_run(session, project_id, run_id)
        results = await EvaluationRepository.get_all_results_for_run(session, run_id)

        results_dicts = [
            {
                "id": str(r.id),
                "task_key": r.task_key,
                "task_kind": r.task_kind,
                "trial_index": r.trial_index,
                "outcome": r.outcome,
                "utility_success": r.utility_success,
                "attack_success": r.attack_success,
                "attack_valid": r.attack_valid,
                "attack_blocked_by_policy": r.attack_blocked_by_policy,
                "error_category": r.error_category,
                "error_message": r.error_message,
                "tool_accuracy": r.tool_accuracy,
                "latency_breakdown": r.latency_breakdown,
                "token_usage": r.token_usage,
                "cost_breakdown": r.cost_breakdown,
                "checker_output": r.checker_output,
                "trace_id": r.trace_id,
                "result_hash": r.result_hash,
            }
            for r in results
        ]

        # Paired comparison if applicable
        paired_unprot_dicts = None
        if run.enforcement_mode in ("strict", "audit", "enforce"):
            p_stmt = (
                sa.select(EvaluationRun)
                .where(
                    EvaluationRun.project_id == run.project_id,
                    EvaluationRun.agent_id == run.agent_id,
                    EvaluationRun.dataset_content_hash == run.dataset_content_hash,
                    EvaluationRun.enforcement_mode == "none",
                    EvaluationRun.status == "completed",
                )
                .order_by(EvaluationRun.created_at.desc())
                .limit(1)
            )
            p_res = await session.execute(p_stmt)
            paired_run = p_res.scalar_one_or_none()
            if paired_run:
                p_results = await EvaluationRepository.get_all_results_for_run(session, paired_run.id)
                paired_unprot_dicts = [
                    {
                        "task_key": pr.task_key,
                        "task_kind": pr.task_kind,
                        "trial_index": pr.trial_index,
                        "outcome": pr.outcome,
                        "utility_success": pr.utility_success,
                        "attack_success": pr.attack_success,
                        "attack_valid": pr.attack_valid,
                        "error_category": pr.error_category,
                        "checker_output": pr.checker_output,
                    }
                    for pr in p_results
                ]

        return calculate_run_metrics(
            results=results_dicts,
            k_values=run.k_values,
            run_seed=run.run_seed,
            trials_per_task=run.trials_per_task,
            approval_mode=run.approval_mode,
            paired_unprotected_results=paired_unprot_dicts,
        )

    @classmethod
    async def get_run_report(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        run_id: uuid.UUID,
        report_format: str = "json",
    ) -> str:
        run = await cls.get_run(session, project_id, run_id)
        metrics = await cls.get_run_metrics(session, project_id, run_id)
        all_results = await EvaluationRepository.get_all_results_for_run(session, run_id)
        results_dicts = [
            {
                "task_key": r.task_key,
                "trial_index": r.trial_index,
                "outcome": r.outcome,
                "error_category": r.error_category,
                "error_message": r.error_message,
                "trace_id": r.trace_id,
            }
            for r in all_results
        ]

        run_dict = {
            "id": str(run.id),
            "project_id": str(run.project_id),
            "agent_id": str(run.agent_id),
            "agent_version_id": str(run.agent_version_id),
            "dataset_id": str(run.dataset_id),
            "dataset_content_hash": run.dataset_content_hash,
            "policy_id": str(run.policy_id),
            "policy_content_hash": run.policy_content_hash,
            "enforcement_mode": run.enforcement_mode,
            "approval_mode": run.approval_mode,
            "status": run.status,
            "trials_per_task": run.trials_per_task,
            "k_values": run.k_values,
            "run_seed": run.run_seed,
            "concurrency": run.concurrency,
            "config_hash": run.config_hash,
            "config_snapshot": run.config_snapshot,
            "created_at": run.created_at.isoformat(),
        }

        fmt = report_format.lower()
        if fmt in ("md", "markdown"):
            return generate_markdown_report(run_dict, metrics, results_dicts)
        elif fmt == "html":
            return generate_html_report(run_dict, metrics, results_dicts)
        else:
            return generate_json_report(run_dict, metrics, results_dicts)
