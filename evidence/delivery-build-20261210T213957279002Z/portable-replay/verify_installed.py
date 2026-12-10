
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
