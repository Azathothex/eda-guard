"""Native formal-case operations used by the resumable transaction controller."""

from __future__ import annotations

from dataclasses import asdict
import difflib
import hashlib
import json
from pathlib import Path
import shutil

from eda_guard import parse_netlist
from eda_guard.bom import baseline_material_constraints, check_bom
from eda_guard.eco import compare_eco
from eda_guard.identity import IdentityPair, validate_identity_map


def freeze_controls(tx):
    # References were exported and checked before either formal candidate changed.
    baseline_record = tx.export("BASELINE", tx.folder / "BASELINE")
    reference_record = tx.export("MATERIAL_REFERENCE", tx.folder / "MATERIAL_REFERENCE")
    baseline = parse_netlist(Path(baseline_record["netlist"]).read_bytes())
    reference = parse_netlist(Path(reference_record["netlist"]).read_bytes())
    detail = json.loads(Path(tx.state["selected_device_detail"]).read_text(encoding="utf-8"))
    properties = detail["property"]["otherProperty"]
    target = tx.state["selected_device"]
    new_values = {
        "PARTTYPE": target["name"], "DESCRIPTION": detail["description"],
        "Device": target["name"], "Symbol": target["symbolName"], "Name": properties["Value"],
        "Manufacturer Part": detail["property"]["manufacturerId"],
        "Supplier Part": detail["property"]["supplierId"],
        "LCSC Part Name": properties["LCSC Part Name"], "Datasheet": properties["Datasheet"],
        "Value": properties["Value"], "Description": properties["Description"],
    }
    authorization = [{"component": "R2", "field": field,
                      "from_value": baseline.components["R2"].value(field), "to_value": value}
                     for field, value in sorted(new_values.items())
                     if baseline.components["R2"].value(field) != value]
    pairs = [IdentityPair(ref, ref) for ref in ("J1", "R1", "R2")]
    identity = validate_identity_map(baseline.components, reference.components, pairs)
    comparison = compare_eco(baseline, reference, identity)
    observed = [{key: getattr(change, key) for key in
                 ("component", "field", "from_value", "to_value")} for change in comparison.changes]
    sort_key = lambda row: (row["component"], row["field"])
    if (any(change.kind != "property" for change in comparison.changes)
            or sorted(observed, key=sort_key) != sorted(authorization, key=sort_key)):
        raise ValueError("Independent reference differences exceed the exact selected-material fields")
    old_contract = json.loads((tx.controls / "baseline-contract.json").read_text(encoding="utf-8"))
    eco_contract = {**old_contract, "nominal_min_v": "0.29", "nominal_max_v": "0.31",
                    "worst_case_min_v": "0.29", "worst_case_max_v": "0.31"}
    new_controls = {"authorization.json": {"authorizations": authorization},
                    "eco-contract.json": eco_contract,
                    "authorization-origin.json": {
                        "basis": "Explicit selected native-library material; independent reference before candidates",
                        "baseline_netlist_sha256": baseline_record["netlist_sha256"],
                        "reference_netlist_sha256": reference_record["netlist_sha256"],
                        "selected_device_detail_sha256": tx.state["selected_device_detail_sha256"],
                        "allowed_component": "R2", "pin_changes_authorized": False,
                        "manufacturer_spec_verified_by_bom_checker": False,
                        "physical_part_verified": False}}
    for name, value in new_controls.items():
        path = tx.controls / name
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != value:
            raise ValueError(f"Frozen control changed: {name}")
        if not path.exists():
            path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted(tx.controls.glob("*.json"))}
    if tx.state.get("frozen_control_hashes") not in (None, hashes):
        raise ValueError("Frozen control bytes changed")
    tx.state["frozen_control_hashes"] = hashes
    tx.state.setdefault("authorization_precedes_candidate_changes",
                        not tx.state.get("mutations", {}).get("CLEAN-REPLACE"))
    tx.save()
    return authorization


