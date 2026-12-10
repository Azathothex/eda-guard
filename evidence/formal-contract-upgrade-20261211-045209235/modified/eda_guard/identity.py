"""Explicit cross-snapshot component identity mappings.

No matching is inferred from designator, `Unique ID`, part number, or position.
Callers must supply a one-to-one set of pairs; unmatched rows remain additions
or removals for the caller to handle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal


class IdentityMappingError(ValueError):
    """Raised for ambiguous, repeated, or unknown component identity pairs."""


@dataclass(frozen=True)
class IdentityPair:
    baseline_ref: str
    candidate_ref: str


@dataclass(frozen=True)
class IdentityMap:
    pairs: tuple[IdentityPair, ...]
    baseline_unmatched: frozenset[str]
    candidate_unmatched: frozenset[str]


def validate_identity_map(
    baseline_components: Iterable[str],
    candidate_components: Iterable[str],
    pairs: Iterable[IdentityPair | tuple[str, str]],
) -> IdentityMap:
    """Validate explicit one-to-one pairs without guessing unmatched identities."""
    baseline = set(baseline_components)
    candidate = set(candidate_components)
    normalized: list[IdentityPair] = []
    seen_baseline: set[str] = set()
    seen_candidate: set[str] = set()

    for item in pairs:
        pair = item if isinstance(item, IdentityPair) else IdentityPair(*item)
        if pair.baseline_ref not in baseline:
            raise IdentityMappingError(f"Unknown baseline component: {pair.baseline_ref!r}")
        if pair.candidate_ref not in candidate:
            raise IdentityMappingError(f"Unknown candidate component: {pair.candidate_ref!r}")
        if pair.baseline_ref in seen_baseline:
            raise IdentityMappingError(f"Baseline component mapped more than once: {pair.baseline_ref!r}")
        if pair.candidate_ref in seen_candidate:
            raise IdentityMappingError(f"Candidate component mapped more than once: {pair.candidate_ref!r}")
        seen_baseline.add(pair.baseline_ref)
        seen_candidate.add(pair.candidate_ref)
        normalized.append(pair)

    return IdentityMap(
        pairs=tuple(normalized),
        baseline_unmatched=frozenset(baseline - seen_baseline),
        candidate_unmatched=frozenset(candidate - seen_candidate),
    )


def canonical_component_keys(
    identity_map: IdentityMap, side: Literal["baseline", "candidate"]
) -> dict[str, str]:
    """Return snapshot refs mapped to shared explicit pair keys.

    Unmatched components are intentionally omitted; callers must not silently
    treat their same-named refs or exporter IDs as cross-snapshot identities.
    """
    if side not in ("baseline", "candidate"):
        raise IdentityMappingError(f"Unknown snapshot side: {side!r}")
    if side == "baseline":
        return {pair.baseline_ref: f"pair:{pair.baseline_ref}" for pair in identity_map.pairs}
    return {pair.candidate_ref: f"pair:{pair.baseline_ref}" for pair in identity_map.pairs}
