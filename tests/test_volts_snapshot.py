"""Round-trip live Ocelot settings through full VOLTS files and overlays."""

from pathlib import Path

import pytest
import yaml
from ocelot import Cavity, Drift, MagneticLattice, Quadrupole, SBend, Sextupole

from euxfel import Beamline, read_kick
from euxfel.machine import MODULES
from euxfel.sequences import cathode_to_b2d
from euxfel.subsequences import l3
from euxfel.volts import (
    ConflictError,
    MachineSetpoints,
    RFModuleKnob,
    load_setpoints,
    save_setpoints,
)

B2 = Path(__file__).parents[1] / "special-optics-files" / "B2_150m_standard.yaml"


def assert_same_settings(source, restored):
    for e, other in zip(source, restored, strict=True):
        assert e.id == other.id
        assert e.l == pytest.approx(other.l, abs=1e-12)
        for attr in ("k1", "k2", "k3", "angle", "v", "phi"):
            if hasattr(e, attr):
                assert getattr(other, attr) == pytest.approx(
                    getattr(e, attr), abs=1e-12
                ), (e.id, attr)


def test_save_live_ocelot_lattice_and_replay_on_design(tmp_path):
    beam = load_setpoints(B2).build(cathode_to_b2d)
    lattice = MagneticLattice(beam)
    beam["QI.1.I1"].write(-0.08)  # upstream of MATCH.52.I1
    beam["QD.388.B2"].write(0.084)
    MachineSetpoints(knobs={"bc2": {"r56": -0.025}}).apply(beam)
    path = tmp_path / "live.yaml"
    text = save_setpoints(lattice, path)
    assert text == path.read_text()
    saved = load_setpoints(path)
    assert saved.elements["QD.388.B2"] == {"k1l": 0.084, "unit": "rad/m"}
    assert not saved.matching
    assert saved.bc2.angle == pytest.approx(abs(beam["BB.1.B2"].read()))
    # L1 design has four gradients and AH1 has +180 degrees. A single
    # linac/injector knob would lose information in both cases.
    restored = saved.build(cathode_to_b2d)
    assert_same_settings(beam, restored)
    assert yaml.safe_load(save_setpoints(lattice, baseline=path)) == {}
    assert saved.to_sascha(cathode_to_b2d, keys=["QD.2.B2"]) == "QD.2.B2 0.084000"


def test_overlay_uses_design_for_unspecified_magnets_and_preserves_zero(tmp_path):
    beam = load_setpoints(B2).build(cathode_to_b2d)
    lattice = MagneticLattice(beam)
    beam["QD.388.B2"].write(0.084)  # absent from B2
    beam["QD.440.B2"].write(0.0)  # explicitly present in B2
    overlay = tmp_path / "changes.yaml"
    save_setpoints(lattice, overlay, baseline=B2)
    assert yaml.safe_load(overlay.read_text()) == {
        "elements": {
            "QD.388.B2": {"k1l": 0.084, "unit": "rad/m"},
            "QD.440.B2": {"k1l": 0.0, "unit": "rad/m"},
        }
    }
    restored = load_setpoints(B2, overlay, cell=cathode_to_b2d).build(cathode_to_b2d)
    assert_same_settings(beam, restored)
    assert yaml.safe_load(save_setpoints(beam, baseline=[B2, overlay])) == {}
    # Returning to design is a change relative to the baseline.
    beam["QD.388.B2"].write(beam.design_reference("QD.2.B2"))
    delta = MachineSetpoints.from_lattice(beam, baseline=[B2, overlay])
    assert delta.elements == {"QD.2.B2": beam["QD.388.B2"].read()}


def test_rf_and_chicane_overlays_only_include_changed_parameters(tmp_path):
    base = MachineSetpoints(
        knobs={
            "l2": {"sum_voltage": 1.7349, "chirp": -9.3},
            "bc2": {"r56": -0.025},
            "b2_tds": {"voltage": 0.005, "phase": 90},
        }
    )
    live = base.model_copy(deep=True)
    live.l2.chirp = -9.1
    live.bc2.angle = 0.0
    live.b2_tds.phase = 0
    beam = live.build(cathode_to_b2d)
    patch = tmp_path / "patch.yaml"
    save_setpoints(beam, patch, baseline=base)
    data = yaml.safe_load(patch.read_text())
    assert data.keys() == {"knobs"}
    assert data["knobs"]["l2"] == pytest.approx({"chirp": -9.1})
    assert data["knobs"]["bc2"] == {"angle": 0}
    assert data["knobs"]["b2_tds"] == {"phase": 0}
    merged = base.merged_with(load_setpoints(patch), cell=cathode_to_b2d)
    assert_same_settings(beam, merged.build(cathode_to_b2d))


