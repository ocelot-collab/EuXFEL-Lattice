from importlib.resources import files
from math import dist
from runpy import run_path

import pytest
from ocelot import MagneticLattice, XYQuadrupole, twiss

from euxfel.conversion import longlist_to_ocelot
from euxfel.sequences import T5D_SUBSEQUENCES, TLD_SUBSEQUENCES


def dispersion(optics):
    return optics.Dx, optics.Dxp, optics.Dy, optics.Dyp


def betas_and_alphas(optics):
    return optics.beta_x, optics.alpha_x, optics.beta_y, optics.alpha_y


@pytest.fixture(scope="module", params=["2026.01.21", "2024.07.04", "2026.02.13"])
def generated_sections(request, tmp_path_factory):
    release = request.param
    outdir = tmp_path_factory.mktemp(f"lattice-{release}")
    config = files("euxfel.longlists") / f"conversion-config-{release}.yaml"
    longlist_to_ocelot(config, outdir)

    # Reload exactly what a tracking job receives, including the fitted strengths.
    return {
        name: run_path(outdir / f"{name}.py")
        for name in set(T5D_SUBSEQUENCES + TLD_SUBSEQUENCES)
    }


def test_generated_injector_match(generated_sections):
    injector = generated_sections["i1"]
    lattice = MagneticLattice(injector["cell"])
    points = twiss(lattice, injector["twiss0"])
    marker = next(point for point in points if point.id == "MATCH.52.I1")
    # MATCH.52.I1 on the I1toI1D sheet in both supported longlists.
    assert betas_and_alphas(marker) == pytest.approx(
        (3.1317, -0.9249, 5.4175, 1.7301), rel=0, abs=1e-8
    )
    assert marker.E == pytest.approx(0.13, rel=0, abs=1e-10)

    # Four optical constraints leave one free setting among the five gradients.
    # Preserve the operating point in the original July and January lattices.
    legacy_k1 = {
        "Q.37.I1": -1.45706160,
        "Q.38.I1": 1.44099003,
        "QI.46.I1": 0.20816316,
        "QI.47.I1": 0.22135970,
        "QI.50.I1": -0.69568840,
    }
    fitted_k1 = {e.id: e.k1 for e in lattice.sequence if e.id in legacy_k1}
    assert fitted_k1 == pytest.approx(legacy_k1, rel=0, abs=2e-5)


def test_generated_extraction_optics(generated_sections):
    sections = generated_sections
    entrance = sections["i1"]["twiss0"]
    t5d = MagneticLattice([sections[name]["cell"] for name in T5D_SUBSEQUENCES])
    tld = MagneticLattice([sections[name]["cell"] for name in TLD_SUBSEQUENCES])
    for lattice, qk, supply, k1 in (
        (t5d, "2027", "QK.2.TL", -0.090359600075815),
        (tld, "1982", "QK.1.TL", 0.090359600075815),
    ):
        (magnet,) = [e for e in lattice.sequence if isinstance(e, XYQuadrupole)]
        assert (magnet.id, magnet.ps_id) == (f"QK.{qk}.TL", supply)
        assert (magnet.l, magnet.k1) == pytest.approx((1.0552, k1))
        assert {f"xslice{qk}", f"yslice{qk}"}.isdisjoint(e.id for e in lattice.sequence)

    t5d_optics = {point.id: point for point in twiss(t5d, entrance)}
    assert dispersion(t5d_optics["ENSUB.2097.T1"]) == pytest.approx((0,) * 4, abs=1e-7)
    assert betas_and_alphas(t5d_optics["MATCH.2197.SA2"]) == pytest.approx(
        (38.8605, 1.2308, 26.4296, -0.8443), rel=0, abs=1e-5
    )
    assert betas_and_alphas(sections["sase2"]["twiss0"]) == pytest.approx(
        betas_and_alphas(t5d_optics["ENSEC.2197.T1"]), rel=0, abs=1e-6
    )

    # Preserve the longitudinal transport of the sliced T1 extraction arc.
    elements = {e.id: e for e in t5d.sequence}
    _, matrix, _ = t5d.transfer_maps(
        t5d_optics["STSUB.1997.TL"].E,
        start=elements["STSUB.1997.TL"],
        stop=elements["ENSUB.2097.T1"],
    )
    assert matrix[4, 5] == pytest.approx(-2.047131343719e-6, rel=0, abs=1e-9)

    tld_optics = {point.id: point for point in twiss(tld, entrance)}
    collimator = tld_optics["VCST40T98Y.2085.TLD"]
    # TWISS_TLD retains small dispersion components below the longlist precision.
    assert dispersion(collimator) == pytest.approx(
        (3.516540558e-5, -7.599144583e-7, -1.776026914e-5, -2.588583587e-7),
        rel=0,
        abs=1e-8,
    )
    assert betas_and_alphas(collimator) == pytest.approx(
        (52.837, -1.3568, 85.1184, -0.7066), rel=0, abs=1e-5
    )

    # Cartesian exit coordinates of the dump markers in the January MAD-8 surveys.
    for lattice, expected in (
        (t5d, (29.70256509, -7.986920477, 3189.884484)),
        (tld, (1.451336301, -9.210116223, 2130.518977)),
    ):
        _, exits = lattice.survey(Y0=-2.75, Z0=23.2)
        end = exits[-1]
        assert dist((end["X"], end["Y"], end["Z"]), expected) < 1e-6
