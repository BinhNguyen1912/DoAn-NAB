"""Khởi tạo khi bút rời ô chọn trong lúc SAM2 xử lý ảnh đầu."""
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (100, 50, 130, 290)


def scene(x, y=50):
    frame = np.full((360, 480, 3), 72, np.uint8)
    frame[y:y+80, x:x+30] = (170, 65, 25)
    frame[y+80:y+240, x:x+30] = np.linspace(145, 212, 30, dtype=np.uint8)[None, :, None]
    return frame


def project(o, i, frame, hint, *, weak=False, stale=False, face=False, blocked=False, switch=False):
    x, y, r, b = hint
    mask = np.zeros(frame.shape[:2], bool)
    mask[y:b, x:r] = True
    result = TrackingResult(i, mask, hint, .5 if weak else 6., 100)
    now = i*.05
    stamp = StampedResult(i, result, now-(.6 if stale else .1),
                          input_seq=i, input_frame=frame, bam_mat=face)
    o.observe(i, frame)
    return o.project(stamp, frame, blocked=blocked, model_switch=switch, now=now)


@pytest.mark.parametrize('horizontal', [True, False])
def test_user_moves_before_first_render(horizontal):
    def orient(frame, box):
        x, y, r, b = box
        if horizontal:
            return frame.transpose(1, 0, 2).copy(), (y, x, b, r)
        return frame, box

    f, box = orient(scene(100), BOX)
    o = MotionOverlay(box, f)
    for i in range(4):
        x = 159+4*i
        frame, hint = orient(scene(x), (x-8, 50, x+29, 290))
        hit = project(o, i, frame, hint, stale=i == 0)
        if i < 2:
            assert hit.mask is None
        else:
            mask = hit.mask.T if horizontal else hit.mask
            assert mask[170, x+15] and not mask[170, 115]
    assert o.capped.origin.ravel().tolist() == list(box)


@pytest.mark.parametrize("reason", ["weak", "stale", "face", "blocked", "switch",
                                    "wrong", "far", "wall", "plain", "two"])
def test_no_blind_jump(reason):
    o = MotionOverlay(BOX, scene(100))
    for i in range(4):
        x = (320 if reason == "far" else 155)+i
        f = scene(x)
        hint = (x, 50, x+30, 290)
        if reason == "wrong":
            hint = BOX
        if reason == "wall":
            f[130:] = 155
        if reason == "plain":
            f[130:290, x:x+30] = 175
        if reason == "two":
            f[:, 100:130] = scene(100)[:, 100:130]
        flags = {reason: True} if reason in ("weak", "stale", "face", "blocked", "switch") else {}
        assert project(o, i, f, hint, **flags).mask is None
        assert o.capped.confirmed is None


def test_late_recovery_with_original_appearance():
    o = MotionOverlay(BOX, scene(100))
    for i in range(4):
        assert project(o, i, scene(160+i), BOX, weak=True).mask is None
    assert project(o, 30, scene(145), (143, 50, 180, 290)).mask is None
    hit = project(o, 31, scene(147), (145, 50, 182, 290))
    assert hit.mask[200, 160]


def test_shifted_seed_is_local_and_checked():
    f = scene(128)
    box = (95, 50, 135, 290)
    hint = (110, 50, 155, 290)
    o = MotionOverlay(box, f)
    assert o.tracker_name == "generic"
    project(o, 0, f, hint)
    assert o.tracker_name == "generic"
    project(o, 1, scene(129), hint)
    assert o.tracker_name == "CappedPen"
    mask = np.zeros(f.shape[:2], bool)
    mask[:, 245:275] = True
    distant = TrackingResult(0, mask, (245, 50, 275, 290), 10., 100)
    assert CappedPen.probe_motion(scene(245), box, distant) is None


def test_two_shifted_pens_before_first_lock():
    o = MotionOverlay(BOX, scene(100))
    for i in range(6):
        f = scene(205+i)
        if i < 3:
            f[:, :200] = scene(155+i)[:, :200]
        hit = project(o, i, f, (205+i, 50, 235+i, 290))
        assert hit.mask is None and o.capped.confirmed is None
    project(o, 6, scene(100), BOX)
    assert project(o, 7, scene(101), BOX).mask[200, 115]


@pytest.mark.parametrize("level", [72, 180])
def test_selection_on_background_cannot_pick_adjacent_pen(level):
    box = (95, 50, 135, 290)
    f = scene(135)
    f[:, :135] = level
    o = MotionOverlay(box, f)
    for i in range(4):
        f = scene(135+i)
        f[:, :135] = level
        project(o, i, f, (116+i, 50, 165+i, 290))
        assert o.capped is None