def fingerprint(export):
    parsed = parse_netlist(Path(export["netlist"]).read_bytes())
    partition = sorted(sorted(f"{pin.designator}-{pin.physical_pin}" for pin in net.connections)
                       for net in parsed.nets)
    canonical = json.dumps(partition, ensure_ascii=False, separators=(",", ":"))
    return {"endpoint_partition": partition,
            "canonical_utf8_json": canonical,
            "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            "profile": "All explicit fixture terminals; net labels excluded"}


def prepare_copy(tx, label, source):
    destination = tx.folder / label
    copy_records = tx.state.setdefault("copy_preparations", {})
    if label in copy_records:
        return destination
    if destination.exists():
        expected = tx.state["candidate_initial_hashes"].get(label)
        if expected is None or hashlib.sha256((destination / "sch/Schematic1/P1.esch2").read_bytes()).hexdigest() != expected:
            raise ValueError(f"Refuse to overwrite an unrecorded edited {label} copy")
        shutil.copytree(source, destination, dirs_exist_ok=True)
    else:
        shutil.copytree(source, destination)
    copy_records[label] = {"source": str(source), "destination": str(destination),
                          "source_schematic_sha256": hashlib.sha256((source / "sch/Schematic1/P1.esch2").read_bytes()).hexdigest(),
                          "copied_schematic_sha256": hashlib.sha256((destination / "sch/Schematic1/P1.esch2").read_bytes()).hexdigest()}
    if copy_records[label]["source_schematic_sha256"] != copy_records[label]["copied_schematic_sha256"]:
        raise ValueError(f"{label} copy mismatch")
    tx.save()
    return destination


def reconstruct_patch(tx, root, shell):
    if tx.state.get("patch_reconstruction"):
        result = tx.state["patch_reconstruction"]
        for key in ("patch", "rebuilt_file"):
            if hashlib.sha256(Path(result[key]).read_bytes()).hexdigest() != result[key + "_sha256"]:
                raise ValueError("Completed patch evidence changed")
        return
    page = Path("sch/Schematic1/P1.esch2")
    original = tx.folder / "BASELINE" / page
    modified = tx.folder / "AUTHORIZED_ECO" / page
    lines = difflib.unified_diff(original.read_bytes().decode("utf-8").splitlines(keepends=True),
                                 modified.read_bytes().decode("utf-8").splitlines(keepends=True),
                                 fromfile="a/" + page.as_posix(), tofile="b/" + page.as_posix())
    patch_text = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                         for line in lines)
    patch = tx.folder / "AUTHORIZED_ECO.patch"
    patch.write_bytes(patch_text.encode("utf-8"))
    rebuilt = tx.attempt / "patch-rebuild" / page
    rebuilt.parent.mkdir(parents=True)
    shutil.copyfile(original, rebuilt)
    git = "E:/Gitee/Git/bin/git.exe"
    tx.execution.run("FORMAL-patch-rebuild", [git, "-c", "core.autocrlf=false", "-c", "core.eol=lf",
                     "apply", "--whitespace=nowarn", str(patch)], cwd=tx.attempt / "patch-rebuild")
    rebuilt_hash = hashlib.sha256(rebuilt.read_bytes()).hexdigest()
    if rebuilt_hash != hashlib.sha256(modified.read_bytes()).hexdigest():
        raise ValueError("Formal patch did not reconstruct the actual native candidate bytes")
    tx.state["patch_reconstruction"] = {"patch": str(patch),
        "patch_sha256": hashlib.sha256(patch.read_bytes()).hexdigest(),
        "rebuilt_file": str(rebuilt), "rebuilt_file_sha256": rebuilt_hash}
    tx.save()


