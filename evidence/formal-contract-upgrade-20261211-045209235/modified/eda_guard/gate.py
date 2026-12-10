"""Result gate merging explicit ECO authorization and divider rules.

The gate is a local pre-approval prototype over exported netlists, not a
replacement for native EDA DRC/ERC, simulation, or engineering sign-off.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

from .eco import (
    AuthorizedChange,
    ECOChange,
    ECOComparison,
    ECODiffError,
    authorize_changes,
    compare_eco,
    normalize_authorizations,
)
from .identity import IdentityMap
from .protel import ParsedNetlist
from .rules import DividerContract, DividerEvaluation, evaluate_divider


GateStatus = Literal["PASS", "REJECT", "BLOCKED"]


@dataclass(frozen=True)
class GateFinding:
    code: str
    message: str


@dataclass(frozen=True)
class GateResult:
    status: GateStatus
    findings: tuple[GateFinding, ...]
    comparison: ECOComparison | None
    authorized_changes: tuple[ECOChange, ...]
    unauthorized_changes: tuple[ECOChange, ...]
    unused_authorizations: tuple[AuthorizedChange, ...]
    baseline_rules: DividerEvaluation | None
    candidate_rules: DividerEvaluation | None


def evaluate_gate(
    baseline: ParsedNetlist,
    candidate: ParsedNetlist,
    contract: DividerContract,
    *,
    identity_map: IdentityMap | None,
    authorizations: Iterable[AuthorizedChange | tuple[str, str, str | None, str | None]] = (),
    baseline_contract: DividerContract | None = None,
) -> GateResult:
    """Run baseline sanity, exact ECO authorization, and candidate contract rules.

    Missing/invalid identity evidence or unsupported baseline/input data yields
    ``BLOCKED``. Known unauthorized ECOs or violated candidate rules yield
    ``REJECT``. Only a valid baseline, fully assessed candidate, and exact
    authorization coverage can yield ``PASS``. An explicit ``baseline_contract``
    validates the prior requirements when an authorized ECO changes the output
    target. Omitting it preserves evaluation of both snapshots under ``contract``.
    """
    findings: list[GateFinding] = []
    if not isinstance(contract, DividerContract):
        return GateResult("BLOCKED", (GateFinding(
            "CONTRACT_REQUIRED", "An explicit DividerContract, including ideal_dc_source, is required."
        ),), None, (), (), (), None, None)
    if baseline_contract is None:
        baseline_contract = contract
    elif not isinstance(baseline_contract, DividerContract):
        return GateResult("BLOCKED", (GateFinding(
            "BASELINE_CONTRACT_REQUIRED", "An explicit baseline DividerContract is required when provided."
        ),), None, (), (), (), None, None)
    try:
        normalized_authorizations = normalize_authorizations(authorizations)
    except ECODiffError as exc:
        return GateResult("BLOCKED", (GateFinding("AUTHORIZATION_INVALID", str(exc)),),
                          None, (), (), (), None, None)
    if identity_map is None:
        return GateResult("BLOCKED", (GateFinding("IDENTITY_MAP_REQUIRED",
                                                   "Explicit baseline-to-candidate component mapping is required."),),
                          None, (), (), normalized_authorizations, None, None)
    try:
        comparison = compare_eco(baseline, candidate, identity_map)
        accepted, denied, unused = authorize_changes(comparison, normalized_authorizations)
    except ECODiffError as exc:
        return GateResult("BLOCKED", (GateFinding("ECO_COMPARISON_BLOCKED", str(exc)),),
                          None, (), (), normalized_authorizations, None, None)

    if comparison.unmatched_baseline or comparison.unmatched_candidate:
        findings.append(GateFinding(
            "UNMAPPED_COMPONENTS",
            "All additions/removals must be explicitly mapped and handled before this prototype can assess the ECO; "
            f"unmatched baseline={sorted(comparison.unmatched_baseline)!r}, "
            f"candidate={sorted(comparison.unmatched_candidate)!r}.",
        ))

    baseline_rules = evaluate_divider(baseline, baseline_contract)
    candidate_rules = evaluate_divider(candidate, contract)
    baseline_not_accepted = baseline_rules.status != "PASS"
    if baseline_not_accepted:
        findings.append(GateFinding("BASELINE_NOT_ACCEPTED",
                                    f"Baseline contract evaluation is {baseline_rules.status}."))
        for item in baseline_rules.findings:
            findings.append(GateFinding("BASELINE_" + item.code, item.message))
    if denied:
        for change in denied:
            findings.append(GateFinding(
                "UNAUTHORIZED_CHANGE",
                f"No exact authorization for ({change.component!r}, {change.field!r}, "
                f"{change.from_value!r}, {change.to_value!r}).",
            ))
    for item in candidate_rules.findings:
        findings.append(GateFinding(item.code, item.message))

    blocked = bool(comparison.unmatched_baseline or comparison.unmatched_candidate)
    blocked = blocked or baseline_not_accepted or candidate_rules.status == "BLOCKED"
    rejected = bool(denied) or candidate_rules.status == "REJECT"
    rejected = rejected or baseline_rules.status == "REJECT"
    status: GateStatus = "BLOCKED" if blocked else "REJECT" if rejected else "PASS"
    return GateResult(status, tuple(findings), comparison, accepted, denied, unused,
                      baseline_rules, candidate_rules)
