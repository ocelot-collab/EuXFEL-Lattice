# Standard B2 optics

The three VOLTS files implement the ten quadrupole changes in N. Golubeva,
*Possible optics in B2 section*, 6 March 2025, slide 8. Each file uses the
magnet names and stores `k1l` in rad/m. Multiplying the printed K1 in m⁻²
by the magnetic length of 0.2367 m gives the integrated strength. All other
magnets retain their baseline settings. To reproduce slide 9, apply **one**
file to the design lattice with the TDS off.

```python
from euxfel.sequences import cathode_to_b2d
from euxfel.volts import load_setpoints

settings = load_setpoints("special-optics-files/B2_150m_standard.yaml")
beam = settings.build(cathode_to_b2d)
```

## Horizontal beta at the TDS

The calculation starts from `CATHODE_TWISS0` on `cathode_to_b2d`. The slide
doesn't specify the position within the two TDS structures. The entrance to
the second structure, `TDSB.430.B2` at s = 407.013506 m, reproduces the design
βₓ and the phase advances below.

| Optics | Ocelot βₓ (m) | Slide βₓ (m) | Difference (m) |
| --- | ---: | ---: | ---: |
| Design | 50.843 | 50.843 | 0.000 |
| [B2_100](B2_100m_standard.yaml) | 101.928 | 101.926 | +0.002 |
| [B2_150](B2_150m_standard.yaml) | 150.543 | 150.540 | +0.003 |
| [B2_200](B2_200m_standard.yaml) | 201.265 | 200.843 | +0.422 |

For **B2_200**, the slide's four sets of screen βₓ, Δμₓ and R₁₂ imply a TDS
βₓ of **201.24–201.31 m** via βₓ(TDS) = R₁₂² / (βₓ(screen) sin² Δμₓ).
This agrees with the calculation and suggests a typo in the printed TDS βₓ.
The YAML preserves all ten supplied strengths.

## Transport from the TDS to the screens

Each pair is **Ocelot / slide 9**. The calculated phase advance uses the
full difference in `mux` before conversion to degrees. R₁₂ comes directly
from the first-order transfer matrix between the TDS entrance and the screen.

| Optics | Screen | βₓ at screen (m) | Δμₓ (°) | R₁₂ (m) |
| --- | --- | ---: | ---: | ---: |
| Design | OTRB.450 | 17.0685 / 17.069 | 71.559 / 71.64 | 27.946 / 27.96 |
| Design | OTRB.454 | 16.9621 / 16.962 | 88.260 / 88.56 | 29.353 / 29.36 |
| Design | OTRB.457 | 17.0690 / 17.069 | 98.556 / 98.64 | 29.131 / 29.12 |
| Design | OTRB.461 | 17.2201 / 17.220 | 115.128 / 115.20 | 26.789 / 26.66 |
| B2_100 | OTRB.450 | 17.0681 / 17.069 | 49.140 / 49.32 | 31.546 / 31.63 |
| B2_100 | OTRB.454 | 16.9614 / 16.962 | 65.842 / 65.88 | 37.938 / 37.95 |
| B2_100 | OTRB.457 | 17.0683 / 17.069 | 76.138 / 76.32 | 40.495 / 40.53 |
| B2_100 | OTRB.461 | 17.2194 / 17.220 | 92.711 / 92.88 | 41.847 / 41.84 |
| B2_150 | OTRB.450 | 17.0686 / 17.069 | 44.439 / 44.28 | 35.491 / 35.39 |
| B2_150 | OTRB.454 | 16.9617 / 16.962 | 61.141 / 61.20 | 44.256 / 44.28 |
| B2_150 | OTRB.457 | 17.0684 / 17.069 | 71.437 / 71.28 | 48.053 / 48.01 |
| B2_150 | OTRB.461 | 17.2193 / 17.220 | 88.010 / 87.84 | 50.883 / 50.88 |
| B2_200 | OTRB.450 | 17.0685 / 17.069 | 42.501 / 42.48 | 39.598 / 39.58 |
| B2_200 | OTRB.454 | 16.9616 / 16.962 | 59.202 / 59.40 | 50.188 / 50.29 |
| B2_200 | OTRB.457 | 17.0684 / 17.069 | 69.498 / 69.48 | 54.899 / 54.90 |
| B2_200 | OTRB.461 | 17.2192 / 17.220 | 86.072 / 86.04 | 58.731 / 58.73 |

**All 16 phase advances match the slide** when the phase at each endpoint
is measured from `STSEC.385.B2` and rounded to 0.001 turn before subtraction.
For example, B2_200 at OTRB.454 gives (0.504 − 0.339) × 360° = 59.40°.
Using unrounded phases gives 59.202°. This rounding convention is inferred
from the data.

For the three overlays, the largest absolute differences from the slide are
0.0009 m in screen βₓ, 0.198° in full-precision phase advance and 0.102 m in
matrix R₁₂. Using the printed phases with the calculated betas in
R₁₂ = √(βₓ(TDS) βₓ(screen)) sin Δμₓ reproduces all 12 values within 0.01 m.
The design row for OTRB.461 has a separate discrepancy. Its printed betas
and phase give 26.773 m, while the slide lists 26.66 m.

Run `python -m pytest -o addopts= -q tests/test_volts_b2_standard.py` from the
repository root to check all 30 gradients, both phase calculations, the
betas and the transfer matrices.
