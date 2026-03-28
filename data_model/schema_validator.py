"""
Salesforce Data Model Validator — models schema design validation, relationship
pattern analysis (lookup vs master-detail), governor limit risk assessment,
and data model anti-pattern detection used in enterprise Salesforce refactoring.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set


class RelationshipType(Enum):
    LOOKUP = "lookup"
    MASTER_DETAIL = "master_detail"
    MANY_TO_MANY = "many_to_many"
    SELF_LOOKUP = "self_lookup"
    EXTERNAL_LOOKUP = "external_lookup"


class FieldType(Enum):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    DATETIME = "datetime"
    BOOLEAN = "boolean"
    PICKLIST = "picklist"
    MULTI_PICKLIST = "multi_picklist"
    LOOKUP = "lookup"
    MASTER_DETAIL = "master_detail"
    FORMULA = "formula"
    ROLL_UP_SUMMARY = "roll_up_summary"
    LONG_TEXT = "long_text"
    RICH_TEXT = "rich_text"


class AntiPattern(Enum):
    TOO_MANY_LOOKUP_FILTERS = "too_many_lookup_filters"
    EXCESSIVE_FORMULA_FIELDS = "excessive_formula_fields"
    CIRCULAR_DEPENDENCY = "circular_dependency"
    DEEP_RELATIONSHIP_CHAIN = "deep_relationship_chain"
    MISSING_INDEXED_FIELD = "missing_indexed_field"
    HARDCODED_RECORD_TYPE = "hardcoded_record_type"
    UNLIMITED_ROLL_UP = "unlimited_roll_up"


@dataclass
class SObjectField:
    api_name: str
    label: str
    field_type: FieldType
    required: bool = False
    unique: bool = False
    indexed: bool = False
    reference_to: Optional[str] = None  # for lookup/master-detail

    @property
    def is_relationship(self) -> bool:
        return self.field_type in (FieldType.LOOKUP, FieldType.MASTER_DETAIL)


@dataclass
class SObjectRelationship:
    relationship_id: str
    parent_object: str
    child_object: str
    relationship_type: RelationshipType
    field_api_name: str
    cascade_delete: bool = False

    @property
    def is_cascade_delete(self) -> bool:
        return self.relationship_type == RelationshipType.MASTER_DETAIL or self.cascade_delete


@dataclass
class SObjectSchema:
    api_name: str
    label: str
    fields: Dict[str, SObjectField] = field(default_factory=dict)
    is_custom: bool = True
    sharingModel: str = "ReadWrite"

    def add_field(self, f: SObjectField) -> None:
        self.fields[f.api_name] = f

    def get_field(self, api_name: str) -> SObjectField:
        if api_name not in self.fields:
            raise KeyError(f"Field '{api_name}' not found on {self.api_name}")
        return self.fields[api_name]

    @property
    def relationship_fields(self) -> List[SObjectField]:
        return [f for f in self.fields.values() if f.is_relationship]

    @property
    def formula_field_count(self) -> int:
        return sum(1 for f in self.fields.values() if f.field_type == FieldType.FORMULA)

    @property
    def roll_up_summary_count(self) -> int:
        return sum(1 for f in self.fields.values() if f.field_type == FieldType.ROLL_UP_SUMMARY)


@dataclass
class AntiPatternFinding:
    pattern: AntiPattern
    object_api_name: str
    description: str
    severity: str  # "high", "medium", "low"
    recommendation: str


class DataModelValidator:
    """
    Validates Salesforce data model design against enterprise best practices.
    Detects anti-patterns that cause governor limit issues, performance problems,
    or maintenance debt in large enterprise orgs.
    """

    MAX_FORMULA_FIELDS = 10
    MAX_ROLL_UP_SUMMARIES = 5
    MAX_RELATIONSHIP_DEPTH = 5

    def __init__(self):
        self._schemas: Dict[str, SObjectSchema] = {}
        self._relationships: List[SObjectRelationship] = []

    def register_object(self, schema: SObjectSchema) -> None:
        self._schemas[schema.api_name] = schema

    def register_relationship(self, rel: SObjectRelationship) -> None:
        self._relationships.append(rel)

    def get_object(self, api_name: str) -> SObjectSchema:
        if api_name not in self._schemas:
            raise KeyError(f"Object '{api_name}' not registered in data model")
        return self._schemas[api_name]

    def get_child_objects(self, parent_api_name: str) -> List[str]:
        return [
            r.child_object for r in self._relationships
            if r.parent_object == parent_api_name
        ]

    def get_parent_objects(self, child_api_name: str) -> List[str]:
        return [
            r.parent_object for r in self._relationships
            if r.child_object == child_api_name
        ]

    def detect_circular_dependencies(self) -> List[List[str]]:
        """Detect circular lookup chains that can cause infinite trigger recursion."""
        cycles = []
        visited: Set[str] = set()

        def dfs(node: str, path: List[str]) -> None:
            if node in path:
                cycle_start = path.index(node)
                cycles.append(path[cycle_start:] + [node])
                return
            if node in visited:
                return
            visited.add(node)
            for child in self.get_child_objects(node):
                dfs(child, path + [node])

        for obj_name in self._schemas:
            if obj_name not in visited:
                dfs(obj_name, [])
        return cycles

    def detect_deep_relationship_chains(self) -> List[AntiPatternFinding]:
        """Detect relationship chains that exceed SOQL relationship traversal limits (5 levels)."""
        findings = []
        for obj_name in self._schemas:
            depth = self._relationship_depth(obj_name)
            if depth > self.MAX_RELATIONSHIP_DEPTH:
                findings.append(AntiPatternFinding(
                    pattern=AntiPattern.DEEP_RELATIONSHIP_CHAIN,
                    object_api_name=obj_name,
                    description=f"Relationship chain depth {depth} exceeds limit of {self.MAX_RELATIONSHIP_DEPTH}",
                    severity="high",
                    recommendation="Refactor to reduce parent-child traversal depth or use custom metadata",
                ))
        return findings

    def _relationship_depth(self, obj_name: str, visited: Optional[Set[str]] = None) -> int:
        if visited is None:
            visited = set()
        if obj_name in visited:
            return 0
        visited.add(obj_name)
        parents = self.get_parent_objects(obj_name)
        if not parents:
            return 0
        return 1 + max(self._relationship_depth(p, visited.copy()) for p in parents)

    def validate_formula_field_counts(self) -> List[AntiPatternFinding]:
        findings = []
        for obj_name, schema in self._schemas.items():
            if schema.formula_field_count > self.MAX_FORMULA_FIELDS:
                findings.append(AntiPatternFinding(
                    pattern=AntiPattern.EXCESSIVE_FORMULA_FIELDS,
                    object_api_name=obj_name,
                    description=f"{schema.formula_field_count} formula fields exceed recommended maximum of {self.MAX_FORMULA_FIELDS}",
                    severity="medium",
                    recommendation="Consolidate formula fields or move calculations to Apex triggers",
                ))
        return findings

    def validate_roll_up_summaries(self) -> List[AntiPatternFinding]:
        findings = []
        for obj_name, schema in self._schemas.items():
            if schema.roll_up_summary_count > self.MAX_ROLL_UP_SUMMARIES:
                findings.append(AntiPatternFinding(
                    pattern=AntiPattern.UNLIMITED_ROLL_UP,
                    object_api_name=obj_name,
                    description=f"{schema.roll_up_summary_count} roll-up summary fields may impact org performance",
                    severity="medium",
                    recommendation="Consider replacing with Apex-maintained counters for high-volume objects",
                ))
        return findings

    def run_full_validation(self) -> List[AntiPatternFinding]:
        findings: List[AntiPatternFinding] = []
        findings.extend(self.detect_deep_relationship_chains())
        findings.extend(self.validate_formula_field_counts())
        findings.extend(self.validate_roll_up_summaries())
        # Circular dependency check
        cycles = self.detect_circular_dependencies()
        for cycle in cycles:
            findings.append(AntiPatternFinding(
                pattern=AntiPattern.CIRCULAR_DEPENDENCY,
                object_api_name=" → ".join(cycle),
                description=f"Circular relationship detected: {' → '.join(cycle)}",
                severity="high",
                recommendation="Remove circular reference to prevent trigger recursion and SOQL issues",
            ))
        return findings

    @property
    def total_objects(self) -> int:
        return len(self._schemas)

    @property
    def total_relationships(self) -> int:
        return len(self._relationships)
