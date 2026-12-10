"""Resume the approved native real-part ECO transaction, retaining each result."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from decimal import Decimal
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "native_export_integration", ROOT / "scripts/05_native_export_integration.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
sys.path.insert(0, str(ROOT / "product_draft"))
from eda_guard import parse_netlist
from eda_guard.bom import baseline_material_constraints, check_bom


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class FormalTransaction:
    def __init__(self, folder: Path):
        self.folder = folder.resolve()
        self.status_path = self.folder / "status.json"
        self.state = load(self.status_path)
        if self.state.get("schema") != "eda_guard.formal-candidate-transaction/v1":
            raise ValueError("An existing formal candidate transaction is required")
        self.attempt = self.folder / "runs" / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.attempt.mkdir(parents=True, exist_ok=False)
        shutil.copyfile(Path(__file__), self.attempt / "runner.py")
        self.execution = native.Execution(self.attempt)
        self.state.setdefault("attempts", []).append({
            "evidence": str(self.attempt), "runner_sha256": native.sha(Path(__file__))})
        self.original = Path(load(ROOT / "transaction/status.json")["TARGET"])
        self.original_hash = native.sha(self.original)
        if self.original_hash != self.state["source_schematic_sha256"]:
            raise ValueError("Protected original differs from the pristine baseline")
        self.role_hashes = {row["role"]: native.sha(Path(row["path"]))
                            for row in load(ROOT / "transaction/roles.json")}
        self.controls = self.folder / "controls"
        self.controls.mkdir(exist_ok=True)
        for name, source in (("baseline-contract.json", ROOT / "product_draft/cases/divider_contract.json"),
                             ("identity.json", ROOT / "product_draft/cases/identity-baseline.json")):
            destination = self.controls / name
            if not destination.exists():
                shutil.copyfile(source, destination)
            elif native.sha(destination) != native.sha(source):
                raise ValueError(f"Bound control changed: {name}")
        self.save()

    def save(self):
        native.write_json(self.status_path, self.state)

    def export(self, label: str, folder: Path):
        exports = self.state.setdefault("exports", {})
        if label in exports:
            result = exports[label]
            for key in ("netlist", "bom"):
                if native.sha(Path(result[key])) != result[key + "_sha256"]:
                    raise ValueError(f"Completed {label} {key} changed")
            if native.sha(folder / native.PAGE) != result["source_schematic_sha256"]:
                raise ValueError(f"Completed {label} native source changed")
            print(json.dumps({"event": "reused_native_export", "label": label}), flush=True)
            return result
        result = native.export_project(self.execution, label, folder)
        exports[label] = result
        self.save()
        return result

    def mutate(self, label: str, folder: Path, script: Path, arguments: dict):
        mutations = self.state.setdefault("mutations", {})
        if label in mutations:
            result = mutations[label]
            if native.sha(folder / native.PAGE) != result["sha256_after"]:
                raise ValueError(f"Completed {label} source changed")
            if native.sha(script) != result["script_sha256"]:
                raise ValueError(f"Completed {label} script changed")
            return result
        manifest = next(folder.glob("*.eprj3"))
        path = manifest.as_posix()
        before = native.sha(folder / native.PAGE)
        opened = self.execution.native(label + "-open", native.template("open", path=path))
        session = opened["value"]["sessionId"]
        try:
            ready = self.execution.native(label + "-select", native.template(
                "select", session=session, code=native.SELECT_PAGE_CODE,
                args=json.dumps({"projectUuid": hashlib.sha256(path.encode("utf-8")).hexdigest(),
                                 "pageUuid": native.PAGE_UUID})), timeout=90)["value"]
            if ready.get("ready") is not True:
                raise ValueError(f"{label}: copied project/page not ready")
            value = self.execution.native(label + "-mutate", native.template(
                "select", session=session, code=script.read_text(encoding="utf-8"),
                args=json.dumps({"pageUuid": native.PAGE_UUID, **arguments}, ensure_ascii=False)),
                timeout=100)["value"]
        finally:
            self.execution.native(label + "-close", native.template("close", session=session))
        result = {"sha256_before": before, "sha256_after": native.sha(folder / native.PAGE),
                  "script": str(script), "script_sha256": native.sha(script),
                  "result": value, "evidence": str(self.attempt / (label + "-mutate.command.json"))}
        if result["sha256_after"] == before:
            raise ValueError(f"{label}: source mutation did not persist")
        mutations[label] = result
        self.save()
        return result

    def gate(self, label: str, candidate: dict, expected: int, *, new_contract: bool = False):
        baseline = self.state["exports"]["BASELINE"]
        controls = {"baseline_contract": self.controls / "baseline-contract.json",
                    "contract": self.controls / ("eco-contract.json" if new_contract else "baseline-contract.json"),
                    "identity": self.controls / "identity.json"}
        authorization = self.controls / "authorization.json"
        if authorization.exists() and label != "CG-001":
            controls["authorization"] = authorization
        bound_hashes = {key: native.sha(value) for key, value in controls.items()}
        cases = self.state.setdefault("cases", {})
        if label in cases:
            result = cases[label]
            if result["control_hashes"] != bound_hashes:
                raise ValueError(f"Completed {label} controls changed")
            if native.sha(Path(result["report"])) != result["report_sha256"]:
                raise ValueError(f"Completed {label} report changed")
            return load(Path(result["report"]))
        report_path = self.attempt / (label + ".report.json")
        command = [sys.executable, "-m", "eda_guard", "--baseline", baseline["netlist"],
                   "--candidate", candidate["netlist"], "--contract", str(controls["contract"]),
                   "--baseline-contract", str(controls["baseline_contract"]),
                   "--identity", str(controls["identity"]), "--pretty", "--output", str(report_path)]
        if "authorization" in controls:
            command.extend(["--authorization", str(authorization)])
        event = self.execution.run(label + "-gate", command, cwd=ROOT / "product_draft", expected=expected)
        report = load(report_path)
        if report["sources"]["baseline"]["sha256"] != baseline["netlist_sha256"]:
            raise ValueError("Gate baseline provenance mismatch")
        if report["sources"]["candidate"]["sha256"] != candidate["netlist_sha256"]:
            raise ValueError("Gate candidate provenance mismatch")
        cases[label] = {"status": report["status"], "exit_status": event["exit_status"],
                        "report": str(report_path), "report_sha256": native.sha(report_path),
                        "control_hashes": bound_hashes,
                        "nominal_output_v": report["candidate_rules"]["nominal_output_v"],
                        "evidence": str(self.attempt / (label + "-gate.command.json"))}
        self.save()
        return report

    def reference(self):
        self.execution.native("doctor", [str(native.CLI), "doctor"])
        baseline = self.export("BASELINE", self.folder / "BASELINE")
        baseline_report = self.gate("CG-001", baseline, 0)
        if baseline_report["findings"] or Decimal(baseline_report["candidate_rules"]["nominal_output_v"]) != Decimal("1.65"):
            raise ValueError("CG-001 baseline acceptance mismatch")
        if not baseline["native_drc"]["passed"] or baseline["native_drc"]["violationCount"] != 0:
            raise ValueError("Formal baseline has native DRC findings")
        detail_path = Path(self.state["selected_device_detail"])
        if native.sha(detail_path) != self.state["selected_device_detail_sha256"]:
            raise ValueError("Selected independent library detail changed")
        reference = self.folder / "MATERIAL_REFERENCE"
        if not reference.exists():
            shutil.copytree(self.folder / "BASELINE", reference)
            self.state["reference_initial_sha256"] = native.sha(reference / native.PAGE)
            self.save()
        self.mutate("REFERENCE-REPLACE", reference, ROOT / "scripts/09_replace_r2.js",
                    {"device": self.state["selected_device"]})
        exported = self.export("MATERIAL_REFERENCE", reference)
        if not exported["native_drc"]["passed"] or exported["native_drc"]["violationCount"] != 0:
            raise ValueError("Independent library reference has native DRC findings")
        parsed = parse_netlist(Path(exported["netlist"]).read_bytes(), source_name=exported["netlist"])
        observed = parsed.components["R2"]
        detail = load(detail_path)
        expected = {"Manufacturer Part": detail["property"]["manufacturerId"],
                    "Supplier Part": detail["property"]["supplierId"],
                    "Value": detail["property"]["otherProperty"]["Value"],
                    "Tolerance": detail["property"]["otherProperty"]["Tolerance"],
                    "FOOTPRINT": self.state["selected_device"]["footprintName"]}
        if any(observed.value(key) != value for key, value in expected.items()):
            raise ValueError("Reference export differs from the independently selected native device")
        constraints = baseline_material_constraints(parsed, resistor_refs={"R1", "R2"})
        bom = check_bom(Path(exported["bom"]).read_bytes(), parsed, constraints)
        if bom.status != "PASS":
            raise ValueError("Reference BOM does not match its native-library declarations")
        record = self.attempt / "material-reference-check.json"
        native.write_json(record, {"schema": "eda_guard.independent-library-declaration/v1",
                                  "native_library_detail": str(detail_path),
                                  "native_library_detail_sha256": native.sha(detail_path),
                                  "reference_netlist": exported["netlist"],
                                  "reference_netlist_sha256": exported["netlist_sha256"],
                                  "selected_material": expected, "bom": asdict(bom),
                                  "scope": "Native library declaration; no physical material measurement"})
        self.state.update(status="INDEPENDENT_MATERIAL_REFERENCE_VERIFIED",
                          material_reference_check=str(record),
                          next_required="Freeze exact independent-reference ECO authorizations, then "
                                        "perform real clean replacement and native miswire verification.")
        for key in ("error", "error_type"):
            self.state.pop(key, None)
        self.save()

    def protect(self):
        self.state["original_schematic_unchanged"] = native.sha(self.original) == self.original_hash
        self.state["fixed_roles_unchanged_during_run"] = all(
            native.sha(Path(row["path"])) == self.role_hashes[row["role"]]
            for row in load(ROOT / "transaction/roles.json"))
        if not self.state["original_schematic_unchanged"] or not self.state["fixed_roles_unchanged_during_run"]:
            self.state.update(status="INCOMPLETE", error="Protected original or fixed role changed")
        self.save()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transaction", type=Path, required=True)
    parser.add_argument("--stage", choices=("reference", "verify"), required=True)
    args = parser.parse_args()
    transaction = FormalTransaction(args.transaction)
    try:
        if args.stage == "reference":
            transaction.reference()
        else:
            from formal_verification import verify
            verify(transaction, native)
    except Exception as exc:
        transaction.state.update(status="INCOMPLETE", error=str(exc), error_type=type(exc).__name__)
        print(str(exc), file=sys.stderr, flush=True)
    finally:
        transaction.protect()
        native.write_json(transaction.attempt / "status.after.json", transaction.state)
        checkpoint_path = ROOT / "checkpoint.json"
        checkpoint = load(checkpoint_path)
        checkpoint.update(formal_candidate_transaction=str(transaction.folder),
                          formal_transaction_status=str(transaction.status_path),
                          formal_cases_complete=transaction.state.get("formal_cases_passed") is True
                                                and transaction.state["status"] == "PASS",
                          LAST_CONFIRMED_RESULT="Formal transaction: " + transaction.state["status"],
                          NEXT_EXECUTABLE_ACTION=transaction.state.get("next_required", "Resume formal transaction"),
                          pending_controller_command=[sys.executable, str(Path(__file__).resolve()),
                                                      "--transaction", str(transaction.folder),
                                                      "--stage", "verify" if transaction.state["status"]
                                                      == "INDEPENDENT_MATERIAL_REFERENCE_VERIFIED" else args.stage])
        native.write_json(checkpoint_path, checkpoint)
    print(json.dumps({"event": "formal_stage_result", "stage": args.stage,
                      "status": transaction.state["status"], "evidence": str(transaction.attempt)}), flush=True)
    return 0 if transaction.state["status"] in {"INDEPENDENT_MATERIAL_REFERENCE_VERIFIED", "PASS"} else 3


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
