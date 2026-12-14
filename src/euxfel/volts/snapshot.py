"""Capture live Ocelot setpoints, either in full or as an absolute overlay."""

from __future__ import annotations

from math import copysign, isclose
from pathlib import Path

from ocelot.cpbd.elements import Cavity, TDCavity

from euxfel import machine
from euxfel.beamline import AmbiguousKeyError, Beamline
from euxfel.kicks import (
    design_kick,
    is_sascha_representable,
    kick_attribute,
    read_kick,
    write_kick,
)

from .config import MachineSetpoints, _beamline_for, _rf_supplies
from .elements import _UNITS, ConflictError, _strength_field
from .knobs import ChicaneKnob, RFModuleKnob, chicane_dipoles


def _same(a: float, b: float) -> bool:
    return isclose(a, b, rel_tol=1e-10, abs_tol=1e-12)


def _baseline(beam, baseline, design, matching, output):
    """Apply a sparse file to the original settings, never to the tuned values."""
    original = _beamline_for(beam if design is None else design)
    if not isinstance(baseline, MachineSetpoints):
        baseline = MachineSetpoints.from_yaml(baseline, cell=original, _exclude=output)
    if design is None:
        _restore_design(original, baseline)
    baseline.apply(original, matching=matching)
    return baseline, original


def _restore_design(beam, baseline):
    # The generated elements carry stamps even when the caller has changed
    # the module-level cells in place. Reset chicanes as complete assemblies.
    restored = set()
    for spec in machine.CHICANES.values():
        if all(s in beam.supplies for s in spec.supplies):
            dipoles, _ = chicane_dipoles(beam, spec)
            angle = abs(design_kick(dipoles[0]))
            ChicaneKnob(angle=angle).apply(beam, spec)
            restored.update(spec.supplies)

    active, _ = baseline._settings(beam)
    explicit = set(active)
    for name, _ in baseline.knobs.set_items():
        explicit.update(_rf_supplies(name))
    for e in beam:
        supply = beam.supply_of(e)
        if supply in restored:
            continue
        if hasattr(e, "design_rf"):
            e.v, e.phi = e.design_rf
        elif hasattr(e, "design_kick"):
            write_kick(e, design_kick(e))
        elif hasattr(e, "design_gradient"):
            setattr(e, kick_attribute(e)[0], e.design_gradient)
        elif isinstance(e, (Cavity, TDCavity)) or is_sascha_representable(e):
            # A complete snapshot can supply the reference even for a hand-
            # built lattice. A sparse one needs a separate untouched cell.
            if supply in explicit or f"id:{e.id}" in explicit:
                continue
            raise ValueError(
                f"No design value for {e.id!r}. Pass design= with the original cell "
                "when comparing a custom lattice to a sparse baseline."
            )


def _save_chicanes(beam, reference, result, wiring):
    handled = set()
    for name, spec in machine.CHICANES.items():
        if not any(s in beam.supplies for s in spec.supplies):
            continue
        originals, signs = chicane_dipoles(wiring, spec)
        dipoles = [beam[wiring.position(d)] for d in originals]
        angle = abs(float(dipoles[0].angle))
        handled.update(spec.supplies)
        if reference is not None and all(
            _same(d.angle, reference[beam.position(d)].angle) for d in dipoles
        ):
            continue
        if all(
            _same(d.angle, copysign(angle, sign)) for d, sign in zip(dipoles, signs)
        ):
            result.knobs.replace(name, ChicaneKnob(angle=angle))
        elif (
            len(spec.supplies) > 1
            and len({round(abs(d.angle), 9) for d in dipoles}) > 1
        ):
            # The laser heater may have three distinct supply settings.
            for supply in spec.supplies:
                result.elements[supply] = _supply_kick(beam.group(supply), wiring)
        else:
            raise ConflictError(f"The four dipole angles of {name} disagree.")
    return handled


def _supply_kick(group, wiring):
    # A hand-built MagneticLattice may carry no design stamps. Take the
    # ratios and the reference member (first +1) from the original cell.
    factors = wiring.group(group.key).factors
    kick = read_kick(group.elements[factors.index(1.0)])
    for e, factor in zip(group.elements, factors, strict=True):
        if not _same(read_kick(e), factor * kick):
            raise ConflictError(
                f"{e.id} violates the design ratios of {group.key}. "
                "Set the whole supply or use explicit id: entries for a simulation."
            )
    return kick


def _save_magnets(beam, reference, result, wiring):
    handled = _save_chicanes(beam, reference, result, wiring)
    for supply in beam.supplies:
        group = beam.group(supply)
        if supply in handled or not all(
            is_sascha_representable(e) for e in group.elements
        ):
            continue
        if reference is not None and all(
            _same(read_kick(e), read_kick(reference[beam.position(e)]))
            for e in group.elements
        ):
            continue
        result.elements[supply] = _supply_kick(group, wiring)

    for i, e in enumerate(beam):
        if beam.supply_of(e) or not is_sascha_representable(e):
            continue
        attr, integrated = kick_attribute(e)
        if reference is not None and _same(
            getattr(e, attr), getattr(reference[i], attr)
        ):
            continue
        try:
            beam.resolve(e.id, namespace="id")
        except AmbiguousKeyError:
            # The full multi-branch catalogue repeats some idle correctors.
            if reference is None and not getattr(e, attr):
                continue
            raise
        if integrated and not e.l:
            result.elements[e.id] = {attr: float(getattr(e, attr))}
        else:
            field = _strength_field(e)
            result.elements[e.id] = {field: read_kick(e), "unit": _UNITS[field]}


