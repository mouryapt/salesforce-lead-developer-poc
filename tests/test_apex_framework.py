"""Tests for Apex Trigger Handler Framework."""
import pytest
from apex_framework.trigger_handler import (
    ApexTestCoverageValidator,
    CaseHandler,
    SObjectRecord,
    TriggerContext,
    TriggerHandler,
    TriggerOperation,
)


def make_record(record_id="001", **fields) -> SObjectRecord:
    return SObjectRecord(record_id=record_id, sobject_type="Case", fields=fields)


def make_context(operation: TriggerOperation, new_records=None, old_records=None) -> TriggerContext:
    return TriggerContext(
        operation=operation,
        new_records=new_records or [],
        old_records=old_records or [],
        sobject_type="Case",
    )


# --- TriggerContext ---

class TestTriggerContext:
    def test_is_insert(self):
        ctx = make_context(TriggerOperation.BEFORE_INSERT)
        assert ctx.is_insert is True
        assert ctx.is_update is False

    def test_is_update(self):
        ctx = make_context(TriggerOperation.AFTER_UPDATE)
        assert ctx.is_update is True

    def test_is_delete(self):
        ctx = make_context(TriggerOperation.BEFORE_DELETE)
        assert ctx.is_delete is True

    def test_is_before(self):
        ctx = make_context(TriggerOperation.BEFORE_INSERT)
        assert ctx.is_before is True
        assert ctx.is_after is False

    def test_is_after(self):
        ctx = make_context(TriggerOperation.AFTER_INSERT)
        assert ctx.is_after is True

    def test_get_changed_records(self):
        record = SObjectRecord(
            record_id="001", sobject_type="Case",
            fields={"Status": "Closed"},
            old_fields={"Status": "New"},
        )
        ctx = TriggerContext(TriggerOperation.BEFORE_UPDATE, new_records=[record])
        changed = ctx.get_changed_records("Status")
        assert len(changed) == 1

    def test_get_changed_records_no_change(self):
        record = SObjectRecord(
            record_id="001", sobject_type="Case",
            fields={"Status": "New"},
            old_fields={"Status": "New"},
        )
        ctx = TriggerContext(TriggerOperation.BEFORE_UPDATE, new_records=[record])
        changed = ctx.get_changed_records("Status")
        assert len(changed) == 0


# --- SObjectRecord ---

class TestSObjectRecord:
    def test_get_field(self):
        rec = make_record("001", Subject="Test Case", Status="New")
        assert rec.get("Subject") == "Test Case"

    def test_get_missing_field_default(self):
        rec = make_record("001")
        assert rec.get("MissingField", "default") == "default"

    def test_is_changed_true(self):
        rec = SObjectRecord("001", "Case", {"Status": "Closed"}, {"Status": "New"})
        assert rec.is_changed("Status") is True

    def test_is_changed_false(self):
        rec = SObjectRecord("001", "Case", {"Status": "New"}, {"Status": "New"})
        assert rec.is_changed("Status") is False


# --- TriggerHandler base ---

class TestTriggerHandlerBase:
    def test_bypass_prevents_execution(self):
        handler = TriggerHandler("Case")
        handler.bypass()
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [make_record()])
        handler.execute(ctx)
        assert any("BYPASSED" in entry for entry in handler.execution_log)

    def test_clear_bypass_re_enables(self):
        handler = TriggerHandler("Case")
        handler.bypass()
        handler.clear_bypass()
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [make_record()])
        handler.execute(ctx)
        assert any("EXECUTING" in entry for entry in handler.execution_log)

    def test_execution_log_populated(self):
        handler = TriggerHandler("Case")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [make_record()])
        handler.execute(ctx)
        assert len(handler.execution_log) == 1


# --- CaseHandler ---

