"""Install a source snapshot in a clean venv and replay completed formal exports.

Only the new --output directory is written. No native EDA process is invoked.
Runtime code has no third-party dependencies. Build tools, if unavailable
offline, are downloaded into this disposable venv only; all attempts are logged.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
DEDICATED_PYTHON = Path(r"C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe")
CASES = {
    "CG-001": ("BASELINE", 0),
    "CG-002": ("AUTHORIZED_ECO", 2),
    "CG-003-CLEAN": ("AUTHORIZED_ECO", 0),
    "CG-003-MISWIRE": ("MISWIRE", 2),
    "ROLLBACK": ("ROLLBACK", 0),
}
EXPORTS = ("BASELINE", "MATERIAL_REFERENCE", "AUTHORIZED_ECO", "MISWIRE", "ROLLBACK")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


class Execution:
    """Preserve literal process output, raw bytes, exits, hashes, and wall times."""

    def __init__(self, output: Path):
        self.output = output
        self.count = 0
        self.events: list[dict] = []

    def run(self, label: str, argv: list[str], *, timeout: int = 600) -> dict:
        self.count += 1
        folder = self.output / "commands"
        folder.mkdir(exist_ok=True)
        prefix = folder / f"{self.count:02d}-{label}"
        event = {"event": "command_execution", "label": label, "argv": argv,
                 "cwd": str(self.output), "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        write(prefix.with_suffix(".started.json"), event)
        start = time.perf_counter()
        try:
            result = subprocess.run(argv, cwd=self.output, capture_output=True, timeout=timeout)
            stdout, stderr, exit_status = result.stdout, result.stderr, result.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            stdout, stderr, exit_status = getattr(exc, "stdout", None) or b"", getattr(exc, "stderr", None) or b"", None
            event["execution_error"] = {"type": type(exc).__name__, "message": str(exc)}
        event.update(exit_status=exit_status, wall_seconds=time.perf_counter() - start)
        for key, raw in (("stdout", stdout), ("stderr", stderr)):
            raw_path = prefix.with_suffix(f".{key}.bin")
            raw_path.write_bytes(raw)
            event[key] = raw.decode("utf-8", errors="backslashreplace")
            event[key + "_encoding"] = "utf-8; invalid bytes are backslash-escaped; raw bytes retained"
            event[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
            event[key + "_raw"] = str(raw_path.relative_to(self.output))
        event_path = prefix.with_suffix(".command.json")
        write(event_path, event)
        self.events.append({"path": str(event_path.relative_to(self.output)), "sha256": sha(event_path),
                            "label": label, "exit_status": exit_status})
        print(json.dumps({"event": "command_finished", "label": label, "exit_status": exit_status,
                          "wall_seconds": round(event["wall_seconds"], 4)}), flush=True)
        if "execution_error" in event:
            raise RuntimeError(f"{label}: {event['execution_error']['message']}; evidence retained")
        return event


def snapshot_package(source: Path, output: Path) -> dict:
    destination = output / "source"
    require(not destination.exists(), "Source snapshot destination already exists")
    files = [source / "pyproject.toml", source / "LICENSE", *sorted((source / "eda_guard").glob("*.py"))]
    require(any(path.name == "formal_acceptance.py" for path in files), "Strict validator is missing")
    manifest = []
    for path in files:
        relative = path.relative_to(source)
        copied = destination / relative
        copied.parent.mkdir(parents=True, exist_ok=True)
        raw = path.read_bytes()
        copied.write_bytes(raw)
        require(copied.read_bytes() == raw, f"Package snapshot mismatch: {relative}")
        manifest.append({"path": relative.as_posix(), "sha256": sha(copied)})
    record = {"original_source": str(source.resolve()), "files": manifest}
    write(output / "package-source.json", record)
    return record


PROBE = r'''
import importlib.metadata as metadata
import json
from pathlib import Path
import site
import sys
import eda_guard
import eda_guard.formal_acceptance
distribution = metadata.distribution("eda-guard")
prefix = Path(sys.prefix).resolve()
module = Path(eda_guard.__file__).resolve()
assert sys.version_info >= (3, 10)
assert sys.prefix != sys.base_prefix
assert site.ENABLE_USER_SITE is False
assert module.is_relative_to(prefix), (str(module), str(prefix))
assert not distribution.requires, distribution.requires
entry = [item for item in distribution.entry_points if item.group == "console_scripts" and item.name == "eda-guard"]
assert len(entry) == 1 and entry[0].value == "eda_guard.cli:main"
cfg = (prefix / "pyvenv.cfg").read_text(encoding="utf-8").lower()
assert "include-system-site-packages = false" in cfg
print(json.dumps({"python": sys.executable, "version": sys.version, "prefix": sys.prefix,
                  "base_prefix": sys.base_prefix, "module": str(module), "sys_path": sys.path,
                  "user_site_enabled": site.ENABLE_USER_SITE, "version_installed": distribution.version,
                  "requires_dist": distribution.requires or [], "console_entry": entry[0].value,
                  "pyvenv_cfg": cfg}, ensure_ascii=True, indent=2))
'''


def install_project(output: Path, execution: Execution, python: Path, source: Path) -> dict:
    package = snapshot_package(source, output)
    venv = output / "venv"
    created = execution.run("create-venv", [str(python), "-I", "-m", "venv", str(venv)])
    require(created["exit_status"] == 0, "Clean venv creation failed")
    installed_python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    pip = [str(installed_python), "-I", "-X", "utf8", "-m", "pip", "--isolated", "--disable-pip-version-check"]
    wheels = output / "wheels"
    wheels.mkdir()
    build = [*pip, "wheel", "--no-index", "--no-build-isolation", "--no-deps",
             "--wheel-dir", str(wheels), str(output / "source")]
    built = execution.run("build-wheel-offline", build)
    if built["exit_status"] != 0:
        # The failure remains in the evidence. Never install tools into the calling environment.
        tools = execution.run("install-build-tools-in-venv", [*pip, "install", "--only-binary=:all:",
                              "--no-cache-dir", "setuptools>=68", "wheel"])
        require(tools["exit_status"] == 0, "Build tools could not be installed in the disposable venv")
        built = execution.run("build-wheel-after-tools", build)
    require(built["exit_status"] == 0, "Wheel build failed; inspect command evidence")
    candidates = list(wheels.glob("eda_guard-*.whl"))
    require(len(candidates) == 1, "Expected one eda_guard wheel")
    wheel = candidates[0]
    installed = execution.run("install-wheel-offline", [*pip, "install", "--no-index", "--no-deps", str(wheel)])
    require(installed["exit_status"] == 0, "Offline wheel install failed")
    probe = execution.run("probe-installed-package", [str(installed_python), "-I", "-X", "utf8", "-c", PROBE])
    require(probe["exit_status"] == 0, "Installed package isolation or metadata check failed")
    module_help = execution.run("module-help", [str(installed_python), "-I", "-m", "eda_guard", "--help"])
    console = venv / ("Scripts/eda-guard.exe" if sys.platform == "win32" else "bin/eda-guard")
    console_help = execution.run("console-help", [str(console), "--help"])
    require(module_help["exit_status"] == console_help["exit_status"] == 0, "An installed CLI entry failed")
    require(b"--baseline" in module_help["stdout"].encode(), "Module CLI did not expose the expected arguments")
    require(b"--baseline" in console_help["stdout"].encode(), "Console CLI did not expose the expected arguments")
    for item in package["files"]:
        require(sha(output / "source" / item["path"]) == item["sha256"], "Build changed snapshot source bytes")
    isolation = json.loads(probe["stdout"])
    installed_files = []
    for item in package["files"]:
        if item["path"].startswith("eda_guard/"):
            path = Path(isolation["module"]).parent / Path(item["path"]).name
            require(sha(path) == item["sha256"], "Installed module differs from snapshotted source: " + item["path"])
            installed_files.append({"path": str(path), "sha256": sha(path)})
    result = {"python": str(installed_python), "venv_cfg_sha256": sha(venv / "pyvenv.cfg"),
              "wheel": str(wheel.relative_to(output)), "wheel_sha256": sha(wheel),
              "isolation": isolation, "installed_source_hashes": installed_files, "source": package}
    write(output / "installation.json", result)
    return result


def snapshot_transaction(transaction: Path, output: Path) -> dict:
    status_path = transaction / "status.json"
    raw_status = status_path.read_bytes()
    state = json.loads(raw_status.decode("utf-8-sig"))
    require(state.get("schema") == "eda_guard.formal-candidate-transaction/v1", "Wrong transaction schema")
    require(state.get("status") == "PASS" and state.get("formal_cases_passed") is True,
            "Formal transaction must be complete before clean replay")
    require(state.get("authorization_precedes_candidate_changes") is True,
            "Independent authorization ordering was not confirmed")
    inputs = output / "inputs"
    inputs.mkdir()
    (inputs / "transaction-status.source.json").write_bytes(raw_status)
    provenance = [{"source": str(status_path), "copy": "inputs/transaction-status.source.json",
                   "sha256": hashlib.sha256(raw_status).hexdigest()}]

    def checked_copy(source: Path, relative: str, expected: str) -> str:
        raw = source.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        require(digest == expected, f"Frozen source hash mismatch: {source}")
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        require(sha(destination) == digest, f"Copied input hash mismatch: {relative}")
        provenance.append({"source": str(source), "copy": relative, "sha256": digest})
        return relative

    frozen = state.get("frozen_control_hashes")
    require(isinstance(frozen, dict), "Frozen control hashes are missing")
    required_controls = {"baseline-contract.json", "eco-contract.json", "identity.json",
                         "authorization.json", "authorization-origin.json"}
    require(required_controls <= set(frozen), "Required frozen controls are missing")
    for name, digest in frozen.items():
        require(Path(name).name == name and name.endswith(".json"), "Unsafe frozen control filename")
        checked_copy(transaction / "controls" / name, "inputs/controls/" + name, digest)
    exports = {}
    for label in EXPORTS:
        source = state["exports"][label]
        exports[label] = {}
        for kind, suffix in (("netlist", "net"), ("bom", "bom.csv")):
            relative = f"inputs/exports/{label}/divider.{suffix}"
            exports[label][kind] = checked_copy(Path(source[kind]), relative, source[kind + "_sha256"])
            exports[label][kind + "_sha256"] = source[kind + "_sha256"]
        exports[label]["native_drc_recorded_before_replay"] = source["native_drc"]
    checked_copy(Path(state["selected_device_detail"]), "inputs/selected-device-detail.json",
                 state["selected_device_detail_sha256"])
    origin = load(inputs / "controls/authorization-origin.json")
    require(origin["baseline_netlist_sha256"] == exports["BASELINE"]["netlist_sha256"]
            and origin["reference_netlist_sha256"] == exports["MATERIAL_REFERENCE"]["netlist_sha256"]
            and origin["selected_device_detail_sha256"] == state["selected_device_detail_sha256"]
            and origin["pin_changes_authorized"] is False,
            "Frozen authorization origin does not match independent inputs")
    cases = {}
    for label, (export_label, expected_exit) in CASES.items():
        case = state["cases"][label]
        require(case.get("strict_acceptance_passed") is True, f"Original {label} is not strictly accepted")
        require(case["exit_status"] == expected_exit, f"Original {label} exit differs from required case")
        report_path = checked_copy(Path(case["report"]), f"inputs/original-reports/{label}.json", case["report_sha256"])
        report = load(output / report_path)
        require(report["sources"]["baseline"]["sha256"] == exports["BASELINE"]["netlist_sha256"]
                and report["sources"]["candidate"]["sha256"] == exports[export_label]["netlist_sha256"],
                f"Original {label} report does not bind its actual exports")
        contract = "eco-contract.json" if label.startswith("CG-003") else "baseline-contract.json"
        expected_controls = {"baseline_contract": frozen["baseline-contract.json"],
                             "contract": frozen[contract], "identity": frozen["identity.json"]}
        if label != "CG-001":
            expected_controls["authorization"] = frozen["authorization.json"]
        require(case["control_hashes"] == expected_controls, f"Original {label} controls were not frozen")
        cases[label] = {"export": export_label, "expected_exit": expected_exit,
                        "expected_status": "REJECT" if expected_exit else "PASS", "contract": contract,
                        "original_report": report_path}
    manifest = {"schema": "eda_guard.clean-replay-inputs/v1", "exports": exports,
                "cases": cases, "frozen_control_hashes": frozen, "provenance": provenance,
                "source_transaction": str(transaction), "source_status_sha256": sha(status_path)}
    write(output / "replay-inputs.json", manifest)
    return manifest


VERIFY_INSTALLED = r'''
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
from eda_guard import parse_netlist
from eda_guard.bom import baseline_material_constraints, check_bom
from eda_guard.formal_acceptance import validate_formal_report
from eda_guard.identity import IdentityPair, validate_identity_map

root = Path(sys.argv[1]).resolve()
load = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
manifest = load(root / "replay-inputs.json")
result = {"schema": "eda_guard.installed-replay-acceptance/v1", "cases": {}, "bom": {}, "fingerprints": {}, "errors": []}
def demand(condition, message):
    if not condition:
        raise ValueError(message)
try:
    for item in manifest["provenance"]:
        demand(sha(root / item["copy"]) == item["sha256"], "Copied input changed: " + item["copy"])
    controls = root / "inputs/controls"
    authorization = load(controls / "authorization.json")["authorizations"]
    pairs = [IdentityPair(item["baseline_ref"], item["candidate_ref"]) for item in load(controls / "identity.json")["pairs"]]
    parsed = {name: parse_netlist((root / item["netlist"]).read_bytes(), source_name=item["netlist"])
              for name, item in manifest["exports"].items()}
    reference = parsed["MATERIAL_REFERENCE"]
    declarations = baseline_material_constraints(reference, resistor_refs={"R1", "R2"})
    detail = load(root / "inputs/selected-device-detail.json")
    r2 = reference.components["R2"]
    for key, expected in {"Manufacturer Part": detail["property"]["manufacturerId"],
                          "Supplier Part": detail["property"]["supplierId"],
                          "Value": detail["property"]["otherProperty"]["Value"],
                          "Tolerance": detail["property"]["otherProperty"]["Tolerance"]}.items():
        demand(r2.value(key) == expected, "Independent library declaration mismatch: " + key)
    base_sha = sha(root / manifest["exports"]["BASELINE"]["netlist"])
    old_sha = sha(controls / "baseline-contract.json")
    for label, case in manifest["cases"].items():
        report = load(root / "reports" / (label + ".json"))
        candidate_sha = sha(root / manifest["exports"][case["export"]]["netlist"])
        validate_formal_report(report, label, base_sha, candidate_sha,
                              [] if label == "CG-001" else authorization, old_sha, sha(controls / case["contract"]))
        original = load(root / case["original_report"])
        # Only the exported file names change when inputs move into this directory.
        for section in ("sources", "contracts"):
            for side in ("baseline", "candidate"):
                original[section][side]["name"] = report[section][side]["name"]
        def comparable(value):
            # Set-like endpoint/finding/change lists can be serialized in a different
            # iteration order in a new interpreter. Their content remains exact.
            if isinstance(value, dict):
                return {key: comparable(item) for key, item in value.items()}
            if isinstance(value, list):
                return sorted((comparable(item) for item in value),
                              key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=True))
            return value
        demand(comparable(original) == comparable(report), label + ": installed replay differs from the original formal report")
        identity = validate_identity_map(parsed["BASELINE"].components, parsed[case["export"]].components, pairs)
        demand(not identity.baseline_unmatched and not identity.candidate_unmatched, label + ": incomplete explicit identity")
        result["cases"][label] = {"strict_acceptance_passed": True, "report_sha256": sha(root / "reports" / (label + ".json")),
                                   "status": report["status"], "exit_code": report["exit_code"]}
    expected_clean = [["J1-1", "R1-1"], ["J1-2", "R2-2"], ["R1-2", "R2-1"]]
    expected_miswire = [["J1-1", "R1-1"], ["J1-2", "R1-2", "R2-1", "R2-2"]]
    expected_hashes = {"clean": "c84427b84e0c37d385ee19b4886bd44d43580a0b49cb28dfc863455bbc803774",
                       "miswire": "4cf71c399eb6e130fb8d214bd2bfed1e5d8b33562918b3aae5fcbb324d22220e"}
    for name, netlist in parsed.items():
        item = manifest["exports"][name]
        checked = check_bom((root / item["bom"]).read_bytes(), netlist, declarations, source_name=item["bom"])
        result["bom"][name] = asdict(checked)
        demand(checked.status == "PASS" and checked.checked_designators == ("J1", "R1", "R2"), name + ": BOM rejected")
        demand(checked.bom_sha256 == sha(root / item["bom"]) and checked.netlist_sha256 == sha(root / item["netlist"])
               and checked.material_constraint_source_sha256 == reference.source_sha256, name + ": BOM provenance mismatch")
        demand(checked.manufacturer_spec_verified is False and checked.physical_part_verified is False, "BOM scope changed")
        partition = sorted(sorted(f"{pin.designator}-{pin.physical_pin}" for pin in net.connections) for net in netlist.nets)
        canonical = json.dumps(partition, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        miswire = name == "MISWIRE"
        demand(partition == (expected_miswire if miswire else expected_clean), name + ": wrong endpoint partition")
        demand(digest == expected_hashes["miswire" if miswire else "clean"], name + ": wrong topology fingerprint")
        result["fingerprints"][name] = {"endpoint_partition": partition, "canonical_utf8_json": canonical,
                                        "sha256": digest, "profile": "All explicit fixture terminals; net labels excluded"}
    result.update(status="PASS", installed_distribution_version=importlib.metadata.version("eda-guard"),
                  scope={"native_eda_rerun": False, "spice": False, "physical_measurement": False, "release_signoff": False})
except Exception as exc:
    result.update(status="FAIL")
    result["errors"].append({"type": type(exc).__name__, "message": str(exc)})
(root / "installed-acceptance.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=True, indent=2))
raise SystemExit(0 if result["status"] == "PASS" else 1)
'''


def replay(output: Path, execution: Execution, installation: dict, manifest: dict) -> dict:
    python = installation["python"]
    reports = output / "reports"
    reports.mkdir()
    controls = output / "inputs/controls"
    events = {}
    for label, case in manifest["cases"].items():
        argv = [python, "-I", "-m", "eda_guard", "--baseline",
                str(output / manifest["exports"]["BASELINE"]["netlist"]), "--candidate",
                str(output / manifest["exports"][case["export"]]["netlist"]), "--contract",
                str(controls / case["contract"]), "--baseline-contract", str(controls / "baseline-contract.json"),
                "--identity", str(controls / "identity.json"), "--pretty", "--output", str(reports / (label + ".json"))]
        if label != "CG-001":
            argv.extend(["--authorization", str(controls / "authorization.json")])
        event = execution.run(label, argv)
        events[label] = {"exit_status": event["exit_status"], "expected_exit": case["expected_exit"],
                         "matches_expected": event["exit_status"] == case["expected_exit"]}
    worker = output / "verify_installed.py"
    worker.write_text(VERIFY_INSTALLED, encoding="utf-8")
    accepted = execution.run("installed-strict-bom-fingerprint", [python, "-I", "-X", "utf8", str(worker), str(output)])
    result = {"cases": events, "installed_acceptance_exit": accepted["exit_status"], "worker_sha256": sha(worker)}
    write(output / "replay-results.json", result)
    require(all(item["matches_expected"] for item in events.values()) and accepted["exit_status"] == 0,
            "Installed clean replay failed; commands, outputs and acceptance errors are retained")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transaction", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new directory; existing directories are never overwritten")
    parser.add_argument("--python", type=Path, default=DEDICATED_PYTHON if DEDICATED_PYTHON.exists() else Path(sys.executable),
                        help="base Python used to create the disposable venv")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    execution = Execution(output)
    summary = {"schema": "eda_guard.clean-replay/v1", "status": "RUNNING", "output": str(output),
               "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "runner_sha256": sha(Path(__file__)), "scope": "Offline replay of completed native exports; no EDA process or physical measurement"}
    started = time.perf_counter()
    write(output / "summary.json", summary)
    try:
        manifest = snapshot_transaction(args.transaction.resolve(), output)
        installation = install_project(output, execution, args.python.resolve(), ROOT / "product_draft")
        summary["replay"] = replay(output, execution, installation, manifest)
        summary["status"] = "PASS"
    except Exception as exc:
        summary.update(status="FAIL", error={"type": type(exc).__name__, "message": str(exc)})
    finally:
        summary.update(commands=execution.events, wall_seconds=time.perf_counter() - started,
                       ended_at=dt.datetime.now(dt.timezone.utc).isoformat())
        write(output / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "summary": str(output / "summary.json")}), flush=True)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
