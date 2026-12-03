import ast
import operator
from math import fsum, isclose

import numpy as np
from ocelot import MagneticLattice, XYQuadrupole
from ocelot.cpbd.elements.element import Element
from ocelot.cpbd.elements.optic_element import OpticElement
from scipy.linalg import null_space
from scipy.spatial.transform import Rotation

ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Mult: operator.mul,
}

ALLOWED_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.Constant,
    ast.Name,
    ast.List,
    ast.Tuple,
)


def eval_slice_expr(expr: str, env: dict):
    """
    Evaluate an expression like '19 * x + 10 * y' where
    x, y are in env. Supports only +, *, ints, strs, and names.
    """
    node = ast.parse(expr, mode="eval")

    def _eval(n):
        if isinstance(n, ast.Expression):
            return _eval(n.body)

        if not isinstance(n, ALLOWED_NODES):
            raise ValueError(f"Disallowed syntax: {type(n).__name__}")

        if isinstance(n, ast.BinOp):
            op_type = type(n.op)
            if op_type not in ALLOWED_BINOPS:
                raise ValueError(f"Operator {op_type.__name__} not allowed")
            left = _eval(n.left)
            right = _eval(n.right)
            return ALLOWED_BINOPS[op_type](left, right)

        if isinstance(n, ast.List):
            return [_eval(elt) for elt in n.elts]

        if isinstance(n, ast.Tuple):
            return tuple(_eval(elt) for elt in n.elts)

        if isinstance(n, ast.Constant):
            # allow ints and strings only
            if isinstance(n.value, (int, str)):
                return n.value
            raise ValueError(f"Constant type {type(n.value)} not allowed")

        if isinstance(n, ast.Name):
            if n.id not in env:
                raise NameError(f"Unknown variable {n.id!r}")
            return env[n.id]

        # You can add more allowed nodes here if needed
        raise ValueError(f"Disallowed expression node: {type(n).__name__}")

    return _eval(node)


class SlicedElement:
    def __init__(
        self, elements: dict[str, Element | OpticElement], expression: str, eid=None
    ):
        self.elements = elements
        self.expression = expression
        self.id = eid

    def expand(self):
        return eval_slice_expr(self.expression, self.elements)

    @property
    def l(self):  # noqa: E743
        return sum(e.l for e in self.expand())

    def __iter__(self):
        return iter(self.expand())


def fit_xyquadrupole(
    reference: SlicedElement,
    length: float,
    k1: float,
    survey_seed: dict[str, float],
    tilt: float = 0.0,
) -> XYQuadrupole:
    """Fit the entrance offsets and direction cosines at fixed length, gradient and roll.

    Preserve all three exit-frame rotations of the MAD-8 slices and minimize
    the transverse exit displacement in the common entrance frame.
    """
    slices = reference.expand()
    if not isclose(fsum(e.l for e in slices), length, abs_tol=1e-12, rel_tol=0):
        raise ValueError(f"{reference.id}: length differs from the reference slices")
    _, survey = MagneticLattice(slices).survey()
    exit_position, exit_frame = survey[-1]["r_end"], survey[-1]["W"]
    names = ("x_offs", "y_offs", "x_angle", "y_angle")
    parameters = np.array([survey_seed[name] for name in names], dtype=float)

    def quadrupole(values):
        return XYQuadrupole(
            l=length, k1=k1, tilt=tilt, eid=reference.id, **dict(zip(names, values))
        )

    def residual(values):
        position, frame, *_ = quadrupole(values).get_transfer_geometry()
        rotation = Rotation.from_matrix(exit_frame.T @ frame).as_rotvec()
        return np.r_[position[:2] - exit_position[:2], rotation]

    # Linearize the survey with centred 10 µm / 10 µrad parameter changes.
    step = 1e-5
    for _ in range(12):
        error = residual(parameters)
        jacobian = np.column_stack(
            [
                (residual(parameters + delta) - residual(parameters - delta))
                / (2 * step)
                for delta in step * np.eye(4)
            ]
        )
        position, rotation = jacobian[:2], jacobian[2:]
        correction = np.linalg.lstsq(rotation, -error[2:], rcond=None)[0]
        # Only the null space of the rotation constraints may be used for position.
        free = null_space(rotation)
        remaining = -error[:2] - position @ correction
        correction += free @ np.linalg.lstsq(position @ free, remaining, rcond=None)[0]
        parameters += correction
        if np.max(np.abs(correction)) < 1e-12:
            break
    else:
        raise ValueError(f"{reference.id}: XYQuadrupole survey fit did not converge")

    parameters = np.round(parameters, 14)
    error = residual(parameters)
    if np.linalg.norm(error[:2]) > 1e-6 or np.linalg.norm(error[2:]) > 1e-10:
        raise ValueError(f"{reference.id}: XYQuadrupole exit survey residual {error}")
    return quadrupole(parameters)
