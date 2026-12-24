"""The pose of an installed part (geometry format version 5, gh-1535).

The frame is the aeroplane frame of the document: x aft, y right, z up; the position is the centre
of the part's bounding box. ``rotation_deg`` are right-handed rotations about the FIXED aeroplane
axes, applied X, then Y, then Z, so ``R = Rz·Ry·Rx``. At zero rotation the part's length lies along
x and a motor's or propeller's thrust points to -x. Hence ``rot_y = -downthrust`` and
``rot_z = -right thrust``.

Pure functions without application state, meant for every consumer of a pose (the CG of the
placed installations, gh-1535 step 3).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Matrix = tuple[tuple[float, float, float], ...]
Vector = tuple[float, float, float]

# Thrust direction of a motor or propeller at zero rotation: forward, along -x.
THRUST_AT_ZERO: Vector = (-1.0, 0.0, 0.0)


def _matmul(a: Matrix, b: Matrix) -> Matrix:
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3)
    )


def rotation_matrix(rotation_deg: Sequence[float]) -> Matrix:
    """The rotation ``R = Rz·Ry·Rx`` of a part, rows of a 3x3 matrix.

    Args:
        rotation_deg: ``[rot_x, rot_y, rot_z]`` in degrees about the fixed aeroplane axes.

    Returns:
        ``R``; a vector ``v`` of the part's own frame is ``R·v`` in the aeroplane frame.
    """
    rx, ry, rz = (math.radians(float(a)) for a in rotation_deg)
    cx, sx, cy, sy, cz, sz = (
        math.cos(rx),
        math.sin(rx),
        math.cos(ry),
        math.sin(ry),
        math.cos(rz),
        math.sin(rz),
    )
    about_x: Matrix = ((1.0, 0.0, 0.0), (0.0, cx, -sx), (0.0, sx, cx))
    about_y: Matrix = ((cy, 0.0, sy), (0.0, 1.0, 0.0), (-sy, 0.0, cy))
    about_z: Matrix = ((cz, -sz, 0.0), (sz, cz, 0.0), (0.0, 0.0, 1.0))
    return _matmul(about_z, _matmul(about_y, about_x))


def rotate(rotation_deg: Sequence[float], vector: Sequence[float]) -> Vector:
    """A vector of the part's own frame in the aeroplane frame."""
    r = rotation_matrix(rotation_deg)
    x, y, z = (r[i][0] * vector[0] + r[i][1] * vector[1] + r[i][2] * vector[2] for i in range(3))
    return (x, y, z)


def thrust_direction(rotation_deg: Sequence[float]) -> Vector:
    """The unit thrust direction ``R·(-1, 0, 0)`` of a motor or propeller in the aeroplane frame."""
    return rotate(rotation_deg, THRUST_AT_ZERO)
