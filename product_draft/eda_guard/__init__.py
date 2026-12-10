"""Pre-approval technical draft for EDA connectivity/identity processing.

This package is not a released product and does not invoke the EDA CLI.
"""

from .graph import CircuitGraph, GraphNetwork, StableEndpoint, build_graph
from .identity import (
    IdentityMap,
    IdentityPair,
    IdentityMappingError,
    canonical_component_keys,
    validate_identity_map,
)
from .eco import (
    AuthorizedChange,
    ECOChange,
    ECOComparison,
    ECODiffError,
    authorize_changes,
    compare_eco,
    normalize_authorizations,
)
from .rules import (
    DividerContract,
    DividerEvaluation,
    RuleFinding,
    evaluate_divider,
    observed_topology,
    resistance_ohm,
)
from .gate import GateFinding, GateResult, GateStatus, evaluate_gate
from .protel import (
    Attribute,
    Component,
    Net,
    NetlistParseError,
    ParsedNetlist,
    PinConnection,
    parse_netlist,
)

__all__ = [
    "Attribute", "AuthorizedChange", "CircuitGraph", "Component", "DividerContract",
    "DividerEvaluation", "ECOChange", "ECOComparison", "ECODiffError", "GateFinding",
    "GateResult", "GateStatus", "GraphNetwork", "IdentityMap", "IdentityMappingError",
    "IdentityPair", "Net", "NetlistParseError", "ParsedNetlist", "PinConnection",
    "RuleFinding", "StableEndpoint", "authorize_changes", "build_graph",
    "canonical_component_keys", "compare_eco", "evaluate_divider", "evaluate_gate",
    "normalize_authorizations", "observed_topology", "parse_netlist", "resistance_ohm",
    "validate_identity_map",
]
