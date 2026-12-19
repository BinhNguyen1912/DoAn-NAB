"""Hồi quy cho bút có một nắp xanh đậm và thân trắng."""
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (100, 50, 130, 290)


def scene(x=100, length=150):
    frame = np.full((360, 480, 3), 86, np.uint8)
    frame[326:355, :200] = 225
    frame[50:140, x:x+30] = (150, 60, 30)
    frame[140:140+length, x:x+30] = 180
    return frame


def tracker():
    return CappedPen.create(scene()[50:290, 100:130])


def test_lamp_never_replaces_pen():
    p = tracker()
    assert p.update(scene(), 0., True, False) is None
    box, _ = p.update(scene(), .06, True, False)
    assert box[1] < 55 and box[3] > 280
    lamp = scene()
    lamp[:310] = 86
    for i in range(10):
        assert not p.update(lamp, .1+i*.04, True, False)


def test_ambiguous_and_duplicate_frames():
    p = tracker()
    both = np.maximum(scene(100), scene(310))
    for t in (0., .05, .10):
        assert not p.update(both, t, True, False)
    assert not p.update(scene(), .15, True, False)
    assert not p.update(scene(), .19, False, False)
    assert p.update(scene(), .22, True, False)
    assert not p.update(scene(), .41, False, False)


def test_rotated_pen_and_partial_body():
    p = tracker()
    f = np.ascontiguousarray(scene().transpose(1, 0, 2))
    assert not p.update(f, 0., True, False)
    box, _ = p.update(f, .05, True, False)
    assert box[2]-box[0] > 220 and box[3]-box[1] < 45
    f[:, 220:] = 86
    assert p.update(f, .1, True, False)
    f[:, 140:] = 86
    assert not p.update(f, .5, True, False)


@pytest.mark.parametrize('face,blocked,lag', [(False, True, 0), (True, False, 0),
                                              (False, False, 31), (False, False, -1)])
def test_background_model_and_veto(face, blocked, lag):
    o = MotionOverlay(BOX, scene())
    assert o.tracker_name == 'CappedPen'
    for i in range(3):
        f = scene()
        f[0, 0] = i
        o.observe(i, f)
        mask = np.zeros(f.shape[:2], bool)
        mask[326:355, :200] = True
        result = TrackingResult(i, mask, (0, 326, 200, 355), 8, 100)
        stamp = StampedResult(i, result, 0, input_seq=i-(lag if i == 2 else 0),
                              input_frame=f, bam_mat=face and i == 2)
        shown = o.project(stamp, f, blocked=blocked and i == 2, now=i*.05)
        if i == 1:
            assert shown.bbox[0] > 80 and not shown.mask[326:].any()
        else:
            assert shown.mask is None
        assert result.bbox == (0, 326, 200, 355)


@pytest.mark.parametrize("x", [180, 370])
def test_no_jump_on_first_selection(x):
    p = CappedPen.create(scene()[50:290, 100:130], BOX)
    for t in (0., .05, .1):
        assert not p.update(scene(x), t, True, False)


def test_detached_stripe_does_not_complete_body():
    p = tracker()
    f = scene(length=32)
    f[240:290, 100:130] = 225
    for t in (0., .05, .1):
        assert not p.update(f, t, True, False)


def test_short_fragment_expires():
    p = tracker()
    p.update(scene(), 0., True, False)
    assert p.update(scene(), .05, True, False)
    for t in (.1, .15, .2, .25):
        assert p.update(scene(length=43), t, True, False)
    assert not p.update(scene(length=43), .32, True, False)
