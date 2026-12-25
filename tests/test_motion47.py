"""Motion 47 — chặn nền ở góc, kiểm phím khi LCD nhỏ và lóa."""

import cv2
import numpy as np
import pytest

from src import panel_screen
from src.panel_tracker import PanelTracker
from test_motion46 import setup_remote


@pytest.mark.parametrize("x,y", [(0, 0), (400, 0), (0, 240), (400, 240)])
def test_corner_needs_nearby_evidence(x, y):
    pts = np.float32([[0, 0], [79, 0], [79, 79], [0, 79]]) + [x, y]
    shape = (320, 480, 3)
    assert PanelTracker._corner_jump(pts, shape, None)
    assert PanelTracker._corner_jump(pts, shape, np.float32([240, 160]))
    assert not PanelTracker._corner_jump(pts, shape, pts.mean(0))


def test_one_edge_is_not_a_corner():
    _, frame, corners = setup_remote()
    assert not PanelTracker._corner_jump(corners - [150, 0], frame.shape, None)


def test_small_screen_needs_keyboard():
    wrapper, source, _ = setup_remote()
    t = wrapper.tracker
    patch = source[40:280, 150:230].copy()
    patch[:18] = 248
    patch[18:69, 12:68] = 220
    patch[20:68, 16:64] = 110
    patch[80:96, 30:50] = 220
    patch[86:100, 32:48] = (100, 105, 210)
    patch[108:][patch[108:] == 135] = 178
    frame = np.zeros_like(source)
    frame[40:148, 150:186] = cv2.resize(patch, (36, 108), interpolation=cv2.INTER_AREA)

    def detect(check):
        return panel_screen.locate_screen(frame, t.reference, t.keys, verify=check)

    assert detect(lambda _: False) is None
    assert detect(t._whole_panel) is not None
    frame[104:132, 153:183] = (105, 130, 190)
    assert detect(lambda _: True) is None


@pytest.mark.parametrize("separated", [False, True])
def test_partial_corner_rejected_before_scoring(separated):
    wrapper, frame, _ = setup_remote()
    t = wrapper.tracker
    panel = cv2.resize(frame[40:280, 150:230], (40, 120))
    panel[58:] = 220
    pts = np.float32([[430, 230], [479, 230], [479, 319], [430, 319]])
    candidate = (pts, panel, True, separated)
    near = pts.mean(0)
    assert t._best([candidate], frame.shape, near) is not None
    assert t._best([candidate], frame.shape, near - [60, 0]) is None


def test_small_contour_separate_from_normal():
    frame = np.full((180, 160, 3), 240, np.uint8)
    cv2.rectangle(frame, (40, 40), (61, 61), (60, 60, 60), -1)
    assert list(panel_screen._screens(frame, True))
    assert not list(panel_screen._screens(frame))
