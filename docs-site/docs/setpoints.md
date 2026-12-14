# Machine setpoints

A VOLTS YAML file combines magnet strengths and high-level settings such as
chicane R56 and RF chirp. Load one file or [stack several](#layering) into a
single `MachineSetpoints` object. You can apply it to a beamline, read settings
back from the lattice and exchange magnet settings with the control room.

## Quick start

```python
from euxfel import sequences
from euxfel.volts import MachineSetpoints

setpoints = MachineSetpoints.design()
setpoints.bc2.r56 = -0.0432          # metres, with automatic drift adjustment
setpoints.l1.sum_voltage = 0.57872   # GV
setpoints.l1.chirp = -9.1
setpoints["QD.388.B2"] = {"k1l": 0.084, "unit": "rad/m"}

beamline = setpoints.build(sequences.cathode_to_t4d)
```

`build` applies the settings to a private copy. Pass the cathode-to-dump
sequence you intend to track. Calling `build()` without a sequence returns a
catalogue spanning all branches, useful for looking up supplies and exporting
settings.

## Saving a live lattice

Use `save_setpoints` after tuning an Ocelot `MagneticLattice`, a `Beamline`
or a sequence of elements. Here a quadrupole is adjusted after loading one
of the standard B2 optics.

```python
from ocelot import MagneticLattice
from euxfel.sequences import cathode_to_b2d
from euxfel.volts import load_setpoints, save_setpoints

base = "special-optics-files/B2_150m_standard.yaml"
beam = load_setpoints(base).build(cathode_to_b2d)
lattice = MagneticLattice(beam)
quad = beam["QD.388.B2"].elements[0]
quad.k1 = 0.084 / quad.l

save_setpoints(lattice, "full.yaml")
save_setpoints(lattice, "changes.yaml", baseline=base)

full = load_setpoints("full.yaml").build(cathode_to_b2d)
stack = load_setpoints(base, "changes.yaml", cell=cathode_to_b2d)
restored = stack.build(cathode_to_b2d)
```

Both paths restore the same magnet and RF settings. The full file captures
all supported settings on the path, including the matched injector magnets.
The overlay contains just the new absolute value of the quadrupole.

```yaml
elements:
  QD.388.B2: {k1l: 0.084, unit: rad/m}
```

Run `python examples/volts/save_lattice.py` from the repository root for a
complete example. It writes `b2_full.yaml` and `b2_changes.yaml` in the
working directory and verifies both ways of restoring the quadrupole.

### Choosing a baseline

- Pass a path, an ordered list of paths or a `MachineSetpoints` object.
  `extends` and legacy supply files work as in [layering](#layering).
  Reload the same baseline followed by the overlay. An empty overlay is
  written as `{}`. Saving compares numbers with relative tolerance 1e-10
  and absolute tolerance 1e-12, so conversion noise stays out of the file.
- For a sparse baseline, omitted settings come from the generated design.
  For hand-built lattices, pass `design=original_cell` with the untouched
  sequence so the exporter can check shared supply ratios. Use
  `matching=True` if the baseline was applied with that flag.
- Omit the output path to get the YAML as a string. Pass `by_element=False`
  for supply keys. Use `MachineSetpoints.from_lattice(lattice, baseline=base)`
  to work with a Python overlay before writing it.

### What a snapshot preserves

Reload on the same lattice. VOLTS records integrated magnet strengths, chicane
angles, RF voltages and phases, including TDS settings. The original sequence
supplies element types, order, lengths and alignment. The chicane knobs
recompute their own geometry, including pole faces. This can cause small
differences from rounded design values. Tracking processes and particle
data stay outside the file.

The exporter checks each shared supply's signed design ratios. A conflicting
member raises `ConflictError`. A symmetric compressor is recorded by angle,
including a zero angle. An asymmetric laser heater retains its separate
supply values. A section knob is used when it reproduces the cavity settings.
Otherwise the exporter uses module knobs or individual `id:` cavity settings.
For example, the design L1 cavities have four different voltages. A later
individual cavity adjustment can replace part of an inherited RF knob while
preserving all the other cavity settings.

For bulk imports, `MachineSetpoints.from_lattice(lattice)` without a baseline
keeps the [matched section](#the-matched-section) under `matching` and reports
nonzero chicanes as R56. For a full file that replays directly with the
default `build`, use `save_setpoints`.

## The file format

This example adds a second quadrupole, a sextupole and a BC0 bend to the
quick start. Save it as `baseline.yaml` for the [layering examples](#layering).

```yaml
version: 1
lattice: component_list_2026.01.21
name: BC2 study

knobs:
  bc2: {r56: -0.0432}
  l1: {sum_voltage: 0.57872, chirp: -9.1}

elements:
  QD.388.B2: {k1l: 0.084, unit: rad/m}
  QD.391.B2: {k1l: -0.172 rad/m}
  SC.74I.I1: {k2l: -9.817523, unit: rad/m^2}
  BB.98.I1: {angle: -130 mrad}
```

Load it with `MachineSetpoints.from_yaml("baseline.yaml")` or
`euxfel.volts.load_setpoints("baseline.yaml")`. The `lattice` field identifies
the source component list. See [version drift](#version-drift) for checking
the values against a different lattice.

### Integrated strengths and units

| Magnet | Field | Quantity | Default unit | Milliradian unit |
|---|---|---|---|---|
| Quadrupole | `k1l` | `k1 × l` | `rad/m` | `mrad/m` |
| Sextupole | `k2l` | `k2 × l` | `rad/m^2` | `mrad/m^2` |
| Octupole | `k3l` | `k3 × l` | `rad/m^3` | `mrad/m^3` |
| Dipole | `angle` | Bend angle | `rad` | `mrad` |

A numeric field such as `{k1l: 0.084}` uses the default unit. For explicit
units use either `{k1l: 0.084, unit: rad/m}` or `{k1l: 84 mrad/m}`. Both give
the same integrated strength. A bare number remains valid and uses the
magnet's default quantity and unit.

VOLTS divides each integrated multipole strength by the magnet length in
metres to obtain the OCELOT coefficient. You can still supply native OCELOT
attributes, for example `{k1: 0.355}` for a quadrupole gradient in m⁻².
Attribute names are checked against the element's constructor.

## Addressing magnets and power supplies

An element's `ps_id` identifies its power supply. `QD.388.B2` and `QD.391.B2`
use separate supplies, `QD.2.B2` and `QD.3.B2`. You can use either name in
`elements`. Prefix a supply name with `ps:` to force a supply lookup. For
example, these entries use the older style of supply settings in YAML.

```yaml
elements:
  ps:QD.2.B2: 0.084
  QD.3.B2: -0.172
```

### Design ratios are preserved

Naming a magnet sets its requested signed kick and adjusts the other magnets
on its supply. A supply setting gives the reference kick directly. The signed
design kick with the largest absolute value serves as the reference. Each
magnet's factor is its design kick divided by that reference.

For example, the middle quadrupole on `QE.1.L3` has the opposite polarity
to the other two. You can inspect the factors and resulting kicks in Python.

```python
from euxfel import read_kick
from euxfel.volts import MachineSetpoints

settings = MachineSetpoints(elements={"QE.1578.L3": {"k1l": -0.2}})
beamline = settings.build()
group = beamline.group("QE.1.L3")
group.ids      # ('QE.1542.L3', 'QE.1578.L3', 'QE.1615.L3')
group.factors  # (1.0, -1.0, 1.0)
[round(read_kick(e), 6) for e in group.elements]  # [0.2, -0.2, 0.2]
```

The same rule preserves unequal magnitudes, as on `QF.4.T5`. VOLTS uses the
design kicks recorded when the generated modules were imported. Setting the
supply to zero and back leaves the ratios intact. When every design kick on a
supply is zero, the factors default to one. If only some are zero, those
magnets have a zero factor and remain at zero.

Within one file, multiple names for the same supply must imply the same
reference kick. Inconsistent values raise `ConflictError`. A later file can
[override the supply](#layering) using any of its magnet names.

### Reading is free, writing is guarded

A direct lookup on a `Beamline` returns the group for the name you used.

```python
group = beamline["BB.96.I1"]
group.read()          # signed angle of this magnet
group.split_from      # 'BB.1.I1'
group.owned_by        # 'bc0'
```

`Group.write` refuses to write one member of a shared supply. To apply a
reference kick directly, use the whole group, for example
`beamline.group("QE.1.L3").write(0.2)`.

#### A knob owns the geometry

Use `MachineSetpoints` for chicane bends. A named magnet takes its **signed**
angle. The chicane knob and its supply take the **magnitude**. For BC0,
`BB.98.I1: {angle: -0.13}`, `BB.1.I1: 0.13` and `knobs: {bc0: {angle: 0.13}}`
are alternative ways to request the same geometry. VOLTS adjusts the dipole
arc lengths and shoulder drifts to keep the chicane closed. Direct
`Group.write` on a chicane supply raises `KnobOwnedError`.

#### Single-magnet simulations

Use the explicit `id:` prefix only to simulate an independent magnet change,
such as a gradient error. This example leaves its neighbour `QI.78.I1` on
`QI.18.I1` unchanged.

```yaml
elements:
  id:QI.73.I1: {k1l: -0.20, unit: rad/m}
```

Splitting a shared supply cannot be represented in a control-room file.
`to_sascha` rejects such a split. An explicit `id:` change to a chicane
dipole also bypasses the geometry adjustment. A separate `id:` change to a
quadrupole applies after the supply setting, independent of YAML key order.
A later layer setting that supply removes the earlier split.

## The matched section

During conversion the injector quadrupoles upstream of `MATCH.52.I1` are
matched to restore the optics at the marker with the laser-heater undulator
closed. The control-room values can differ from this solution, as in
`special-optics-files/BC2_TDS.txt` below.

| Supply | Design `k1·l` (rad/m) | File `k1·l` (rad/m) | File / design |
| --- | --- | --- | --- |
| `Q.A1.1.I1` | −0.311228 | −0.309370 | 0.994 |
| `Q.AH1.1.I1` | 0.307795 | 0.310489 | 1.009 |
| `QI.1.I1` | 0.049480 | −0.053430 | −1.080 |
| `QI.2.I1` | 0.052618 | 0.164670 | 3.130 |
| `QI.3.I1` | −0.165364 | −0.205530 | 1.243 |

### Applying imported settings

Bulk imports with `from_sascha` or `from_lattice` without a baseline place
upstream magnet supplies in `matching`. By default, building a beamline leaves
those supplies unchanged and warns about the held settings. Use
`matching=True` to apply them too. [Live snapshots](#saving-a-live-lattice)
write the upstream strengths as active settings.

```python
from euxfel import sequences
from euxfel.volts import MachineSetpoints

cell = sequences.cathode_to_b2d
setpoints = MachineSetpoints.from_sascha("special-optics-files/BC2_TDS.txt", cell)
beamline = setpoints.build(cell)
with_injector = setpoints.build(cell, matching=True)
```

You can also call `setpoints.write_matching_section(beamline)` to write the
held supplies separately. Explicit entries in `elements` take priority over
`matching` when building a beamline. `resolve` and `to_sascha` include held
values so the original settings can be exported.

The marker comes from `euxfel-knobs.yaml`. A sequence without this marker
has no matched section. The laser heater sits upstream of the marker, so its
imported settings are also held. `Group.matched_by` identifies the section
for any supply.

## Knobs

The knob definitions in `euxfel-knobs.yaml` map the following controls to
hardware. Unknown knobs or parameter names cause an error.

| Knob | Parameters | Hardware |
|---|---|---|
| `i1` | `E1`, `chirp`, `curvature`, `skewness` | A1 (1.3 GHz) + AH1 (3.9 GHz), solved together |
| `bc0`, `bc1`, `bc2` | exactly one of `r56`, `angle`, `rho` | The four-dipole bunch compressors |
| `lh` | exactly one of `r56`, `angle`, `rho` | The laser heater chicane, with the LH undulator in its middle |
| `l1`, `l2`, `l3` | `sum_voltage`, `chirp` | A2 / A3–A5 / A6–A25 |
| `i1_tds`, `b1_tds`, `b2_tds` | `voltage`, `phase` | Transverse deflecting structures, including both B2 structures on `b2_tds` |
| `modules["A7"]` | `voltage`, `phase` | One RF module |

Chicane `r56` and `rho` are in metres, and `angle` is in radians. Assigning
one chicane parameter clears the others. `report(beamline, spec)` gives all
three at once. RF and TDS voltages use GV and phases use degrees. The
injector takes `E1` and optional `gun_energy` in GeV.

Use `set` to assign several parameters in one call.

```python
setpoints.b2_tds.set(voltage=0.005, phase=90.0)
setpoints.i1.set(E1=0.130, chirp=-8.92, curvature=180.5, skewness=20332)
```

`set` returns the knob. Passing more than one of `r56`, `angle` and `rho`
in one call raises an error.

An R56 is solved numerically against the real transfer matrix, seeded from the
small-angle closed form, and reaches the requested value to ~1e-12 m. The drifts
between the dipoles rescale to hold the projected geometry fixed — the magnets
are bolted to the floor, so bending harder lengthens the *path* between them by
`1/cos(angle)` while leaving their separation alone. Only `Drift` elements
absorb the change. A BPM between the dipoles has a fixed physical length.

The RF knobs wrap OCELOT's `beam2rf`/`rf2beam` and their linac wrappers, which
are exact inverses, so a chirp survives a round trip to machine precision.

### Setting a single RF module

`l3` drives all twenty modules of L3 together, which is usually what you want.
For a study of one module, set its voltage and phase directly.

```python
from euxfel.volts.knobs import RFModuleKnob
setpoints.modules["A7"] = RFModuleKnob(voltage=0.5, phase=10.0)
```

The module voltage is divided equally across its cavities. Available modules
are `A1`, `AH1` and `A2` through `A25`. Assigning a module together with its
linac or injector in the same file raises `ConflictError`. A later file can
replace one module of a section by specifying its voltage and phase. All
other cavities keep the inherited settings.

### Multi-supply chicanes

The laser heater uses three supplies. `BL.1.I1` drives two magnets, while
`BL.3.I1` and `BL.4.I1` each drive one. The `lh` knob uses their signed
design kicks to recover the polarity pattern `[−, +, +, −]`.

In the shipped control-room files, `BL.3.I1` runs about 1.75 % weaker than
the other two supplies. When applying unequal magnitudes, VOLTS warns and
sets each supply individually to preserve that asymmetry. Setting `lh`
directly gives a symmetric chicane. A later layer that names a single laser
heater dipole replaces all three inherited supply values with the corresponding
symmetric chicane, including for export.

### What the linac parameters mean

`sum_voltage` gives the **energy gain** in GV. Setting
`l1.sum_voltage = 0.57872` adds 0.57872 GeV to the 0.13 GeV entering L1, giving
0.70872 GeV out. The knob solves for the cavity voltage and phase needed to
reach this gain at the requested chirp.

`chirp` is `−k·v·sin(φ) / E₁` in **1/m**, where `k = 2πf/c ≈ 27.246 1/m` and E₁
is that section's final energy. A chirp of −9.1 m⁻¹ corresponds to a relative
energy change of about −0.9 % over 1 mm. The initial energies for L1, L2 and
L3 are defined in `euxfel-knobs.yaml`.

## The control-room (Sascha) format

Legacy files in `special-optics-files/*.txt` store one `NAME VALUE` pair per
line with six decimal places and no trailing newline. Names are power supply
IDs. Values use the [default integrated units](#integrated-strengths-and-units).
VOLTS reverses the sign of bend angles on import and export. Multipole
strengths keep their signs.

```bash
euxfel setpoints dump --from-sascha special-optics-files/BC2_TDS.txt -o imported.yaml
euxfel setpoints to-sascha imported.yaml --like special-optics-files/BC2_TDS.txt -o restored.txt
```

`dump --from-sascha` preserves the imported supply settings, including the
held injector values and the laser heater asymmetry. `--like` restores the
original key set and order. The shipped control-room files round trip byte
for byte this way.

Chicane supply settings adjust the geometry through their knobs. Changing an
unrelated bend, such as a dogleg or dump magnet, produces a warning because
the downstream survey moves without drift compensation.

### Writing part of a machine

Each line in a Sascha file sets a whole supply. You can limit the export to
changed supplies, a range, or a list of names.

```python
setpoints.to_sascha(cell, path="changed.txt", changed=True)
setpoints.to_sascha(cell, path="injector.txt", within=(cell[0], "MATCH.52.I1"))
setpoints.to_sascha(cell, path="two.txt", names=["QI.1.I1", "BB.96.I1"])
```

```bash
euxfel setpoints to-sascha baseline.yaml --changed
euxfel setpoints to-sascha baseline.yaml --within ocelot_start MATCH.52.I1
```

The criteria combine with **and**, and the same question can be asked of a
beamline directly with [`select`](api.md#finding-elements). `keys=` is the other
way to narrow — *exactly these, in this order*, which is what makes a round trip
byte identical — and cannot be combined with a selection.

#### Two ranges, because a supply is not a magnet

A range may include only some of the magnets on a shared supply. Choose how
to handle those supplies when exporting.

| | Selects | Warns about |
|---|---|---|
| `between=(a, b)` | supplies with **any** magnet in the range, included whole | the ones reaching past it, and how far |
| `within=(a, b)` | supplies with **every** magnet in the range | the ones it dropped for reaching past |

`names=` includes the whole supply of each named magnet and warns about
additional magnets. Explicitly naming a cavity or TDS raises an error because
Sascha cannot store these settings. Range selections skip them.

!!! warning "Use a beam path for ranges"
    `all_machine_elements()` combines branches and can place magnets on a
    shared supply far apart. Use the relevant `cathode_to_*` path for ranges.

#### What "changed" compares against

By default, changes are measured against the design kicks from
`subsequences/*.py`. Use `set_design_optics` to change this process-wide
baseline, preserving the original design ratios.

```python
from euxfel import set_design_optics

previous = set_design_optics("special-optics-files/BEAM_B2D.txt")
try:
    setpoints.to_sascha(path="diff.txt", changed=True)
finally:
    set_design_optics(previous)
```

The baseline can be a Sascha or YAML file, a `MachineSetpoints` object, a
`Beamline`, a mapping, or `None` to restore generated values. Unspecified
supplies keep their generated references. Chicane supplies set to zero also
keep their references so their polarity remains defined.

`beamline.select(changed=True)` compares numerical values with a tolerance.
`to_sascha(changed=True)` also excludes changes that disappear when rounded
to six decimal places.

## Start-to-end tracking

The `s2e_scripts/*_volts.py` scripts use `euxfel.section_track.SectionLattice`.
Apply the settings **before** constructing it so each section calculates its
initial Twiss parameters with the requested magnet and RF values.

```python
from euxfel.section_track import SectionLattice
from euxfel.volts import load_setpoints

setpoints = load_setpoints("s2e_scripts/setpoints/nominal_14gev.yaml")
setpoints.i1.gun_energy = p_array_init.E
setpoints.apply_in_place()
section_lat = SectionLattice(sequence=all_sections, tws0=tws0, data_dir=data_dir)
```

`apply_in_place` changes the shared module-level cells for the whole Python
process. Use `build(cell)` for independent scans, plots and exports.

The VOLTS `SectionLattice` rejects `rho`, `v` and `phi` in tracking configuration
dictionaries. Set compressor and RF knobs in VOLTS and keep physics processes
in the tracking configuration. Legacy scripts using
`ocelot.utils.section_track.SectionLattice` still accept those dictionary
keys. Their updated compressor radii differ from the earlier BKR angles in
`nominal_14gev.yaml`.

## Layering

Load a baseline followed by any number of changes, in order. Later files
override the settings they name. Both loaders accept a mix of VOLTS YAML
and legacy `.txt` files.

```python
from euxfel.volts import MachineSetpoints, load_setpoints

base = "special-optics-files/BC2_TDS.txt"
overlays = ["baseline.yaml", "scan.yaml"]
settings = MachineSetpoints.from_yaml(base, *overlays)
settings = load_setpoints(base, *overlays)  # equivalent
```

For example, the following `scan.yaml` changes the L1 chirp while retaining
the sum voltage from `baseline.yaml`. It replaces the BC2 R56 setting with an
angle, and updates the same supply as `QD.2.B2` in the legacy file.

```yaml
knobs:
  l1: {chirp: -9.3}
  bc2: {angle: 0.041}
elements:
  QD.388.B2: {k1l: 0.090, unit: rad/m}
```

To record the order in YAML, `extends` accepts a single path such as
`extends: baseline.yaml` or an ordered list. The following file combines
the same three inputs when saved alongside `baseline.yaml` and `scan.yaml`
at the repository root.

```yaml
extends:
  - special-optics-files/BC2_TDS.txt
  - baseline.yaml
  - scan.yaml
```

Each parent can extend other files. Paths are relative to the file declaring
them. Parents load from left to right, then the current file applies last.
Circular references are rejected.

- RF, injector, TDS and individual module knobs merge parameter by parameter.
  The final settings must provide all required parameters.
- Each chicane takes one of `angle`, `rho` or `r56`. A later chicane setting
  replaces the earlier one, including an equivalent magnet or supply entry.
- A later integrated magnet strength replaces the earlier setting for that
  supply, even when the files use different member names or a `ps:` prefix.

## Version drift

Store a snapshot with `setpoints.resolved = setpoints.resolve()` before
calling `to_yaml`. Applying the file warns if the resulting supply values
differ from the snapshot, for example after a lattice change.

## Command line

To convert an existing file to named magnets with explicit units, run
`euxfel setpoints dump --from-sascha special-optics-files/BC2_TDS.txt --by-element -o named.yaml`.
The equivalent Python call is `settings.to_yaml("named.yaml", by_element=True)`.
One reference magnet represents each active supply. Ambiguous names retain
an explicit supply key. Held `matching` entries keep their supply names.
Omit `--by-element` to preserve the original supply names throughout.

```bash
euxfel setpoints apply baseline.yaml scan.yaml --target B2D
euxfel setpoints apply special-optics-files/BC2_TDS.txt baseline.yaml scan.yaml --target B2D --matching
euxfel setpoints dump --from-sascha special-optics-files/BC2_TDS.txt -o imported.yaml
euxfel setpoints to-sascha imported.yaml baseline.yaml scan.yaml --changed -o changed.txt
euxfel setpoints diff special-optics-files/BC2_TDS.txt special-optics-files/BEAM_B2D.txt
```

`apply` and `to-sascha` take one or more files in the same order as
`load_setpoints`. For optics, select a beam path that contains all referenced
elements. For export, `--target full` covers the entire machine across its
branches.
