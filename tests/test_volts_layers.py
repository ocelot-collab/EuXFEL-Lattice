"""Layer VOLTS files and legacy optics in the order supplied."""

from pathlib import Path

import pytest

from euxfel.machine import CHICANES
from euxfel.sequences import cathode_to_b2d
from euxfel.subsequences import l3
from euxfel.volts import ChicaneKnob, MachineSetpoints, load_setpoints


def test_nested_parents_resolve_relative_to_each_file_in_list_order(tmp_path):
    settings = tmp_path / "settings"
    settings.mkdir()
    (settings / "base.yaml").write_text(
        "knobs: {l1: {sum_voltage: 0.57, chirp: -8}, bc2: {angle: 0.04}}\n"
    )
    (settings / "scan.yaml").write_text(
        "extends: base.yaml\nknobs: {l1: {chirp: -9}, bc2: {rho: 12}}\n"
    )
    (tmp_path / "trim.yaml").write_text(
        "knobs: {l1: {chirp: -10}, bc2: {angle: 0.03}}\n"
    )
    study = tmp_path / "study.yaml"
    study.write_text(
        "extends: [settings/scan.yaml, trim.yaml]\nknobs: {bc2: {r56: -0.02}}\n"
    )

    result = MachineSetpoints.from_yaml(study, cell=cathode_to_b2d)
    assert (result.l1.sum_voltage, result.l1.chirp) == (0.57, -10)
    assert result.bc2 == ChicaneKnob(r56=-0.02)


def test_cycle_in_parent_list_is_rejected(tmp_path):
    (tmp_path / "base.yaml").write_text("name: base\n")
    (tmp_path / "a.yaml").write_text("extends: [base.yaml, b.yaml]\n")
    (tmp_path / "b.yaml").write_text("extends: ./a.yaml\n")
    with pytest.raises(ValueError, match="(?i)cycl"):
        load_setpoints(tmp_path / "a.yaml")


def test_partial_rf_and_tds_overlays_keep_unmentioned_parameters(tmp_path):
    base = MachineSetpoints(
        knobs={
            "i1": {"E1": 0.13, "chirp": -9, "curvature": 180, "skewness": 20332},
            "modules": {"A3": {"voltage": 0.42, "phase": -10}},
            "b2_tds": {"voltage": 0.005, "phase": 90},
        }
    )
    patch = MachineSetpoints(
        knobs={
            "i1": {"gun_energy": 0.0065},
            "modules": {"A3": {"phase": 0}},
            "b2_tds": {"voltage": 0.008},
        }
    )
    overlay = tmp_path / "overlay.yaml"
    patch.to_yaml(overlay)
    result = base.merged_with(load_setpoints(overlay), cell=cathode_to_b2d)
    assert result.i1.gun_energy == 0.0065
    assert result.i1.chirp == -9
    assert base.i1.gun_energy is None
    assert base.modules["A3"].phase == -10
    beamline = result.build(cathode_to_b2d)
    for supply, total, phase in [("C.A3.L2", 0.42, 0), ("TDSB.B2", 0.008, 90)]:
        cavities = beamline[supply].elements
        assert sum(c.v for c in cavities) == pytest.approx(total)
        assert all(c.phi == phase for c in cavities)


@pytest.mark.filterwarnings("ignore:.*matched section.*:UserWarning")
@pytest.mark.filterwarnings("ignore:.*survey downstream.*:UserWarning")
@pytest.mark.parametrize("filename", ["bc2_tds.yaml", "BC2_TDS.txt"])
def test_chicane_knob_and_legacy_supply_override_each_other(tmp_path, filename):
    optics = Path(__file__).parents[1] / "special-optics-files" / filename
    scan = tmp_path / "scan.yaml"
    scan.write_text("knobs: {bc2: {r56: -0.015}}\n")

    def read_bc2(*paths):
        settings = load_setpoints(*paths, cell=cathode_to_b2d)
        beamline = settings.build(cathode_to_b2d)
        return ChicaneKnob().report(beamline, CHICANES["bc2"])

    assert read_bc2(optics, scan).r56 == pytest.approx(-0.015, abs=1e-12)
    assert read_bc2(scan, optics).angle == pytest.approx(0.04119)


def test_later_sibling_replaces_the_whole_shared_supply(tmp_path):
    cell = [l3.qe_1542_l3, l3.qe_1578_l3, l3.qe_1615_l3]
    legacy = tmp_path / "base.txt"
    first = tmp_path / "first.yaml"
    last = tmp_path / "last.yaml"
    legacy.write_text("QE.1.L3 0.100000")
    first.write_text("elements: {QE.1578.L3: {k1l: -0.2}}\n")
    last.write_text("elements: {QE.1615.L3: {k1l: 0.3}}\n")

    for overlays, kick in [((first,), 0.2), ((first, last), 0.3)]:
        settings = MachineSetpoints.from_yaml(legacy, *overlays, cell=cell)
        assert [e.k1 * e.l for e in settings.build(cell)] == pytest.approx(
            [kick, -kick, kick]
        )
        assert settings.to_sascha(cell, keys=["QE.1.L3"]) == f"QE.1.L3 {kick:.6f}"


def test_named_laser_heater_bend_replaces_all_held_chicane_supplies(tmp_path):
    base = Path(__file__).parents[1] / "special-optics-files" / "BC2_TDS.txt"
    overlay = tmp_path / "laser.yaml"
    overlay.write_text("elements: {BL.48I.I1: {angle: -123 mrad}}\n")
    settings = load_setpoints(base, overlay, cell=cathode_to_b2d)
    supplies = CHICANES["lh"].supplies
    assert settings.matching.keys().isdisjoint(supplies)
    beam = settings.build(cathode_to_b2d)
    actual = [beam.group(supply).read() for supply in supplies]
    assert actual == pytest.approx([-0.123, 0.123, -0.123])
    exported = settings.sascha_values(cathode_to_b2d, keys=supplies)
    assert [-exported[supply] for supply in supplies] == pytest.approx(actual)
