## How to Run the Conversion Now
Currently the OCELOT Python EuXFEL sequences are generated from the
"Component List", an Excel spreadsheet generated internally by the
group leader as the "single source of truth" for what actually is in
the tunnel.  These files can be found [here](https://xfel.desy.de/operation/component_list/).


Clone the repository and install the Python package.  Put the
component list you want to convert in `src/euxfel/longlists`, or use
one that is already there.  The converter will look for a file called
`conversion-config.yaml` to drive the entire conversion process.
Either use the existing one, make a new one, or make a symlink with
the name `conversion-config.yaml` that points to one of the
explicitly named (i.e. dated) yaml files. Look at one of the other conversion
yaml files for guidance on how to write your own for a given component list. 
Further details on the makeup of these conversion-config.yaml files is
follows [here](#conversion-configuration).

```bash
$ euxfel convert
```

This will run, and the output will automatically be written to
`src/euxfel/subsequences/`.

For dipoles bracketed by `BENDIN` and `BENDOUT`, the converter starts the
magnet at the entrance marker and sets its arc length to the difference
between the two markers’ `S` coordinates. It uses those same faces to
calculate the neighboring drift lengths. For a dipole without a complete
marker pair, it uses the magnet row’s `S` and `LENGTH`.


## Changing OCELOT Lattice Versions

If you want to use a different version of the lattice, then the
easiest way is to check out a different tagged release.
Always use the latest version for a given model type:

To use v0.2 (at the time of writing the latest version) of the July 2024 model:

```
$ git checkout 0.2.0+componentlist.20240704
```

To use v0.2 of the January 2026 model:

```
$ git checkout 0.2.0+componentlist.20260121
```

API changes should be separate from lattice versions and the two packages
should be functionally identical except for the lattice files.


## Conversion Configuration

The conversion should be as transparent as possible, and absolutely no
hand edits of the output Python modules should be necessary.  To this
end, the configuration is fully described in the file
conversion-config.yaml.  I'll try to explain some of the sections of
this config file here.

The filename is chosen as:

```
component_list: component_list_2026.01.21.xls
```

### Writer

Configure the writing of the output Python files with the `writer`
heading.  Currently the only setting is `writer_types_power_supplies`
with which you can configure which element types have their power
supply IDs written.

```
writer:
  write_types_power_supplies: ["Quadrupole", "XYQuadrupole", "Sextupole", "Octupole", "Cavity", "TDCavity", "RBend", "SBend"]
```

### Rows

Row based edits with `rows` header.  Subheaders include `skip` for
skipping certain elements altogether based on TYPE, CLASS, GROUP and
NAME1 from the component list.  `edit` provides for a crude update to
the component list row dictionary immediately prior to generating the
OCELOT component.  The below skips all of the listed `TYPE`, `CLASS`
and `GROUP`, as well as setting all "CAX", "CAY", "CBX" and "CBY"
lengths to zero (these are the aircoils, which in pairs are directly
on top of each other in the component list, yet with non-zero length,
which is not permitted).


```
rows:
  skip:
    TYPE: ["BENDMARK", "RF", "CTBI", "CUX"]
    CLASS: ["CRYO", "UNDPLACEH"]
    GROUP: ["CRYO",
            "VACUUM",
            "MOVER",
            "PHOTON",
            "DUMP"]
    NAME1: []

  edit:
    TYPE:
      CAX: { LENGTH: 0.0 }
      CAY: { LENGTH: 0.0 }
      CBX: { LENGTH: 0.0 }
      CBY: { LENGTH: 0.0 }
    CLASS: {}
    GROUP: {}
```

#### SASE3 alignment quadrupoles

Each of SA3 cells 24–27 contains two `QP` permanent-magnet quadrupoles
used only to align the UE90 helical undulator. During normal operation
these magnets are unavailable for beam-based alignment or optics control.

The dated configurations skip all eight magnets by name under
`rows.skip.NAME1`. The converter absorbs each 0.1 m length into the
adjacent drift, preserving the undulator positions and the powered `QA`
quadrupoles. Neither the `QP.*.SA3` magnets nor the `QP.CELL*.SA3` supply
IDs appear in the Ocelot lattice.

### Sections

With `sections` header the modules themselves are defined.  The basic
definition requires a name, for example I1D (which would then become
i1d.py), a sheet name from the Component List to use (not LONGLIST, in
order to ensure the correct extraction are powered for each path
through the machine), and two *marker* names from the Component List,
one for start and one for stop.

#### New Markers

For the effective inclusion of physics processes, it's necessary to
introduce additional markers.  For example, the OCELOT simulation
starts at 3.2m after the cathode, but there is no marker at this point
in the component list.  These can all be added with the `new_markers`
section.  For example, in I1:

```yaml
sections:
  I1:
    [...]
    new_markers:
      stop_astra: { s: 3.2 }
      start_ocelot: { s: 3.2 }
      lh_start: { reference: U74.49.I1, adjacent: before }
      lh_stop: { reference: U74.49.I1, adjacent: after }
      DUMP.CSR.START: { s: 38.789005 }
```

This introduces two markers at 3.2m and one at 38.789m (just befor the
I1D dump dipole).

⚠️ **Warning:**: It is up to the user to ensure that these inserted markers are not placed inside of
other elements!  There is no checking done on this and it may fail cryptically.

Additionaly, the laser heater undulator `U74.49.I1` is wrapped with
two markers, one immediately `before` and one immediately `after` in
order to attach the laser heater process correctly.

#### Additional Element Properties


In I1D it is necessary to introduce two additional element properties
which are missing in the component list.  Firstly, the TDS must be
rotated by 90 degrees, and the undulator must be closed.  This is done
with the `extras` section of the section definition:

```yaml
sections:
  I1:
    [...]
    extras:
      TDSA.52.I1:
        tilt: 1.570796327
      U74.49.I1:
        Kx: 1.294
        Ky: 0
```

#### Rematching at Conversion Time


Closing the laser heater undulator changes the injector focusing. The
section-level `matching` block uses Ocelot’s `MatchProblem` to fit the
horizontal and vertical beta and alpha at `MATCH.52.I1` and check its energy.
The five listed quadrupoles control four transverse conditions. Starting
from their longlist gradients and using the simplex solver in beamline order
reproduces the historical injector settings.

```yaml
sections:
  I1:
    [...]
    matching:
      marker: MATCH.52.I1
      quadrupoles:
        - Q.37.I1
        - Q.38.I1
        - QI.46.I1
        - QI.47.I1
        - QI.50.I1
```

The top-level `extraction_matching` block uses Ocelot’s `MatchProblem`.
It tracks the incoming Twiss parameters from the start of the configured
route, varies one strength per listed quadrupole supply, and writes the
matched strengths and propagated section optics into the generated modules.

On the T5D route, the fit closes horizontal and vertical dispersion and
their slopes at `ENSUB.2097.T1`, matches the four transverse Twiss parameters
at `MATCH.2197.SA2`, and preserves the sliced arc’s `R56` from
`STSUB.1997.TL` to `ENSUB.2097.T1`. On the TLD route, the fit matches both
planes at `VCST40T98Y.2085.TLD`. A column name in the YAML reads the target
from that marker’s longlist row. A number supplies the target directly.
The TLD dispersion targets use full-precision values from the MAD-8 Twiss
tape because the longlist rounds them to zero.

#### Inserting Additional Elements

On the extracted trajectories through `QK.2027.TL` and `QK.1982.TL`, the
converter fits a single `XYQuadrupole` to the exit geometry of the MAD-8
slice stack specified under `new_elements`. It keeps the magnetic length
and gradient fixed. The resulting entrance offsets and direction parameters
are effective survey fits. For example, on TLD the native quadrupole begins
0.4724 m downstream of the exit marker `MBZ.1980d.TLD`. The output lattice
contains the fitted native element and can be imported directly for tracking.

The `new_elements` block also accepts Ocelot's zero-length `SRot` and
`YRot` survey elements. Give the rotation angle in radians and specify
its position relative to a named element. Rotations at the same anchor
are applied in YAML order. On the SASE2 branch, the three rotations
before the entrance marker `MBZ.2030a.T1` of dipole `BZ.2030.T1`
and the one after `STSEC.2197.SA2` reproduce the
MAD-8 survey frame. Their particle transfer maps are the identity.

```yaml
new_elements:
  ROT.Y.SA2:
    type: YRot
    angle: -2.365095999996847e-06
    position: { reference: STSEC.2197.SA2, adjacent: after }
```
