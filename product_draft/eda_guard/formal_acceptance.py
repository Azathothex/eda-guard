"""Strict acceptance of the frozen formal divider case reports.

The caller supplies hashes of independently read netlists/contracts and the
property authorization frozen from an independent library reference.  This
validator does not infer authorization from a candidate report, invoke EDA,
establish BOM consistency, or claim a physical voltage for a miswired circuit.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation, localcontext
import re
from typing import Any


_LABELS = {"CG-001", "CG-002", "CG-003-CLEAN", "CG-003-MISWIRE", "ROLLBACK"}
_AUTH_FIELDS = {"component", "field", "from_value", "to_value"}
_CHANGE_FIELDS = _AUTH_FIELDS | {
    "candidate_component", "kind", "from_net_members", "to_net_members",
}
_OUTPUT = frozenset({"R1-2", "R2-1"})
_INPUT = frozenset({"J1-1", "R1-1"})
_GROUND = frozenset({"J1-2", "R2-2"})
_TOPOLOGY = frozenset({_OUTPUT, _INPUT, _GROUND})
_BRIDGED_GROUND = _OUTPUT | _GROUND
_MISWIRE_TOPOLOGY = frozenset({_INPUT, _BRIDGED_GROUND})
_VOLTAGE_FINDINGS = Counter({
    "NOMINAL_OUTPUT_OUT_OF_RANGE": 1, "WORST_CASE_OUT_OF_RANGE": 1,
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


def _text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path} must be a non-empty string")
    return value


def _digest(value: Any, path: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{path} must be a lowercase SHA-256 hex digest")
    return value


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


def _findings(value: Any, path: str) -> Counter[str]:
    if not isinstance(value, list):
        raise ValueError(f"{path} must be a findings list")
    result: Counter[str] = Counter()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        finding = _object(item, item_path)
        code = _text(_field(finding, "code", item_path), item_path + ".code")
        _text(_field(finding, "message", item_path), item_path + ".message")
        result[code] += 1
    return result


def _members(value: Any, path: str, *, empty_allowed: bool = False) -> frozenset[str]:
    if not isinstance(value, list) or (not value and not empty_allowed):
        raise ValueError(f"{path} must be an endpoint list")
    for index, endpoint in enumerate(value):
        _text(endpoint, f"{path}[{index}]")
    if len(value) != len(set(value)):
        raise ValueError(f"{path} contains duplicate endpoints")
    return frozenset(value)


def _topology(value: Any, path: str, expected: frozenset[frozenset[str]]) -> dict[str, frozenset[str]]:
    topology = _object(value, path)
    seen: set[str] = set()
    result = {}
    for name, endpoints in topology.items():
        _text(name, path + " net name")
        members = _members(endpoints, path + "." + name)
        if seen.intersection(members):
            raise ValueError(f"{path} repeats an endpoint across nets")
        seen.update(members)
        result[name] = members
    _equal(frozenset(result.values()), expected, path)
    return result


def _rules(
    value: Any, path: str, *, r2: Decimal, findings: Counter[str], miswire: bool = False,
) -> dict[str, frozenset[str]]:
    rules = _object(value, path)
    _equal(_field(rules, "status", path), "REJECT" if findings else "PASS", path + ".status")
    _equal(_findings(_field(rules, "findings", path), path + ".findings"),
           findings, path + ".findings")
    # Under a topology failure these are resistance-parameter diagnostics, not
    # the voltage of the incorrectly connected physical circuit.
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
    return _topology(_field(rules, "observed_topology", path), path + ".observed_topology",
                     _MISWIRE_TOPOLOGY if miswire else _TOPOLOGY)


def _authorization_key(value: Any, path: str) -> tuple[str, str, str | None, str | None]:
    item = _object(value, path)
    _equal(set(item), _AUTH_FIELDS, path + " fields")
    component = _text(item["component"], path + ".component")
    field = _text(item["field"], path + ".field")
    if component != "R2" or field.startswith("pin."):
        raise ValueError(f"{path} must authorize an R2 property, not a pin/net change")
    for key in ("from_value", "to_value"):
        if item[key] is not None and not isinstance(item[key], str):
            raise ValueError(f"{path}.{key} must be a string or None")
    if item["from_value"] == item["to_value"]:
        raise ValueError(f"{path} must describe a real property transition")
    return component, field, item["from_value"], item["to_value"]


def _authorizations(value: Any, path: str) -> set[tuple[str, str, str | None, str | None]]:
    if not isinstance(value, list):
        raise ValueError(f"{path} must be a frozen authorization list")
    keys = [_authorization_key(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if len(keys) != len(set(keys)):
        raise ValueError(f"{path} contains duplicate authorizations")
    if len(keys) != len({key[:2] for key in keys}):
        raise ValueError(f"{path} repeats a component property transition")
    return set(keys)


def _change_key(value: Any, path: str) -> tuple[Any, ...]:
    change = _object(value, path)
    _equal(set(change), _CHANGE_FIELDS, path + " fields")
    component = _text(change["component"], path + ".component")
    _equal(change["candidate_component"], component, path + ".candidate_component")
    field = _text(change["field"], path + ".field")
    for key in ("from_value", "to_value"):
        if change[key] is not None and not isinstance(change[key], str):
            raise ValueError(f"{path}.{key} must be a string or None")
    if change["from_value"] == change["to_value"]:
        raise ValueError(f"{path} must describe a real transition")
    kind = change["kind"]
    if kind not in ("property", "pin_net_change"):
        raise ValueError(f"{path}.kind is unsupported")
    before = _members(change["from_net_members"], path + ".from_net_members", empty_allowed=kind == "property")
    after = _members(change["to_net_members"], path + ".to_net_members", empty_allowed=kind == "property")
    if kind == "property":
        if before or after or field.startswith("pin."):
            raise ValueError(f"{path} mixes property and pin/net semantics")
    else:
        if re.fullmatch(r"pin\.[^.]+\.net", field) is None:
            raise ValueError(f"{path}.field must identify a pin/net change")
        _text(change["from_value"], path + ".from_value")
        _text(change["to_value"], path + ".to_value")
        if before == after:
            raise ValueError(f"{path} is only a net-label rename")
    return (component, component, field, change["from_value"], change["to_value"], kind, before, after)


def _changes(value: Any, path: str) -> set[tuple[Any, ...]]:
    if not isinstance(value, list):
        raise ValueError(f"{path} must be a changes list")
    keys = [_change_key(item, f"{path}[{index}]") for index, item in enumerate(value)]
    if len(keys) != len(set(keys)):
        raise ValueError(f"{path} contains duplicate changes")
    return set(keys)


def validate_formal_report(
    report: Any, label: str, baseline_sha256: str, candidate_sha256: str,
    authorizations: list[dict[str, Any]], baseline_contract_sha256: str,
    candidate_contract_sha256: str,
) -> None:
    """Raise ``ValueError`` unless the exact formal case is fully evidenced.

    CG-002 retains the original output contract and must fail its two voltage
    ranges only.  Both CG-003 cases use the independently hash-bound new output
    contract; the miswire must fail topology and have two unauthorized pin
    moves.  A reported 0.3 V cannot replace evidence of that physical net change.
    """
    if not isinstance(label, str) or label not in _LABELS:
        raise ValueError(f"Unknown formal acceptance label: {label!r}")
    record = _object(report, "report")
    _equal(_field(record, "schema", "report"), "eda_guard.report/v1", "report.schema")
    frozen = _authorizations(authorizations, "authorizations")
    modified = label in {"CG-002", "CG-003-CLEAN", "CG-003-MISWIRE"}
    miswire = label == "CG-003-MISWIRE"
    voltage_fault = label == "CG-002"
    if modified and ("R2", "Value", "10kΩ", "1kΩ") not in frozen:
        raise ValueError("Frozen authorizations must include the exact R2.Value 10kΩ to 1kΩ transition")

    rejected = voltage_fault or miswire
    _equal(_field(record, "status", "report"), "REJECT" if rejected else "PASS", "report.status")
    exit_code = _field(record, "exit_code", "report")
    if type(exit_code) is not int:
        raise ValueError("report.exit_code must be an integer")
    _equal(exit_code, 2 if rejected else 0, "report.exit_code")

    for section, digests in (
        ("sources", (("baseline", baseline_sha256), ("candidate", candidate_sha256))),
        ("contracts", (("baseline", baseline_contract_sha256), ("candidate", candidate_contract_sha256))),
    ):
        sources = _object(_field(record, section, "report"), "report." + section)
        for side, digest in digests:
            path = f"report.{section}.{side}"
            _digest(digest, f"Expected {section}.{side}.sha256")
            source = _object(_field(sources, side, "report." + section), path)
            _text(_field(source, "name", path), path + ".name")
            _equal(_field(source, "sha256", path), digest, path + ".sha256")
            if section == "sources":
                _equal(_field(source, "format_version", path), "2.0", path + ".format_version")

    comparison = _object(_field(record, "comparison", "report"), "report.comparison")
    _equal(_field(comparison, "identity_basis", "report.comparison"), "explicit",
           "report.comparison.identity_basis")
    for key in ("unmatched_baseline", "unmatched_candidate"):
        _equal(_field(comparison, key, "report.comparison"), [], "report.comparison." + key)

    baseline_topology = _rules(_field(record, "baseline_rules", "report"), "report.baseline_rules",
                               r2=Decimal(10000), findings=Counter())
    candidate_findings = (Counter({"TOPOLOGY_MISMATCH": 1}) if miswire
                          else _VOLTAGE_FINDINGS if voltage_fault else Counter())
    candidate_topology = _rules(_field(record, "candidate_rules", "report"), "report.candidate_rules",
                                r2=Decimal(1000 if modified else 10000),
                                findings=candidate_findings, miswire=miswire)

    expected_properties = {
        (component, component, field, before, after, "property", frozenset(), frozenset())
        for component, field, before, after in frozen
    } if modified else set()
    expected_pins = set()
    if miswire:
        old_net = next(name for name, endpoints in baseline_topology.items() if endpoints == _OUTPUT)
        new_net = next(name for name, endpoints in candidate_topology.items() if endpoints == _BRIDGED_GROUND)
        expected_pins = {
            (component, component, field, old_net, new_net, "pin_net_change", _OUTPUT, _BRIDGED_GROUND)
            for component, field in (("R1", "pin.2.net"), ("R2", "pin.1.net"))
        }
    _equal(_changes(_field(comparison, "changes", "report.comparison"), "report.comparison.changes"),
           expected_properties | expected_pins, "report.comparison.changes")
    _equal(_changes(_field(record, "authorized_changes", "report"), "report.authorized_changes"),
           expected_properties, "report.authorized_changes")
    _equal(_changes(_field(record, "unauthorized_changes", "report"), "report.unauthorized_changes"),
           expected_pins, "report.unauthorized_changes")

    unused = _authorizations(_field(record, "unused_authorizations", "report"),
                             "report.unused_authorizations")
    if modified:
        _equal(unused, set(), "report.unused_authorizations")
    elif unused and unused != frozen:
        raise ValueError("report.unused_authorizations must be empty or the complete frozen authorization list")
    expected_findings = candidate_findings + Counter({"UNAUTHORIZED_CHANGE": 2} if miswire else {})
    _equal(_findings(_field(record, "findings", "report"), "report.findings"),
           expected_findings, "report.findings")
    scope = _object(_field(record, "scope", "report"), "report.scope")
    for key in ("native_eda_checks", "spice", "physical_measurement", "release_signoff"):
        if _field(scope, key, "report.scope") is not False:
            raise ValueError(f"report.scope.{key} must remain false")
