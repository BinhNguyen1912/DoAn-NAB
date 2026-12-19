"""Bám đoạn thân còn nhìn thấy, không dùng ảnh cũ để nhận lại."""
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (100, 50, 130, 290)


def scene(x=100, covered=False):
    f = np.full((360, 480, 3), 95, np.uint8)
    f[50:140, x:x+30] = (150, 60, 30)
    f[140:290, x:x+30] = np.linspace(145, 235, 30).astype(np.uint8)[None, :, None]
    if covered:
        f[40:165, x-30:x+60] = (77, 103, 161)
    return f


def locked():
    p = CappedPen.create(scene()[50:290, 100:130], BOX)
    p.update(scene(), 0, True, False)
    assert p.update(scene(), .05, True, False)
    return p


def test_body_moves_with_hand_and_expires():
    p = locked()
    for i in range(1, 49):
        x = 100+2*i
        hit = p.update(scene(x, True), .05+i*.05, True, False)
        assert hit is not None
        if i > 34:
            assert hit[1][222, x+12] and not hit[1][100, x+12]
    assert p.confirmed == .05
    assert not p.update(scene(x, True), 2.8, False, False)
    assert not p.update(scene(x, True), 3., True, False)


@pytest.mark.parametrize("case", ["background", "uniform", "blocked", "no_hand"])
def test_no_neutral_stripe_or_hand_only(case):
    p = locked()
    f = scene(103, True)
    if case == "background":
        f[165:] = 95
    elif case == "uniform":
        f[165:290, 103:133] = 210
    elif case == "no_hand":
        f[:165] = 95
    assert not p.update(f, .24, True, case == "blocked")


@pytest.mark.parametrize("case", ["warning", "face", "stale", "veto", "absent"])
def test_warning_is_never_a_solid_confirmation(case):
    o = MotionOverlay(BOX, scene())
    for i in range(3):
        f = scene(100+i)
        if i == 2 and case == "absent":
            f[:] = 100
        o.observe(i, f)
        result = TrackingResult(i, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -1., 100)
        stamp = StampedResult(i, result, i*.05, input_seq=-31 if i == 2 and case == "stale" else i,
                              input_frame=f, bam_mat=i == 2 and case == "face")
        shown = o.project(stamp, f, now=i*.05, blocked=i == 2 and case == "veto", model_switch=i == 2)
    if case == "warning":
        assert o.reason == "pen_warning" and shown.mask[200, 115]
    else:
        assert shown.mask is None
    assert not result.mask.any()


def test_warning_then_duplicate_does_not_promote():
    o = MotionOverlay(BOX, scene())
    for i in range(4):
        f = scene(100+min(i, 2))
        o.observe(i, f)
        result = TrackingResult(i, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -1., 100)
        stamp = StampedResult(i, result, i*.05, input_seq=i, input_frame=f)
        shown = o.project(stamp, f, now=i*.05, model_switch=i == 2)
        if i == 2:
            assert shown.mask is not None and o.reason == 'pen_warning'
            assert o.capped.confirmed == .05
    assert shown.mask is None


def test_ambiguous_body_cannot_recover_after_conflict():
    p = locked()
    p.backlit = True
    f = scene()
    f[:, 170:] = scene(190)[:, 170:]
    assert not p.update(f, .11, True, False)
    assert p.body_ref is None
    assert not p.update(scene(100, True), .15, True, False)


def test_warning_keeps_conflict_when_only_other_pen_returns():
    o = MotionOverlay(BOX, scene())
    for i in range(6):
        f = scene(100+i if i < 3 else 160+i)
        if i == 2:
            f[:, 150:] = scene(162)[:, 150:]
        o.observe(i, f)
        result = TrackingResult(i, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -1., 100)
        stamp = StampedResult(i, result, i*.05, input_seq=i, input_frame=f)
        shown = o.project(stamp, f, now=i*.05, model_switch=i == 2)
        if i >= 2:
            assert shown.mask is None
