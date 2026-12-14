from importlib.resources import files
from math import dist
from runpy import run_path

import pytest
import yaml
from ocelot import MagneticLattice, SRot, YRot

from euxfel import sequences
from euxfel.conversion import longlist_to_ocelot


@pytest.mark.parametrize("release", ["2024.07.04", "2026.01.21", "2026.02.13"])
def test_convert_sase2_branch_rotations(release, tmp_path):
    source = files("euxfel.longlists") / f"conversion-config-{release}.yaml"
    config = yaml.safe_load(source.read_text())
    config["sections"] = {name: config["sections"][name] for name in ("T1", "SASE2")}
    config["targets"] = {}
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))
    longlist_to_ocelot(config_path, tmp_path)

    t1 = MagneticLattice(run_path(tmp_path / "t1.py")["cell"]).sequence
    sa2 = MagneticLattice(run_path(tmp_path / "sase2.py")["cell"]).sequence
    entrance = next(i for i, element in enumerate(t1) if element.id == "MBZ.2030a.T1")
    assert t1[entrance + 1].id == "BZ.2030.T1"
    assert sa2[0].id == "STSEC.2197.SA2"
    expected_placements = [*t1[entrance - 3 : entrance], sa2[1]]
    rotations = [e for cell in (t1, sa2) for e in cell if isinstance(e, (SRot, YRot))]
    assert rotations == expected_placements
    assert [(e.id, type(e), e.angle) for e in rotations] == [
        ("ROT.Z1.T1", SRot, -0.00440392786446921),
        ("ROT.Y.T1", YRot, 9.27121409529346e-08),
        ("ROT.Z2.T1", SRot, 0.00441369699554469),
        ("ROT.Y.SA2", YRot, -2.365095999996847e-06),
    ]


def test_t5d_survey_matches_mad8():
    # INITIAL, rotation exits and ENSEC.T5D.T5D in the 2026-01-22 SURVEY_T5D tape.
    orientations = {
        "ROT.Z1.T1": (0.006154668171, -0.0003651168577, -0.004411407230),
        "ROT.Y.T1": (0.006154575460, -0.0003651164487, -0.004411407264),
        "ROT.Z2.T1": (0.006154575460, -0.0003651164487, 0.000002289731746),
        "ROT.Y.SA2": (0.03989578531, -0.0003648313878, 0.00001460556149),
    }
    _, exits = MagneticLattice(sequences.cathode_to_t5d).survey(Y0=-2.75, Z0=23.2)
    rotation_exits = {
        point["element"].id: point
        for point in exits
        if isinstance(point["element"], (SRot, YRot))
    }
    assert rotation_exits.keys() == orientations.keys()
    angles = ("THETA", "PHI", "PSI")
    for eid, expected in orientations.items():
        assert tuple(rotation_exits[eid][k] for k in angles) == pytest.approx(
            expected, rel=0, abs=1e-10
        )

    end = exits[-1]
    assert tuple(end[k] for k in angles) == pytest.approx(
        (0.03003652566, -0.1748978817, 0.00001117775786), rel=0, abs=1e-10
    )
    assert (
        dist((end["X"], end["Y"], end["Z"]), (29.70256509, -7.986920477, 3189.884484))
        < 1e-6
    )
