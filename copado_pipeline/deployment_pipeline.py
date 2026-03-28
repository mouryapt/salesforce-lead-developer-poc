"""
Copado CI/CD Pipeline — models Salesforce deployment pipeline automation:
environment promotion chains, quality gate enforcement, test coverage validation,
PMD static analysis, and deployment result tracking.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class PipelineStage(Enum):
    SCRATCH_ORG = "scratch_org"
    DEVELOPMENT = "development"
    SIT = "sit"
    UAT = "uat"
    STAGING = "staging"
    PRODUCTION = "production"


class DeploymentStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    PASSED = "passed"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class PMDViolationCategory(Enum):
    SOQL_IN_LOOP = "ApexSOQLInjection"
    DML_IN_LOOP = "AvoidDmlStatementsInLoops"
    NO_PRINT = "AvoidDebugStatements"
    HARDCODED_ID = "HardcodingId"
    EMPTY_CATCH = "EmptyCatchBlock"
    GOVERNOR_LIMIT = "AvoidHardcodingId"


@dataclass
class PMDViolation:
    rule: PMDViolationCategory
    class_name: str
    line_number: int
    message: str
    blocking: bool = True  # blocking violations fail the gate


@dataclass
class PMDAnalysisResult:
    violations: List[PMDViolation] = field(default_factory=list)
    classes_scanned: int = 0

    def add_violation(self, violation: PMDViolation) -> None:
        self.violations.append(violation)

    @property
    def blocking_violations(self) -> List[PMDViolation]:
        return [v for v in self.violations if v.blocking]

    @property
    def has_blocking_violations(self) -> bool:
        return len(self.blocking_violations) > 0

    @property
    def violation_count_by_rule(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for v in self.violations:
            counts[v.rule.value] = counts.get(v.rule.value, 0) + 1
        return counts


@dataclass
class DeploymentResult:
    stage: PipelineStage
    status: DeploymentStatus
    components_deployed: int = 0
    apex_test_run_passed: bool = True
    coverage_pct: float = 0.0
    pmd_result: Optional[PMDAnalysisResult] = None
    error_message: str = ""
    rollback_available: bool = True

    @property
    def is_successful(self) -> bool:
        return self.status == DeploymentStatus.PASSED


@dataclass
class QualityGate:
    gate_id: str
    name: str
    min_coverage_pct: float = 75.0
    enterprise_coverage_pct: float = 85.0
    block_on_pmd_violations: bool = True
    required_for_stages: List[PipelineStage] = field(default_factory=list)

    def evaluate(
        self,
        coverage_pct: float,
        pmd_result: Optional[PMDAnalysisResult],
        stage: PipelineStage,
    ) -> tuple[bool, List[str]]:
        """Returns (passed, list_of_failure_reasons)."""
        failures = []
        min_required = (
            self.enterprise_coverage_pct
            if stage == PipelineStage.PRODUCTION
            else self.min_coverage_pct
        )
        if coverage_pct < min_required:
            failures.append(
                f"Coverage {coverage_pct:.1f}% below required {min_required:.1f}%"
            )
        if self.block_on_pmd_violations and pmd_result and pmd_result.has_blocking_violations:
            failures.append(
                f"{len(pmd_result.blocking_violations)} blocking PMD violations found"
            )
        return len(failures) == 0, failures


class CopadoDeploymentPipeline:
    """
    Models the Copado CI/CD deployment pipeline for Salesforce.
    Enforces promotion chains, quality gates, and rollback capabilities
    for enterprise Salesforce delivery.
    """

    PROMOTION_CHAIN = [
        PipelineStage.SCRATCH_ORG,
        PipelineStage.DEVELOPMENT,
        PipelineStage.SIT,
        PipelineStage.UAT,
        PipelineStage.STAGING,
        PipelineStage.PRODUCTION,
    ]

    def __init__(self, pipeline_name: str):
        self.pipeline_name = pipeline_name
        self._quality_gates: Dict[str, QualityGate] = {}
        self._deployment_history: List[DeploymentResult] = []
        self._current_stage: PipelineStage = PipelineStage.SCRATCH_ORG

    def add_quality_gate(self, gate: QualityGate) -> None:
        self._quality_gates[gate.gate_id] = gate

    def get_quality_gate(self, gate_id: str) -> QualityGate:
        if gate_id not in self._quality_gates:
            raise KeyError(f"Quality gate '{gate_id}' not found")
        return self._quality_gates[gate_id]

    def can_promote_to(self, target_stage: PipelineStage) -> bool:
        """Validate that target stage is the next stage in the chain."""
        current_idx = self.PROMOTION_CHAIN.index(self._current_stage)
        target_idx = self.PROMOTION_CHAIN.index(target_stage)
        return target_idx == current_idx + 1

    def deploy(
        self,
        stage: PipelineStage,
        components: int,
        coverage_pct: float,
        pmd_result: Optional[PMDAnalysisResult] = None,
        gate_id: Optional[str] = None,
    ) -> DeploymentResult:
        """Execute a deployment to the specified stage with quality gate check."""
        if not self.can_promote_to(stage):
            return DeploymentResult(
                stage=stage,
                status=DeploymentStatus.FAILED,
                error_message=f"Cannot skip promotion chain: {self._current_stage.value} → {stage.value}",
            )

        gate_passed = True
        gate_failures: List[str] = []
        if gate_id and gate_id in self._quality_gates:
            gate = self._quality_gates[gate_id]
            gate_passed, gate_failures = gate.evaluate(coverage_pct, pmd_result, stage)

        if gate_passed:
            result = DeploymentResult(
                stage=stage,
                status=DeploymentStatus.PASSED,
                components_deployed=components,
                coverage_pct=coverage_pct,
                pmd_result=pmd_result,
            )
            self._current_stage = stage
        else:
            result = DeploymentResult(
                stage=stage,
                status=DeploymentStatus.FAILED,
                components_deployed=0,
                coverage_pct=coverage_pct,
                pmd_result=pmd_result,
                error_message="; ".join(gate_failures),
            )

        self._deployment_history.append(result)
        return result

    def rollback(self, stage: PipelineStage) -> bool:
        """Roll back the most recent deployment at the given stage."""
        for result in reversed(self._deployment_history):
            if result.stage == stage and result.status == DeploymentStatus.PASSED:
                result.status = DeploymentStatus.ROLLED_BACK
                # Step back in chain
                stage_idx = self.PROMOTION_CHAIN.index(stage)
                if stage_idx > 0:
                    self._current_stage = self.PROMOTION_CHAIN[stage_idx - 1]
                return True
        return False

    @property
    def current_stage(self) -> PipelineStage:
        return self._current_stage

    @property
    def deployment_history(self) -> List[DeploymentResult]:
        return list(self._deployment_history)

    def get_stage_history(self, stage: PipelineStage) -> List[DeploymentResult]:
        return [r for r in self._deployment_history if r.stage == stage]

    @property
    def successful_deployments(self) -> int:
        return sum(1 for r in self._deployment_history if r.status == DeploymentStatus.PASSED)

    @property
    def failed_deployments(self) -> int:
        return sum(1 for r in self._deployment_history if r.status == DeploymentStatus.FAILED)
