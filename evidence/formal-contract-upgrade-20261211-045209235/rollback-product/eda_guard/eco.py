"""Explicit-identity ECO differencing for the pre-approval prototype.

This module compares parsed schematic netlists. It does not mutate EDA files,
infer component identity, or authorize a change from labels alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

from .identity import IdentityMap, validate_identity_map
from .protel import ParsedNetlist


class ECODiffError(ValueError):
    """Raised when explicit snapshot identity cannot be validated."""


@dataclass(frozen=True)
class AuthorizedChange:
    """One exact allowed transition: (component, field, from, to).

    ``component`` is the baseline-side designator in an explicit identity pair.
    A missing attribute or pin assignment is represented by ``None``; an
    explicitly empty attribute remains the empty string.
    """

    component: str
    field: str
    from_value: str | None
    to_value: str | None

    def key(self) -> tuple[str, str, str | None, str | None]:
        return self.component, self.field, self.from_value, self.to_value


@dataclass(frozen=True)
class ECOChange:
    component: str
    candidate_component: str
    field: str
    from_value: str | None
    to_value: str | None
    kind: Literal["property", "pin_net_change"]
    from_net_members: tuple[str, ...] = ()
    to_net_members: tuple[str, ...] = ()

    def authorization(self) -> AuthorizedChange:
        return AuthorizedChange(self.component, self.field, self.from_value, self.to_value)


@dataclass(frozen=True)
class ECOComparison:
    changes: tuple[ECOChange, ...]
    unmatched_baseline: frozenset[str]
    unmatched_candidate: frozenset[str]
    identity_basis: Literal["explicit"] = "explicit"

    @property
    def property_changes(self) -> tuple[ECOChange, ...]:
        return tuple(change for change in self.changes if change.kind == "property")

    @property
    def pin_net_changes(self) -> tuple[ECOChange, ...]:
        return tuple(change for change in self.changes if change.kind == "pin_net_change")


def _validated_pairs(
    baseline: ParsedNetlist,
    candidate: ParsedNetlist,
    identity_map: IdentityMap,
) -> IdentityMap:
    if not isinstance(identity_map, IdentityMap):
        raise ECODiffError("An explicit IdentityMap is required; identity is never inferred")
    try:
        checked = validate_identity_map(
            baseline.components,
            candidate.components,
            identity_map.pairs,
        )
    except (TypeError, ValueError) as exc:
        raise ECODiffError(f"Invalid explicit identity map: {exc}") from exc
    if (checked.baseline_unmatched != identity_map.baseline_unmatched
            or checked.candidate_unmatched != identity_map.candidate_unmatched):
        raise ECODiffError("IdentityMap unmatched sets do not match its explicit pairs")
    return checked


def _net_assignments(
    parsed: ParsedNetlist,
    ref_to_baseline: dict[str, str],
) -> tuple[
    dict[tuple[str, str], str],
    dict[tuple[str, str], frozenset[tuple[str, str]]],
]:
    names: dict[tuple[str, str], str] = {}
    members: dict[str, set[tuple[str, str]]] = {}
    endpoint_net: dict[tuple[str, str], str] = {}
    for net in parsed.nets:
        stable_endpoints: set[tuple[str, str]] = set()
        for pin in net.connections:
            baseline_ref = ref_to_baseline.get(pin.designator)
            if baseline_ref is None:
                # Unmatched components are reported separately as a blocker;
                # do not invent a cross-snapshot identity for their pins.
                continue
            endpoint = (baseline_ref, pin.physical_pin)
            names[endpoint] = net.name
            endpoint_net[endpoint] = net.name
            stable_endpoints.add(endpoint)
        members[net.name] = stable_endpoints
    signature_by_name = {name: frozenset(items) for name, items in members.items()}
    return names, {
        endpoint: signature_by_name[net_name]
        for endpoint, net_name in endpoint_net.items()
    }


def compare_eco(
    baseline: ParsedNetlist,
    candidate: ParsedNetlist,
    identity_map: IdentityMap,
) -> ECOComparison:
    """Return exact property and endpoint/net-membership changes.

    A net-name-only rename with identical membership is not reported as a pin
    move. Each pin transfer is represented separately, so authorization can be
    limited to an exact component pin and old/new net labels.
    """
    checked = _validated_pairs(baseline, candidate, identity_map)
    changes: list[ECOChange] = []
    baseline_to_candidate: dict[str, str] = {}
    candidate_to_baseline: dict[str, str] = {}

    for pair in checked.pairs:
        baseline_to_candidate[pair.baseline_ref] = pair.candidate_ref
        candidate_to_baseline[pair.candidate_ref] = pair.baseline_ref
        before = baseline.components[pair.baseline_ref]
        after = candidate.components[pair.candidate_ref]
        for field in sorted(set(before.attributes) | set(after.attributes)):
            old_attr = before.attributes.get(field)
            new_attr = after.attributes.get(field)
            old_value = old_attr.value if old_attr is not None else None
            new_value = new_attr.value if new_attr is not None else None
            if old_value != new_value:
                changes.append(ECOChange(
                    component=pair.baseline_ref,
                    candidate_component=pair.candidate_ref,
                    field=field,
                    from_value=old_value,
                    to_value=new_value,
                    kind="property",
                ))

    old_names, old_members = _net_assignments(baseline, {
        ref: ref for ref in baseline.components
    })
    new_names, new_members = _net_assignments(candidate, candidate_to_baseline)
    for endpoint in sorted(set(old_members) | set(new_members)):
        old_membership = old_members.get(endpoint, frozenset())
        new_membership = new_members.get(endpoint, frozenset())
        old_net = old_names.get(endpoint)
        new_net = new_names.get(endpoint)
        # Membership sets suppress net-label-only renames. A real terminal
        # move changes both the pin's assigned net label and its endpoint set;
        # other pins left on the affected nets are not themselves ECO moves.
        if old_net == new_net or old_membership == new_membership:
            continue
        old_ref, pin = endpoint
        changes.append(ECOChange(
            component=old_ref,
            candidate_component=baseline_to_candidate.get(old_ref, old_ref),
            field=f"pin.{pin}.net",
            from_value=old_net,
            to_value=new_net,
            kind="pin_net_change",
            from_net_members=tuple(f"{ref}-{number}" for ref, number in sorted(old_membership)),
            to_net_members=tuple(f"{ref}-{number}" for ref, number in sorted(new_membership)),
        ))

    changes.sort(key=lambda item: (item.component, item.kind, item.field,
                                   item.from_value or "", item.to_value or ""))
    return ECOComparison(
        changes=tuple(changes),
        unmatched_baseline=checked.baseline_unmatched,
        unmatched_candidate=checked.candidate_unmatched,
    )


def normalize_authorizations(
    authorizations: Iterable[AuthorizedChange | tuple[str, str, str | None, str | None]],
) -> tuple[AuthorizedChange, ...]:
    """Validate authorization entries and reject duplicates or loose values."""
    result: list[AuthorizedChange] = []
    seen: set[tuple[str, str, str | None, str | None]] = set()
    try:
        iterator = iter(authorizations)
    except TypeError as exc:
        raise ECODiffError("Authorizations must be an iterable of exact four-field items") from exc
    for item in iterator:
        try:
            normalized = item if isinstance(item, AuthorizedChange) else AuthorizedChange(*item)
        except (TypeError, ValueError) as exc:
            raise ECODiffError(f"Malformed authorization item: {item!r}") from exc
        if (not isinstance(normalized.component, str) or not normalized.component
                or not isinstance(normalized.field, str) or not normalized.field):
            raise ECODiffError("Authorization component and field must be non-empty")
        if (normalized.from_value is not None and not isinstance(normalized.from_value, str)):
            raise ECODiffError("Authorization from value must be a string or None")
        if normalized.to_value is not None and not isinstance(normalized.to_value, str):
            raise ECODiffError("Authorization to value must be a string or None")
        if normalized.from_value == normalized.to_value:
            raise ECODiffError("Authorization must describe a real from/to transition")
        key = normalized.key()
        if key in seen:
            raise ECODiffError(f"Duplicate authorization item: {key!r}")
        seen.add(key)
        result.append(normalized)
    return tuple(result)


def authorize_changes(
    comparison: ECOComparison,
    authorizations: Iterable[AuthorizedChange | tuple[str, str, str | None, str | None]],
) -> tuple[tuple[ECOChange, ...], tuple[ECOChange, ...], tuple[AuthorizedChange, ...]]:
    """Partition observed changes by exact four-field authorization tuples."""
    allowed = normalize_authorizations(authorizations)
    allowed_keys = {item.key() for item in allowed}
    used: set[tuple[str, str, str | None, str | None]] = set()
    accepted: list[ECOChange] = []
    rejected: list[ECOChange] = []
    for change in comparison.changes:
        key = change.authorization().key()
        if key in allowed_keys:
            accepted.append(change)
            used.add(key)
        else:
            rejected.append(change)
    unused = tuple(item for item in allowed if item.key() not in used)
    return tuple(accepted), tuple(rejected), unused
