"""Integrated settings from named magnets, including shared supplies."""

from pathlib import Path

import pytest
import yaml
from ocelot.cpbd.elements import Hcor, Octupole, Quadrupole, Sextupole, XYQuadrupole

from euxfel import Beamline, read_kick
from euxfel.machine import CHICANES
from euxfel.sequences import cathode_to_b2d, cathode_to_t4d
from euxfel.subsequences import l2, l3, t5
from euxfel.volts import ConflictError, MachineSetpoints, load_setpoints, read_sascha

ROOT = Path(__file__).parents[1]
TRIPLET = [l3.qe_1542_l3, l3.qe_1578_l3, l3.qe_1615_l3]


def test_named_quads_and_a_knob_from_the_example_stack():
    settings = load_setpoints(ROOT / "examples/volts/b2_scan.yaml", cell=cathode_to_t4d)
    beam = settings.build(cathode_to_t4d)
    assert beam["QD.2.B2"].read() == pytest.approx(0.084)
    assert beam["QD.3.B2"].read() == pytest.approx(-0.172)
    assert beam["QD.388.B2"].elements[0].k1 == pytest.approx(0.084 / 0.2367)
    assert settings.l1.sum_voltage == 0.57872
    assert settings.l1.chirp == -9.3
    assert settings.bc2.report(beam, CHICANES["bc2"]).r56 == pytest.approx(-0.030)


@pytest.mark.parametrize(
    "element,setting,attr,kick",
    [
        (Quadrupole, {"k1l": "80 mrad/m"}, "k1", 0.08),
        (XYQuadrupole, {"k1l": 0.08}, "k1", 0.08),
        (Sextupole, {"k2l": -1.5, "unit": "rad/m^2"}, "k2", -1.5),
        (Octupole, {"k3l": "300 mrad/m³"}, "k3", 0.3),
        (Hcor, {"angle": 2, "unit": "mrad"}, "angle", 0.002),
    ],
)
def test_explicit_units_and_native_coefficients(element, setting, attr, kick):
    source = element(l=0.4, eid="M")
    beam = MachineSetpoints(elements={"M": setting}).build([source])
    assert read_kick(beam[0]) == pytest.approx(kick)
    expected = kick if attr == "angle" else kick / source.l
    assert getattr(beam[0], attr) == pytest.approx(expected)


@pytest.mark.parametrize(
    "setting",
    [
        {"k2l": 1.0},
        {"angle": 1.0},
        {"k1l": 1.0, "unit": "rad"},
        {"k1l": "1 mrad/m", "unit": "rad/m"},
        {"k1l": 1.0, "k1": 1.0},
        {"k1l": "nan rad/m"},
    ],
)
def test_invalid_strengths_fail_before_in_place_changes(setting):
    beam = Beamline.from_cell([l2.qd_388_b2, l2.qd_391_b2])
    before = read_kick(beam[0])
    with pytest.raises(ValueError, match="QD.391.B2"):
        MachineSetpoints(elements={"QD.388.B2": 1.0, "QD.391.B2": setting}).apply(beam)
    assert read_kick(beam[0]) == before


def test_members_and_ps_aliases_must_agree_in_one_file():
    settings = MachineSetpoints(
        elements={
            "QE.1542.L3": 0.2,
            "QE.1578.L3": {"k1l": "-200 mrad/m"},
            "ps:QE.1.L3": 0.2,
        }
    )
    beam = settings.build(TRIPLET)
    assert [read_kick(e) for e in beam] == pytest.approx([0.2, -0.2, 0.2])
    settings["QE.1578.L3"] = {"k1l": 0.2}
    with pytest.raises(ConflictError, match="QE.1.L3"):
        settings.apply(beam)
    assert [read_kick(e) for e in beam] == pytest.approx([0.2, -0.2, 0.2])


def test_non_reference_magnet_scales_the_supply_even_after_zero():
    cell = [t5.qe_2947_t5, t5.qf_2948_t5]
    beam = MachineSetpoints(elements={"QF.4.T5": 0}).build(cell)
    MachineSetpoints(elements={"QE.2947.T5": {"k1l": 0.1}}).apply(beam)
    expected = 0.1 * read_kick(cell[1]) / read_kick(cell[0])
    assert [read_kick(e) for e in beam] == pytest.approx([0.1, expected])
    MachineSetpoints(elements={"QE.2947.T5": {"k1": 0.1 / cell[0].l}}).apply(beam)
    assert read_kick(beam[1]) == pytest.approx(expected)


