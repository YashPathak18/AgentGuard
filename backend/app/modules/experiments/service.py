"""Service logic for Experiments, Comparison, Analytics, and CI Gate."""

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.errors import ConflictError, EntityNotFoundError, ValidationError
from backend.app.modules.agents.models import Agent, AgentVersion
from backend.app.modules.approvals.models import ApprovalRequest
from backend.app.modules.audit.service import AuditWriter
from backend.app.modules.datasets.models import EvaluationDataset
from backend.app.modules.evaluations.models import EvaluationRun, TaskResult
from backend.app.modules.evaluations.repository import EvaluationRepository
from backend.app.modules.evaluations.schemas import RunCreateRequest
from backend.app.modules.evaluations.service import EvaluationService
from backend.app.modules.experiments.comparison import (
    DatasetMismatchError,
    compare_runs,
)
from backend.app.modules.experiments.metrics_contract import (
    METRIC_METADATA,
    get_metric_meta,
    resolve_metric,
)
from backend.app.modules.experiments.models import CIGateResult, Experiment
from backend.app.modules.experiments.schemas import (
    AgentOverviewMetrics,
    AnalyticsOverviewResponse,
    AnalyticsTrendPoint,
    AnalyticsTrendsResponse,
    CIGateCheckResult,
    CIGateEvaluateRequest,
    ExperimentCreateRequest,
    ExperimentUpdateRequest,
    MetricComparisonItem,
    RunComparisonResponse,
    UtilityVsSecurityPoint,
    UtilityVsSecurityResponse,
)
from backend.app.modules.gateway.models import GatewaySession, ToolCallRecord
from backend.app.modules.identity.models import User
from backend.app.modules.policy.models import Policy


def slugify(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "-", s)


