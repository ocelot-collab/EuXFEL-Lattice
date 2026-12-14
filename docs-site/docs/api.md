# API

The public surface, by what you are trying to do. Each entry points at the page
that explains it properly.

## The lattice

```python
from euxfel import sequences

sequences.cathode_to_t5d       # flat list of OCELOT elements, cathode to T5D
sequences.CATHODE_TWISS0       # initial Twiss for every target
sequences.TARGET_NAMES         # ("I1D", "B1D", "B2D", "TLD", "T4D", "T5D")
```

The six targets share element objects; see [Layout](layout.md).

```python
from euxfel import all_machine_elements
all_machine_elements()            # every element exactly once, across all branches
```

A catalogue to address and write to, **not a beam path**: the joins between
branches are fictional, so tracking it returns nonsense. It is the default for
every `cell` argument below, because a setpoints file is machine-wide and no
single `cathode_to_*` is. Pass the one you mean when you intend to track.

## Machine setpoints

Full documentation in [Machine setpoints](setpoints.md).

```python
from euxfel.volts import MachineSetpoints, load_setpoints, save_setpoints

setpoints = MachineSetpoints.design()          # empty; the lattice keeps design values
setpoints = load_setpoints("optics.yaml", "scan.yaml")  # later files override earlier ones
setpoints = MachineSetpoints.from_sascha(path, cell)   # from a control-room file
setpoints = MachineSetpoints.from_lattice(cell)        # read back off a lattice
save_setpoints(lattice, "full.yaml")
save_setpoints(lattice, "changes.yaml", baseline="optics.yaml")
```

See [Saving a live lattice](setpoints.md#saving-a-live-lattice) for how to
replay the snapshot or stack the changes over the original baseline.

| Method | Does |
|---|---|
| `build(cell=None)` | Apply to a **copy**; returns a new sequence. Use this by default. |
| `apply_in_place(cell=None)` | Apply to the caller's elements. Process-global; only for s2e scripts. |
| `write_matching_section(beamline)` | Write the held `matching` setpoints too |
| `merged_with(other, cell=cell)` | Apply an overlay using the supply aliases in this cell |
| `resolve(cell=None)` | Every supply setpoint as a flat mapping |
| `to_yaml(path, by_element=True)` | Write named magnets and explicit units |
| `to_sascha(cell=None, path=None)` | Write control-room magnet settings |

`to_sascha` also takes `names=`/`between=`/`within=`/`changed=` to write only
part of a machine — see [Writing part of a
machine](setpoints.md#writing-part-of-a-machine).

```python
from euxfel import design_optics, set_design_optics

set_design_optics("BEAM_B2D.txt")   # what `changed` compares against
set_design_optics(None)             # back to what subsequences/*.py says
```

`build` and `apply_in_place` take `matching=True` to write the
[matched section](setpoints.md#the-matched-section) — held back by default when
the setpoints were swept in from a file rather than named by hand.

Access knobs through attributes such as `setpoints.bc2.r56` or `setpoints.l1.chirp`.
Set a named magnet with `setpoints["QD.388.B2"] = {"k1l": 0.084, "unit": "rad/m"}`.

### Finding elements

```python
from euxfel import Beamline

beamline = Beamline.from_cell(cell)    # deep-copies by default
group = beamline["QI.1.I1"]            # by power supply or by element id
group.read()                           # the current setpoint
group.write(-0.053)                    # set it, preserving design ratios
```

```python
beamline.select(changed=True)                    # differs from the design optics
beamline.select(within=(beamline[0], "MATCH.52.I1"))   # wholly inside a range
beamline.select(between=("A", "B"), names=["QI.1.I1"]) # criteria combine with AND
```

Direct `Group.write` refuses to change a magnet when a knob owns the geometry
(`owned_by`) or the magnet shares a supply (`split_from`). See
[reading is free, writing is guarded](setpoints.md#reading-is-free-writing-is-guarded).

A `Beamline` is a sequence of elements you can also address by name — the
name-to-element lookup OCELOT does not provide. Being a sequence, it goes
straight into `MagneticLattice` where a list would:

```python
len(beamline); beamline[0]; list(beamline)     # an ordinary sequence
MagneticLattice(beamline, start=..., stop=...) # no `.cell` needed
"QI.1.I1" in beamline                          # membership by name
beamline.cell                                  # a plain list, to concatenate
```

`build()` and `apply_in_place()` both return one, so the magnets stay reachable
by name after a file is applied. It also offers `resolve` (the explicit spelling
of the string subscript, and the one that takes `namespace=`), `position`,
`between`, `siblings`, `supply_of` and `design_kicks`.

Slicing gives a plain list rather than another `Beamline`: design ratios belong
to a whole power supply, and half a supply has none.

### Exceptions

| Raised when |  |
|---|---|
| `UnknownKeyError` | The name matches no element and no supply |
| `GangedMagnetError` | A magnet sharing a supply was *set* alone |
| `KnobOwnedError` | A chicane dipole was set without its knob, so no drift moved |
| `AmbiguousKeyError` | A name resolves two different ways |
| `ConflictError` | Two settings claim the same attribute |
| `ChicaneError` | A chicane cannot be configured as asked |
| `KickError` | The element has no generalised-kick representation |

## Tracking

See [Start to end simulations](s2e.md).

```python
from euxfel.section_track import SectionLattice
from euxfel.sections import A1, AH1, BC0    # ... and the rest

section_lat = SectionLattice(sequence=sections, tws0=tws0, data_dir=data_dir)
p_array = section_lat.track_sections(sections=sections, p_array=beam, config=config)
```

The `config` dict carries physics-process toggles only. Magnet and RF values
belong in `MachineSetpoints`.

## Optics and comparison

```python
from euxfel.optics import (
    print_optics_at_points,        # Twiss at the fixed match points, with Bmag
    print_surveyed_match_points,   # surveyed positions vs the component list
    bmag,                          # the mismatch parameter
)
from euxfel.plot import plot_cathode_to_target, compare_cathode_to_target
```

Note the name collision: `euxfel.optics` is this comparison module. The
setpoints class lives in `euxfel.volts`, which names the file format; the
lattice model it configures is `euxfel.beamline`, `euxfel.kicks` and
`euxfel.machine`.

## The component list

See [Conversion](conversion.md).

```python
from euxfel.complist import ComponentList
from euxfel.conversion import longlist_to_ocelot

ComponentList(path).longlist          # a polars DataFrame
longlist_to_ocelot(config, outdir)    # regenerate the subsequence modules
```

## Command line

```
euxfel convert                       regenerate subsequences from the component list
euxfel plot [TARGET...]              design optics, cathode to each dump
euxfel compare [TARGET...]           OCELOT optics vs the component list's own columns
euxfel subsequence --list            subsequence names per target
euxfel setpoints apply BASE [OVERLAY ...]        apply setpoints and show the resulting optics
euxfel setpoints dump                read the setpoints off the lattice as YAML
euxfel setpoints to-sascha BASE [OVERLAY ...]    export to the control-room format
euxfel setpoints diff A B            compare resolved magnet settings
euxfel version
```