def test_zero_factor_cannot_determine_the_supply():
    a, b = [Quadrupole(l=1, eid=name) for name in ("A", "B")]
    a.ps_id = b.ps_id = "PS"
    settings = MachineSetpoints(elements={"A": {"k1l": 0.2}})
    assert [read_kick(e) for e in settings.build([a, b])] == pytest.approx([0.2, 0.2])
    b.k1 = 1.0
    with (
        pytest.warns(UserWarning, match="zero design kick"),
        pytest.raises(ConflictError, match="zero design factor"),
    ):
        settings.build([a, b])


def test_signed_member_angle_rescales_the_entire_chicane():
    by_name = MachineSetpoints(elements={"BB.98.I1": {"angle": "-130 mrad"}})
    beam = by_name.build(cathode_to_b2d)
    by_knob = MachineSetpoints(knobs={"bc0": {"angle": 0.13}}).build(cathode_to_b2d)
    assert [e.l for e in beam] == pytest.approx([e.l for e in by_knob])
    assert [e.angle for e in beam.group("BB.1.I1").elements] == pytest.approx(
        [0.13, -0.13, -0.13, 0.13]
    )
    by_name["BB.98.I1"] = {"angle": 0.13}
    with pytest.raises(ConflictError, match="polarity"):
        by_name.apply(beam)


def test_matched_alias_always_has_priority():
    settings = MachineSetpoints(
        elements={"QI.46.I1": {"k1l": 0.1}}, matching={"QI.1.I1": 0.9}
    )
    beam = settings.build(cathode_to_b2d, matching=True)
    settings.write_matching_section(beam)
    assert beam["QI.1.I1"].read() == pytest.approx(0.1)


def test_duplicate_keys_in_yaml_do_not_silently_hide_conflicts(tmp_path):
    path = tmp_path / "duplicate.yaml"
    path.write_text("elements:\n  QD.388.B2: 1.0\n  QD.388.B2: 2.0\n")
    with pytest.raises(ValueError, match="Duplicate key 'QD.388.B2'"):
        load_setpoints(path)


@pytest.mark.parametrize(
    "source", ["BC2_TDS.txt", "BC2_TDS_HIGH_ET_RES.txt", "BEAM_B2D.txt"]
)
def test_named_yaml_round_trip_to_legacy(tmp_path, source):
    path = ROOT / "special-optics-files" / source
    settings = load_setpoints(path, cell=cathode_to_b2d)
    dest = tmp_path / "named.yaml"
    settings.to_yaml(dest, by_element=True, cell=cathode_to_b2d)
    data = yaml.safe_load(dest.read_text())
    assert data["elements"]["QD.388.B2"]["unit"] == "rad/m"
    assert data["elements"]["BB.96.I1"]["unit"] == "rad"
    assert data["matching"] == settings.matching
    rebuilt = load_setpoints(dest)
    assert rebuilt.to_sascha(cathode_to_b2d, keys=read_sascha(path)) == path.read_text()


@pytest.mark.parametrize("split_first", [True, False])
def test_explicit_split_is_applied_last_and_a_later_supply_restores_the_group(
    split_first,
):
    entries = [("id:QE.1578.L3", -0.15), ("QE.1.L3", 0.1)]
    settings = MachineSetpoints(
        elements=dict(entries if split_first else reversed(entries))
    )
    assert [read_kick(e) for e in settings.build(TRIPLET)] == pytest.approx(
        [0.1, -0.15, 0.1]
    )
    restored = settings.merged_with(
        MachineSetpoints(elements={"QE.1615.L3": 0.3}), cell=TRIPLET
    )
    assert restored.to_sascha(TRIPLET) == "QE.1.L3 0.300000"


def test_single_magnet_native_gradient_agrees_with_legacy_alias():
    settings = MachineSetpoints(elements={"QD.388.B2": {"k1": 0.3}, "QD.2.B2": 0.07101})
    assert settings.build([l2.qd_388_b2])[0].k1 == pytest.approx(0.3)
