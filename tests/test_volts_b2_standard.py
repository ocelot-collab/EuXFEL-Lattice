"""B2 optics from N. Golubeva, 6 March 2025, slides 8 and 9."""

from math import degrees, sin, sqrt, tau
from pathlib import Path

import pytest
from ocelot import MagneticLattice, twiss

from euxfel.sequences import CATHODE_TWISS0, cathode_to_b2d
from euxfel.volts import MachineSetpoints, load_setpoints

OPTICS = Path(__file__).parents[1] / "special-optics-files"
MAGNETS = (415, 417, 418, 425, 427, 431, 434, 437, 440, 444)
SCREENS = (450, 454, 457, 461)

# Slide 8 gives K1 in m^-2. Each row lists QD.6.B2 through QD.15.B2 in order.
# fmt: off
GRADIENTS = {
    100: (0.072491, -1.473963, 0.971096, -1.473801, 0.989710,
          0.672911, -1.232668, 0.400715,  0.000000, -1.094613),
    150: (0.032803, -1.499939, 0.881217, -1.496292, 1.036208,
          0.695434, -1.351769, 0.490456, -0.123062, -1.200821),
    200: (0.013176, -1.463509, 0.769662, -1.496328, 1.045357,
          0.749059, -1.331536, 0.289347,  0.000000, -1.297772),
}
# fmt: on


@pytest.mark.parametrize("target", GRADIENTS)
def test_standard_b2_gradients(target):
    settings = load_setpoints(OPTICS / f"B2_{target}m_standard.yaml")
    names = [f"QD.{number}.B2" for number in MAGNETS]
    assert set(settings.elements) == set(names)
    assert not settings.knobs.set_items()
    beam = settings.build(cathode_to_b2d)
    for supply, (name, gradient) in enumerate(zip(names, GRADIENTS[target]), start=6):
        group = beam.group(f"QD.{supply}.B2")
        assert group.ids == (name,)
        assert group.elements[0].k1 == pytest.approx(gradient, abs=1e-12)


# Check the unrounded calculation and the phase advances printed on slide 9.
# See special-optics-files/B2_standard.md for the two phase conventions.
@pytest.mark.parametrize(
    "target, beta_tds, phases, slide_phases, r12",
    [
        (
            None,
            50.843,
            [71.559, 88.260, 98.556, 115.128],
            [71.64, 88.56, 98.64, 115.20],
            [27.946, 29.353, 29.131, 26.789],
        ),
        (
            100,
            101.928,
            [49.140, 65.842, 76.138, 92.711],
            [49.32, 65.88, 76.32, 92.88],
            [31.546, 37.938, 40.495, 41.847],
        ),
        (
            150,
            150.543,
            [44.439, 61.141, 71.437, 88.010],
            [44.28, 61.20, 71.28, 87.84],
            [35.491, 44.256, 48.053, 50.883],
        ),
        (
            200,
            201.265,
            [42.501, 59.202, 69.498, 86.072],
            [42.48, 59.40, 69.48, 86.04],
            [39.598, 50.188, 54.899, 58.731],
        ),
    ],
)
def test_standard_b2_transport(target, beta_tds, phases, slide_phases, r12):
    settings = (
        MachineSetpoints.design()
        if target is None
        else load_setpoints(OPTICS / f"B2_{target}m_standard.yaml")
    )
    beam = settings.build(cathode_to_b2d)
    lattice = MagneticLattice(beam)
    points = twiss(lattice, CATHODE_TWISS0)
    tds = beam["TDSB.430.B2"].elements[0]
    # The preceding Twiss point is at the entrance to the second structure.
    # Upstream elements may contribute more than one map to the Twiss list.
    tds_exit = next(i for i, point in enumerate(points) if point.id == tds.id)
    start = points[tds_exit - 1]
    assert start.s == pytest.approx(407.013506, abs=1e-6)
    assert start.beta_x == pytest.approx(beta_tds, abs=0.001)

    origin = next(point.mux for point in points if point.id == "STSEC.385.B2")

    def rounded_turns(point):
        return round((point.mux - origin) / tau, 3)

    for number, beta, phase, slide_phase, r in zip(
        SCREENS,
        (17.069, 16.962, 17.069, 17.220),
        phases,
        slide_phases,
        r12,
        strict=True,
    ):
        screen = beam[f"OTRB.{number}.B2"].elements[0]
        end = next(point for point in points if point.id == screen.id)
        assert end.beta_x == pytest.approx(beta, abs=0.001)
        mu = end.mux - start.mux
        assert degrees(mu) == pytest.approx(phase, abs=0.001)
        assert 360 * (rounded_turns(end) - rounded_turns(start)) == pytest.approx(
            slide_phase, abs=1e-10
        )
        _, matrix, _ = lattice.transfer_maps(start.E, start=tds, stop=screen)
        assert matrix[0, 1] == pytest.approx(r, abs=0.001)
        assert matrix[0, 1] == pytest.approx(
            sqrt(start.beta_x * end.beta_x) * sin(mu), abs=1e-9
        )
