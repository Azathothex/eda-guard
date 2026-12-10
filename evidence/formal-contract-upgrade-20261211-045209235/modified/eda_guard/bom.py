"""Read-only checks of the observed UTF-8, tab-delimited native BOM export.

``BaselineMaterialConstraints`` records 基线声明约束 only. Its values come from a
selected baseline netlist, not an independently verified manufacturer catalogue
or a physical part. A successful result establishes agreement with those declared
inputs; it is not material selection, native EDA validation, or release sign-off.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import io
import re
from typing import Iterable, Literal, Mapping

from .protel import Component, ParsedNetlist
from .rules import resistance_ohm


BomStatus = Literal["PASS", "REJECT", "BLOCKED"]
BASELINE_DECLARATION_BASIS = "基线声明约束"
_HEADERS = (
    "Quantity", "Designator", "Value", "Footprint", "Manufacturer Part",
    "Manufacturer", "Supplier Part", "Supplier",
)
_IDENTITY_FIELDS = ("Manufacturer", "Manufacturer Part", "Supplier", "Supplier Part")


class BomParseError(ValueError):
    """A malformed/unsupported export or an unambiguous count/ref conflict."""

    def __init__(self, code: str, message: str, *, status: BomStatus = "BLOCKED"):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class BomRow:
    quantity: int
    designators: tuple[str, ...]
    fields: Mapping[str, str]
    source_line: int


@dataclass(frozen=True)
class ParsedBom:
    rows: tuple[BomRow, ...]
    by_designator: Mapping[str, BomRow]
    total_quantity: int
    source_name: str
    source_sha256: str


@dataclass(frozen=True)
class MaterialDeclaration:
    identity: tuple[str, str, str, str]
    footprint: str
    value: str
    resistance_ohm: Decimal | None


@dataclass(frozen=True)
class BaselineMaterialConstraints:
    declarations: tuple[MaterialDeclaration, ...]
    source_name: str
    source_sha256: str
    basis: str = BASELINE_DECLARATION_BASIS


@dataclass(frozen=True)
class BomFinding:
    code: str
    message: str
    status: BomStatus
    designator: str | None = None
    source_line: int | None = None


@dataclass(frozen=True)
class BomResult:
    status: BomStatus
    findings: tuple[BomFinding, ...]
    checked_designators: tuple[str, ...]
    bom_sha256: str
    netlist_sha256: str
    material_constraint_source_sha256: str | None
    basis: str = BASELINE_DECLARATION_BASIS
    manufacturer_spec_verified: bool = False
    physical_part_verified: bool = False


def _raw_bytes(raw: bytes | str) -> bytes:
    if not isinstance(raw, (bytes, str)):
        raise BomParseError("BOM_INPUT_REQUIRED", "BOM must be UTF-8 bytes or text")
    return raw.encode("utf-8") if isinstance(raw, str) else raw


def parse_bom(raw: bytes | str, *, source_name: str = "<memory>") -> ParsedBom:
    """Parse the observed TSV dialect, preserving blank Value and row provenance.

    The ``.csv`` filename does not select comma separation. Counts are checked
    before building the per-designator map so duplicates cannot disappear in a
    set/dict conversion. Grouped and individually listed components are allowed.
    """
    raw_bytes = _raw_bytes(raw)
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BomParseError("BOM_ENCODING_UNSUPPORTED", "BOM is not valid UTF-8") from exc
    reader = csv.reader(io.StringIO(text, newline=""), delimiter="\t", strict=True)
    rows: list[BomRow] = []
    by_designator: dict[str, BomRow] = {}
    try:
        header = next(reader, None)
        if (not header or any(not column for column in header)
                or len(set(header)) != len(header) or not set(_HEADERS) <= set(header)):
            raise BomParseError("BOM_HEADER_REQUIRED", "Unique required native BOM columns are missing")
        for values in reader:
            if not values or all(not value.strip() for value in values):
                continue
            line = reader.line_num
            if len(values) != len(header):
                raise BomParseError("BOM_ROW_WIDTH", f"BOM row at line {line} has the wrong column count")
            fields = dict(zip(header, values))
            quantity_text = fields["Quantity"].strip()
            if re.fullmatch(r"[1-9][0-9]*", quantity_text) is None:
                raise BomParseError("BOM_QUANTITY_INVALID", f"Positive integer Quantity required at line {line}")
            quantity = int(quantity_text)
            refs = tuple(ref.strip() for ref in fields["Designator"].split(","))
            if any(not ref for ref in refs):
                raise BomParseError("BOM_DESIGNATOR_REQUIRED", f"Empty designator at line {line}")
            if len(set(refs)) != len(refs) or set(refs).intersection(by_designator):
                raise BomParseError("BOM_DUPLICATE_DESIGNATOR", f"Duplicate designator at line {line}",
                                    status="REJECT")
            if quantity != len(refs):
                raise BomParseError("BOM_QUANTITY_MISMATCH",
                                    f"Quantity {quantity} differs from {len(refs)} designators at line {line}",
                                    status="REJECT")
            row = BomRow(quantity, refs, fields, line)
            rows.append(row)
            for ref in refs:
                by_designator[ref] = row
    except csv.Error as exc:
        raise BomParseError("BOM_CSV_INVALID", f"Invalid TSV quoting: {exc}") from exc
    if not rows:
        raise BomParseError("BOM_EMPTY", "BOM has no component rows")
    return ParsedBom(tuple(rows), by_designator, sum(row.quantity for row in rows),
                     source_name, hashlib.sha256(raw_bytes).hexdigest())


def _identity(component: Component) -> tuple[str, str, str, str]:
    values = tuple(component.value(field) for field in _IDENTITY_FIELDS)
    if any(value is None or not value.strip() for value in values):
        raise ValueError(f"{component.designator}: explicit manufacturer/supplier identity fields are required")
    return values  # type: ignore[return-value]


def _included(netlist: ParsedNetlist) -> dict[str, Component]:
    result = {}
    for ref, component in netlist.components.items():
        inclusion = component.value("Add into BOM")
        if inclusion not in ("yes", "no"):
            raise ValueError(f"{ref}: Add into BOM must explicitly be 'yes' or 'no'")
        if inclusion == "yes":
            result[ref] = component
    return result


def baseline_material_constraints(
    baseline: ParsedNetlist, *, resistor_refs: Iterable[str],
) -> BaselineMaterialConstraints:
    """Record baseline declarations without inferring resistor kind from names.

    The caller explicitly names resistors. Connectors may legitimately omit
    Value in the netlist and export an empty BOM Value. Conflicting declarations
    for the same manufacturer/supplier identity cannot form a valid constraint.
    """
    included = _included(baseline)
    resistor_refs = set(resistor_refs)
    if not resistor_refs <= set(included):
        raise ValueError("Every explicit resistor ref must be present and included in the baseline BOM")
    declarations: dict[tuple[str, str, str, str], MaterialDeclaration] = {}
    for ref, component in included.items():
        identity = _identity(component)
        footprint = component.value("FOOTPRINT")
        if footprint is None or not footprint.strip():
            raise ValueError(f"{ref}: baseline FOOTPRINT is required")
        value = component.value("Value", "")
        ohms = resistance_ohm(value) if ref in resistor_refs else None
        declaration = MaterialDeclaration(identity, footprint, value, ohms)
        previous = declarations.get(identity)
        if previous is not None and (previous.footprint != footprint
                or previous.resistance_ohm != ohms
                or (ohms is None and previous.value != value)):
            raise ValueError(f"Conflicting baseline declarations for {identity!r}")
        declarations[identity] = declaration
    if not declarations:
        raise ValueError("The baseline contains no declared BOM materials")
    return BaselineMaterialConstraints(tuple(declarations.values()), baseline.source_name,
                                       baseline.source_sha256)


def check_bom(
    bom: bytes | str | ParsedBom,
    netlist: ParsedNetlist,
    material_constraints: BaselineMaterialConstraints | None = None,
    *, source_name: str = "<memory>",
) -> BomResult:
    """Check counts, export agreement, and explicit baseline material declarations.

    Missing declarations or unsupported inputs are BLOCKED. A known mismatch is
    REJECT. BLOCKED takes priority if some required evidence is also unavailable;
    all observed conflict findings are retained. No missing-data fallback exists.
    """
    findings: list[BomFinding] = []
    constraint_sha = (material_constraints.source_sha256
                      if isinstance(material_constraints, BaselineMaterialConstraints) else None)
    bom_sha = (bom.source_sha256 if isinstance(bom, ParsedBom)
               else hashlib.sha256(_raw_bytes(bom)).hexdigest())

    def result(checked: tuple[str, ...] = ()) -> BomResult:
        status: BomStatus = ("BLOCKED" if any(item.status == "BLOCKED" for item in findings)
                             else "REJECT" if findings else "PASS")
        return BomResult(status, tuple(findings), checked, bom_sha, netlist.source_sha256, constraint_sha)

    try:
        parsed = bom if isinstance(bom, ParsedBom) else parse_bom(bom, source_name=source_name)
    except BomParseError as exc:
        findings.append(BomFinding(exc.code, str(exc), exc.status))
        return result()
    try:
        included = _included(netlist)
    except ValueError as exc:
        findings.append(BomFinding("NETLIST_BOM_SCOPE_UNKNOWN", str(exc), "BLOCKED"))
        return result()
    if set(parsed.by_designator) != set(included):
        findings.append(BomFinding("BOM_DESIGNATOR_MISMATCH",
            f"BOM refs={sorted(parsed.by_designator)!r}; included netlist refs={sorted(included)!r}", "REJECT"))

    declarations = {}
    if (not isinstance(material_constraints, BaselineMaterialConstraints)
            or material_constraints.basis != BASELINE_DECLARATION_BASIS
            or re.fullmatch(r"[0-9a-f]{64}", material_constraints.source_sha256) is None
            or not material_constraints.declarations):
        findings.append(BomFinding("MATERIAL_CONSTRAINT_REQUIRED",
            "Explicit 基线声明约束 with baseline provenance is required; no manufacturer specification is inferred.",
            "BLOCKED"))
    else:
        for declaration in material_constraints.declarations:
            if declaration.identity in declarations:
                findings.append(BomFinding("MATERIAL_CONSTRAINT_AMBIGUOUS",
                                           "Duplicate material identity in 基线声明约束", "BLOCKED"))
            declarations[declaration.identity] = declaration

    for ref in sorted(set(parsed.by_designator) & set(included)):
        row, component = parsed.by_designator[ref], included[ref]

        def add(code: str, message: str, status: BomStatus = "REJECT") -> None:
            findings.append(BomFinding(code, message, status, ref, row.source_line))

        try:
            identity = _identity(component)
        except ValueError as exc:
            add("NETLIST_IDENTITY_REQUIRED", str(exc), "BLOCKED")
            continue
        for field in _IDENTITY_FIELDS:
            bom_value = row.fields[field]
            if not bom_value.strip():
                add("BOM_IDENTITY_REQUIRED", f"{field} is empty", "BLOCKED")
            elif bom_value != component.value(field):
                code = "EXPORT_MPN_MISMATCH" if field == "Manufacturer Part" else "EXPORT_IDENTITY_MISMATCH"
                add(code, f"BOM {field} {bom_value!r} differs from netlist {component.value(field)!r}")
        footprint = component.value("FOOTPRINT")
        if footprint is None or not footprint.strip() or not row.fields["Footprint"].strip():
            add("FOOTPRINT_REQUIRED", "Both exports must contain an explicit footprint", "BLOCKED")
        elif footprint != row.fields["Footprint"]:
            add("EXPORT_FOOTPRINT_MISMATCH", "BOM Footprint differs from netlist FOOTPRINT")

        declaration = declarations.get(identity)
        if declarations and declaration is None:
            add("MATERIAL_IDENTITY_UNDECLARED", f"No 基线声明约束 for {identity!r}", "BLOCKED")
        net_value, bom_value = component.value("Value", ""), row.fields["Value"]
        if declaration is not None and declaration.resistance_ohm is not None:
            try:
                net_ohms, bom_ohms = resistance_ohm(net_value), resistance_ohm(bom_value)
            except ValueError as exc:
                add("RESISTANCE_VALUE_UNSUPPORTED", str(exc), "BLOCKED")
                continue
            if net_ohms != bom_ohms:
                add("EXPORT_VALUE_MISMATCH", "BOM and netlist resistor Value disagree")
            if (net_ohms != declaration.resistance_ohm or bom_ohms != declaration.resistance_ohm):
                add("MATERIAL_VALUE_CONFLICT",
                    f"Value conflicts with 基线声明约束 {declaration.resistance_ohm} ohm for {identity!r}")
        else:
            if net_value != bom_value:
                add("EXPORT_VALUE_MISMATCH", "BOM and netlist Value disagree")
            if declaration is not None and (net_value != declaration.value or bom_value != declaration.value):
                add("MATERIAL_VALUE_CONFLICT", "Value conflicts with the explicit baseline declaration")
        if declaration is not None and (footprint != declaration.footprint
                                       or row.fields["Footprint"] != declaration.footprint):
            add("MATERIAL_FOOTPRINT_CONFLICT", "Footprint conflicts with the explicit baseline declaration")
    return result(tuple(sorted(set(parsed.by_designator) & set(included))))