class TestCaseHandler:
    def setup_method(self):
        self.handler = CaseHandler()

    def test_before_insert_defaults_status(self):
        rec = make_record("001", Subject="Test", AccountId="001AC")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [rec])
        self.handler.execute(ctx)
        assert rec.get("Status") == "New"

    def test_before_insert_defaults_priority(self):
        rec = make_record("001", Subject="Test", AccountId="001AC")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [rec])
        self.handler.execute(ctx)
        assert rec.get("Priority") == "Medium"

    def test_before_insert_no_override_existing_status(self):
        rec = make_record("001", Subject="Test", AccountId="001AC", Status="In Progress")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [rec])
        self.handler.execute(ctx)
        assert rec.get("Status") == "In Progress"

    def test_before_insert_validation_missing_subject(self):
        rec = make_record("001", AccountId="001AC")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [rec])
        self.handler.execute(ctx)
        errors = self.handler.get_validation_errors("001")
        assert any("Subject" in e for e in errors)

    def test_before_insert_validation_missing_account(self):
        rec = make_record("001", Subject="Test")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [rec])
        self.handler.execute(ctx)
        errors = self.handler.get_validation_errors("001")
        assert any("Account" in e for e in errors)

    def test_before_insert_no_errors_when_valid(self):
        rec = make_record("001", Subject="Test", AccountId="001AC")
        ctx = make_context(TriggerOperation.BEFORE_INSERT, [rec])
        self.handler.execute(ctx)
        assert self.handler.get_validation_errors("001") == []

    def test_after_insert_assigns_high_priority(self):
        rec = make_record("001", Subject="Urgent", AccountId="001AC", Priority="High")
        ctx = make_context(TriggerOperation.AFTER_INSERT, [rec])
        self.handler.execute(ctx)
        assert "001" in self.handler.assigned_high_priority_cases

    def test_after_insert_no_assignment_medium_priority(self):
        rec = make_record("001", Subject="Normal", AccountId="001AC", Priority="Medium")
        ctx = make_context(TriggerOperation.AFTER_INSERT, [rec])
        self.handler.execute(ctx)
        assert "001" not in self.handler.assigned_high_priority_cases

    def test_before_update_resolution_required_for_close(self):
        rec = SObjectRecord(
            "001", "Case",
            {"Status": "Closed"},
            {"Status": "In Progress"},
        )
        ctx = TriggerContext(TriggerOperation.BEFORE_UPDATE, new_records=[rec])
        self.handler.execute(ctx)
        errors = self.handler.get_validation_errors("001")
        assert any("Resolution" in e for e in errors)

    def test_before_update_close_with_resolution_no_error(self):
        rec = SObjectRecord(
            "001", "Case",
            {"Status": "Closed", "Resolution__c": "Fixed"},
            {"Status": "In Progress"},
        )
        ctx = TriggerContext(TriggerOperation.BEFORE_UPDATE, new_records=[rec])
        self.handler.execute(ctx)
        assert self.handler.get_validation_errors("001") == []

    def test_after_update_sla_breach_tracked(self):
        rec = SObjectRecord(
            "001", "Case",
            {"SLA_Breach__c": True},
            {"SLA_Breach__c": False},
        )
        ctx = TriggerContext(TriggerOperation.AFTER_UPDATE, new_records=[rec])
        self.handler.execute(ctx)
        assert "001" in self.handler.sla_breached_cases


# --- ApexTestCoverageValidator ---

class TestApexTestCoverageValidator:
    def setup_method(self):
        self.validator = ApexTestCoverageValidator()

    def test_meets_platform_minimum(self):
        result = self.validator.validate("AccountTriggerHandler", 80, 100)
        assert result.meets_platform_minimum is True
        assert result.coverage_pct == 80.0

    def test_below_platform_minimum(self):
        result = self.validator.validate("LeadTriggerHandler", 70, 100)
        assert result.meets_platform_minimum is False

    def test_meets_enterprise_standard(self):
        result = self.validator.validate("CaseTriggerHandler", 90, 100)
        assert result.meets_enterprise_standard is True

    def test_below_enterprise_standard(self):
        result = self.validator.validate("CaseTriggerHandler", 80, 100)
        assert result.meets_enterprise_standard is False

    def test_zero_lines_is_100_pct(self):
        result = self.validator.validate("EmptyClass", 0, 0)
        assert result.coverage_pct == 100.0

    def test_validate_batch(self):
        classes = [
            {"class_name": "A", "lines_covered": 90, "lines_total": 100},
            {"class_name": "B", "lines_covered": 80, "lines_total": 100},
        ]
        results = self.validator.validate_batch(classes)
        assert len(results) == 2

    def test_org_coverage_pct(self):
        classes = [
            {"class_name": "A", "lines_covered": 90, "lines_total": 100},
            {"class_name": "B", "lines_covered": 10, "lines_total": 100},
        ]
        results = self.validator.validate_batch(classes)
        org_pct = self.validator.org_coverage_pct(results)
        assert org_pct == 50.0
