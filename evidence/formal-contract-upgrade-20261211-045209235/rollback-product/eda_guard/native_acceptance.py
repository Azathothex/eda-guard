"""Strict acceptance for the three legacy native-export integration cases.

This validates a gate report against the fixed Value-only fault fixture. It does
not invoke EDA, establish BOM consistency, or validate a real part replacement.
The caller must independently supply hashes of the freshly exported netlists.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext
import re
from typing import Any


_AUTHORIZATION = {
    "component": "R2", "field": "Value",
    "from_value": "10kΩ", "to_value": "1kΩ",
}
_CHANGE = {
    **_AUTHORIZATION, "candidate_component": "R2", "kind": "property",
    "from_net_members": [], "to_net_members": [],
}
_NAME_CHANGE = {**_CHANGE, "field": "Name"}
_FAULT_CODES = {"NOMINAL_OUTPUT_OUT_OF_RANGE", "WORST_CASE_OUT_OF_RANGE"}
_TOPOLOGY = frozenset({
    frozenset({"R1-2", "R2-1"}),
    frozenset({"J1-1", "R1-1"}),
    frozenset({"J1-2", "R2-2"}),
})


def _object(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be an object")
    return value


def _field(record: dict[str, Any], key: str, path: str) -> Any:
    if key not in record:
        raise ValueError(f"Missing {path}.{key}")
    return record[key]


def _equal(actual: Any, expected: Any, path: str) -> None:
    if actual != expected:
        raise ValueError(f"{path}: expected {expected!r}, observed {actual!r}")


def _decimal(value: Any, path: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"{path} must be a finite decimal")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{path} must be a finite decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{path} must be a finite decimal")
    return result


def _codes(value: Any, path: str) -> set[str]:
    if not isinstance(value, list):
        raise ValueError(f"{path} must be a findings list")
    codes = []
    for index, item in enumerate(value):
        finding = _object(item, f"{path}[{index}]")
        code = _field(finding, "code", f"{path}[{index}]")
        message = _field(finding, "message", f"{path}[{index}]")
        if not isinstance(code, str) or not code or not isinstance(message, str) or not message:
            raise ValueError(f"{path}[{index}] requires a non-empty code and message")
        codes.append(code)
    if len(codes) != len(set(codes)):
        raise ValueError(f"{path} contains duplicate finding codes")
    return set(codes)


def _rules(value: Any, path: str, *, r2: Decimal, fault: bool) -> None:
    rules = _object(value, path)
    _equal(_field(rules, "status", path), "REJECT" if fault else "PASS", path + ".status")
    _equal(_codes(_field(rules, "findings", path), path + ".findings"),
           _FAULT_CODES if fault else set(), path + ".findings")
    with localcontext() as context:
        context.prec = 50
        r1, voltage, tolerance = Decimal(10000), Decimal("3.3"), Decimal("0.01")
        expected = {
            "r1_ohm": r1,
            "r2_ohm": r2,
            "nominal_output_v": voltage * r2 / (r1 + r2),
            "worst_case_min_v": voltage * r2 * (1 - tolerance) / (
                r1 * (1 + tolerance) + r2 * (1 - tolerance)),
            "worst_case_max_v": voltage * r2 * (1 + tolerance) / (
                r1 * (1 - tolerance) + r2 * (1 + tolerance)),
        }
    for key, expected_value in expected.items():
        _equal(_decimal(_field(rules, key, path), path + "." + key),
               expected_value, path + "." + key)

    topology = _object(_field(rules, "observed_topology", path), path + ".observed_topology")
    partitions = []
    endpoints_seen: set[str] = set()
    for name, endpoints in topology.items():
        if (not isinstance(name, str) or not name or not isinstance(endpoints, list)
                or any(not isinstance(endpoint, str) or not endpoint for endpoint in endpoints)):
            raise ValueError(f"{path}.observed_topology must map names to endpoint lists")
        if len(endpoints) != len(set(endpoints)) or endpoints_seen.intersection(endpoints):
            raise ValueError(f"{path}.observed_topology repeats an endpoint")
        endpoints_seen.update(endpoints)
        partitions.append(frozenset(endpoints))
    _equal(frozenset(partitions), _TOPOLOGY, path + ".observed_topology")


def validate_native_gate_report(
    report: Any, label: str, baseline_sha256: str, candidate_sha256: str,
    *, expect_native_name_change: bool = False,
) -> None:
    """Raise ``ValueError`` unless the hash-bound fixture report is accepted.

    BASELINE and ROLLBACK must be unchanged 10k/10k PASS cases. MODIFIED must
    contain the authorized R2.Value fault and both voltage-range failures.
    The explicit native-export profile also requires the observed R2.Name
    change to remain unauthorized, with its exact UNAUTHORIZED_CHANGE finding.
    It never grants authorization or discards that extra change. Network labels
    may change while their endpoint partition remains identical.
    """
    if label not in ("BASELINE", "MODIFIED", "ROLLBACK"):
        raise ValueError(f"Unknown native acceptance label: {label!r}")
    record = _object(report, "report")
    _equal(_field(record, "schema", "report"), "eda_guard.report/v1", "report.schema")
    fault = label == "MODIFIED"
    expected_status, expected_exit = ("REJECT", 2) if fault else ("PASS", 0)
    _equal(_field(record, "status", "report"), expected_status, "report.status")
    exit_code = _field(record, "exit_code", "report")
    if type(exit_code) is not int:
        raise ValueError("report.exit_code must be an integer")
    _equal(exit_code, expected_exit, "report.exit_code")

    sources = _object(_field(record, "sources", "report"), "report.sources")
    for side, digest in (("baseline", baseline_sha256), ("candidate", candidate_sha256)):
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError(f"Expected {side}_sha256 must be a lowercase SHA-256 hex digest")
        source = _object(_field(sources, side, "report.sources"), "report.sources." + side)
        _equal(_field(source, "sha256", "report.sources." + side), digest,
               "report.sources." + side + ".sha256")

    comparison = _object(_field(record, "comparison", "report"), "report.comparison")
    _equal(_field(comparison, "identity_basis", "report.comparison"), "explicit",
           "report.comparison.identity_basis")
    for key in ("unmatched_baseline", "unmatched_candidate"):
        _equal(_field(comparison, key, "report.comparison"), [], "report.comparison." + key)
    native_name_fault = fault and expect_native_name_change
    expected_changes = ([_NAME_CHANGE, _CHANGE] if native_name_fault else [_CHANGE]) if fault else []
    _equal(_field(comparison, "changes", "report.comparison"), expected_changes,
           "report.comparison.changes")
    _equal(_field(record, "authorized_changes", "report"), [_CHANGE] if fault else [],
           "report.authorized_changes")
    _equal(_field(record, "unauthorized_changes", "report"), [_NAME_CHANGE] if native_name_fault else [],
           "report.unauthorized_changes")
    unused = _field(record, "unused_authorizations", "report")
    if fault:
        _equal(unused, [], "report.unused_authorizations")
    elif unused != [] and unused != [_AUTHORIZATION]:
        raise ValueError("report.unused_authorizations contains an unexpected authorization")
    expected_findings = _FAULT_CODES | {"UNAUTHORIZED_CHANGE"} if native_name_fault else _FAULT_CODES if fault else set()
    _equal(_codes(_field(record, "findings", "report"), "report.findings"),
           expected_findings, "report.findings")
    _rules(_field(record, "baseline_rules", "report"), "report.baseline_rules",
           r2=Decimal(10000), fault=False)
    _rules(_field(record, "candidate_rules", "report"), "report.candidate_rules",
           r2=Decimal(1000) if fault else Decimal(10000), fault=fault)
