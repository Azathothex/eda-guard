"""Resume only unfinished native cases, retaining prior exports and failures."""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "native_export_integration", ROOT / "scripts/05_native_export_integration.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def recover_exported_case(run: Path, summary: dict, label: str, expected_exit: int) -> dict | None:
    """Recheck a completed export/gate that a prior acceptance profile rejected."""
    for previous in reversed(summary.get("resume_attempts", [])[:-1]):
        attempt = Path(previous["evidence"])
        provenance_path = attempt / label / "provenance.json"
        report_path = attempt / label / "gate.report.json"
        gate_event_path = attempt / (label + "-gate.command.json")
        if not all(path.is_file() for path in (provenance_path, report_path, gate_event_path)):
            continue
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
        event = json.loads(gate_event_path.read_text(encoding="utf-8"))
        copied_project = Path(provenance["copied_project"])
        if copied_project.parent != run / "inputs" / label or provenance.get("project_identity_verified") is not True:
            raise RuntimeError(f"Previously exported {label} is not the bound native copy")
        for field in ("netlist", "bom"):
            if native.sha(Path(provenance[field])) != provenance[field + "_sha256"]:
                raise RuntimeError(f"Previously exported {label} {field} changed")
        current_hash = native.sha(copied_project.parent / native.PAGE)
        if not current_hash == provenance["source_schematic_sha256"] == provenance["schematic_sha256_after_close"]:
            raise RuntimeError(f"Previously exported {label} source changed")
        if event["exit_status"] != expected_exit:
            raise RuntimeError(f"Previously executed {label} gate had a different exit status")
        close_event = json.loads((attempt / (label + "-close.command.json")).read_text(encoding="utf-8"))
        if close_event["exit_status"] != 0:
            raise RuntimeError(f"Previously exported {label} native session was not closed")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        native.validate_native_gate_report(report, label, summary["cases"]["BASELINE"]["netlist_sha256"],
                                           provenance["netlist_sha256"], expect_native_name_change=True)
        return {"status": report["status"], "exit_status": expected_exit,
                "nominal_output_v": report["candidate_rules"]["nominal_output_v"],
                "report": str(report_path), "report_sha256": native.sha(report_path),
                "recovered_export_provenance": str(provenance_path), **provenance}
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True,
                        help="existing native integration run with copied inputs")
    args = parser.parse_args()
    run = args.run.resolve()
    status_path = run / "status.json"
    previous = status_path.read_bytes()
    summary = json.loads(previous)
    if summary.get("schema") != "eda_guard.native-integration/v1":
        raise ValueError("Expected a recorded native integration run")
    attempt = run / "resumes" / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    attempt.mkdir(parents=True, exist_ok=False)
    (attempt / "status.before.json").write_bytes(previous)
    execution = native.Execution(attempt)
    command = [sys.executable, str(Path(__file__).resolve()), "--run", str(run)]
    attempt_record = {"command": command, "evidence": str(attempt),
                      "runner_sha256": native.sha(Path(__file__).resolve()),
                      "export_runner_sha256": native.sha(ROOT / "scripts/05_native_export_integration.py"),
                      "acceptance_profile": "native Value plus exact unauthorized Name; both voltage failures required",
                      "status": "RUNNING"}
    summary.setdefault("resume_attempts", []).append(attempt_record)
    summary["status"] = "RUNNING"
    for key in ("error", "error_type", "protection_error", "completed_at"):
        summary.pop(key, None)
    native.write_json(status_path, summary)
    protected = {ROOT / "exercise/baseline": native.snapshot(ROOT / "exercise/baseline"),
                 ROOT / "exercise/modified": native.snapshot(ROOT / "exercise/modified")}
    roles = json.loads((ROOT / "transaction/roles.json").read_text(encoding="utf-8"))
    before_roles = {row["role"]: native.sha(Path(row["path"])) for row in roles}
    original = Path(summary["original_schematic"]["path"])
    original_before = native.sha(original)
    try:
        if original_before != summary["original_schematic"]["recorded_pristine_sha256"]:
            raise RuntimeError("Original schematic no longer matches pristine hash")
        for row in roles:
            if before_roles[row["role"]] != row["sha256"]:
                raise RuntimeError(f"Fixed role hash changed: {row['role']}")
        controls = {"contract": ROOT / "product_draft/cases/divider_contract.json",
                    "identity": ROOT / "product_draft/cases/identity-baseline.json",
                    "authorization": run / "authorization.json"}
        if {key: native.sha(path) for key, path in controls.items()} != summary["control_input_sha256"]:
            raise RuntimeError("Recorded integration control inputs changed")
        rollback_event = json.loads((run / "rollback-bytes.command.json").read_text(encoding="utf-8"))
        if rollback_event["exit_status"] != 0 or native.sha(run / "inputs/ROLLBACK" / native.PAGE) != original_before:
            raise RuntimeError("Previously executed rollback is not intact")
        execution.native("doctor", [str(native.CLI), "doctor"])
        for label, expected_exit in (("BASELINE", 0), ("MODIFIED", 2), ("ROLLBACK", 0)):
            cases = summary["cases"]
            if label in cases:
                case = cases[label]
                for field in ("netlist", "bom", "report"):
                    if native.sha(Path(case[field])) != case[field + "_sha256"]:
                        raise RuntimeError(f"Recorded {label} {field} changed")
                if native.sha(Path(case["copied_project"]).parent / native.PAGE) != case["source_schematic_sha256"]:
                    raise RuntimeError(f"Recorded {label} schematic changed")
                report = json.loads(Path(case["report"]).read_text(encoding="utf-8"))
                native.validate_native_gate_report(report, label, cases["BASELINE"]["netlist_sha256"],
                                                   case["netlist_sha256"], expect_native_name_change=True)
                print(json.dumps({"event": "reused_verified_case", "case": label,
                                  "status": case["status"], "evidence": case["report"]}), flush=True)
                continue
            recovered = recover_exported_case(run, summary, label, expected_exit)
            if recovered is not None:
                cases[label] = recovered
                native.write_json(status_path, summary)
                print(json.dumps({"event": "recovered_verified_native_export", "case": label,
                                  "status": recovered["status"], "report": recovered["report"]}), flush=True)
                continue
            provenance = native.export_project(execution, label, run / "inputs" / label)
            baseline = Path(cases["BASELINE"]["netlist"]) if "BASELINE" in cases else Path(provenance["netlist"])
            report_path = attempt / label / "gate.report.json"
            gate_command = [sys.executable, "-m", "eda_guard", "--baseline", str(baseline),
                            "--candidate", provenance["netlist"], "--contract", str(controls["contract"]),
                            "--identity", str(controls["identity"]), "--authorization", str(controls["authorization"]),
                            "--pretty", "--output", str(report_path)]
            execution.run(label + "-gate", gate_command, cwd=ROOT / "product_draft", expected=expected_exit)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            native.validate_native_gate_report(report, label, native.sha(baseline), provenance["netlist_sha256"],
                                               expect_native_name_change=True)
            cases[label] = {"status": report["status"], "exit_status": expected_exit,
                            "nominal_output_v": report["candidate_rules"]["nominal_output_v"],
                            "report": str(report_path), "report_sha256": native.sha(report_path), **provenance}
            native.write_json(status_path, summary)
            print(json.dumps({"case": label, "status": report["status"],
                              "nominal_output_v": report["candidate_rules"]["nominal_output_v"]}), flush=True)
        summary["status"] = "PASS"
    except Exception as exc:
        summary.update(status="BLOCKED", error_type=type(exc).__name__, error=str(exc))
        print(str(exc), file=sys.stderr, flush=True)
    finally:
        summary["protected_source_trees_unchanged"] = all(
            native.snapshot(folder) == before for folder, before in protected.items())
        summary["fixed_role_hashes_unchanged"] = all(
            native.sha(Path(row["path"])) == before_roles[row["role"]] for row in roles)
        summary["original_schematic"]["sha256_after"] = native.sha(original)
        summary["original_schematic"]["unchanged"] = native.sha(original) == original_before
        if not (summary["protected_source_trees_unchanged"] and summary["fixed_role_hashes_unchanged"]
                and summary["original_schematic"]["unchanged"]):
            summary.update(status="BLOCKED", protection_error="Protected source or fixed role changed")
        attempt_record["status"] = summary["status"]
        summary["completed_at"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat()
        native.write_json(status_path, summary)
        native.write_json(attempt / "status.after.json", summary)
    print(json.dumps({"status": summary["status"], "run": str(run), "attempt": str(attempt)}), flush=True)
    return 0 if summary["status"] == "PASS" else 3


if __name__ == "__main__":
    raise SystemExit(main())
