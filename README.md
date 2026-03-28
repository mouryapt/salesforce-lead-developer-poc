# Salesforce Lead Developer POC

Python implementation demonstrating enterprise Salesforce technical leadership capabilities:
Apex trigger handler framework, Lightning Web Component architecture patterns,
Copado CI/CD deployment pipelines, and Salesforce data model validation.

Built to mirror the Salesforce technical leadership requirements for the Cpl Life Sciences
Salesforce Lead Developer role at an FCA-regulated financial services client.

## Modules

| Module | Salesforce Equivalent | Capabilities |
|--------|----------------------|--------------|
| `apex_framework/trigger_handler.py` | Apex Trigger Handler | Single-trigger pattern, before/after routing, CaseHandler (Service Cloud), test coverage validation |
| `lwc_patterns/component_registry.py` | LWC Component Architecture | Component registry, wire adapters, Experience Cloud permissioning, dependency tree |
| `copado_pipeline/deployment_pipeline.py` | Copado CI/CD | Promotion chain (scratch→dev→SIT→UAT→staging→prod), quality gates, PMD, rollback |
| `data_model/schema_validator.py` | Schema Builder | Anti-pattern detection (circular deps, formula overload, RUS limits), relationship modelling |

## Quick Start

```bash
pip install -r requirements.txt
pytest tests/ -v
```

## Test Coverage

```
tests/test_apex_framework.py    — 32 tests (TriggerHandler, CaseHandler, CoverageValidator)
tests/test_copado_pipeline.py   — 24 tests (DeploymentPipeline, QualityGate, PMDAnalysis)
tests/test_data_model.py        — 20 tests (DataModelValidator, SObjectSchema, anti-patterns)
tests/test_lwc_patterns.py      — 20 tests (LWCComponent, ComponentRegistry, permissioning)
```

## Key Patterns

### Apex Trigger Handler (single-trigger-per-object)
```python
from apex_framework.trigger_handler import CaseHandler, TriggerContext, TriggerOperation, SObjectRecord

handler = CaseHandler()
context = TriggerContext(
    operation=TriggerOperation.BEFORE_INSERT,
    new_records=[SObjectRecord("001", "Case", {"Subject": "Urgent Issue", "AccountId": "001AC"})],
)
handler.execute(context)  # auto-defaults Status=New, Priority=Medium, validates required fields
```

### Copado Deployment Pipeline
```python
from copado_pipeline.deployment_pipeline import CopadoDeploymentPipeline, PipelineStage, QualityGate

pipeline = CopadoDeploymentPipeline("EMAS Release Pipeline")
gate = QualityGate("G1", "Enterprise Gate", min_coverage_pct=75.0, enterprise_coverage_pct=85.0)
pipeline.add_quality_gate(gate)

result = pipeline.deploy(PipelineStage.DEVELOPMENT, components=25, coverage_pct=88.0, gate_id="G1")
# Enforces: coverage ≥ 75%, no blocking PMD violations, stage promotion chain
```

### Data Model Anti-Pattern Detection
```python
from data_model.schema_validator import DataModelValidator, SObjectSchema, FieldType, SObjectField

validator = DataModelValidator()
schema = SObjectSchema("Case__c", "Case")
for i in range(12):  # too many formula fields
    schema.add_field(SObjectField(f"Formula_{i}__c", f"Formula", FieldType.FORMULA))
validator.register_object(schema)

findings = validator.run_full_validation()
# Returns: AntiPattern.EXCESSIVE_FORMULA_FIELDS with recommendation
```
