"""First-order optics matching during longlist conversion."""

import logging
from math import isfinite

import polars as pl
from ocelot import MagneticLattice, Quadrupole, Twiss, twiss
from ocelot.cpbd.matcher import MatchProblem, MatchResult

LOG = logging.getLogger(__name__)
LOG.setLevel(logging.INFO)


def _index(sequence, name):
    indices = [i for i, element in enumerate(sequence) if element.id == name]
    if len(indices) != 1:
        raise ValueError(f"Expected one lattice element {name!r}, found {len(indices)}")
    return indices[0]


def _target_value(reference, sheet, name):
    if isinstance(reference, str):
        if reference not in sheet.columns:
            raise ValueError(f"Unknown longlist column {reference!r} for {name}")
        values = sheet.filter(pl.col("NAME1") == name)[reference]
        if len(values) != 1:
            raise ValueError(
                f"Expected one longlist row for {name}, found {len(values)}"
            )
        reference = values.item()
    try:
        value = float(reference)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Invalid numeric matching target {reference!r} for {name}"
        ) from exc
    if not isfinite(value):
        raise ValueError(f"Nonfinite matching target for {name}: {value}")
    return value


def _solve(problem, initial, location, **options) -> MatchResult:
    try:
        result = problem.solve(**options)
        if not result.success:
            raise ValueError(result.message)
    except Exception as exc:
        for element, k1 in initial.items():
            element.k1 = k1
        raise ValueError(f"Optics match {location} failed: {exc}") from exc
    return result


def match_section_optics(sequence, twiss0, sheet, marker_name, quadrupole_names):
    """Match the longlist beta, alpha and energy at a section marker."""
    interval = sequence[: _index(sequence, marker_name) + 1]
    problem = MatchProblem(MagneticLattice(interval), twiss0)
    if not quadrupole_names or len(set(quadrupole_names)) != len(quadrupole_names):
        raise ValueError(f"Expected distinct quadrupoles to match {marker_name}")
    initial = {}
    for i in sorted(_index(interval, name) for name in quadrupole_names):
        quad = interval[i]
        if not isinstance(quad, Quadrupole):
            raise ValueError(f"{quad.id} is not a quadrupole")
        problem.vary_element(quad, quantity="k1")
        initial[quad] = quad.k1

    for quantity, column in (
        ("beta_x", "BETX"),
        ("beta_y", "BETY"),
        ("alpha_x", "ALFX"),
        ("alpha_y", "ALFY"),
        ("E", "ENERGY"),
    ):
        value = _target_value(column, sheet, marker_name)
        problem.target_twiss(interval[-1], quantity, value, tol=1e-10)

    # Five injector gradients control four transverse constraints. Keeping the
    # original simplex method and beamline order selects the historical solution.
    result = _solve(
        problem, initial, marker_name, solver="simplex", tol=1e-12, max_iter=1000
    )
    LOG.info("Matched %s with quadrupole gradients %s", marker_name, result.variables)
    return result


def match_extraction_optics(
    sequence, twiss0: Twiss, sheet: pl.DataFrame, request: dict
) -> MatchResult:
    """Adjust the requested quadrupole supplies in place along one ordered route.

    Element targets are evaluated at their exits. R56 uses the inclusive
    interval from the configured start to its own end marker.
    """
    missing = {"start", "end", "quadrupole_supplies"} - request.keys()
    if missing:
        raise ValueError(f"Missing extraction match settings: {sorted(missing)}")
    start = _index(sequence, request["start"])
    end = _index(sequence, request["end"])
    if end < start:
        raise ValueError(f"Matching end {request['end']} precedes {request['start']}")
    supplies = request["quadrupole_supplies"]
    if (
        not isinstance(supplies, list)
        or not supplies
        or len(set(supplies)) != len(supplies)
    ):
        raise ValueError("quadrupole_supplies must contain distinct supply names")
    groups = {name: [] for name in supplies}
    fit_start = start
    for i, element in enumerate(sequence):
        name = getattr(element, "ps_id", None)
        if isinstance(element, Quadrupole) and name in groups:
            if element not in groups[name]:
                groups[name].append(element)
            fit_start = min(fit_start, i)

    incoming = twiss0
    if fit_start:
        incoming = twiss(MagneticLattice(sequence[:fit_start]), tws0=twiss0)[-1]
    problem = MatchProblem(MagneticLattice(sequence[fit_start : end + 1]), incoming)
    interval = sequence[start : end + 1]
    initial = {}
    for name, members in groups.items():
        if not any(element in problem.lat.sequence for element in members):
            raise ValueError(
                f"No quadrupole on supply {name!r} before {request['end']}"
            )
        initial.update({element: element.k1 for element in members})
        powered = [element for element in members if element.k1 != 0]
        if powered:
            # A common multiplier starts at one and preserves the signed k1
            # ratios, including any zero-strength members on the supply.
            problem.vary_linked_elements(
                powered, scales=[element.k1 for element in powered], name=name
            )
        elif len(members) == 1:
            problem.vary_element(members[0], name=name)
        else:
            raise ValueError(f"Cannot infer k1 ratios for unpowered supply {name!r}")

    # Scale the residuals to comparable magnitudes across beta functions,
    # dimensionless dispersion slopes, and micrometre-scale R56.
    for name, targets in request.get("twiss", {}).items():
        element = interval[_index(interval, name)]
        for quantity, reference in targets.items():
            if quantity not in (
                "beta_x",
                "alpha_x",
                "beta_y",
                "alpha_y",
                "Dx",
                "Dxp",
                "Dy",
                "Dyp",
            ):
                raise ValueError(f"Unsupported Twiss target {quantity!r} for {name}")
            value = _target_value(reference, sheet, name)
            scale = {"Dxp": 0.02, "Dyp": 0.02}.get(quantity, max(1.0, abs(value)))
            problem.target_twiss(
                element, quantity, value, weight=1 / scale**2, tol=1e-11
            )
    if "r56" in request:
        spec = request["r56"]
        end_element = interval[_index(interval, spec["end"])]
        value = _target_value(spec["value"], sheet, spec["end"])
        problem.target_rmatrix(
            interval[0], end_element, 4, 5, value, weight=1e6, tol=1e-12
        )
    if not problem.targets:
        raise ValueError("Extraction matching needs a Twiss or R56 target")

    result = _solve(
        problem, initial, f"{request['start']} to {request['end']}", tol=1e-13
    )
    changes = {
        element.ps_id: element.k1 / k1 - 1 for element, k1 in initial.items() if k1
    }
    largest = max(changes, key=lambda name: abs(changes[name]), default=None)
    trim = (
        f"largest relative k1 change {changes[largest]:+.5%} on {largest}"
        if largest is not None
        else "all supply strengths started at zero"
    )
    LOG.info(
        "Matched %s to %s, met %d targets using %d supplies, %s",
        request["start"],
        request["end"],
        len(result.target_reports),
        len(supplies),
        trim,
    )
    return result