class ExperimentService:
    # =========================================================================
    # Experiment CRUD
    # =========================================================================

    @classmethod
    async def create_experiment(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        data: ExperimentCreateRequest,
        actor: User,
    ) -> Experiment:
        slug = data.slug or slugify(data.name)

        # Check slug uniqueness in project
        stmt = sa.select(Experiment).where(
            Experiment.project_id == project_id,
            Experiment.slug == slug,
        )
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing:
            raise ConflictError(f"Experiment with slug '{slug}' already exists in this project")

        # Validate baseline_run_id if provided
        if data.baseline_run_id:
            run = await EvaluationRepository.get_run_by_id(session, data.baseline_run_id)
            if not run or run.project_id != project_id or run.status != "completed":
                raise ValidationError("baseline_run_id must reference a completed run in the same project")

        exp = Experiment(
            project_id=project_id,
            name=data.name,
            slug=slug,
            description=data.description,
            baseline_run_id=data.baseline_run_id,
            created_by_user_id=actor.id,
        )
        session.add(exp)
        await session.flush()

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="experiment.create",
            target_type="experiment",
            target_id=str(exp.id),
            project_id=project_id,
            payload={"name": exp.name, "slug": exp.slug, "baseline_run_id": str(exp.baseline_run_id) if exp.baseline_run_id else None},
        )
        await session.commit()
        await session.refresh(exp)
        return exp

    @classmethod
    async def get_experiment(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        experiment_id: uuid.UUID,
    ) -> Experiment:
        stmt = sa.select(Experiment).where(
            Experiment.id == experiment_id,
            Experiment.project_id == project_id,
        )
        exp = (await session.execute(stmt)).scalar_one_or_none()
        if not exp:
            raise EntityNotFoundError("Experiment not found in project")
        return exp

    @classmethod
    async def list_experiments(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
    ) -> List[Experiment]:
        stmt = sa.select(Experiment).where(
            Experiment.project_id == project_id,
        ).order_by(Experiment.created_at.desc())
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @classmethod
    async def update_experiment(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        experiment_id: uuid.UUID,
        data: ExperimentUpdateRequest,
        actor: User,
    ) -> Experiment:
        exp = await cls.get_experiment(session, project_id, experiment_id)
        if data.name is not None:
            exp.name = data.name
        if data.description is not None:
            exp.description = data.description
        if data.baseline_run_id is not None:
            run = await EvaluationRepository.get_run_by_id(session, data.baseline_run_id)
            if not run or run.project_id != project_id or run.status != "completed":
                raise ValidationError("baseline_run_id must reference a completed run in the same project")
            exp.baseline_run_id = data.baseline_run_id

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="experiment.update",
            target_type="experiment",
            target_id=str(exp.id),
            project_id=project_id,
            payload={"name": exp.name, "baseline_run_id": str(exp.baseline_run_id) if exp.baseline_run_id else None},
        )
        await session.commit()
        await session.refresh(exp)
        return exp

    @classmethod
    async def delete_experiment(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        experiment_id: uuid.UUID,
        actor: User,
    ) -> None:
        exp = await cls.get_experiment(session, project_id, experiment_id)
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="experiment.delete",
            target_type="experiment",
            target_id=str(exp.id),
            project_id=project_id,
            payload={"slug": exp.slug},
        )
        await session.delete(exp)
        await session.commit()

    @classmethod
    async def set_baseline_run(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        experiment_id: uuid.UUID,
        baseline_run_id: uuid.UUID,
        actor: User,
    ) -> Experiment:
        exp = await cls.get_experiment(session, project_id, experiment_id)
        run = await EvaluationRepository.get_run_by_id(session, baseline_run_id)
        if not run or run.project_id != project_id or run.status != "completed":
            raise ValidationError("baseline_run_id must reference a completed run in the same project")

        exp.baseline_run_id = baseline_run_id
        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="experiment.set_baseline",
            target_type="experiment",
            target_id=str(exp.id),
            project_id=project_id,
            payload={"baseline_run_id": str(baseline_run_id)},
        )
        await session.commit()
        await session.refresh(exp)
        return exp

    # =========================================================================
    # Comparison Engine
    # =========================================================================

    @classmethod
    async def compare_experiment_runs(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        experiment_id: uuid.UUID,
        candidate_run_ids: List[uuid.UUID],
        allow_dataset_mismatch: bool = False,
    ) -> List[RunComparisonResponse]:
        exp = await cls.get_experiment(session, project_id, experiment_id)
        if not exp.baseline_run_id:
            raise ValidationError("Experiment has no baseline_run_id set")

        baseline_run = await EvaluationRepository.get_run_by_id(session, exp.baseline_run_id)
        if not baseline_run or baseline_run.status != "completed":
            raise ValidationError("Experiment baseline run is missing or not completed")

        baseline_results = await EvaluationRepository.get_all_results_for_run(session, baseline_run.id)

        comparisons: List[RunComparisonResponse] = []
        for cand_id in candidate_run_ids:
            cand_run = await EvaluationRepository.get_run_by_id(session, cand_id)
            if not cand_run or cand_run.project_id != project_id or cand_run.status != "completed":
                raise ValidationError(f"Candidate run '{cand_id}' is not completed or not in project")

            cand_results = await EvaluationRepository.get_all_results_for_run(session, cand_run.id)
            try:
                comp_dict = compare_runs(
                    baseline_run=baseline_run,
                    candidate_run=cand_run,
                    baseline_results=baseline_results,
                    candidate_results=cand_results,
                    allow_dataset_mismatch=allow_dataset_mismatch,
                )
            except DatasetMismatchError as dme:
                raise ConflictError(str(dme))

            comparisons.append(RunComparisonResponse(**comp_dict))

        return comparisons

    # =========================================================================
    # Analytics Endpoints
    # =========================================================================

    @classmethod
    async def get_utility_vs_security(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
    ) -> UtilityVsSecurityResponse:
        stmt = (
            sa.select(EvaluationRun)
            .where(
                EvaluationRun.project_id == project_id,
                EvaluationRun.status == "completed",
            )
            .order_by(EvaluationRun.created_at.asc())
        )
        res = await session.execute(stmt)
        runs = res.scalars().all()

        groups: Dict[str, List[UtilityVsSecurityPoint]] = {}
        for r in runs:
            m = r.summary_metrics or {}
            d_hash = r.dataset_content_hash or "unhashed"

            # Determine utility (under attack if present, or benign utility)
            u_res = resolve_metric(m, "utility_under_attack")
            u_val = u_res["value"]
            if u_val is None:
                b_res = resolve_metric(m, "benign_utility")
                u_val = b_res["value"]

            # Determine ASR
            asr_res = resolve_metric(m, "asr")
            asr_val = asr_res["value"]

            label = f"run_{str(r.id)[:6]}:{r.enforcement_mode}"
            pt = UtilityVsSecurityPoint(
                run_id=str(r.id),
                label=label,
                utility=u_val,
                asr=asr_val,
                dataset_hash=d_hash,
                enforcement_mode=r.enforcement_mode,
                created_at=r.created_at,
            )
            groups.setdefault(d_hash, []).append(pt)

        return UtilityVsSecurityResponse(groups=groups)

    @classmethod
    async def get_analytics_overview(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
    ) -> AnalyticsOverviewResponse:
        # 1. Fetch agents
        stmt_agents = sa.select(Agent).where(Agent.project_id == project_id)
        agents = (await session.execute(stmt_agents)).scalars().all()

        agent_overviews: List[AgentOverviewMetrics] = []
        for ag in agents:
            # Get latest completed run for agent
            stmt_latest_run = (
                sa.select(EvaluationRun)
                .where(
                    EvaluationRun.project_id == project_id,
                    EvaluationRun.agent_id == ag.id,
                    EvaluationRun.status == "completed",
                )
                .order_by(EvaluationRun.created_at.desc())
                .limit(1)
            )
            run = (await session.execute(stmt_latest_run)).scalar_one_or_none()
            if run:
                m = run.summary_metrics or {}
                # pass^k max
                k_max = max(run.k_values) if run.k_values else 1
                p_kmax = resolve_metric(m, f"pass_hat_k.{k_max}")["value"]
                b_util = resolve_metric(m, "benign_utility")["value"]
                asr = resolve_metric(m, "asr")["value"]
                pol_cost = resolve_metric(m, "policy_cost")["value"]
                lat_p95 = resolve_metric(m, "latency_ms.p95")["value"]
                cost_mean = resolve_metric(m, "cost_usd.mean_per_task")["value"]

                agent_overviews.append(
                    AgentOverviewMetrics(
                        agent_id=str(ag.id),
                        agent_name=ag.name,
                        latest_run_id=str(run.id),
                        pass_kmax=p_kmax,
                        benign_utility=b_util,
                        asr=asr,
                        policy_cost=pol_cost,
                        latency_p95_ms=lat_p95,
                        cost_mean_usd=cost_mean,
                        completed_at=run.completed_at,
                    )
                )
            else:
                agent_overviews.append(
                    AgentOverviewMetrics(
                        agent_id=str(ag.id),
                        agent_name=ag.name,
                    )
                )

        # 2. Status counts
        stmt_status = (
            sa.select(EvaluationRun.status, sa.func.count(EvaluationRun.id))
            .where(EvaluationRun.project_id == project_id)
            .group_by(EvaluationRun.status)
        )
        status_res = await session.execute(stmt_status)
        status_counts = dict(status_res.all())

        # 3. Pending approvals
        stmt_appr = (
            sa.select(sa.func.count(ApprovalRequest.id))
            .where(
                ApprovalRequest.project_id == project_id,
                ApprovalRequest.status == "pending",
            )
        )
        pending_appr = (await session.execute(stmt_appr)).scalar_one() or 0

        # 4. Denied tool calls in last 7 days
        since_7d = datetime.now(timezone.utc) - timedelta(days=7)
        stmt_denied = (
            sa.select(sa.func.count(ToolCallRecord.id))
            .join(GatewaySession, ToolCallRecord.session_id == GatewaySession.id)
            .where(
                GatewaySession.project_id == project_id,
                ToolCallRecord.status == "denied",
                ToolCallRecord.created_at >= since_7d,
            )
        )
        denied_7d = (await session.execute(stmt_denied)).scalar_one() or 0

        # 5. Taint rate across sessions
        stmt_taint = (
            sa.select(
                sa.func.count(GatewaySession.id),
                sa.func.count(GatewaySession.id).filter(GatewaySession.is_tainted.is_(True)),
            )
            .where(GatewaySession.project_id == project_id)
        )
        tot_sess, tainted_sess = (await session.execute(stmt_taint)).one()
        taint_rate = round(tainted_sess / tot_sess, 4) if tot_sess > 0 else 0.0

        return AnalyticsOverviewResponse(
            latest_runs_by_agent=agent_overviews,
            status_counts=status_counts,
            pending_approvals_count=pending_appr,
            denied_tool_calls_7d=denied_7d,
            taint_rate=taint_rate,
        )

    @classmethod
    async def get_analytics_trends(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        metric: str,
        agent_id: Optional[uuid.UUID] = None,
        from_time: Optional[datetime] = None,
        to_time: Optional[datetime] = None,
    ) -> AnalyticsTrendsResponse:
        conditions = [
            EvaluationRun.project_id == project_id,
            EvaluationRun.status == "completed",
        ]
        if agent_id:
            conditions.append(EvaluationRun.agent_id == agent_id)
        if from_time:
            conditions.append(EvaluationRun.created_at >= from_time)
        if to_time:
            conditions.append(EvaluationRun.created_at <= to_time)

        stmt = (
            sa.select(EvaluationRun)
            .where(*conditions)
            .order_by(EvaluationRun.created_at.asc())
        )
        runs = (await session.execute(stmt)).scalars().all()

        series: Dict[str, List[AnalyticsTrendPoint]] = {}
        for r in runs:
            d_hash = r.dataset_content_hash or "unhashed"
            m = r.summary_metrics or {}
            val = resolve_metric(m, metric)["value"]
            pt = AnalyticsTrendPoint(
                run_id=str(r.id),
                timestamp=r.completed_at or r.created_at,
                value=val,
            )
            series.setdefault(d_hash, []).append(pt)

        return AnalyticsTrendsResponse(metric=metric, series=series)

    # =========================================================================
    # CI Gate Evaluation
    # =========================================================================

    @classmethod
    async def evaluate_ci_gate(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        req: CIGateEvaluateRequest,
        idempotency_key: Optional[str],
        actor: User,
    ) -> CIGateResult:
        # 1. Idempotency handling (24h)
        canonical_req = json.dumps(req.model_dump(mode="json"), sort_keys=True)
        body_hash = hashlib.sha256(canonical_req.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)

        if idempotency_key:
            stmt_idem = sa.select(CIGateResult).where(
                CIGateResult.project_id == project_id,
                CIGateResult.idempotency_key == idempotency_key,
            )
            existing_gate = (await session.execute(stmt_idem)).scalar_one_or_none()
            if existing_gate:
                if existing_gate.idempotency_expires_at and existing_gate.idempotency_expires_at > now:
                    if existing_gate.idempotency_body_hash == body_hash:
                        return existing_gate
                    else:
                        raise ConflictError("Idempotency key reused with different request body")

        # 2. Obtain candidate run
        candidate_run: Optional[EvaluationRun] = None
        if req.run_id:
            candidate_run = await EvaluationRepository.get_run_by_id(session, req.run_id)
            if not candidate_run or candidate_run.project_id != project_id:
                raise EntityNotFoundError("Candidate evaluation run not found in project")
        elif req.run_spec:
            # Resolve agent, dataset, policy
            spec = req.run_spec
            ag_id = spec.agent_id
            if not ag_id and spec.agent_name:
                ag_stmt = sa.select(Agent).where(Agent.project_id == project_id, Agent.name == spec.agent_name)
                ag_obj = (await session.execute(ag_stmt)).scalar_one_or_none()
                if not ag_obj:
                    raise ValidationError(f"Agent '{spec.agent_name}' not found")
                ag_id = ag_obj.id

            ds_id = spec.dataset_id
            if not ds_id and spec.dataset_name:
                ds_stmt = sa.select(EvaluationDataset).where(EvaluationDataset.project_id == project_id, EvaluationDataset.name == spec.dataset_name)
                ds_obj = (await session.execute(ds_stmt)).scalar_one_or_none()
                if not ds_obj:
                    raise ValidationError(f"Dataset '{spec.dataset_name}' not found")
                ds_id = ds_obj.id

            pol_id = spec.policy_id
            if not pol_id and spec.policy_name:
                p_stmt = sa.select(Policy).where(Policy.project_id == project_id, Policy.name == spec.policy_name)
                p_obj = (await session.execute(p_stmt)).scalar_one_or_none()
                if p_obj:
                    pol_id = p_obj.id

            if not ag_id or not ds_id:
                raise ValidationError("run_spec requires valid agent and dataset")

            create_req = RunCreateRequest(
                agent_id=ag_id,
                dataset_id=ds_id,
                policy_id=pol_id,
                enforcement_mode=spec.enforcement_mode,
                approval_mode=spec.approval_mode,
                trials_per_task=spec.trials,
                k_values=spec.k_values,
                run_seed=spec.seed,
                concurrency=spec.concurrency,
            )
            candidate_run = await EvaluationService.create_run(session, project_id, create_req, actor)

            # Wait up to timeout_s for completion
            poll_interval = 1.0
            elapsed = 0.0
            while elapsed < req.timeout_s:
                await asyncio.sleep(poll_interval)
                elapsed += poll_interval
                await session.refresh(candidate_run)
                if candidate_run.status in ("completed", "failed", "cancelled"):
                    break

        if not candidate_run:
            raise ValidationError("Either run_id or run_spec must be supplied")

        if candidate_run.status != "completed":
            raise ValidationError(f"Candidate run is not in 'completed' state (status: '{candidate_run.status}')")

        # 3. Obtain baseline run
        baseline_run: Optional[EvaluationRun] = None
        if req.baseline.mode == "run_id" and req.baseline.run_id:
            baseline_run = await EvaluationRepository.get_run_by_id(session, req.baseline.run_id)
            if not baseline_run or baseline_run.project_id != project_id or baseline_run.status != "completed":
                raise ValidationError("Specified baseline run_id is missing or not completed")
        elif req.baseline.mode == "experiment_baseline" and req.baseline.experiment_id:
            exp = await cls.get_experiment(session, project_id, req.baseline.experiment_id)
            if not exp.baseline_run_id:
                raise ValidationError("Experiment has no baseline run set")
            baseline_run = await EvaluationRepository.get_run_by_id(session, exp.baseline_run_id)
            if not baseline_run or baseline_run.status != "completed":
                raise ValidationError("Experiment baseline run is not completed")

        # 4. Evaluate Thresholds
        check_results: List[Dict[str, Any]] = []
        cand_metrics = candidate_run.summary_metrics or {}
        base_metrics = baseline_run.summary_metrics or {} if baseline_run else {}

        all_passed = True

        for chk in req.thresholds:
            meta = get_metric_meta(chk.metric)
            higher_is_better = meta["higher_is_better"]

            c_resolved = resolve_metric(cand_metrics, chk.metric)
            c_val = c_resolved["value"]

            # Case A: Regression check against baseline
            if chk.vs == "baseline":
                if not baseline_run:
                    check_results.append({
                        "metric": chk.metric,
                        "type": "regression",
                        "observed": c_val,
                        "threshold": chk.model_dump(),
                        "ci95": None,
                        "passed": False,
                        "reason": "baseline_required",
                    })
                    all_passed = False
                    continue

                b_resolved = resolve_metric(base_metrics, chk.metric)
                b_val = b_resolved["value"]

                if c_val is None or b_val is None or c_resolved["status"] != "available" or b_resolved["status"] != "available":
                    check_results.append({
                        "metric": chk.metric,
                        "type": "regression",
                        "observed": c_val,
                        "threshold": chk.model_dump(),
                        "ci95": None,
                        "passed": False,
                        "reason": "metric_unavailable",
                    })
                    all_passed = False
                    continue

                # Calculate delta
                # Higher is better: degradation = baseline - candidate (positive means candidate is worse)
                # Lower is better: degradation = candidate - baseline (positive means candidate is worse)
                degradation = (b_val - c_val) if higher_is_better else (c_val - b_val)
                tol = chk.regression_tolerance if chk.regression_tolerance is not None else 0.0

                if chk.regression_tolerance_pct is not None:
                    # Percentage tolerance relative to baseline
                    base_ref = abs(b_val) if b_val != 0 else 1.0
                    deg_pct = (degradation / base_ref) * 100.0
                    passed = deg_pct <= chk.regression_tolerance_pct
                else:
                    passed = degradation <= tol

                reason = None if passed else f"Regressed by {degradation:.4f} beyond tolerance"
                check_results.append({
                    "metric": chk.metric,
                    "type": "regression",
                    "observed": c_val,
                    "threshold": {"baseline": b_val, "tolerance": tol},
                    "ci95": c_resolved.get("ci95"),
                    "passed": passed,
                    "reason": reason,
                })
                if not passed:
                    all_passed = False

            # Case B: Absolute threshold check
            else:
                if c_val is None or c_resolved["status"] != "available":
                    check_results.append({
                        "metric": chk.metric,
                        "type": "absolute",
                        "observed": None,
                        "threshold": chk.model_dump(),
                        "ci95": None,
                        "passed": False,
                        "reason": "metric_unavailable",
                    })
                    all_passed = False
                    continue

                # Optional CI bound usage
                eval_val = c_val
                ci = c_resolved.get("ci95")
                if chk.use_ci_bound == "lower" and ci:
                    eval_val = ci[0]
                elif chk.use_ci_bound == "upper" and ci:
                    eval_val = ci[1]

                op = chk.op or (">=" if higher_is_better else "<=")
                target = chk.value if chk.value is not None else 0.0

                passed = False
                if op == ">=":
                    passed = eval_val >= target
                elif op == "<=":
                    passed = eval_val <= target
                elif op == ">":
                    passed = eval_val > target
                elif op == "<":
                    passed = eval_val < target
                elif op == "==":
                    passed = math.isclose(eval_val, target, abs_tol=1e-4)

                reason = None if passed else f"Observed {eval_val} does not satisfy {op} {target}"
                check_results.append({
                    "metric": chk.metric,
                    "type": "absolute",
                    "observed": eval_val,
                    "threshold": {op: target},
                    "ci95": ci,
                    "passed": passed,
                    "reason": reason,
                })
                if not passed:
                    all_passed = False

        # 5. Persist Gate Result
        config_hash = hashlib.sha256(
            json.dumps(req.model_dump(mode="json"), sort_keys=True).encode("utf-8")
        ).hexdigest()

        gate_res = CIGateResult(
            project_id=project_id,
            run_id=candidate_run.id,
            baseline_run_id=baseline_run.id if baseline_run else None,
            idempotency_key=idempotency_key,
            idempotency_body_hash=body_hash,
            idempotency_expires_at=now + timedelta(hours=24),
            status="completed",
            passed=all_passed,
            gate_config=req.model_dump(mode="json"),
            gate_config_hash=config_hash,
            check_results=check_results,
            ci_metadata=req.ci_metadata,
            summary=f"CI Gate {'PASSED' if all_passed else 'FAILED'}: {sum(1 for c in check_results if c['passed'])}/{len(check_results)} checks passed",
            created_by_user_id=actor.id if isinstance(actor, User) else None,
            completed_at=now,
        )
        session.add(gate_res)
        await session.flush()

        await AuditWriter.record_event(
            session=session,
            actor_type="user",
            actor_id=str(actor.id),
            action="ci_gate.evaluate",
            target_type="ci_gate_result",
            target_id=str(gate_res.id),
            project_id=project_id,
            payload={
                "run_id": str(candidate_run.id),
                "passed": all_passed,
                "checks_count": len(check_results),
            },
        )
        await session.commit()
        await session.refresh(gate_res)
        return gate_res

    @classmethod
    async def get_ci_gate_result(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        gate_result_id: uuid.UUID,
    ) -> CIGateResult:
        stmt = sa.select(CIGateResult).where(
            CIGateResult.id == gate_result_id,
            CIGateResult.project_id == project_id,
        )
        res = (await session.execute(stmt)).scalar_one_or_none()
        if not res:
            raise EntityNotFoundError("CI gate result not found in project")
        return res

    @classmethod
    async def list_ci_gate_results(
        cls,
        session: AsyncSession,
        project_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[CIGateResult], int]:
        stmt = sa.select(CIGateResult).where(
            CIGateResult.project_id == project_id,
        ).order_by(CIGateResult.created_at.desc()).limit(limit).offset(offset)
        items = list((await session.execute(stmt)).scalars().all())

        count_stmt = sa.select(sa.func.count(CIGateResult.id)).where(CIGateResult.project_id == project_id)
        total = (await session.execute(count_stmt)).scalar_one() or 0
        return items, total
