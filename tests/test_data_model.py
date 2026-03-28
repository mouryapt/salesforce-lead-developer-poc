"""Tests for Salesforce Data Model Validator."""
import pytest
from data_model.schema_validator import (
    AntiPattern,
    DataModelValidator,
    FieldType,
    RelationshipType,
    SObjectField,
    SObjectRelationship,
    SObjectSchema,
)


def make_schema(api_name="Account__c", label="Account", formula_fields=0, russ=0) -> SObjectSchema:
    schema = SObjectSchema(api_name=api_name, label=label)
    for i in range(formula_fields):
        schema.add_field(SObjectField(f"Formula_{i}__c", f"Formula {i}", FieldType.FORMULA))
    for i in range(russ):
        schema.add_field(SObjectField(f"RUS_{i}__c", f"RUS {i}", FieldType.ROLL_UP_SUMMARY))
    return schema


def make_rel(rid, parent, child, rel_type=RelationshipType.LOOKUP, field="Lookup__c") -> SObjectRelationship:
    return SObjectRelationship(
        relationship_id=rid,
        parent_object=parent,
        child_object=child,
        relationship_type=rel_type,
        field_api_name=field,
    )


# --- SObjectField ---

class TestSObjectField:
    def test_relationship_field_detection(self):
        f = SObjectField("Account__c", "Account", FieldType.LOOKUP, reference_to="Account")
        assert f.is_relationship is True

    def test_non_relationship_field(self):
        f = SObjectField("Name", "Name", FieldType.TEXT)
        assert f.is_relationship is False


# --- SObjectSchema ---

class TestSObjectSchema:
    def test_add_and_get_field(self):
        schema = make_schema()
        f = SObjectField("Status__c", "Status", FieldType.PICKLIST)
        schema.add_field(f)
        assert schema.get_field("Status__c") is f

    def test_get_missing_field_raises(self):
        schema = make_schema()
        with pytest.raises(KeyError):
            schema.get_field("Ghost__c")

    def test_formula_field_count(self):
        schema = make_schema(formula_fields=5)
        assert schema.formula_field_count == 5

    def test_roll_up_summary_count(self):
        schema = make_schema(russ=3)
        assert schema.roll_up_summary_count == 3

    def test_relationship_fields(self):
        schema = make_schema()
        schema.add_field(SObjectField("Account__c", "Account", FieldType.LOOKUP))
        schema.add_field(SObjectField("Name", "Name", FieldType.TEXT))
        assert len(schema.relationship_fields) == 1


# --- DataModelValidator ---

class TestDataModelValidator:
    def setup_method(self):
        self.validator = DataModelValidator()

    def test_register_and_get_object(self):
        schema = make_schema("Case__c")
        self.validator.register_object(schema)
        assert self.validator.get_object("Case__c") is schema

    def test_missing_object_raises(self):
        with pytest.raises(KeyError):
            self.validator.get_object("Ghost__c")

    def test_get_child_objects(self):
        self.validator.register_object(make_schema("Account"))
        self.validator.register_object(make_schema("Contact"))
        self.validator.register_relationship(make_rel("R1", "Account", "Contact"))
        children = self.validator.get_child_objects("Account")
        assert "Contact" in children

    def test_get_parent_objects(self):
        self.validator.register_object(make_schema("Account"))
        self.validator.register_object(make_schema("Contact"))
        self.validator.register_relationship(make_rel("R1", "Account", "Contact"))
        parents = self.validator.get_parent_objects("Contact")
        assert "Account" in parents

    def test_no_circular_dependency(self):
        self.validator.register_object(make_schema("A"))
        self.validator.register_object(make_schema("B"))
        self.validator.register_relationship(make_rel("R1", "A", "B"))
        cycles = self.validator.detect_circular_dependencies()
        assert cycles == []

    def test_detects_circular_dependency(self):
        self.validator.register_object(make_schema("A"))
        self.validator.register_object(make_schema("B"))
        self.validator.register_object(make_schema("C"))
        self.validator.register_relationship(make_rel("R1", "A", "B"))
        self.validator.register_relationship(make_rel("R2", "B", "C"))
        self.validator.register_relationship(make_rel("R3", "C", "A"))
        cycles = self.validator.detect_circular_dependencies()
        assert len(cycles) > 0

    def test_formula_field_anti_pattern_detected(self):
        schema = make_schema("Heavy__c", formula_fields=12)
        self.validator.register_object(schema)
        findings = self.validator.validate_formula_field_counts()
        assert any(f.pattern == AntiPattern.EXCESSIVE_FORMULA_FIELDS for f in findings)

    def test_formula_field_within_limit_no_finding(self):
        schema = make_schema("Light__c", formula_fields=5)
        self.validator.register_object(schema)
        findings = self.validator.validate_formula_field_counts()
        assert findings == []

    def test_roll_up_summary_anti_pattern(self):
        schema = make_schema("Agg__c", russ=7)
        self.validator.register_object(schema)
        findings = self.validator.validate_roll_up_summaries()
        assert any(f.pattern == AntiPattern.UNLIMITED_ROLL_UP for f in findings)

    def test_roll_up_within_limit_no_finding(self):
        schema = make_schema("Agg__c", russ=3)
        self.validator.register_object(schema)
        findings = self.validator.validate_roll_up_summaries()
        assert findings == []

    def test_run_full_validation_combines_findings(self):
        schema = make_schema("BigObj__c", formula_fields=12, russ=7)
        self.validator.register_object(schema)
        findings = self.validator.run_full_validation()
        patterns = {f.pattern for f in findings}
        assert AntiPattern.EXCESSIVE_FORMULA_FIELDS in patterns
        assert AntiPattern.UNLIMITED_ROLL_UP in patterns

    def test_total_objects_and_relationships(self):
        self.validator.register_object(make_schema("A"))
        self.validator.register_object(make_schema("B"))
        self.validator.register_relationship(make_rel("R1", "A", "B"))
        assert self.validator.total_objects == 2
        assert self.validator.total_relationships == 1

    def test_cascade_delete_master_detail(self):
        rel = SObjectRelationship(
            "R1", "Account", "Case",
            RelationshipType.MASTER_DETAIL, "Account__c"
        )
        assert rel.is_cascade_delete is True

    def test_no_cascade_delete_lookup(self):
        rel = SObjectRelationship(
            "R1", "Account", "Contact",
            RelationshipType.LOOKUP, "Account__c",
            cascade_delete=False
        )
        assert rel.is_cascade_delete is False
