"""Chặn mảnh nền dưới đáy và phục hồi điều khiển bằng ảnh mới."""

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.panel_shell import ShellMatch, reject_bottom_jump
from src.panel_backlit import CalibratedPanel


@pytest.mark.parametrize(
    "box", [(281, 431, 354, 480), (280, 418, 353, 480), (281, 412, 352, 480)]
)
def test_bottom_fragment(box):
    assert reject_bottom_jump(box, (480, 640, 3))
    assert not reject_bottom_jump((280, 271, 353, 480), (480, 640, 3))
    assert not reject_bottom_jump((280, 200, 353, 260), (480, 640, 3))


def scene():
    frame = np.full((300, 400, 3), 86, np.uint8)
    p = frame[65:185, 160:200]
    p[:] = 194
    p[11:34, 7:33] = 80
    p[41:50, 15:25] = (120, 113, 150)
    for x in (8, 20, 32):
        for y in (59, 69, 79, 89, 99):
            cv2.circle(p, (x, y), 3, (126, 126, 126), -1)
    keys = p[56:102, 5:35, 1].copy()
    return frame, SimpleNamespace(keys=keys)


@pytest.mark.parametrize(
    "case", ["target", "blank", "orange", "cream", "flat", "two", "expired"]
)
def test_tiny_panel_requires_current_evidence(case):
    f, t = scene()
    s = ShellMatch()
    assert s.recover(f, 0, t) is None
    s.observe(0, np.array([180, 111]), 40)
    if case == "blank":
        f[:] = 145
    if case == "orange":
        f[106:115, 175:185] = (54, 145, 199)
    if case == "cream":
        f[65:185, 160:200, 0] -= 34
    if case == "flat":
        f[120:185, 160:200] = 194
    if case == "two":
        f[65:185, 210:250] = f[65:185, 160:200]
        s.observe(0, np.array([205, 111]), 40)
    hit = s.recover(f, 1.1 if case == "expired" else 0.07, t)
    if case == "target":
        assert hit and hit[1][100, 178] and not hit[1][240, 180]
    else:
        assert hit is None


def test_shortcut_cannot_repeat_bottom_fragment():
    t = SimpleNamespace(update=lambda *args: None, tail=None)
    s = CalibratedPanel(t, (0, 0, 0), 1.0)
    f = np.zeros((480, 640, 3), np.uint8)
    s.update(f, 0, True, False)
    s.detail.recover = lambda *args: ((280, 418, 353, 480), np.zeros(f.shape[:2], bool))
    assert s.update(f, 0.08, True, False) is None
    assert s.update(f, 0.11, False, False) is None


def test_center_column_is_not_enough():
    f, t = scene()
    f[120:185, 160:174] = 194
    f[120:185, 186:200] = 194
    s = ShellMatch()
    s.observe(0, np.array([180, 111]), 40)
    assert s.recover(f, 0.05, t) is None


def test_long_gap_needs_two_fresh_matches():
    f, t = scene()
    s = ShellMatch()
    s.observe(0, np.array([180, 111]), 40)
    assert s.recover(f, 0.57, t) is None
    assert s.recover(f, 0.62, t) is not None
