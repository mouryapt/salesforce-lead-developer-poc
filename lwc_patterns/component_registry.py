"""
Lightning Web Component Patterns — models LWC component architecture,
wire adapter patterns, component communication (pubsub/events), and
Experience Cloud permissioning for enterprise Salesforce platforms.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class ComponentType(Enum):
    DATA_TABLE = "data_table"
    FORM = "form"
    RECORD_DETAIL = "record_detail"
    RELATED_LIST = "related_list"
    UTILITY = "utility"
    NAVIGATION = "navigation"
    DASHBOARD = "dashboard"


class WireAdapterType(Enum):
    GET_RECORD = "getRecord"
    GET_RELATED_LIST_RECORDS = "getRelatedListRecords"
    GET_LIST = "getList"
    APEX_WIRE = "apex_wire"
    CURRENT_USER = "currentUser"


class ComponentVisibility(Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    ADMIN_ONLY = "admin_only"
    PROFILE_RESTRICTED = "profile_restricted"


@dataclass
class WireAdapter:
    adapter_type: WireAdapterType
    object_api_name: str = ""
    fields: List[str] = field(default_factory=list)
    apex_method: str = ""

    def to_descriptor(self) -> Dict[str, Any]:
        desc: Dict[str, Any] = {"adapter": self.adapter_type.value}
        if self.object_api_name:
            desc["objectApiName"] = self.object_api_name
        if self.fields:
            desc["fields"] = self.fields
        if self.apex_method:
            desc["apexMethod"] = self.apex_method
        return desc


@dataclass
class ComponentProp:
    name: str
    prop_type: str  # "String", "Boolean", "Integer", "Object", "Array"
    required: bool = False
    default_value: Any = None
    track: bool = False  # @track for reactive private state


@dataclass
class LWCComponent:
    name: str
    component_type: ComponentType
    visibility: ComponentVisibility = ComponentVisibility.PUBLIC
    props: List[ComponentProp] = field(default_factory=list)
    wire_adapters: List[WireAdapter] = field(default_factory=list)
    child_components: List["LWCComponent"] = field(default_factory=list)
    event_names: List[str] = field(default_factory=list)
    description: str = ""
    reusable: bool = True

    def add_prop(self, prop: ComponentProp) -> None:
        self.props.append(prop)

    def add_wire_adapter(self, adapter: WireAdapter) -> None:
        self.wire_adapters.append(adapter)

    def add_child(self, child: "LWCComponent") -> None:
        if child not in self.child_components:
            self.child_components.append(child)

    def emit_event(self, event_name: str) -> None:
        if event_name not in self.event_names:
            self.event_names.append(event_name)

    @property
    def required_props(self) -> List[ComponentProp]:
        return [p for p in self.props if p.required]

    @property
    def reactive_props(self) -> List[ComponentProp]:
        return [p for p in self.props if p.track]

    def get_dependency_tree(self) -> List[str]:
        """Return all component names in the dependency tree (DFS)."""
        seen: Set[str] = set()
        result: List[str] = []

        def dfs(comp: LWCComponent) -> None:
            if comp.name in seen:
                return
            seen.add(comp.name)
            result.append(comp.name)
            for child in comp.child_components:
                dfs(child)

        dfs(self)
        return result


class LWCComponentRegistry:
    """
    Registry of LWC components for an Experience Cloud community or
    Service Cloud console, tracking reuse, composition, and permissioning.
    """

    def __init__(self, community_name: str = "default"):
        self.community_name = community_name
        self._components: Dict[str, LWCComponent] = {}
        self._profile_restrictions: Dict[str, Set[str]] = {}  # component → allowed profiles

    def register(self, component: LWCComponent) -> None:
        self._components[component.name] = component

    def get(self, name: str) -> LWCComponent:
        if name not in self._components:
            raise KeyError(f"Component '{name}' not registered in registry '{self.community_name}'")
        return self._components[name]

    def restrict_to_profiles(self, component_name: str, profiles: List[str]) -> None:
        self.get(component_name)  # validate exists
        self._components[component_name].visibility = ComponentVisibility.PROFILE_RESTRICTED
        self._profile_restrictions[component_name] = set(profiles)

    def is_visible_to_profile(self, component_name: str, profile: str) -> bool:
        comp = self.get(component_name)
        if comp.visibility == ComponentVisibility.PUBLIC:
            return True
        if comp.visibility == ComponentVisibility.ADMIN_ONLY:
            return profile == "System Administrator"
        if comp.visibility == ComponentVisibility.PROFILE_RESTRICTED:
            allowed = self._profile_restrictions.get(component_name, set())
            return profile in allowed
        return True

    @property
    def total_components(self) -> int:
        return len(self._components)

    @property
    def reusable_components(self) -> List[LWCComponent]:
        return [c for c in self._components.values() if c.reusable]

    def get_by_type(self, component_type: ComponentType) -> List[LWCComponent]:
        return [c for c in self._components.values() if c.component_type == component_type]

    def find_components_with_wire(self, adapter_type: WireAdapterType) -> List[LWCComponent]:
        return [
            c for c in self._components.values()
            if any(w.adapter_type == adapter_type for w in c.wire_adapters)
        ]

    def get_component_inventory(self) -> Dict[str, int]:
        return {ct.value: len(self.get_by_type(ct)) for ct in ComponentType}
