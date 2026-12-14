# Using EuXFEL VOLTS in another project

VOLTS version 1 describes machine setpoints in YAML. The Python interface is
[`euxfel.volts`](src/euxfel/volts). Start with the [format guide](docs-site/docs/setpoints.md)
for the full schema and the [BC2 study](examples/volts/b2_scan.yaml) for a runnable stack.
The examples below assume the EuXFEL-Lattice repository root as the working directory.

## Install and build a beamline

Use Python 3.12 or newer. From the consuming project's environment, run
`python -m pip install -e /path/to/EuXFEL-Lattice`. For reproducibility, record
the repository commit and use the Ocelot revision pinned in
[`pyproject.toml`](pyproject.toml). The wheel includes the machine definition
and generated lattice. The example optics files live in this checkout, so
pass paths to your own files or to the checkout explicitly.

```python
from ocelot import MagneticLattice, twiss
from euxfel import sequences
from euxfel.volts import load_setpoints

sequence = sequences.cathode_to_t4d
baseline = "examples/volts/b2_scan.yaml"
settings = load_setpoints(baseline, cell=sequence)
beamline = settings.build(sequence)
assert abs(beamline["QD.388.B2"].read() - 0.084) < 1e-12
lattice = MagneticLattice(beamline)
optics = twiss(lattice, tws0=sequences.CATHODE_TWISS0)
```

Here `sequence` is the ordered list of Ocelot elements from the cathode to T4D.
The two calls use it for different purposes.

1. `load_setpoints(..., cell=sequence)` looks up magnets and shared supplies
   while merging files. Without `cell=`, it uses the full machine catalogue.
   The returned `MachineSetpoints` stores the settings only.
2. `settings.build(sequence)` chooses the beam path, copies its elements and
   applies the settings. It returns a `Beamline` ready for `MagneticLattice`.

- Choose a path containing all requested hardware. The available sequences are
  `cathode_to_i1d`, `cathode_to_b1d`, `cathode_to_b2d`, `cathode_to_tld`,
  `cathode_to_t4d` and `cathode_to_t5d`. For example, the nominal file sets
  L3, so use T4D or T5D to include it.
- Rebuild from the original sequence for each scan point.
  Bare `build()` returns a catalogue containing several branches.
  Use that catalogue for lookups and exports only.
- `apply(beamline)` mutates a prepared `Beamline`. For section tracking,
  `apply_in_place()` changes process-wide elements. Call it before constructing
  `euxfel.section_track.SectionLattice` in a dedicated tracking process.
  Keep physics switches in the tracker config. See the [S2E guide](docs-site/docs/s2e.md).
- For custom lattices, use the same sequence for both calls. Include complete
  supplies so VOLTS can check the strength ratios of all their magnets.

## Save a live Ocelot lattice

Continue with the lattice above or run [the standalone example](examples/volts/save_lattice.py).
`save_setpoints` accepts a `MagneticLattice`, a `Beamline` or an element sequence.

```python
from euxfel.volts import save_setpoints

beamline["QD.388.B2"].write(0.090)
save_setpoints(lattice, "full.yaml")
save_setpoints(lattice, "changes.yaml", baseline=baseline)

settings = load_setpoints(baseline, "changes.yaml", cell=sequence)
restored = settings.build(sequence)
```

Use the same original beam path when rebuilding. The file stores magnet and
RF settings. Geometry outside the chicane knobs, element order and tracking
processes come from the original lattice. Each change is an absolute setting,
including an explicit zero. Unchanged settings yield an empty mapping.

- `baseline` accepts a file, an ordered list of files or a `MachineSetpoints`.
  For custom cells with sparse baselines pass `design=original_cell`. Use
  `matching=True` if you applied the baseline's held injector settings.
- The default uses named magnets and units. Set `by_element=False` for supply
  keys. A split shared supply raises `ConflictError`. Unequal RF settings
  may require module knobs or `id:` cavity entries.
- Omit the output path to get YAML text. Use
  `MachineSetpoints.from_lattice(lattice, baseline=base)` for a Python overlay.
  Without a baseline this lower-level importer holds matched supplies and
  reports nonzero chicanes as R56. `save_setpoints` writes active settings
  and uses measured angles for direct replay.

## Write a baseline and layer changes

Each file can contain `version`, `lattice`, `name`, `description`, `extends`,
`knobs`, `elements`, `matching` and `resolved`. The lattice label records
provenance. Loading a file uses the installed lattice unless you pass a cell.

```yaml
version: 1
name: BC2 study
extends:
  - ../../s2e_scripts/setpoints/nominal_14gev.yaml
  - b2_quads.yaml
knobs:
  l1: {chirp: -9.3}
  bc2: {r56: -0.030}
```

Here the paths are relative to [the study file](examples/volts/b2_scan.yaml).
Parents load from left to right, then the current file applies last. Each
parent may extend a path or a list. Cycles and duplicate YAML keys are errors.

Use `load_setpoints(base, trim, scan)` or `MachineSetpoints.from_yaml(base, *overlays)`
to supply the order in Python. Use `base.merged_with(patch)` for objects.
The result is a single `MachineSetpoints`. A later file replaces the setting
for the same physical supply, even through a different magnet name.
RF parameters merge individually. A later chicane setting replaces all earlier
ways of setting that chicane, including its equivalent dipole or supply entry.
The final RF and TDS knobs must be complete before application.

