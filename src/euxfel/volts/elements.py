"""Translate VOLTS magnet names and integrated strengths into supply setpoints."""

from __future__ import annotations

import math
from dataclasses import dataclass

from euxfel.beamline import Beamline, Group
from euxfel.kicks import design_kick, is_sascha_representable, kick_attribute

ElementValue = float | dict[str, float | str]
_UNITS = {"k1l": "rad/m", "k2l": "rad/m^2", "k3l": "rad/m^3", "angle": "rad"}


class ConflictError(Exception):
    """Two settings cannot be realised together on the machine."""


def split_namespace(key: str) -> tuple[str, str | None]:
    for namespace in ("id", "ps"):
        if key.startswith(namespace + ":"):
            return key[len(namespace) + 1 :].strip(), namespace
    return key, None


def _number(key: str, value) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{key}: expected a finite setpoint, got {value!r}.")
    return number


def _integrated(key: str, field: str, value, unit) -> float:
    """Accept either a numeric value with optional unit or 'number unit'."""
    if isinstance(value, str):
        parts = value.split(maxsplit=1)
        if len(parts) == 2:
            if unit is not None:
                raise ValueError(f"{key}: specify the unit only once.")
            value, unit = parts
    expected = _UNITS[field]
    unit = expected if unit is None else str(unit).strip()
    unit = unit.replace("²", "^2").replace("³", "^3").replace("**", "^")
    if unit == expected:
        return _number(key, value)
    if unit == "m" + expected:
        return _number(key, value) * 1e-3
    raise ValueError(f"{key}: {field} expects {expected} or m{expected}, got {unit!r}.")


def _strength_field(element) -> str:
    attr, per_metre = kick_attribute(element)
    return attr + "l" if per_metre else attr


def _reference(group: Group):
    # A supply can drive both a quadrupole and its bend representation on a
    # different path. Its units are those of the design reference magnet.
    if len(group) == 1:
        return group.elements[0]
    return max(group.elements, key=lambda e: abs(design_kick(e)))


def _parse_value(key: str, group: Group, value: ElementValue):
    if not isinstance(value, dict):
        return _number(key, value)

    integrated = value.keys() & _UNITS.keys()
    if integrated or "unit" in value:
        if len(integrated) != 1 or value.keys() - integrated - {"unit"}:
            raise ValueError(
                f"{key}: specify one of k1l, k2l, k3l or angle and an optional unit."
            )
        field = next(iter(integrated))
        expected = _strength_field(_reference(group))
        if field != expected:
            raise ValueError(f"{key}: expected {expected}, got {field}.")
        return _integrated(key, field, value[field], value.get("unit"))

    # Keep raw OCELOT attributes for existing files. A gradient addressing
    # a shared supply still has to respect the integrated design ratios.
    values = {attr: _number(key, v) for attr, v in value.items()}
    if not values:
        raise ValueError(f"{key}: empty element setting.")
    if all(is_sascha_representable(e) for e in group.elements):
        reference = _reference(group)
        attr, per_metre = kick_attribute(reference)
        if per_metre and attr in values:
            if len(values) == 1 and reference.l:
                return values[attr] * reference.l
            if group.split_from or len(group) > 1:
                raise ConflictError(f"{key}: specify the shared strength separately.")
    return values


@dataclass
class Setting:
    """One physical write, retaining its original spellings for YAML overlays."""

    names: list[str]
    value: float | dict[str, float]


def resolve_elements(
    beamline: Beamline, elements: dict[str, ElementValue]
) -> dict[str, Setting]:
    """Group compatible requests before any writes, in supply coordinates.

    A plain key in the result is always a supply. An id: key addresses one
    element, either unpowered or deliberately split off for simulation.
    """
    settings: dict[str, Setting] = {}
    for raw, entry in elements.items():
        key, namespace = split_namespace(raw)
        group = beamline.resolve(key, namespace=namespace)
        value = _parse_value(raw, group, entry)
        element = group.elements[0]
        supply = group.key if group.is_supply else beamline.supply_of(element)

        if namespace == "id" or not supply:
            target = f"id:{key}"
        elif isinstance(value, dict):
            if group.split_from:
                raise ConflictError(
                    f"{key} shares {supply}. Use an integrated strength, "
                    f"or id:{key} for a simulation-only change."
                )
            target = supply
        else:
            target = supply
            if not group.is_supply:
                if group.owned_by and value * design_kick(element) < 0:
                    raise ConflictError(
                        f"{key}: angle has the opposite polarity to chicane "
                        f"{group.owned_by}. Use the signed magnet angle or set the knob."
                    )
                members = beamline.group(supply)
                factor = members.factors[members.elements.index(element)]
                if not factor:
                    raise ConflictError(
                        f"{key} has zero design factor on {supply}. "
                        f"Set the supply or a nonzero member instead."
                    )
                value = _number(raw, value / factor)

        previous = settings.get(target)
        if previous is None:
            settings[target] = Setting([raw], value)
            continue
        if isinstance(value, dict) or isinstance(previous.value, dict):
            agrees = value == previous.value
        else:
            agrees = math.isclose(value, previous.value, rel_tol=1e-9, abs_tol=1e-12)
        if not agrees:
            raise ConflictError(
                f"{previous.names[0]} and {raw} imply different setpoints for "
                f"{target} ({previous.value} and {value})."
            )
        previous.names.append(raw)
    return settings


def named_elements(beamline: Beamline, elements: dict[str, ElementValue]) -> dict:
    """Emit one reference magnet per supply, retaining ambiguous supply names."""
    from euxfel.beamline import AmbiguousKeyError

    output = {}
    for key, setting in resolve_elements(beamline, elements).items():
        value = setting.value
        if key.startswith("id:") or isinstance(value, dict):
            for raw in setting.names:
                output[raw] = elements[raw]
            continue
        group = beamline.group(key)
        if not all(is_sascha_representable(e) for e in group.elements):
            output[key] = value
            continue

        reference = _reference(group)
        field = _strength_field(reference)
        # Repeated element IDs across alternative paths cannot be addressed
        # individually. Keep the explicit supply key in that case.
        try:
            beamline.resolve(reference.id)
            name = reference.id
        except AmbiguousKeyError:
            name = f"ps:{key}"
        if group.owned_by and value * design_kick(reference) < 0:
            name = f"ps:{key}"
        output[name] = {field: value, "unit": _UNITS[field]}
    return output
