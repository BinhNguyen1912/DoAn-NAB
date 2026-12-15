"""Hồi quy cho điều khiển ở xa, che ngang và nối chuyển động."""

import cv2
import numpy as np
import pytest

from src.motion_overlay import MotionOverlay
from src.panel_backlit import CalibratedPanel
from src.panel_detail import PanelFlow, _local


def scene():
    f = np.full((360, 480, 3), 60, np.uint8)
    p = f[50:290, 180:260]
    p[:] = 228
    p[18:69, 12:68] = 100
    p[80:96, 30:50] = (115, 120, 218)
    for y in range(114, 210, 17):
        for x in (16, 40, 64):
            cv2.circle(p, (x, y), 7, (155, 155, 155), -1)
    return f


def test_native_uses_shared_recovery_and_resets():
    f = scene()
    panel = MotionOverlay((180, 50, 260, 290), f).panel
    assert isinstance(panel, CalibratedPanel) and panel.scale == 1
    panel.update(f, 0, True, False)
    assert panel.update(f, 0.04, True, False)
    assert panel.detail.observed
    assert panel.update(f, 0.06, True, True) is None
    assert panel.flow.sample is None and not panel.detail.observed


@pytest.mark.parametrize("case", ["small", "cross", "cream", "orange", "two", "blank"])
def test_local_evidence(case):
    f = scene()
    keys = cv2.cvtColor(cv2.resize(f[50:290, 180:260], (40, 120)), cv2.COLOR_BGR2GRAY)[
        56:102, 5:35
    ]
    center = np.array([220, 140])
    w = 80
    if case == "cross":
        f[40:160, 80:350] = (155, 198, 220)
    if case == "cream":
        f[50:290, 180:260, 0] -= 35
    if case == "orange":
        f[130:146, 210:230] = (52, 165, 226)
    if case == "two":
        f[50:290, 280:360] = f[50:290, 180:260]
    if case == "blank":
        f[160:290, 180:260] = 228
    if case == "small":
        f = cv2.resize(f, None, fx=0.4, fy=0.4)
        center = center * 0.4
        w = 32
    match = _local(f, center, w, keys, (0, 0, 0))
    if case in ("small", "cross"):
        assert match is not None
        if case == "cross":
            assert match[0][:, 1].min() >= 159
    else:
        assert match is None


def test_flow_requires_current_pixels_and_expires():
    f = scene()
    mask = np.zeros(f.shape[:2], bool)
    mask[50:290, 180:260] = True
    flow = PanelFlow()
    flow.observe(f, ((180, 50, 260, 290), mask), 1)
    shifted = np.roll(f, 7, axis=1)
    assert flow.follow(shifted, 1.05)[0][0] == 187
    assert flow.follow(np.zeros_like(f), 1.08) is None
    assert flow.follow(shifted, 1.16) is None


def test_flow_rejects_orange_at_same_brightness():
    f = scene()
    mask = np.zeros(f.shape[:2], bool)
    mask[50:290, 180:260] = True
    flow = PanelFlow()
    flow.observe(f, ((180, 50, 260, 290), mask), 1)
    f[130:146, 210:230] = (52, 150, 183)
    assert flow.follow(f, 1.05) is None


def test_flow_repeated_frame_never_extends_limit(monkeypatch):
    f = scene()
    panel = MotionOverlay((180, 50, 260, 290), f).panel
    panel.update(f, 0.95, True, False)
    assert panel.update(f, 1, True, False)
    monkeypatch.setattr(panel.tracker, "update", lambda *args: None)
    monkeypatch.setattr(panel.detail, "recover", lambda *args: None)
    shifted = np.roll(f, 4, axis=1)
    assert panel.update(shifted, 1.12, True, False)
    assert panel.update(shifted, 1.13, False, False)
    assert panel.update(shifted, 1.15, False, False) is None
