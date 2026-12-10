"""Endpoint-set circuit graph and name-independent network signatures."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Mapping

from .protel import ParsedNetlist


@dataclass(frozen=True, order=True)
class StableEndpoint:
    component_key: str
    physical_pin: str

    def as_tuple(self) -> tuple[str, str]:
        return self.component_key, self.physical_pin


@dataclass(frozen=True)
class GraphNetwork:
    name: str
    endpoints: frozenset[StableEndpoint]
    signature: str
    source_lines: tuple[int, ...]


@dataclass(frozen=True)
class CircuitGraph:
    networks: Mapping[str, GraphNetwork]
    endpoint_to_net: Mapping[StableEndpoint, str]
    identity_basis: str


def _network_signature(endpoints: frozenset[StableEndpoint]) -> str:
    canonical = sorted(endpoint.as_tuple() for endpoint in endpoints)
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_graph(
    parsed: ParsedNetlist,
    *,
    explicit_component_keys: Mapping[str, str] | None = None,
) -> CircuitGraph:
    """Build net-to-terminal sets.

    Without explicit keys, refs form *snapshot-local* endpoint IDs only. For
    comparing two snapshots, supply keys produced from a validated explicit
    one-to-one identity map; this function does not infer identity from Protel
    `Unique ID`, designator equality, value, part number, or coordinates.
    """
    keys = dict(explicit_component_keys or {})
    unknown_refs = set(keys) - set(parsed.components)
    if unknown_refs:
        raise ValueError(f"Identity keys reference unknown components: {sorted(unknown_refs)!r}")
    if any(not isinstance(key, str) or not key for key in keys.values()):
        raise ValueError("Canonical component keys must be non-empty strings")
    if len(set(keys.values())) != len(keys):
        raise ValueError("Canonical component keys must be one-to-one within a snapshot")

    networks: dict[str, GraphNetwork] = {}
    endpoint_to_net: dict[StableEndpoint, str] = {}
    for net in parsed.nets:
        endpoints = frozenset(
            StableEndpoint(keys.get(pin.designator, f"local:{pin.designator}"), pin.physical_pin)
            for pin in net.connections
        )
        graph_net = GraphNetwork(
            name=net.name,
            endpoints=endpoints,
            signature=_network_signature(endpoints),
            source_lines=tuple(pin.line_number for pin in net.connections),
        )
        networks[net.name] = graph_net
        for endpoint in endpoints:
            if endpoint in endpoint_to_net:
                raise ValueError(f"Endpoint appears in multiple graph nets: {endpoint}")
            endpoint_to_net[endpoint] = net.name
    return CircuitGraph(networks, endpoint_to_net,
                        "explicit" if explicit_component_keys is not None else "snapshot-local")