def test_module_and_individual_cavity_adjustments_over_section(tmp_path):
    base = tmp_path / "base.yaml"
    base.write_text("knobs: {l2: {sum_voltage: 1.7, chirp: -9}}\n")
    beam = load_setpoints(base).build(cathode_to_b2d)
    RFModuleKnob(voltage=0.4, phase=12).apply(beam, MODULES["A4"])
    module = tmp_path / "module.yaml"
    save_setpoints(beam, module, baseline=base)
    assert yaml.safe_load(module.read_text()) == {
        "knobs": {"modules": {"A4": pytest.approx({"voltage": 0.4, "phase": 12})}}
    }
    assert_same_settings(
        beam, load_setpoints(base, module, cell=beam).build(cathode_to_b2d)
    )
    cavity = beam["C.A4.L2"].elements[4]
    cavity.phi = 7
    trim = tmp_path / "trim.yaml"
    save_setpoints(beam, trim, baseline=[base, module])
    assert load_setpoints(trim).elements == {
        f"id:{cavity.id}": {"v": cavity.v, "phi": 7}
    }
    merged = load_setpoints(base, module, trim, cell=beam)
    assert_same_settings(beam, merged.build(cathode_to_b2d))
    # A later section setting owns all its cavities again.
    reset = load_setpoints(base, module, trim, base, cell=beam)
    assert_same_settings(
        load_setpoints(base).build(cathode_to_b2d), reset.build(cathode_to_b2d)
    )


def test_shared_supply_is_saved_once_and_rejects_split_before_writing(tmp_path):
    cell = [l3.qe_1542_l3, l3.qe_1578_l3, l3.qe_1615_l3]
    beam = Beamline.from_cell(cell)
    beam["QE.1.L3"].write(0.2)
    path = tmp_path / "shared.yaml"
    text = save_setpoints(beam, path)
    assert list(load_setpoints(path).elements) == ["QE.1542.L3"]
    assert [read_kick(e) for e in load_setpoints(path).build(cell)] == pytest.approx(
        [0.2, -0.2, 0.2]
    )
    assert yaml.safe_load(save_setpoints(beam, by_element=False)) == {
        "elements": {"QE.1.L3": 0.2}
    }
    beam[1].k1 *= 0.9
    with pytest.raises(ConflictError, match="QE.1.L3"):
        save_setpoints(beam, path)
    assert path.read_text() == text


def test_custom_design_defines_ratios_even_after_tuning():
    design = [
        Quadrupole(l=0.25, k1=1, eid="Q1"),
        Quadrupole(l=0.25, k1=-1, eid="Q2"),
    ]
    for q in design:
        q.ps_id = "PS"
    beam = Beamline.from_cell(design)
    lattice = MagneticLattice(beam)
    beam[1].k1 = -1.05
    with pytest.raises(ConflictError, match="PS"):
        save_setpoints(lattice, baseline=MachineSetpoints.design(), design=design)


def test_custom_lattice_without_supplies(tmp_path):
    design = [
        Quadrupole(l=0.2, k1=1, eid="Q"),
        Drift(l=2, eid="D"),
        Sextupole(l=0.1, k2=-2, eid="S"),
        SBend(l=1, angle=0.05, eid="B"),
        Cavity(v=0.1, phi=5, eid="C"),
    ]
    beam = Beamline.from_cell(design)
    lattice = MagneticLattice(beam)
    full = tmp_path / "full.yaml"
    save_setpoints(lattice, full)
    saved = load_setpoints(full)
    assert saved.elements["Q"] == {"k1l": 0.2, "unit": "rad/m"}
    assert saved.elements["S"] == {"k2l": -0.2, "unit": "rad/m^2"}
    assert saved.elements["B"] == {"angle": 0.05, "unit": "rad"}
    assert "D" not in saved.elements
    beam[0].k1 = 0.5
    beam[4].phi = 10
    overlay = tmp_path / "patch.yaml"
    save_setpoints(lattice, overlay, baseline=full)
    assert set(load_setpoints(overlay).elements) == {"Q", "id:C"}
    rebuilt = load_setpoints(full, overlay, cell=design).build(design)
    assert_same_settings(beam, rebuilt)
    with pytest.raises(ValueError, match="design="):
        save_setpoints(lattice, baseline=MachineSetpoints.design())
    assert (
        save_setpoints(lattice, baseline=MachineSetpoints.design(), design=design)
        == overlay.read_text()
    )
    with pytest.raises(ValueError, match="baseline"):
        save_setpoints(lattice, full, baseline=full)


def test_snapshot_respects_an_asymmetric_laser_heater_and_matching(tmp_path):
    base = B2.with_name("BC2_TDS.txt")
    with pytest.warns(UserWarning, match="different magnitudes"):
        beam = load_setpoints(base, cell=cathode_to_b2d).build(
            cathode_to_b2d, matching=True
        )
    full = tmp_path / "live.yaml"
    save_setpoints(beam, full)
    settings = load_setpoints(full)
    assert not settings.lh.is_set()
    with pytest.warns(UserWarning, match="different magnitudes"):
        restored = settings.build(cathode_to_b2d)
    assert_same_settings(beam, restored)
    with pytest.warns(UserWarning, match="different magnitudes"):
        assert yaml.safe_load(save_setpoints(beam, baseline=base, matching=True)) == {}


def test_inconsistent_chicane_polarity_cannot_silently_change_on_load():
    beam = Beamline.from_cell(cathode_to_b2d)
    beam["BL.3.I1"].elements[0].angle *= -1
    with pytest.raises(ConflictError, match="lh"):
        save_setpoints(beam)


def test_overlay_never_overwrites_an_inherited_baseline(tmp_path):
    parent = tmp_path / "parent.yaml"
    parent.write_text("elements: {QD.388.B2: 0.091}\n")
    base = tmp_path / "base.yaml"
    base.write_text("extends: parent.yaml\n")
    with pytest.raises(ValueError, match="baseline"):
        save_setpoints(cathode_to_b2d, parent, baseline=base)
    assert parent.read_text() == "elements: {QD.388.B2: 0.091}\n"
