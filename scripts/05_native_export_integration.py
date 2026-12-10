"""Replay the product gate on fresh native exports from disposable project copies.

Reuses the observed successful CLI command templates, never the original
transaction controller. The legacy modified input changes only R2.Value and
retains the 10k part number; it is an attribute-fault fixture, not a valid BOM
replacement or the formal competition CG-002/CG-003 demonstrations.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PAGE = Path("sch/Schematic1/P1.esch2")
PAGE_UUID = "43429c2caed79260"
CLI = Path("F:/嘉立创/lceda-pro/lceda-pro.exe")
SHELL = Path("E:/Gitee/Git/bin/sh.exe")
TEMPLATES = {
    "open": "tx-BASELINE-open-230909083683.json",
    "select": "tx-BASELINE-select-230921997019.json",
    "export": "tx-BASELINE-export-230935526143.json",
    "close": "tx-BASELINE-close-230943176042.json",
}
SELECT_PAGE_CODE = """
await new Promise(resolve => setTimeout(resolve, 5000));
const expected = __CLI__.args;
const opened = await eda.dmt_Project.openProject(expected.projectUuid);
let project = null;
let ready = false;
let polls = 0;
for (; polls < 100; polls++) {
  project = await eda.dmt_Project.getCurrentProjectInfo();
  ready = project?.uuid === expected.projectUuid &&
    (project?.data || []).some(board =>
      (board.schematic?.page || []).some(page => page.uuid === expected.pageUuid));
  if (ready) break;
  await new Promise(resolve => setTimeout(resolve, 500));
}
return {opened, ready, polls, project};
"""
sys.path.insert(0, str(ROOT / "product_draft"))
from eda_guard.native_acceptance import validate_native_gate_report  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def snapshot(root: Path) -> dict[str, str]:
    return {str(path.relative_to(root)): sha(path)
            for path in sorted(root.rglob("*")) if path.is_file()}


def decode(raw: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            pass
    # The original bytes are retained even if neither text codec applies.
    return raw.decode("utf-8", errors="backslashreplace"), "utf-8/backslashreplace"


class Execution:
    def __init__(self, output: Path):
        self.output = output

    def run(self, label: str, argv: list[str], *, cwd: Path = ROOT,
            expected: int = 0, timeout: int = 60) -> dict:
        prefix = self.output / label
        event = {"event": "command_execution", "label": label, "argv": argv,
                 "cwd": str(cwd), "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        try:
            process = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            stdout, stderr = process.stdout, process.stderr
            event["exit_status"] = process.returncode
        except subprocess.TimeoutExpired as exc:
            stdout, stderr = exc.stdout or b"", exc.stderr or b""
            event.update(exit_status=None, timeout_seconds=timeout)
        except OSError as exc:
            stdout, stderr = b"", str(exc).encode("utf-8")
            event.update(event="command_launch_error", exit_status=None)
        prefix.with_suffix(".stdout.bin").write_bytes(stdout)
        prefix.with_suffix(".stderr.bin").write_bytes(stderr)
        event["stdout"], event["stdout_encoding"] = decode(stdout)
        event["stderr"], event["stderr_encoding"] = decode(stderr)
        event["stdout_sha256"] = hashlib.sha256(stdout).hexdigest()
        event["stderr_sha256"] = hashlib.sha256(stderr).hexdigest()
        write_json(prefix.with_suffix(".command.json"), event)
        print(json.dumps({"label": label, "exit_status": event["exit_status"],
                          "evidence": str(prefix.with_suffix(".command.json"))}), flush=True)
        if event["exit_status"] != expected:
            raise RuntimeError(f"{label}: expected exit {expected}, observed {event['exit_status']}; see evidence")
        return event

    def native(self, label: str, argv: list[str], *, timeout: int = 60) -> dict:
        event = self.run(label, argv, timeout=timeout)
        try:
            result = json.loads(event["stdout"].strip())
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"{label}: native command did not return JSON") from exc
        if result.get("ok") is not True:
            raise RuntimeError(f"{label}: native API returned ok != true; see evidence")
        return result


def template(name: str, **options: str) -> list[str]:
    record = json.loads((ROOT / "evidence/commands" / TEMPLATES[name]).read_text(encoding="utf-8"))
    if record["exit_status"] != 0 or json.loads(record["stdout"])["ok"] is not True:
        raise RuntimeError(f"Stored {name} command template was not successful")
    argv = record["argv"].copy()
    for option, value in options.items():
        argv[argv.index("--" + option.replace("_", "-")) + 1] = value
    return argv


def export_project(execution: Execution, label: str, folder: Path) -> dict:
    projects = list(folder.glob("*.eprj3"))
    if len(projects) != 1:
        raise RuntimeError(f"{label}: exactly one copied .eprj3 is required")
    cli_path = projects[0].as_posix()
    project_uuid = hashlib.sha256(cli_path.encode("utf-8")).hexdigest()
    before = sha(folder / PAGE)
    opened = execution.native(label + "-open", template("open", path=cli_path))
    session_id = opened["value"]["sessionId"]
    try:
        selected = execution.native(label + "-select", template(
            "select", session=session_id, code=SELECT_PAGE_CODE,
            args=json.dumps({"projectUuid": project_uuid, "pageUuid": PAGE_UUID})
        ), timeout=90)["value"]
        write_json(execution.output / (label + "-page-readiness.json"), selected)
        project = selected.get("project") or {}
        pages = [page["uuid"] for board in project.get("data", [])
                 for page in (board.get("schematic") or {}).get("page", [])]
        if selected.get("ready") is not True or project.get("uuid") != project_uuid or PAGE_UUID not in pages:
            raise RuntimeError(f"{label}: requested copied project/page was not ready after page polling; "
                               f"observed project={project.get('uuid')!r}, pages={pages!r}; "
                               "see saved page-readiness evidence")
        value = execution.native(label + "-export", template(
            "export", session=session_id,
            args=json.dumps({"pageUuid": PAGE_UUID, "readOnly": True, "includeImage": False})
        ), timeout=125)["value"]
        if not value["netlist"]["size"] or not value["bom"]["size"]:
            raise RuntimeError(f"{label}: native export is empty")
        destination = execution.output / label
        destination.mkdir()
        write_json(destination / "native-export.json", value)
        (destination / "divider.net").write_bytes(value["netlist"]["text"].encode("utf-8"))
        (destination / "divider-bom.csv").write_bytes(value["bom"]["text"].encode("utf-8"))
        rows = list(csv.DictReader(io.StringIO(value["bom"]["text"].lstrip("\ufeff")), delimiter="\t"))
        observed_refs = {ref.strip() for row in rows for ref in row.get("Designator", "").split(",")}
        if observed_refs != {"R1", "R2", "J1"}:
            raise RuntimeError(f"{label}: expected BOM designators not observed: {sorted(observed_refs)!r}")
        evidence = {"copied_project": str(projects[0]), "project_uuid": project_uuid,
                    "page_uuid": PAGE_UUID, "project_identity_verified": True,
                    "source_schematic_sha256": before,
                    "netlist": str(destination / "divider.net"),
                    "netlist_sha256": sha(destination / "divider.net"),
                    "bom": str(destination / "divider-bom.csv"),
                    "bom_sha256": sha(destination / "divider-bom.csv"),
                    "bom_designators": sorted(observed_refs), "native_drc": value["drc"]}
    finally:
        execution.native(label + "-close", template("close", session=session_id))
    evidence["schematic_sha256_after_close"] = sha(folder / PAGE)
    if evidence["schematic_sha256_after_close"] != before:
        raise RuntimeError(f"{label}: copied schematic bytes changed during read-only export")
    write_json(execution.output / label / "provenance.json", evidence)
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="a new disposable run directory")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    execution = Execution(output)
    protected = {ROOT / "exercise/baseline": snapshot(ROOT / "exercise/baseline"),
                 ROOT / "exercise/modified": snapshot(ROOT / "exercise/modified")}
    role_data = json.loads((ROOT / "transaction/roles.json").read_text(encoding="utf-8"))
    before_roles = {row["role"]: sha(Path(row["path"])) for row in role_data}
    transaction = json.loads((ROOT / "transaction/status.json").read_text(encoding="utf-8"))
    original_target = Path(transaction["TARGET"])
    original_before = sha(original_target)
    summary = {"schema": "eda_guard.native-integration/v1", "status": "RUNNING",
               "scope": "legacy Value-only attribute fault; ideal unloaded divider theory",
               "command": [sys.executable, str(Path(__file__).resolve()), "--output", str(output)],
               "roles": role_data, "cases": {},
               "original_schematic": {"path": str(original_target), "sha256_before": original_before,
                                      "recorded_pristine_sha256": transaction["original_sha256"]},
               "runner_sha256": sha(Path(__file__).resolve()),
               "bom_validation_scope": "exported file and exact designator set; no material sign-off"}
    write_json(output / "status.json", summary)
    try:
        if original_before != transaction["original_sha256"]:
            raise RuntimeError("Original schematic does not match recorded pristine SHA-256")
        doctor = execution.native("doctor", [str(CLI), "doctor"])
        summary["initial_doctor"] = doctor["value"]
        inputs = output / "inputs"
        inputs.mkdir()
        for label, source in (("BASELINE", "baseline"), ("MODIFIED", "modified"), ("ROLLBACK", "modified")):
            shutil.copytree(ROOT / "exercise" / source, inputs / label)
        execution.run("rollback-bytes", [str(SHELL), str(ROOT / "transaction/ROLLBACK.sh"),
                                        (inputs / "ROLLBACK" / PAGE).as_posix()])
        if sha(inputs / "ROLLBACK" / PAGE) != sha(ROOT / "exercise/baseline" / PAGE):
            raise RuntimeError("Restored copy SHA-256 does not equal baseline")
        authorization = output / "authorization.json"
        write_json(authorization, {"authorizations": [{"component": "R2", "field": "Value",
                   "from_value": "10kΩ", "to_value": "1kΩ"}]})
        summary["control_input_sha256"] = {
            "contract": sha(ROOT / "product_draft/cases/divider_contract.json"),
            "identity": sha(ROOT / "product_draft/cases/identity-baseline.json"),
            "authorization": sha(authorization),
        }
        for label, expected_status, expected_exit in (("BASELINE", "PASS", 0),
                                                       ("MODIFIED", "REJECT", 2),
                                                       ("ROLLBACK", "PASS", 0)):
            provenance = export_project(execution, label, inputs / label)
            report = output / label / "gate.report.json"
            gate_command = [sys.executable, "-m", "eda_guard", "--baseline",
                            str(output / "BASELINE/divider.net"), "--candidate", provenance["netlist"],
                            "--contract", str(ROOT / "product_draft/cases/divider_contract.json"),
                            "--identity", str(ROOT / "product_draft/cases/identity-baseline.json"),
                            "--authorization", str(authorization), "--pretty", "--output", str(report)]
            execution.run(label + "-gate", gate_command, cwd=ROOT / "product_draft", expected=expected_exit)
            result = json.loads(report.read_text(encoding="utf-8"))
            validate_native_gate_report(result, label, sha(output / "BASELINE/divider.net"),
                                        provenance["netlist_sha256"], expect_native_name_change=True)
            summary["cases"][label] = {"status": result["status"], "exit_status": expected_exit,
                 "nominal_output_v": result["candidate_rules"]["nominal_output_v"],
                 "report": str(report), "report_sha256": sha(report), **provenance}
            write_json(output / "status.json", summary)
            print(json.dumps({"case": label, "gate_status": result["status"],
                              "nominal_output_v": result["candidate_rules"]["nominal_output_v"]}), flush=True)
        summary["status"] = "PASS"
    except Exception as exc:
        summary.update(status="BLOCKED", error_type=type(exc).__name__, error=str(exc))
        print(str(exc), file=sys.stderr, flush=True)
    finally:
        summary["protected_source_trees_unchanged"] = all(snapshot(folder) == before
                                                         for folder, before in protected.items())
        summary["fixed_role_hashes_unchanged"] = all(sha(Path(row["path"])) == before_roles[row["role"]]
                                                    for row in role_data)
        try:
            summary["original_schematic"]["sha256_after"] = sha(original_target)
            original_unchanged = summary["original_schematic"]["sha256_after"] == original_before
        except OSError as exc:
            original_unchanged = False
            summary["original_schematic"]["verification_error"] = str(exc)
        summary["original_schematic"]["unchanged"] = original_unchanged
        if (not summary["protected_source_trees_unchanged"] or not summary["fixed_role_hashes_unchanged"]
                or not original_unchanged):
            summary.update(status="BLOCKED", protection_error="Source or fixed role hashes changed")
        summary["completed_at"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat()
        write_json(output / "status.json", summary)
    print(json.dumps({"status": summary["status"], "output": str(output)}), flush=True)
    return 0 if summary["status"] == "PASS" else 3


if __name__ == "__main__":
    raise SystemExit(main())
