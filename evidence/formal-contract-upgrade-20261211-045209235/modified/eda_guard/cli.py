"""Command-line replay entry point for the isolated EDA preflight prototype.

The CLI deliberately operates on exported netlists and JSON evidence files. It
does not edit a schematic, infer identity, invoke native ERC/DRC, run SPICE, or
claim that a design is ready for fabrication.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, is_dataclass
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from .eco import AuthorizedChange
from .gate import GateResult, evaluate_gate
from .identity import IdentityPair, validate_identity_map
from .protel import parse_netlist
from .rules import DividerContract


EXIT_CODES = {"PASS": 0, "REJECT": 2, "BLOCKED": 3}
INPUT_ERROR = 4


def _json_value(value: Any) -> Any:
    """Convert domain objects into deterministic JSON-compatible values."""
    if isinstance(value, Decimal):
        return str(value)
    if is_dataclass(value):
        return {key: _json_value(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, frozenset, set)):
        return [_json_value(item) for item in value]
    return value


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Cannot read JSON file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc


def _load_contract(path: Path) -> tuple[DividerContract, dict[str, str]]:
    """Parse and hash the same file bytes, so provenance names the actual input."""
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid contract JSON in {path}: {exc}") from exc
    return _contract_from_json(data), {
        "name": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _contract_from_json(data: Any) -> DividerContract:
    if not isinstance(data, dict):
        raise ValueError("Contract JSON must be an object")
    required = {
        "input_voltage_v", "ideal_dc_source", "r1_ref", "r2_ref",
        "r1_tolerance", "r2_tolerance", "nominal_min_v", "nominal_max_v",
        "worst_case_min_v", "worst_case_max_v", "unloaded", "assumptions",
        "expected_topology",
    }
    missing = sorted(required - set(data))
    if missing:
        raise ValueError(f"Contract is missing fields: {missing!r}")
    if not isinstance(data["expected_topology"], dict):
        raise ValueError("Contract expected_topology must be an object")
    topology = {}
    for name, endpoints in data["expected_topology"].items():
        if not isinstance(name, str) or not name:
            raise ValueError("Contract topology network names must be non-empty strings")
        if not isinstance(endpoints, list) or any(
            not isinstance(endpoint, str) or not endpoint for endpoint in endpoints
        ):
            raise ValueError(f"Contract topology endpoints for {name!r} must be a list of non-empty strings")
        topology[name] = frozenset(endpoints)
    if not isinstance(data["assumptions"], list):
        raise ValueError("Contract assumptions must be a list")
    return DividerContract(
        input_voltage_v=data["input_voltage_v"],
        ideal_dc_source=data["ideal_dc_source"],
        r1_ref=data["r1_ref"],
        r2_ref=data["r2_ref"],
        r1_tolerance=data["r1_tolerance"],
        r2_tolerance=data["r2_tolerance"],
        nominal_min_v=data["nominal_min_v"],
        nominal_max_v=data["nominal_max_v"],
        worst_case_min_v=data["worst_case_min_v"],
        worst_case_max_v=data["worst_case_max_v"],
        unloaded=data["unloaded"],
        assumptions=tuple(str(item) for item in data["assumptions"]),
        expected_topology=topology,
    )


def _identity_pairs(data: Any) -> list[IdentityPair]:
    if isinstance(data, dict):
        data = data.get("pairs")
    if not isinstance(data, list):
        raise ValueError("Identity JSON must be a list or an object with a 'pairs' list")
    pairs: list[IdentityPair] = []
    for item in data:
        if isinstance(item, dict):
            if not {"baseline_ref", "candidate_ref"} <= set(item):
                raise ValueError(f"Malformed identity pair: {item!r}")
            before, after = item["baseline_ref"], item["candidate_ref"]
            if not isinstance(before, str) or not before or not isinstance(after, str) or not after:
                raise ValueError(f"Identity pair refs must be non-empty strings: {item!r}")
            pairs.append(IdentityPair(before, after))
        elif (isinstance(item, (list, tuple)) and len(item) == 2
              and all(isinstance(ref, str) and ref for ref in item)):
            pairs.append(IdentityPair(item[0], item[1]))
        else:
            raise ValueError(f"Malformed identity pair: {item!r}")
    return pairs


def _authorizations(data: Any) -> list[AuthorizedChange]:
    if isinstance(data, dict):
        data = data.get("authorizations")
    if not isinstance(data, list):
        raise ValueError("Authorization JSON must be a list or an object with an 'authorizations' list")
    required = {"component", "field", "from_value", "to_value"}
    result: list[AuthorizedChange] = []
    for item in data:
        if not isinstance(item, dict) or not required <= set(item):
            raise ValueError(f"Malformed authorization item: {item!r}")
        if (not isinstance(item["component"], str) or not item["component"]
                or not isinstance(item["field"], str) or not item["field"]):
            raise ValueError(f"Authorization component and field must be non-empty strings: {item!r}")
        if any(value is not None and not isinstance(value, str)
               for value in (item["from_value"], item["to_value"])):
            raise ValueError(f"Authorization values must be strings or null: {item!r}")
        result.append(AuthorizedChange(
            item["component"],
            item["field"],
            item["from_value"],
            item["to_value"],
        ))
    return result


def _rule_summary(result: Any) -> dict[str, Any] | None:
    if result is None:
        return None
    return {
        "status": result.status,
        "findings": [_json_value(item) for item in result.findings],
        "r1_ohm": _json_value(result.r1_ohm),
        "r2_ohm": _json_value(result.r2_ohm),
        "nominal_output_v": _json_value(result.nominal_output_v),
        "worst_case_min_v": _json_value(result.worst_case_min_v),
        "worst_case_max_v": _json_value(result.worst_case_max_v),
        "observed_topology": _json_value(result.observed_topology),
    }


def make_report(
    result: GateResult, *, baseline: Any, candidate: Any,
    contract_sources: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    comparison = result.comparison
    return {
        "schema": "eda_guard.report/v1",
        "status": result.status,
        "exit_code": EXIT_CODES[result.status],
        "sources": {
            "baseline": {"name": baseline.source_name, "sha256": baseline.source_sha256,
                         "format_version": baseline.format_version},
            "candidate": {"name": candidate.source_name, "sha256": candidate.source_sha256,
                          "format_version": candidate.format_version},
        },
        "contracts": contract_sources,
        "findings": [_json_value(item) for item in result.findings],
        "comparison": None if comparison is None else {
            "identity_basis": comparison.identity_basis,
            "changes": [_json_value(item) for item in comparison.changes],
            "unmatched_baseline": sorted(comparison.unmatched_baseline),
            "unmatched_candidate": sorted(comparison.unmatched_candidate),
        },
        "authorized_changes": [_json_value(item) for item in result.authorized_changes],
        "unauthorized_changes": [_json_value(item) for item in result.unauthorized_changes],
        "unused_authorizations": [_json_value(item) for item in result.unused_authorizations],
        "baseline_rules": _rule_summary(result.baseline_rules),
        "candidate_rules": _rule_summary(result.candidate_rules),
        "scope": {"native_eda_checks": False, "spice": False,
                  "physical_measurement": False, "release_signoff": False},
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Replay the eda_guard exported-netlist preflight gate")
    parser.add_argument("--baseline", required=True, type=Path, help="baseline Protel netlist")
    parser.add_argument("--candidate", required=True, type=Path, help="candidate Protel netlist")
    parser.add_argument("--contract", required=True, type=Path, help="DividerContract JSON")
    parser.add_argument("--baseline-contract", type=Path,
                        help="prior baseline DividerContract JSON; defaults to --contract")
    parser.add_argument("--identity", required=True, type=Path, help="explicit identity-pair JSON")
    parser.add_argument("--authorization", type=Path, help="exact ECO authorization JSON")
    parser.add_argument("--output", type=Path, help="write report JSON here; otherwise print it")
    parser.add_argument("--pretty", action="store_true", help="indent report JSON")
    return parser


def run(args: argparse.Namespace) -> int:
    baseline = parse_netlist(args.baseline.read_bytes(), source_name=str(args.baseline))
    candidate = parse_netlist(args.candidate.read_bytes(), source_name=str(args.candidate))
    contract, candidate_contract_source = _load_contract(args.contract)
    if args.baseline_contract is not None:
        baseline_contract, baseline_contract_source = _load_contract(args.baseline_contract)
    else:
        baseline_contract, baseline_contract_source = contract, candidate_contract_source
    identity = validate_identity_map(
        baseline.components, candidate.components, _identity_pairs(_load_json(args.identity))
    )
    authorizations = _authorizations(_load_json(args.authorization)) if args.authorization else []
    result = evaluate_gate(baseline, candidate, contract, identity_map=identity,
                           authorizations=authorizations, baseline_contract=baseline_contract)
    payload = make_report(result, baseline=baseline, candidate=candidate,
                          contract_sources={"baseline": baseline_contract_source,
                                            "candidate": candidate_contract_source})
    rendered = json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None, sort_keys=True)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return EXIT_CODES[result.status]


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"eda_guard input error: {exc}", file=sys.stderr)
        return INPUT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