| YAML knob under `knobs` | Inputs and conventions |
| --- | --- |
| `lh`, `bc0`, `bc1`, `bc2` | Choose one of `angle` in rad, `r56` in m or `rho` in m. Use a magnitude for angle or radius. Compressor R56 is normally negative. The knob updates the bends and shoulder drifts together. |
| `i1` | `E1` in GeV, `chirp` in 1/m, `curvature` in 1/m², `skewness` in 1/m³, optional `gun_energy` in GeV. Solves A1 and AH1 together. |
| `l1`, `l2`, `l3` | `sum_voltage` in GV gives the energy gain. `chirp` is in 1/m. |
| `modules` | Map `A1`, `AH1` or `A2` through `A25` to `{voltage: 0.5, phase: 10}` in GV and degrees. Use either a module or its parent section for the same cavities. |
| `i1_tds`, `b1_tds`, `b2_tds` | Total `voltage` in GV and `phase` in degrees. B2 shares the voltage across two structures. |

For a Python-only setup, create `MachineSetpoints.design()`, then assign
`settings.bc2.r56 = -0.030`, call `settings.l1.set(sum_voltage=0.57872, chirp=-9.1)`
or set `settings["QD.388.B2"] = {"k1l": 0.084, "unit": "rad/m"}`.
Use `settings.to_yaml("study.yaml")` to save a flattened configuration.

## Address magnets and shared supplies

```yaml
elements:
  QD.388.B2: {k1l: 0.084, unit: rad/m}
  QD.391.B2: {k1l: -172 mrad/m}
  SC.74I.I1: {k2l: -9.817523, unit: rad/m^2}
  BB.98.I1: {angle: -0.130, unit: rad}
```

Use the component ID as printed on the machine. Integrated fields are
`k1l = k1 × l` in rad/m, `k2l = k2 × l` in rad/m², `k3l = k3 × l` in rad/m³,
and `angle` in rad. Use ASCII `^2` and `^3` in YAML. A numeric field uses those
units by default. Write a separate `unit` or an inline value with units,
including the corresponding mrad form. Native `k1`, `k2`, `k3` are gradients.
A named chicane dipole takes a signed angle consistent with its design polarity.

```python
from euxfel import read_kick
from euxfel.volts import MachineSetpoints

settings = MachineSetpoints(elements={"QE.1578.L3": {"k1l": -0.2}})
catalogue = settings.build()
magnet = catalogue["QE.1578.L3"].elements[0]
group = catalogue.group(magnet.ps_id)
print(group.key, group.ids, group.factors)
print([read_kick(e) for e in group.elements])  # [0.2, -0.2, 0.2]
```

- The group reference is the signed design kick of largest magnitude.
  Each factor is the member's design kick divided by this reference.
  Naming a member divides its requested kick by its factor, then applies
  the resulting supply setting to all members. These ratios come from the
  generated optics. They are an inference about shared hardware.
- All-zero groups use equal factors. A zero-factor member in a partly powered
  group stays at zero and cannot determine the supply. Use a nonzero member
  or the supply name.
- Bare supply keys and scalar integrated values remain valid. Prefix `ps:`
  to force a supply lookup. Inconsistent aliases in one file raise
  `ConflictError`. Repeated IDs on alternate paths may require selecting
  the intended path or naming the supply.
- `id:` explicitly isolates one magnet for simulations. A split supply
  cannot be exported to a control-room file. An isolated bend bypasses
  chicane geometry adjustment. Avoid this form for machine optics.

## Read and write legacy files

`load_setpoints` accepts DESY `.txt` supply files anywhere in a stack.
`MachineSetpoints.from_sascha(path)` imports the same format directly.
The reader and writer convert bend signs. YAML uses Ocelot signs.
Imported settings before `MATCH.52.I1` go into `matching` and stay at the
lattice values by default. Pass `matching=True` to `build` to include them.
An explicit `elements` setting takes precedence. Exports include held values.

```bash
euxfel setpoints apply examples/volts/b2_scan.yaml --target T4D
euxfel setpoints apply special-optics-files/BC2_TDS.txt examples/volts/b2_quads.yaml --target B2D
euxfel setpoints dump --from-sascha special-optics-files/BC2_TDS.txt --by-element -o named.yaml
euxfel setpoints to-sascha named.yaml --like special-optics-files/BC2_TDS.txt -o restored.txt
euxfel setpoints diff special-optics-files/BC2_TDS.txt restored.txt
```

`to_yaml(by_element=True)` emits one reference magnet with explicit units per
active supply. Ambiguous names retain the supply key. The default preserves
the input spelling. `resolve()` gives a flat mapping of supply kicks.
For a snapshot check, assign `settings.resolved = settings.resolve()` before
saving. For legacy output use `to_sascha(changed=True)` for changed supplies,
or `keys=read_sascha(path)` for the original selection and order.
Legacy text contains magnet settings only. Keep the YAML to preserve RF and
high-level knob parameters.

## Maintaining the implementation

- [Machine catalogue](src/euxfel/euxfel-knobs.yaml) and [specs](src/euxfel/machine.py)
  define hardware. [Beamline](src/euxfel/beamline.py) and [kicks](src/euxfel/kicks.py)
  implement name lookup, design factors and native Ocelot conversions.
- [VOLTS](src/euxfel/volts) contains file layering, element units, knob physics
  and legacy import/export. Keep YAML concerns there.
- Regenerate lattice modules from the dated conversion configuration when
  hardware changes. See the [conversion guide](docs-site/docs/conversion.md).
- Run `python -m pytest -o addopts= -q tests/test_volts*.py tests/test_setpoints_cli.py`
  for VOLTS changes and `python -m pytest -o addopts= -q` for the full suite.
  The tests cover the requested R56, geometry, signed supply ratios, layering
  and byte-for-byte legacy exports without a full tracking job.
