"""Decimal-based checks for the explicitly scoped divider contract.

These rules are a deterministic netlist/theory preflight. They are not SPICE,
physical measurement, native EDA DRC/ERC, or a released engineering product.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
import re
from typing import Mapping

from .protel import ParsedNetlist


@dataclass(frozen=True)
class DividerContract:
    input_voltage_v: Decimal
    ideal_dc_source: bool
    r1_ref: str
    r2_ref: str
    r1_tolerance: Decimal
    r2_tolerance: Decimal
    nominal_min_v: Decimal
    nominal_max_v: Decimal
    worst_case_min_v: Decimal
    worst_case_max_v: Decimal
    unloaded: bool
    assumptions: tuple[str, ...]
    expected_topology: Mapping[str, frozenset[str]]

    def __post_init__(self) -> None:
        decimal_fields = (
            "input_voltage_v", "r1_tolerance", "r2_tolerance",
            "nominal_min_v", "nominal_max_v", "worst_case_min_v", "worst_case_max_v",
        )
        for field_name in decimal_fields:
            try:
                object.__setattr__(self, field_name, Decimal(str(getattr(self, field_name))))
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValueError(f"Contract field {field_name} must be a finite Decimal") from exc
            if not getattr(self, field_name).is_finite():
                raise ValueError(f"Contract field {field_name} must be finite")
        if self.input_voltage_v <= 0:
            raise ValueError("input_voltage_v must be positive")
        if not isinstance(self.ideal_dc_source, bool):
            raise ValueError("ideal_dc_source must be explicitly true or false")
        if not self.r1_ref or not self.r2_ref or self.r1_ref == self.r2_ref:
            raise ValueError("R1/R2 refs must be distinct and non-empty")
        for label, tolerance in (("r1_tolerance", self.r1_tolerance), ("r2_tolerance", self.r2_tolerance)):
            if tolerance < 0 or tolerance >= 1:
                raise ValueError(f"{label} must be in [0, 1)")
        for minimum, maximum, name in (
            (self.nominal_min_v, self.nominal_max_v, "nominal"),
            (self.worst_case_min_v, self.worst_case_max_v, "worst_case"),
        ):
            if minimum > maximum:
                raise ValueError(f"{name} voltage range minimum exceeds maximum")
        if not isinstance(self.unloaded, bool):
            raise ValueError("unloaded must be explicitly true or false")
        if not self.assumptions or any(not item.strip() for item in self.assumptions):
            raise ValueError("Explicit non-empty assumptions are required")
        if not self.expected_topology:
            raise ValueError("Exact expected_topology is required")
        normalized = {name: frozenset(endpoints) for name, endpoints in self.expected_topology.items()}
        all_endpoints = [endpoint for endpoints in normalized.values() for endpoint in endpoints]
        if len(all_endpoints) != len(set(all_endpoints)):
            raise ValueError("An endpoint cannot belong to multiple expected nets")
        object.__setattr__(self, "expected_topology", normalized)


@dataclass(frozen=True)
class RuleFinding:
    code: str
    message: str


@dataclass(frozen=True)
class DividerEvaluation:
    status: str
    findings: tuple[RuleFinding, ...]
    observed_topology: Mapping[str, frozenset[str]]
    r1_ohm: Decimal | None = None
    r2_ohm: Decimal | None = None
    nominal_output_v: Decimal | None = None
    worst_case_min_v: Decimal | None = None
    worst_case_max_v: Decimal | None = None


_RESISTOR = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(m|k|K|M)?\s*(?:Ω|ohm)?\s*$", re.IGNORECASE)
_SCALE_EXPONENT = {"": 0, "k": 3, "K": 3, "m": -3, "M": 6}


def resistance_ohm(value: str) -> Decimal:
    match = _RESISTOR.fullmatch(value)
    if not match:
        raise ValueError(f"Unsupported resistor value: {value!r}")
    # Captures retain the original case even with IGNORECASE. Re-searching the
    # suffix would mistake the last letter of bare "ohm" for a milli prefix.
    unit = match.group(2) or ""
    # Construct the decimal exactly: context-limited multiplication can erase
    # a real BOM value difference when an input has many significant digits.
    number = Decimal(match.group(1)).as_tuple()
    ohms = Decimal((number.sign, number.digits, number.exponent + _SCALE_EXPONENT[unit]))
    if not ohms.is_finite() or ohms <= 0:
        raise ValueError("Resistance must be finite and positive")
    return ohms


def observed_topology(parsed: ParsedNetlist) -> dict[str, frozenset[str]]:
    return {
        net.name: frozenset(f"{pin.designator}-{pin.physical_pin}" for pin in net.connections)
        for net in parsed.nets
    }


def evaluate_divider(parsed: ParsedNetlist, contract: DividerContract) -> DividerEvaluation:
    """Evaluate exact topology, ideal unloaded output, and independent tolerances."""
    findings: list[RuleFinding] = []
    topology = observed_topology(parsed)
    if not contract.unloaded:
        findings.append(RuleFinding("UNSUPPORTED_LOADED_DIVIDER",
                                    "This prototype only evaluates the explicitly unloaded divider model."))
    if not contract.ideal_dc_source:
        findings.append(RuleFinding("UNSUPPORTED_NON_IDEAL_SOURCE",
                                    "This prototype requires an explicitly ideal DC input source."))
    observed_partition = frozenset(topology.values())
    expected_partition = frozenset(contract.expected_topology.values())
    if observed_partition != expected_partition:
        findings.append(RuleFinding("TOPOLOGY_MISMATCH",
                                    f"Observed endpoint partition differs from contract; "
                                    f"observed={sorted(map(sorted, observed_partition))!r}; "
                                    f"expected={sorted(map(sorted, expected_partition))!r}. "
                                    "Network labels are intentionally ignored."))
    try:
        r1_component = parsed.components[contract.r1_ref]
        r2_component = parsed.components[contract.r2_ref]
        r1_text = r1_component.value("Value")
        r2_text = r2_component.value("Value")
        if r1_text is None or r2_text is None:
            raise ValueError("R1/R2 Value attributes must both exist")
        r1 = resistance_ohm(r1_text)
        r2 = resistance_ohm(r2_text)
    except (KeyError, ValueError) as exc:
        findings.append(RuleFinding("DIVIDER_INPUT_BLOCKED", str(exc)))
        return DividerEvaluation("BLOCKED", tuple(findings), topology)

    with localcontext() as context:
        context.prec = 50
        v = contract.input_voltage_v
        nominal = v * r2 / (r1 + r2)
        lower = v * r2 * (Decimal(1) - contract.r2_tolerance) / (
            r1 * (Decimal(1) + contract.r1_tolerance)
            + r2 * (Decimal(1) - contract.r2_tolerance)
        )
        upper = v * r2 * (Decimal(1) + contract.r2_tolerance) / (
            r1 * (Decimal(1) - contract.r1_tolerance)
            + r2 * (Decimal(1) + contract.r2_tolerance)
        )
    status = "BLOCKED" if not contract.unloaded or not contract.ideal_dc_source else "PASS"
    if not (contract.nominal_min_v <= nominal <= contract.nominal_max_v):
        findings.append(RuleFinding("NOMINAL_OUTPUT_OUT_OF_RANGE",
                                    f"Nominal output {nominal} V is outside "
                                    f"[{contract.nominal_min_v}, {contract.nominal_max_v}] V."))
    if not (contract.worst_case_min_v <= lower <= upper <= contract.worst_case_max_v):
        findings.append(RuleFinding("WORST_CASE_OUT_OF_RANGE",
                                    f"Worst-case output [{lower}, {upper}] V is outside "
                                    f"[{contract.worst_case_min_v}, {contract.worst_case_max_v}] V."))
    has_rejection = any(item.code in {
        "TOPOLOGY_MISMATCH", "NOMINAL_OUTPUT_OUT_OF_RANGE", "WORST_CASE_OUT_OF_RANGE"
    } for item in findings)
    if has_rejection and status != "BLOCKED":
        status = "REJECT"
    return DividerEvaluation(status, tuple(findings), topology, r1, r2, nominal, lower, upper)
