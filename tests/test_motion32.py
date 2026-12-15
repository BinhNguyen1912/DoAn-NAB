"""Căn bảng phím lệch dưới ánh sáng ấm hoặc lạnh, không học tay/nắp trơn."""

import cv2
import numpy as np
import pytest

from src.motion_overlay import MotionOverlay
from src.panel_backlit import CalibratedPanel


def scene(color, shift=0):
    f = np.full((420, 340, 3), 72, np.uint8)
    p = f[80:320, 110 + shift : 190 + shift]
    p[:] = 184
    p[18:68, 12:68] = 82
    p[80:100, 30:50] = (81, 83, 185)
    for y in range(90, 211, 19):
        for x in (16, 40, 64):
            if x != 40 or y != 90:
                cv2.circle(p, (x, y), 7, (116, 116, 116), -1)
    return cv2.add(f, color)


BOX = (94, 80, 184, 313)


@pytest.mark.parametrize("color", [(0, 2, 16), (0, 4, 23), (12, 5, 0)])
@pytest.mark.parametrize("size", [1, 2])
def test_offset_panel_across_light_and_size(color, size):
    def frame(x):
        return cv2.resize(scene(color, x), None, fx=size, fy=size)

    f = frame(0)
    before = f.copy()
    tr = CalibratedPanel.create(f, tuple(k * size for k in BOX))
    assert tr is not None
    assert tr.update(f, 0, True, False) is None
    assert tr.update(f, 0.01, False, False) is None
    hit = tr.update(frame(3), 0.05, True, False)
    assert hit is not None
    (x, y, r, b), mask = hit
    assert mask.shape == f.shape[:2] and mask.dtype == bool
    assert abs((x + r) / 2 - 153 * size) < 12 * size
    assert np.array_equal(f, before)
    assert tr.update(f, 0.08, True, True) is None


def test_no_learning_from_cream_or_hand():
    f = scene((0, 2, 16))
    tr = MotionOverlay(BOX, f).panel
    assert isinstance(tr, CalibratedPanel)
    tr.update(f, 0, True, False)
    assert tr.update(scene((0, 2, 16), 2), 0.05, True, False)
    for i in range(12):
        other = f.copy()
        other[155:320, 110:190] = (162, 193, 212)
        other[160:180, 115:135] = (55, 166, 224)
        if i > 5:
            other[:] = (92, 140, 192)
        assert CalibratedPanel.create(other, BOX) is None
        assert tr.update(other, 0.1 + i / 20, True, False) is None
    assert tr.update(f, 1, True, False) is None
    assert tr.update(scene((0, 2, 16), 2), 1.04, True, False) is not None


@pytest.mark.parametrize("fresh", [False, True])
def test_resolution_change_cannot_reuse_anchor(fresh):
    f = scene((0, 2, 16))
    tr = CalibratedPanel.create(f, BOX)
    tr.update(f, 0, True, False)
    assert tr.update(scene((0, 2, 16), 2), 0.05, True, False)
    assert tr.update(cv2.resize(f, (160, 180)), 0.1, fresh, False) is None
    assert tr.tracker.anchor is None
    assert tr.update(f, 0.15, True, False) is None


def test_middle_column_is_not_the_selected_keyboard():
    f = scene((0, 2, 16))
    tr = CalibratedPanel.create(f, BOX)
    tr.update(f, 0, True, False)
    assert tr.update(scene((0, 2, 16), 2), 0.05, True, False)
    f[180:320, 110:136] = f[180:320, 164:190] = (184, 186, 200)
    for i in range(10):
        assert tr.update(f, 0.1 + i / 10, True, False) is None
        assert not tr.independent


def test_large_partial_contour_at_border_cannot_replace_the_remote():
    frame = scene((0, 2, 16))
    tr = CalibratedPanel.create(frame, BOX)
    patch = cv2.resize(cv2.add(frame[80:320, 110:190], tr.offset), (40, 120))
    pts = np.float32([[0, 0], [80, 0], [80, 115], [0, 115]])
    assert tr.tracker._best([(pts, patch, True, False)], frame.shape)
    assert tr.tracker._best([(pts * 2, patch, True, False)], frame.shape) is None
