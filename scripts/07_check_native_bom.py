"""Accept BOM checks against completed, hash-bound native integration exports.

This checks the legacy Value-only fault against baseline declarations. It does
not establish manufacturer specifications, a valid replacement part, or physical
performance. Acceptance PASS includes the expected rejection of the faulty BOM.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "product_draft"))
from eda_guard.bom import baseline_material_constraints, check_bom  # noqa: E402
from eda_guard.protel import parse_netlist  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new evidence directory")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    status_path = args.run.resolve() / "status.json"
    summary = {"schema": "eda_guard.native-bom-acceptance/v1", "acceptance_status": "RUNNING",
               "native_integration_status": str(status_path), "cases": {},
               "scope": "legacy Value-only fault; baseline declarations, not manufacturer/physical verification"}
    sources: dict[Path, str] = {}
    try:
        native = json.loads(status_path.read_text(encoding="utf-8"))
        if native.get("schema") != "eda_guard.native-integration/v1" or native.get("status") != "PASS":
            raise RuntimeError("Completed native integration is required; old fixtures are not substituted")
        summary["native_integration_status_sha256"] = sha(status_path)
        for label in ("BASELINE", "MODIFIED", "ROLLBACK"):
            case = native["cases"][label]
            if case.get("project_identity_verified") is not True:
                raise RuntimeError(f"Missing verified native project identity for {label}")
            for field in ("netlist", "bom"):
                path = Path(case[field])
                digest = sha(path)
                if digest != case[field + "_sha256"]:
                    raise RuntimeError(f"Hash mismatch for native {label} {field}")
                sources[path] = digest
        baseline_path = Path(native["cases"]["BASELINE"]["netlist"])
        baseline = parse_netlist(baseline_path.read_bytes(), source_name=str(baseline_path))
        constraints = baseline_material_constraints(baseline, resistor_refs={"R1", "R2"})
        summary["constraint_source_netlist_sha256"] = constraints.source_sha256
        summary["constraint_basis"] = constraints.basis
        for label, expected in (("BASELINE", "PASS"), ("MODIFIED", "REJECT"), ("ROLLBACK", "PASS")):
            case = native["cases"][label]
            netlist_path, bom_path = Path(case["netlist"]), Path(case["bom"])
            netlist = parse_netlist(netlist_path.read_bytes(), source_name=str(netlist_path))
            result = check_bom(bom_path.read_bytes(), netlist, constraints, source_name=str(bom_path))
            report = {"schema": "eda_guard.bom-report/v1", "case": label,
                      "sources": {"netlist": str(netlist_path), "bom": str(bom_path)}, **asdict(result)}
            report_path = output / (label + ".bom-report.json")
            write_json(report_path, report)
            summary["cases"][label] = {"status": result.status, "expected_status": expected,
                                       "report": str(report_path), "report_sha256": sha(report_path)}
            if result.status != expected:
                raise RuntimeError(f"{label} BOM: expected {expected}, observed {result.status}")
            expected_findings = {("MATERIAL_VALUE_CONFLICT", "R2")} if label == "MODIFIED" else set()
            if {(finding.code, finding.designator) for finding in result.findings} != expected_findings:
                raise RuntimeError(f"{label}: BOM rejected for an unexpected reason")
            if result.manufacturer_spec_verified or result.physical_part_verified:
                raise RuntimeError("BOM scope must not claim manufacturer or physical verification")
            print(json.dumps({"case": label, "bom_status": result.status,
                              "finding_codes": [finding.code for finding in result.findings]}), flush=True)
        summary["acceptance_status"] = "PASS"
    except Exception as exc:
        summary.update(acceptance_status="BLOCKED", error_type=type(exc).__name__, error=str(exc))
        print(str(exc), file=sys.stderr, flush=True)
    finally:
        summary["native_exports_unchanged"] = all(sha(path) == digest for path, digest in sources.items())
        if not summary["native_exports_unchanged"]:
            summary.update(acceptance_status="BLOCKED", protection_error="Native export bytes changed")
        write_json(output / "status.json", summary)
    print(json.dumps({"acceptance_status": summary["acceptance_status"], "output": str(output)}), flush=True)
    return 0 if summary["acceptance_status"] == "PASS" else 3


if __name__ == "__main__":
    raise SystemExit(main())