def verify(tx, native):
    from eda_guard.formal_acceptance import validate_formal_report

    root = Path(__file__).resolve().parents[1]
    authorization = freeze_controls(tx)
    exports = tx.state["exports"]
    baseline = exports["BASELINE"]
    tx.execution.native("doctor", [str(native.CLI), "doctor"])
    clean_folder = tx.folder / "AUTHORIZED_ECO"
    tx.mutate("CLEAN-REPLACE", clean_folder, root / "scripts/09_replace_r2.js",
              {"device": tx.state["selected_device"]})
    clean = tx.export("AUTHORIZED_ECO", clean_folder)
    if clean["native_drc"]["passed"] is not True or clean["native_drc"]["violationCount"] != 0:
        raise ValueError("Clean real-material replacement has native DRC findings")
    original_requirement = tx.gate("CG-002", clean, 2)
    clean_report = tx.gate("CG-003-CLEAN", clean, 0, new_contract=True)
    miswire_folder = prepare_copy(tx, "MISWIRE", clean_folder)
    tx.mutate("MISWIRE-BRIDGE", miswire_folder, root / "scripts/11_inject_miswire.js", {})
    miswire = tx.export("MISWIRE", miswire_folder)
    miswire_report = tx.gate("CG-003-MISWIRE", miswire, 2, new_contract=True)
    restored_folder = prepare_copy(tx, "ROLLBACK", clean_folder)
    if not tx.state.get("rollback_bytes_verified"):
        tx.execution.run("FORMAL-rollback-bytes", [str(native.SHELL), str(root / "transaction/ROLLBACK.sh"),
                                                 (restored_folder / native.PAGE).as_posix()])
        restored_hash = native.sha(restored_folder / native.PAGE)
        if restored_hash != tx.state["source_schematic_sha256"]:
            raise ValueError("Formal rollback did not restore pristine schematic bytes")
        tx.state["rollback_bytes_verified"] = {"sha256": restored_hash,
                                                "evidence": str(tx.attempt / "FORMAL-rollback-bytes.command.json")}
        tx.save()
    rollback = tx.export("ROLLBACK", restored_folder)
    rollback_report = tx.gate("ROLLBACK", rollback, 0)
    reports = {"CG-001": json.loads(Path(tx.state["cases"]["CG-001"]["report"]).read_text(encoding="utf-8")),
               "CG-002": original_requirement, "CG-003-CLEAN": clean_report,
               "CG-003-MISWIRE": miswire_report, "ROLLBACK": rollback_report}
    candidates = {"CG-001": baseline, "CG-002": clean, "CG-003-CLEAN": clean,
                  "CG-003-MISWIRE": miswire, "ROLLBACK": rollback}
    old_sha = native.sha(tx.controls / "baseline-contract.json")
    new_sha = native.sha(tx.controls / "eco-contract.json")
    for label, report in reports.items():
        validate_formal_report(report, label, baseline["netlist_sha256"], candidates[label]["netlist_sha256"],
                               authorization if label != "CG-001" else [], old_sha,
                               new_sha if label.startswith("CG-003") else old_sha)
        tx.state["cases"][label]["strict_acceptance_passed"] = True
    reference = exports["MATERIAL_REFERENCE"]
    declarations = baseline_material_constraints(
        parse_netlist(Path(reference["netlist"]).read_bytes(), source_name=reference["netlist"]),
        resistor_refs={"R1", "R2"})
    bom_results = {}
    for label in ("BASELINE", "AUTHORIZED_ECO", "MISWIRE", "ROLLBACK"):
        item = exports[label]
        result = check_bom(Path(item["bom"]).read_bytes(),
                           parse_netlist(Path(item["netlist"]).read_bytes(), source_name=item["netlist"]),
                           declarations, source_name=item["bom"])
        if result.status != "PASS":
            raise ValueError(f"{label} native BOM conflicts with the independent material reference")
        bom_results[label] = asdict(result)
    native.write_json(tx.attempt / "bom-checks.json", bom_results)
    tx.state["formal_bom_checks"] = str(tx.attempt / "bom-checks.json")
    fingerprints = {label: fingerprint(exports[label])
                    for label in ("BASELINE", "AUTHORIZED_ECO", "MISWIRE", "ROLLBACK")}
    if not (fingerprints["BASELINE"]["sha256"] == fingerprints["AUTHORIZED_ECO"]["sha256"]
            == fingerprints["ROLLBACK"]["sha256"] != fingerprints["MISWIRE"]["sha256"]):
        raise ValueError("Formal endpoint fingerprints did not preserve clean/rollback and detect miswire")
    native.write_json(tx.attempt / "protected-topology-fingerprints.json", fingerprints)
    tx.state["protected_topology_fingerprints"] = str(tx.attempt / "protected-topology-fingerprints.json")
    reconstruct_patch(tx, root, native.SHELL)
    tx.state.update(status="PASS", formal_cases_passed=True,
                    next_required="Reproduce the formal exported cases in a clean environment; "
                                  "prepare installable open-source delivery and demonstration.",
                    scope="Native-library real part ECO and native wire fault; ideal unloaded divider theory only.")
    for key in ("error", "error_type"):
        tx.state.pop(key, None)
    tx.save()
