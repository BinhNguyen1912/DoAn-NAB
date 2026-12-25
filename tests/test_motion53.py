"""Kiểm tra bút trở lại sát biên và cảnh báo đổi vật."""
import numpy as np
import pytest

from src.motion_overlay import MotionOverlay
from src.pen_edge import PenEdge
from src.pen_ends import PenEnds
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult
from src.visualizer import Visualizer

BOX = (120, 60, 140, 294)
BLUE = (170, 75, 40)


def selected():
    f = np.full((400, 540, 3), 90, np.uint8)
    f[60:294, 120:140] = 180
    f[60:119, 120:140] = f[235:294, 120:140] = BLUE
    return f


def edge():
    return PenEdge(PenEnds.create(selected()[60:294, 120:140], BOX))


def side(tail=True):
    f = np.full_like(selected(), 90)
    f[120:140, 362:438] = BLUE
    f[128:133, 438:] = (150, 110, 100)
    if tail:
        f[122:138, 500:535] = BLUE
    return f


@pytest.mark.parametrize("mirror", [True, False])
def test_two_new_frames_and_no_warning_promotion(mirror):
    e = edge()
    f = side()
    if mirror:
        f = np.ascontiguousarray(f[:, ::-1])
    assert not e.check(f, 0., True, True)
    assert not e.check(f, .03, False, True)
    box, mask = e.check(f, .07, True, True)
    assert mask.any() and box[2]-box[0] >= 170
    assert not e.check(f, .09, False, False)
    assert not e.check(f, .12, True, False)


def test_no_reacquisition_from_partial_or_detached_cap():
    e = edge()
    f = side(False)
    e.pen.cap_track = 0., np.array([400, 130]), (76, 20)
    assert not e.check(f, .02, True, False)
    assert e.check(f, .08, True, False)
    for t in (.12, .17, .22):
        assert e.check(f, t, True, False)
    assert not e.check(f, .27, True, False)
    for t in (1.4, 1.46):
        assert not e.check(f, t, True, True)
    f[:, 438:510] = 90
    for t in (2., 2.06):
        assert not e.check(f, t, True, True)


def test_two_candidates_are_ambiguous():
    e = edge()
    f = side()
    f[:, :200] = f[:, -200:][:, ::-1].copy()
    for t in (0., .05, .1):
        assert not e.check(f, t, True, True)


def test_warning_is_dashed_only_and_honors_veto():
    obj = MotionOverlay(BOX, selected())
    f = side()
    viz = Visualizer()
    lost = TrackingResult(0, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -2, 100)
    for i in range(6):
        f = f.copy()
        f[0, 0] = i
        viz.consume(lost)
        obj.observe(i, f)
        stamp = StampedResult(i, lost, 0, input_seq=i, input_frame=f, bam_mat=i == 4)
        out = obj.project(stamp, f, now=.05*i, model_switch=True, blocked=i == 5)
        if i in (0, 4, 5):
            assert out.mask is None
            continue
        assert obj.reason == 'pen_warning'
        viz.render(f, out, switch_warning=True, panel_warning=True)
        assert viz.dang_nghi and viz.o_da_ve and not lost.mask.any()
        viz.render(f, out, switch_warning=True, panel_warning=True, bam_mat=True)
        assert not viz.o_da_ve


def test_only_verified_pair_extends_warning():
    e = edge()
    assert not e.check(side(), 0., True, True)
    assert e.check(side(), .05, True, True)
    assert e.check(side(False), .1, True, True)
    assert e.check(side(False), .15, True, True)
    assert not e.check(side(False), .2, False, True)
    assert not e.check(side(False), .2, True, True)
    assert not e.check(side(False), .25, False, True)
