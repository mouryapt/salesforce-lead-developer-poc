"""Tests for Copado Deployment Pipeline."""
import pytest
from copado_pipeline.deployment_pipeline import (
    CopadoDeploymentPipeline,
    DeploymentStatus,
    PMDAnalysisResult,
    PMDViolation,
    PMDViolationCategory,
    PipelineStage,
    QualityGate,
)


def make_pipeline(name="Test Pipeline") -> CopadoDeploymentPipeline:
    pipeline = CopadoDeploymentPipeline(name)
    gate = QualityGate(
        gate_id="G001",
        name="Standard Gate",
        min_coverage_pct=75.0,
        enterprise_coverage_pct=85.0,
        block_on_pmd_violations=True,
        required_for_stages=[PipelineStage.SIT, PipelineStage.UAT, PipelineStage.PRODUCTION],
    )
    pipeline.add_quality_gate(gate)
    return pipeline


def clean_pmd() -> PMDAnalysisResult:
    return PMDAnalysisResult(classes_scanned=10)


def pmd_with_violation() -> PMDAnalysisResult:
    result = PMDAnalysisResult(classes_scanned=5)
    result.add_violation(PMDViolation(
        rule=PMDViolationCategory.SOQL_IN_LOOP,
        class_name="AccountHandler",
        line_number=42,
        message="SOQL inside for loop",
        blocking=True,
    ))
    return result


# --- PMDAnalysisResult ---

class TestPMDAnalysisResult:
    def test_no_violations_initially(self):
        result = PMDAnalysisResult()
        assert not result.has_blocking_violations

    def test_blocking_violation_detected(self):
        result = pmd_with_violation()
        assert result.has_blocking_violations

    def test_non_blocking_violation_not_blocking(self):
        result = PMDAnalysisResult()
        result.add_violation(PMDViolation(
            rule=PMDViolationCategory.NO_PRINT,
            class_name="SomeClass",
            line_number=1,
            message="Debug statement",
            blocking=False,
        ))
        assert not result.has_blocking_violations

    def test_violation_count_by_rule(self):
        result = pmd_with_violation()
        counts = result.violation_count_by_rule
        assert counts.get(PMDViolationCategory.SOQL_IN_LOOP.value, 0) == 1


# --- QualityGate ---

class TestQualityGate:
    def make_gate(self) -> QualityGate:
        return QualityGate(
            gate_id="G1",
            name="Test Gate",
            min_coverage_pct=75.0,
            enterprise_coverage_pct=85.0,
        )

    def test_passes_above_minimum(self):
        gate = self.make_gate()
        passed, failures = gate.evaluate(80.0, None, PipelineStage.SIT)
        assert passed is True
        assert failures == []

    def test_fails_below_minimum(self):
        gate = self.make_gate()
        passed, failures = gate.evaluate(70.0, None, PipelineStage.SIT)
        assert passed is False
        assert len(failures) == 1

    def test_production_requires_enterprise_standard(self):
        gate = self.make_gate()
        # 80% passes SIT but fails production
        passed_sit, _ = gate.evaluate(80.0, None, PipelineStage.SIT)
        passed_prod, _ = gate.evaluate(80.0, None, PipelineStage.PRODUCTION)
        assert passed_sit is True
        assert passed_prod is False

    def test_production_passes_enterprise_standard(self):
        gate = self.make_gate()
        passed, _ = gate.evaluate(90.0, None, PipelineStage.PRODUCTION)
        assert passed is True

    def test_pmd_violation_fails_gate(self):
        gate = self.make_gate()
        passed, failures = gate.evaluate(90.0, pmd_with_violation(), PipelineStage.SIT)
        assert passed is False
        assert any("PMD" in f for f in failures)

    def test_clean_pmd_passes_gate(self):
        gate = self.make_gate()
        passed, _ = gate.evaluate(90.0, clean_pmd(), PipelineStage.SIT)
        assert passed is True


# --- CopadoDeploymentPipeline ---

class TestCopadoDeploymentPipeline:
    def setup_method(self):
        self.pipeline = make_pipeline()

    def test_initial_stage_is_scratch_org(self):
        assert self.pipeline.current_stage == PipelineStage.SCRATCH_ORG

    def test_can_promote_to_next_stage(self):
        assert self.pipeline.can_promote_to(PipelineStage.DEVELOPMENT) is True

    def test_cannot_skip_stage(self):
        assert self.pipeline.can_promote_to(PipelineStage.SIT) is False

    def test_successful_deployment_advances_stage(self):
        result = self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 90.0, clean_pmd(), "G001")
        assert result.is_successful
        assert self.pipeline.current_stage == PipelineStage.DEVELOPMENT

    def test_failed_deployment_does_not_advance_stage(self):
        result = self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 60.0, clean_pmd(), "G001")
        assert not result.is_successful
        assert self.pipeline.current_stage == PipelineStage.SCRATCH_ORG

    def test_skip_stage_fails(self):
        result = self.pipeline.deploy(PipelineStage.SIT, 10, 90.0)
        assert not result.is_successful
        assert "skip" in result.error_message.lower() or "cannot" in result.error_message.lower()

    def test_pmd_violation_blocks_deployment(self):
        result = self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 90.0, pmd_with_violation(), "G001")
        assert not result.is_successful

    def test_rollback_reverts_stage(self):
        self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 90.0, clean_pmd(), "G001")
        assert self.pipeline.current_stage == PipelineStage.DEVELOPMENT
        success = self.pipeline.rollback(PipelineStage.DEVELOPMENT)
        assert success is True
        assert self.pipeline.current_stage == PipelineStage.SCRATCH_ORG

    def test_rollback_nonexistent_returns_false(self):
        success = self.pipeline.rollback(PipelineStage.PRODUCTION)
        assert success is False

    def test_deployment_history_tracked(self):
        self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 90.0, clean_pmd(), "G001")
        assert len(self.pipeline.deployment_history) == 1

    def test_successful_deployment_count(self):
        self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 90.0, clean_pmd(), "G001")
        assert self.pipeline.successful_deployments == 1

    def test_failed_deployment_count(self):
        self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 60.0, clean_pmd(), "G001")
        assert self.pipeline.failed_deployments == 1

    def test_full_promotion_chain(self):
        """Deploy through full chain: scratch → dev → sit → uat → staging → production"""
        stages = [
            PipelineStage.DEVELOPMENT,
            PipelineStage.SIT,
            PipelineStage.UAT,
            PipelineStage.STAGING,
            PipelineStage.PRODUCTION,
        ]
        for stage in stages:
            result = self.pipeline.deploy(stage, 10, 90.0, clean_pmd(), "G001")
            assert result.is_successful, f"Failed at {stage.value}: {result.error_message}"
        assert self.pipeline.current_stage == PipelineStage.PRODUCTION

    def test_get_stage_history(self):
        self.pipeline.deploy(PipelineStage.DEVELOPMENT, 10, 90.0)
        history = self.pipeline.get_stage_history(PipelineStage.DEVELOPMENT)
        assert len(history) == 1
