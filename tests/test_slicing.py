from dataclasses import dataclass
from importlib.resources import files

import numpy as np
import pytest
import yaml
from ocelot import MagneticLattice, XYQuadrupole
from ocelot.cpbd.elements import RBend
from ocelot.cpbd.magnetic_lattice import flatten

from euxfel.conversion import _parse_new_elements_dict
from euxfel.slicing import SlicedElement


@dataclass
class SlicedFixture:
    xslice: RBend
    yslice: RBend
    se: SlicedElement
    expression: str


@pytest.fixture
def sliced_fixture() -> SlicedFixture:
    x = RBend(l=0.25, angle=0.1)
    y = RBend(l=0.25, angle=0.2, tilt=np.pi / 2)

    expression = "(2*[y] + [x]) * 2"
    se = SlicedElement(elements={"x": x, "y": y}, expression=expression)
    return SlicedFixture(x, y, se, expression)


def test_SlicedElement_init(sliced_fixture: SlicedFixture) -> None:
    sliced_element = sliced_fixture.se
    x = sliced_fixture.xslice
    y = sliced_fixture.yslice

    assert sliced_element.expression == sliced_fixture.expression
    assert sliced_element.elements == {"x": x, "y": y}
    assert sliced_element.elements["x"] is x
    assert sliced_element.elements["y"] is y


def test_SlicedElement_read_l(sliced_fixture: SlicedFixture) -> None:
    assert sliced_fixture.se.l == 1.5


def test_SlicedElement_l_cant_be_set(sliced_fixture: SlicedFixture) -> None:
    with pytest.raises(AttributeError):
        sliced_fixture.se.l = 2


def test_SlicedEelment_expand(sliced_fixture: SlicedFixture) -> None:
    x = sliced_fixture.xslice
    y = sliced_fixture.yslice
    # We use standard Python list multiplication and flatten to
    # reproduce what we know we expect
    expanded = list(flatten([2 * [y] + [x]] * 2))  # type: ignore

    assert expanded[0] is y
    assert expanded[2] is x
    assert sliced_fixture.se.expand() == expanded


@pytest.mark.parametrize(
    "section,name,supply",
    [("T1", "QK.2027.TL", "QK.2.TL"), ("TL2TLD", "QK.1982.TL", "QK.1.TL")],
)
def test_xyquadrupole_follows_reference_survey(section, name, supply):
    config = files("euxfel.longlists") / "conversion-config-2026.01.21.yaml"
    definition = yaml.safe_load(config.read_text())["sections"][section][
        "new_elements"
    ][name]
    reference = definition["reference_slices"]

    # A changed reference must trigger a new fit during conversion.
    for angle_scale in (1, 1.05):
        for bend in reference["elements"].values():
            bend["angle"] *= angle_scale
        placed = _parse_new_elements_dict({name: definition})[name]
        magnet = placed.element
        historical = {
            "type": "SlicedElement",
            "position": definition["position"],
            **reference,
        }
        slices = _parse_new_elements_dict({name: historical})[name].element.expand()
        _, exits = MagneticLattice(slices).survey()
        position, frame, *_ = magnet.get_transfer_geometry()

        assert isinstance(magnet, XYQuadrupole)
        assert (magnet.id, magnet.ps_id) == (name, supply)
        assert magnet.l == pytest.approx(
            sum(bend.l for bend in slices), abs=1e-12, rel=0
        )
        # A quarter turn reverses the normal quadrupole component of a slice.
        integrated_gradient = sum(
            bend.k1 * bend.l * np.cos(2 * bend.tilt) for bend in slices
        )
        assert magnet.k1 * magnet.l == pytest.approx(integrated_gradient, rel=1e-12)
        np.testing.assert_allclose(position, exits[-1]["r_end"], atol=8e-8, rtol=0)
        np.testing.assert_allclose(frame, exits[-1]["W"], atol=1e-12, rtol=0)
