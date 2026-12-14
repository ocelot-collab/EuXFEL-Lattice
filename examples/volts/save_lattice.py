"""Save an Ocelot lattice and a one-quadrupole overlay in the current directory."""

from pathlib import Path

from ocelot import MagneticLattice

from euxfel.sequences import cathode_to_b2d
from euxfel.volts import load_setpoints, save_setpoints


def main():
    baseline = (
        Path(__file__).resolve().parents[2]
        / "special-optics-files/B2_150m_standard.yaml"
    )
    beam = load_setpoints(baseline).build(cathode_to_b2d)
    lattice = MagneticLattice(beam)
    quad = next(e for e in lattice.sequence if e.id == "QD.388.B2")
    quad.k1 = 0.084 / quad.l

    save_setpoints(lattice, "b2_full.yaml")
    print(save_setpoints(lattice, "b2_changes.yaml", baseline=baseline))

    full = load_setpoints("b2_full.yaml").build(cathode_to_b2d)
    stacked = load_setpoints(baseline, "b2_changes.yaml", cell=cathode_to_b2d).build(
        cathode_to_b2d
    )
    for restored in (full, stacked):
        assert abs(restored[quad.id].read() - 0.084) < 1e-12


if __name__ == "__main__":
    main()