def _same_rf(a, b):
    return _same(a.v, b.v) and _same(a.phi, b.phi)


def _uniform(cavities):
    return all(_same_rf(c, cavities[0]) for c in cavities)


def _save_rf(beam, reference, base, result):
    """Use the highest-level knob that reproduces every cavity it controls."""
    changed = {
        e.id
        for i, e in enumerate(beam)
        if isinstance(e, (Cavity, TDCavity))
        and (reference is None or not _same_rf(e, reference[i]))
    }
    if not changed:
        return

    previous = dict(base.knobs.set_items()) if base is not None else {}

    def record(name, knob, cavities):
        if changed.isdisjoint(c.id for c in cavities):
            return
        if name in previous:
            for key, value in previous[name].model_dump(exclude_none=True).items():
                current = getattr(knob, key)
                if current is not None and _same(value, current):
                    setattr(knob, key, None)
        result.knobs.replace(name, knob)
        changed.difference_update(c.id for c in cavities)

    for name, spec in machine.TDS.items():
        if spec.supply in beam.supplies:
            cavities = beam.group(spec.supply).elements
            if _uniform(cavities):
                record(name, result.knobs.get(name).read(beam, spec), cavities)

    for name, spec in {**machine.LINACS, "i1": machine.INJECTOR}.items():
        modules = [m for m in machine.MODULES.values() if m.linac == name]
        groups = [
            beam.group(m.supply).elements for m in modules if m.supply in beam.supplies
        ]
        cavities = [c for group in groups for c in group]
        if changed.isdisjoint(c.id for c in cavities):
            continue
        # The injector has two independent voltages and phases. A linac
        # knob, in contrast, applies one pair to every cavity in the section.
        uniform = (
            all(_uniform(g) for g in groups) if name == "i1" else _uniform(cavities)
        )
        was_modular = any(machine.MODULE_PREFIX + m.name in previous for m in modules)
        if (
            len(groups) == len(modules)
            and uniform
            and not was_modular
            and all(g[0].v for g in groups)
        ):
            source = (base or result).knobs.get(name)
            knob = source.read(beam, spec)
            # Phase wrapping (e.g. +180 to -180 degrees) and a zero voltage
            # can lose the original phase. Prefer modules in these cases.
            voltages = knob.rf(spec)
            starts = groups if name == "i1" else [cavities]
            if all(
                _same(group[0].v, v / len(group)) and _same(group[0].phi, phi)
                for group, v, phi in zip(
                    starts, voltages[::2], voltages[1::2], strict=True
                )
            ):
                record(name, knob, cavities)
                continue
        for module in modules:
            if module.supply not in beam.supplies:
                continue
            group = beam.group(module.supply).elements
            if _uniform(group):
                record(
                    machine.MODULE_PREFIX + module.name,
                    RFModuleKnob().read(beam, module),
                    group,
                )

    for e in beam:
        if e.id in changed:
            beam.resolve(e.id, namespace="id")
            result.elements[f"id:{e.id}"] = {"v": float(e.v), "phi": float(e.phi)}


def capture(
    beam: Beamline, result: MachineSetpoints, *, baseline, design, matching, output=None
) -> Beamline:
    """Fill result and return the design wiring used to name supply members."""
    wiring = beam
    if design is not None:
        wiring = _beamline_for(design, copy_elements=False)
        if [(e.id, type(e), beam.supply_of(e)) for e in beam] != [
            (e.id, type(e), wiring.supply_of(e)) for e in wiring
        ]:
            raise ValueError(
                "The design and live lattice must describe the same sequence."
            )
        design = wiring
    base = reference = None
    if baseline is not None:
        base, reference = _baseline(beam, baseline, design, matching, output)
    _save_magnets(beam, reference, result, wiring)
    _save_rf(beam, reference, base, result)
    return wiring


def save_setpoints(
    lattice,
    path: str | Path | None = None,
    *,
    baseline=None,
    design=None,
    by_element: bool = True,
    matching: bool = False,
) -> str:
    """Write live VOLTS settings to a file and return the YAML text.

    Pass an Ocelot MagneticLattice, Beamline or element sequence. With a
    baseline file, list of files or MachineSetpoints, write only the absolute
    overrides needed by load_setpoints(baseline, path). For a hand-built
    lattice with a sparse baseline, supply its unmodified design cell.
    """
    beam = _beamline_for(lattice, copy_elements=False)
    result = MachineSetpoints()
    output = Path(path).resolve() if path is not None else None
    wiring = capture(
        beam, result, baseline=baseline, design=design, matching=matching, output=output
    )
    return result.to_yaml(path, by_element=by_element, cell=wiring)
