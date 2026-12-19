from importlib.resources import files
from runpy import run_path

import pytest
import yaml
from ocelot import Drift, Quadrupole, Undulator

from euxfel import Beamline, subsequences
from euxfel.conversion import longlist_to_ocelot


@pytest.fixture(
    scope="module", params=["packaged", "2024.07.04", "2026.01.21", "2026.02.13"]
)
def sase3_cell(request, tmp_path_factory):
    if request.param == "packaged":
        return subsequences.sase3.cell

    source = files("euxfel.longlists") / f"conversion-config-{request.param}.yaml"
    config = yaml.safe_load(source.read_text())
    config["sections"] = {"SASE3": config["sections"]["SASE3"]}
    config["targets"] = {}
    outdir = tmp_path_factory.mktemp("sase3")
    config_path = outdir / "config.yaml"
    config_path.write_text(yaml.safe_dump(config))
    longlist_to_ocelot(config_path, outdir)
    return run_path(outdir / "sase3.py")["cell"]


def test_sase3_excludes_alignment_quadrupoles(sase3_cell):
    assert not any(e.id.startswith("QP.") for e in sase3_cell)
    beamline = Beamline(sase3_cell)
    for cell in range(24, 28):
        assert f"QP.CELL{cell}.SA3" not in beamline

    # The powered QA shares its position number with one of the removed QPs.
    qa = beamline["QA.2948.SA3"].elements[0]
    assert isinstance(qa, Quadrupole)
    assert qa.ps_id == "QA.2.SA3"
    assert qa.k1 != 0


def test_sase3_drifts_preserve_helical_undulator_positions(sase3_cell):
    # Distances in metres from STSEC.2800.SA3 on the I1toT4D sheet.
    centers = {}
    s = 0.0
    for i, element in enumerate(sase3_cell):
        if element.id.startswith("UE90."):
            assert isinstance(element, Undulator)
            centers[element.id] = s + element.l / 2
            before, after = sase3_cell[i - 1], sase3_cell[i + 1]
            assert isinstance(before, Drift) and isinstance(after, Drift)
            assert (before.l, after.l) == pytest.approx(
                (0.40128, 0.3632), rel=0, abs=1e-9
            )
        s += element.l

    assert centers == pytest.approx(
        {
            "UE90.2942.SA3": 142.009,
            "UE90.2946.SA3": 145.709,
            "UE90.2950.SA3": 149.409,
            "UE90.2953.SA3": 153.109,
        },
        rel=0,
        abs=1e-9,
    )
    assert s == pytest.approx(155.1, rel=0, abs=1e-9)
