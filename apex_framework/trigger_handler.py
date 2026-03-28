"""
Apex Trigger Handler Framework — models the enterprise Salesforce Apex trigger
handler pattern used to prevent spaghetti triggers, enforce single-trigger-per-object
conventions, and standardise before/after insert/update/delete/undelete routing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set


class TriggerOperation(Enum):
    BEFORE_INSERT = "before_insert"
    BEFORE_UPDATE = "before_update"
    BEFORE_DELETE = "before_delete"
    AFTER_INSERT = "after_insert"
    AFTER_UPDATE = "after_update"
    AFTER_DELETE = "after_delete"
    AFTER_UNDELETE = "after_undelete"


class ApexSeverity(Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class SObjectRecord:
    """Lightweight model of a Salesforce SObject record."""
    record_id: str
    sobject_type: str
    fields: Dict[str, Any] = field(default_factory=dict)
    old_fields: Dict[str, Any] = field(default_factory=dict)  # for update/delete context

    def get(self, field_name: str, default: Any = None) -> Any:
        return self.fields.get(field_name, default)

    def get_old(self, field_name: str, default: Any = None) -> Any:
        return self.old_fields.get(field_name, default)

    def is_changed(self, field_name: str) -> bool:
        return self.fields.get(field_name) != self.old_fields.get(field_name)


@dataclass
class TriggerContext:
    operation: TriggerOperation
    new_records: List[SObjectRecord] = field(default_factory=list)
    old_records: List[SObjectRecord] = field(default_factory=list)
    sobject_type: str = ""

    @property
    def is_insert(self) -> bool:
        return self.operation in (TriggerOperation.BEFORE_INSERT, TriggerOperation.AFTER_INSERT)

    @property
    def is_update(self) -> bool:
        return self.operation in (TriggerOperation.BEFORE_UPDATE, TriggerOperation.AFTER_UPDATE)

    @property
    def is_delete(self) -> bool:
        return self.operation in (TriggerOperation.BEFORE_DELETE, TriggerOperation.AFTER_DELETE)

    @property
    def is_before(self) -> bool:
        return self.operation.value.startswith("before")

    @property
    def is_after(self) -> bool:
        return self.operation.value.startswith("after")

    def get_changed_records(self, field_name: str) -> List[SObjectRecord]:
        return [r for r in self.new_records if r.is_changed(field_name)]


class TriggerHandlerError(Exception):
    pass


@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    record_id: str = ""

    def add_error(self, message: str) -> None:
        self.errors.append(message)
        self.is_valid = False


class TriggerHandler:
    """
    Base class for all Apex trigger handlers.
    Each SObject has exactly one trigger that delegates to one TriggerHandler subclass.
    Handlers override only the operation methods they need.
    """

    def __init__(self, sobject_type: str):
        self.sobject_type = sobject_type
        self._bypass_enabled: bool = False
        self._execution_log: List[str] = []

    def bypass(self) -> None:
        """Disable trigger handler execution (useful for data migrations)."""
        self._bypass_enabled = True

    def clear_bypass(self) -> None:
        self._bypass_enabled = False

    def execute(self, context: TriggerContext) -> None:
        if self._bypass_enabled:
            self._execution_log.append(f"BYPASSED: {context.operation.value}")
            return
        self._execution_log.append(f"EXECUTING: {context.operation.value}")
        handler_map = {
            TriggerOperation.BEFORE_INSERT: self.before_insert,
            TriggerOperation.BEFORE_UPDATE: self.before_update,
            TriggerOperation.BEFORE_DELETE: self.before_delete,
            TriggerOperation.AFTER_INSERT: self.after_insert,
            TriggerOperation.AFTER_UPDATE: self.after_update,
            TriggerOperation.AFTER_DELETE: self.after_delete,
            TriggerOperation.AFTER_UNDELETE: self.after_undelete,
        }
        handler_fn = handler_map.get(context.operation)
        if handler_fn:
            handler_fn(context)

    # Subclasses override only what they need
    def before_insert(self, context: TriggerContext) -> None: pass
    def before_update(self, context: TriggerContext) -> None: pass
    def before_delete(self, context: TriggerContext) -> None: pass
    def after_insert(self, context: TriggerContext) -> None: pass
    def after_update(self, context: TriggerContext) -> None: pass
    def after_delete(self, context: TriggerContext) -> None: pass
    def after_undelete(self, context: TriggerContext) -> None: pass

    @property
    def execution_log(self) -> List[str]:
        return list(self._execution_log)


class CaseHandler(TriggerHandler):
    """
    Concrete handler for Case SObject.
    Demonstrates Service Cloud case management patterns:
    auto-assignment, status defaulting, SLA tracking.
    """

    def __init__(self):
        super().__init__("Case")
        self._assigned_cases: List[str] = []
        self._sla_breached_cases: List[str] = []
        self._validation_errors: Dict[str, List[str]] = {}

    def before_insert(self, context: TriggerContext) -> None:
        for record in context.new_records:
            # Default status on insert
            if not record.get("Status"):
                record.fields["Status"] = "New"
            # Default priority
            if not record.get("Priority"):
                record.fields["Priority"] = "Medium"
            # Validate required fields
            errors = []
            if not record.get("Subject"):
                errors.append("Subject is required")
            if not record.get("AccountId"):
                errors.append("Account is required")
            if errors:
                self._validation_errors[record.record_id] = errors

    def after_insert(self, context: TriggerContext) -> None:
        for record in context.new_records:
            if record.get("Priority") == "High" or record.get("Priority") == "Critical":
                self._assigned_cases.append(record.record_id)

    def before_update(self, context: TriggerContext) -> None:
        for record in context.new_records:
            if record.is_changed("Status") and record.get("Status") == "Closed":
                if not record.get("Resolution__c"):
                    self._validation_errors[record.record_id] = ["Resolution required to close case"]

    def after_update(self, context: TriggerContext) -> None:
        for record in context.new_records:
            if record.is_changed("SLA_Breach__c") and record.get("SLA_Breach__c"):
                self._sla_breached_cases.append(record.record_id)

    def get_validation_errors(self, record_id: str) -> List[str]:
        return self._validation_errors.get(record_id, [])

    @property
    def assigned_high_priority_cases(self) -> List[str]:
        return list(self._assigned_cases)

    @property
    def sla_breached_cases(self) -> List[str]:
        return list(self._sla_breached_cases)


class ApexTestCoverageValidator:
    """
    Validates Apex test coverage meets Salesforce platform minimums
    and enterprise governance standards (85%+).
    """
    PLATFORM_MINIMUM_PCT = 75.0
    ENTERPRISE_STANDARD_PCT = 85.0

    @dataclass
    class CoverageResult:
        class_name: str
        lines_covered: int
        lines_total: int
        coverage_pct: float
        meets_platform_minimum: bool
        meets_enterprise_standard: bool

    def validate(self, class_name: str, lines_covered: int, lines_total: int) -> "ApexTestCoverageValidator.CoverageResult":
        if lines_total == 0:
            pct = 100.0
        else:
            pct = (lines_covered / lines_total) * 100.0
        return self.CoverageResult(
            class_name=class_name,
            lines_covered=lines_covered,
            lines_total=lines_total,
            coverage_pct=round(pct, 1),
            meets_platform_minimum=pct >= self.PLATFORM_MINIMUM_PCT,
            meets_enterprise_standard=pct >= self.ENTERPRISE_STANDARD_PCT,
        )

    def validate_batch(self, classes: List[Dict]) -> List["ApexTestCoverageValidator.CoverageResult"]:
        """Validate a list of {class_name, lines_covered, lines_total} dicts."""
        return [
            self.validate(c["class_name"], c["lines_covered"], c["lines_total"])
            for c in classes
        ]

    def org_coverage_pct(self, results: List["ApexTestCoverageValidator.CoverageResult"]) -> float:
        total_lines = sum(r.lines_total for r in results)
        if total_lines == 0:
            return 100.0
        covered = sum(r.lines_covered for r in results)
        return round((covered / total_lines) * 100.0, 1)
