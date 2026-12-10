"""Check this single CLI tutorial fixture, not a general circuit-verification product."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
from decimal import Decimal
from pathlib import Path


def resistance(value):
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKMm]?)\s*(?:Ω|ohm)?\s*", value)
    if not match:
        raise ValueError(f"Unsupported resistance: {value!r}")
    scale = {"": "1", "k": "1000", "K": "1000", "M": "1000000", "m": "0.001"}
    result = Decimal(match[1]) * Decimal(scale[match[2]])
    if result <= 0:
        raise ValueError("Resistance must be strictly positive")
    return result


def check(export_path, contract_path):
    raw = export_path.read_bytes()
    contract_raw = contract_path.read_bytes()
    export = json.loads(raw)
    contract = json.loads(contract_raw)
    netlist_text = export["netlist"]["text"]
    if not isinstance(netlist_text, str):
        raise ValueError("Netlist text must be a string")
    netlist = netlist_text.replace("\r\n", "\n")
    if not netlist.startswith("PROTEL NETLIST 2.0\n"):
        raise ValueError("Unsupported netlist format")
    components = {}
    for block in re.findall(r"(?ms)^\[\n(.*?)^\]", netlist):
        lines = block.split("\n")
        attrs = {}
        i = 0
        while i + 1 < len(lines) and lines[i] not in ("", "*"):
            if lines[i] in attrs:
                raise ValueError("Duplicate component attribute: " + lines[i])
            attrs[lines[i]] = lines[i + 1]
            i += 2
        ref = attrs["DESIGNATOR"]
        if ref in components:
            raise ValueError("Duplicate designator: " + ref)
        components[ref] = attrs
    if set(components) != {"R1", "R2", "J1"}:
        raise ValueError("Expected exactly R1, R2 and J1")
    nets = {}
    seen_terminals = set()
    for block in re.findall(r"(?ms)^\(\n(.*?)^\)", netlist):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            raise ValueError("Empty net block or net without terminals")
        name = lines[0]
        if name in nets:
            raise ValueError("Duplicate net name: " + name)
        pins = [line.split()[0] for line in lines[1:]]
        if len(set(pins)) != len(pins) or seen_terminals.intersection(pins):
            raise ValueError("Terminal mapped more than once")
        seen_terminals.update(pins)
        nets[name] = set(pins)
    topology = {frozenset(p) for p in nets.values()} == {
        frozenset(p) for p in contract["expected_terminals"]
    }
    topology = topology and nets.get(contract["input_net"]) == {"J1-1", "R1-1"}
    topology = topology and nets.get(contract["ground_net"]) == {"J1-2", "R2-2"}
    bom = {}
    bom_text = export["bom"]["text"]
    if not isinstance(bom_text, str):
        raise ValueError("BOM text must be a string")
    for row in csv.DictReader(io.StringIO(bom_text), delimiter="\t"):
        refs = row["Designator"].split(",")
        if int(row["Quantity"]) != len(refs):
            raise ValueError("BOM quantity/designator mismatch")
        for ref in refs:
            if ref in bom:
                raise ValueError("Duplicate BOM designator: " + ref)
            bom[ref] = row
    if set(bom) != set(components):
        raise ValueError("Netlist and BOM designators differ")
    r1 = resistance(components["R1"]["Value"])
    r2 = resistance(components["R2"]["Value"])
    for ref, value in (("R1", r1), ("R2", r2)):
        if resistance(bom[ref]["Value"]) != value:
            raise ValueError("BOM/netlist value mismatch: " + ref)
    vin = Decimal(str(contract["voltage_V"]))
    t1 = Decimal(str(contract["resistor_tolerance_fraction"]["R1"]))
    t2 = Decimal(str(contract["resistor_tolerance_fraction"]["R2"]))
    if not (0 <= t1 < 1 and 0 <= t2 < 1):
        raise ValueError("Tolerance must be in [0,1)")
    nominal = vin * r2 / (r1 + r2)
    lower = vin * r2 * (1 - t2) / (r1 * (1 + t1) + r2 * (1 - t2))
    upper = vin * r2 * (1 + t2) / (r1 * (1 - t1) + r2 * (1 + t2))
    nlo, nhi = map(lambda x: Decimal(str(x)), contract["nominal_output_range_V"])
    wlo, whi = map(lambda x: Decimal(str(x)), contract["worst_case_output_range_V"])
    checks = dict(native_schematic_drc=(export["drc"]["passed"] is True and export["drc"]["violationCount"] == 0),
                  exact_fixture_topology=bool(topology), nominal_output=(nlo <= nominal <= nhi),
                  worst_case_output=(wlo <= lower <= upper <= whi))
    passed = all(checks.values())
    return dict(status="PASS" if passed else "REJECT", checks=checks,
                R1_ohm=float(r1), R2_ohm=float(r2), input_V=float(vin),
                theoretical_output_V=float(nominal), worst_case_V=[float(lower), float(upper)],
                native_drc=export["drc"], assumption=contract["assumptions"],
                bom_check_scope="Designator set, row quantity and resistor Value only; MPN and footprint identity are not verified",
                part_replacement_validation="NOT_PERFORMED; value-only synthetic fault is intentionally not a production BOM change",
                export_sha256=hashlib.sha256(raw).hexdigest(),
                contract_sha256=hashlib.sha256(contract_raw).hexdigest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--contract", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = check(args.export, args.contract)
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError) as exc:
        print(json.dumps({"status": "BLOCKED", "error": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 3
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
