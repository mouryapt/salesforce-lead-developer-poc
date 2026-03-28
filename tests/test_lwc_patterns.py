"""Tests for LWC Component Registry."""
import pytest
from lwc_patterns.component_registry import (
    ComponentType,
    ComponentVisibility,
    LWCComponent,
    LWCComponentRegistry,
    WireAdapter,
    WireAdapterType,
    ComponentProp,
)


def make_component(
    name="caseList",
    component_type=ComponentType.DATA_TABLE,
    visibility=ComponentVisibility.PUBLIC,
) -> LWCComponent:
    return LWCComponent(name=name, component_type=component_type, visibility=visibility)


# --- LWCComponent ---

class TestLWCComponent:
    def test_add_prop(self):
        comp = make_component()
        comp.add_prop(ComponentProp("recordId", "String", required=True))
        assert len(comp.props) == 1

    def test_required_props(self):
        comp = make_component()
        comp.add_prop(ComponentProp("recordId", "String", required=True))
        comp.add_prop(ComponentProp("showDetails", "Boolean", required=False))
        assert len(comp.required_props) == 1

    def test_reactive_props(self):
        comp = make_component()
        comp.add_prop(ComponentProp("data", "Array", track=True))
        comp.add_prop(ComponentProp("label", "String", track=False))
        assert len(comp.reactive_props) == 1

    def test_add_wire_adapter(self):
        comp = make_component()
        adapter = WireAdapter(WireAdapterType.GET_RECORD, "Case", ["Subject", "Status"])
        comp.add_wire_adapter(adapter)
        assert len(comp.wire_adapters) == 1

    def test_add_child_no_duplicate(self):
        parent = make_component("parent")
        child = make_component("child")
        parent.add_child(child)
        parent.add_child(child)
        assert len(parent.child_components) == 1

    def test_emit_event_no_duplicate(self):
        comp = make_component()
        comp.emit_event("caseselect")
        comp.emit_event("caseselect")
        assert comp.event_names.count("caseselect") == 1

    def test_dependency_tree_single(self):
        comp = make_component("A")
        tree = comp.get_dependency_tree()
        assert tree == ["A"]

    def test_dependency_tree_with_children(self):
        parent = make_component("parent")
        child1 = make_component("child1")
        child2 = make_component("child2")
        parent.add_child(child1)
        parent.add_child(child2)
        tree = parent.get_dependency_tree()
        assert "parent" in tree
        assert "child1" in tree
        assert "child2" in tree

    def test_dependency_tree_deduplicates(self):
        shared = make_component("shared")
        comp_a = make_component("A")
        comp_b = make_component("B")
        comp_a.add_child(shared)
        comp_b.add_child(shared)
        parent = make_component("parent")
        parent.add_child(comp_a)
        parent.add_child(comp_b)
        tree = parent.get_dependency_tree()
        assert tree.count("shared") == 1


# --- LWCComponentRegistry ---

class TestLWCComponentRegistry:
    def setup_method(self):
        self.registry = LWCComponentRegistry("Service Cloud Console")

    def test_register_and_get(self):
        comp = make_component("caseList")
        self.registry.register(comp)
        assert self.registry.get("caseList") is comp

    def test_get_missing_raises(self):
        with pytest.raises(KeyError):
            self.registry.get("ghost")

    def test_total_components(self):
        self.registry.register(make_component("A"))
        self.registry.register(make_component("B"))
        assert self.registry.total_components == 2

    def test_reusable_components(self):
        reusable = LWCComponent("util", ComponentType.UTILITY, reusable=True)
        non_reusable = LWCComponent("oneoff", ComponentType.FORM, reusable=False)
        self.registry.register(reusable)
        self.registry.register(non_reusable)
        assert len(self.registry.reusable_components) == 1

    def test_get_by_type(self):
        self.registry.register(make_component("dt1", ComponentType.DATA_TABLE))
        self.registry.register(make_component("dt2", ComponentType.DATA_TABLE))
        self.registry.register(make_component("form1", ComponentType.FORM))
        dt_comps = self.registry.get_by_type(ComponentType.DATA_TABLE)
        assert len(dt_comps) == 2

    def test_restrict_to_profiles(self):
        comp = make_component("adminOnly")
        self.registry.register(comp)
        self.registry.restrict_to_profiles("adminOnly", ["System Administrator"])
        assert self.registry.is_visible_to_profile("adminOnly", "System Administrator") is True
        assert self.registry.is_visible_to_profile("adminOnly", "Standard User") is False

    def test_public_visible_to_all(self):
        comp = make_component("public", visibility=ComponentVisibility.PUBLIC)
        self.registry.register(comp)
        assert self.registry.is_visible_to_profile("public", "Standard User") is True

    def test_admin_only_visible_to_admin(self):
        comp = make_component("admin", visibility=ComponentVisibility.ADMIN_ONLY)
        self.registry.register(comp)
        assert self.registry.is_visible_to_profile("admin", "System Administrator") is True
        assert self.registry.is_visible_to_profile("admin", "Sales User") is False

    def test_find_components_with_wire(self):
        comp1 = make_component("A")
        comp1.add_wire_adapter(WireAdapter(WireAdapterType.GET_RECORD, "Case"))
        comp2 = make_component("B")
        comp2.add_wire_adapter(WireAdapter(WireAdapterType.APEX_WIRE))
        self.registry.register(comp1)
        self.registry.register(comp2)
        wire_comps = self.registry.find_components_with_wire(WireAdapterType.GET_RECORD)
        assert len(wire_comps) == 1
        assert wire_comps[0].name == "A"

    def test_component_inventory(self):
        self.registry.register(make_component("dt1", ComponentType.DATA_TABLE))
        self.registry.register(make_component("f1", ComponentType.FORM))
        inventory = self.registry.get_component_inventory()
        assert inventory["data_table"] == 1
        assert inventory["form"] == 1
