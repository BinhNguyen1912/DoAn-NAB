"""Khởi tạo bút lệch trong ô tối và chuyển bộ bám có xác minh."""
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (100, 50, 141, 290)


def scene(bg=75, shaft=102, x=120):
    f = np.full((360, 480, 3), bg, np.uint8)
    f[50:130, x:x+30] = (90, 34, 22)
    f[130:290, x:x+30] = shaft
    return f


def project(o, f, i, blocked=False, face=False):
    o.observe(i, f)
    result = TrackingResult(i, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -1., 100)
    stamp = StampedResult(i, result, i*.05, input_seq=i, input_frame=f, bam_mat=face)
    return o.project(stamp, f, now=i*.05, blocked=blocked)


def test_switch_requires_second_image_and_survives_light_change():
    f = scene()
    o = MotionOverlay(BOX, f)
    assert o.tracker_name == 'generic'
    project(o, f, 0)
    project(o, f.copy(), 1)
    assert o.tracker_name == 'generic'
    result = project(o, scene(76), 2)
    assert o.tracker_name == 'CappedPen' and result.mask[230, 130]
    assert project(o, scene(245, 142, 152), 3).mask[235, 162]
    assert project(o, np.full_like(f, 230), 4).mask is None


@pytest.mark.parametrize("reason", ["blocked", "face", "late", "away", "flat"])
def test_no_promotion_on_unsafe_frames(reason):
    o = MotionOverlay(BOX, scene())
    project(o, scene(), 0)
    f = scene(76)
    if reason == "away":
        f = scene(x=300)
    if reason == "flat":
        f = scene(130, 130)
    project(o, f, 16 if reason == 'late' else 1, reason == 'blocked', reason == 'face')
    assert o.tracker_name == 'generic'


def test_no_probe_for_solid_blue_or_two_caps():
    f = scene()
    f[210:290, 120:150] = (90, 34, 22)
    assert CappedPen.probe_selection(f[50:290, 100:141], BOX) is None
    f[130:290, 120:150] = (90, 34, 22)
    assert CappedPen.probe_selection(f[50:290, 100:141], BOX) is None


@pytest.mark.parametrize("locked, gap", [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize("other", [180, 300])
def test_two_pens_then_only_distractor(locked, gap, other):
    o = MotionOverlay(BOX, scene())
    project(o, scene(), 0)
    if locked:
        assert project(o, scene(77), 1).mask[220, 130]
    if gap:
        assert project(o, np.full_like(scene(), 75), 2).mask is None
    f = scene(76)
    f[:, 165:] = scene(x=other)[:, 165:]
    assert project(o, f, 3).mask is None
    for i in range(4, 8):
        assert project(o, scene(75+i, x=other), i).mask is None
    assert (o.capped is not None) == locked
    project(o, scene(75), 8)
    assert project(o, scene(78), 9).mask[220, 130]


def test_small_horizontal_streak_after_vertical_pen():
    o = MotionOverlay(BOX, scene())
    project(o, scene(), 0)
    assert project(o, scene(77), 1).mask[220, 130]
    f = np.full_like(scene(), 75)
    project(o, f.copy(), 2)
    f[140:155, 240:280] = (90, 34, 22)
    f[140:155, 280:360] = 165
    for i in range(3, 6):
        f[0, 0] = i
        assert project(o, f.copy(), i).mask is None


@pytest.mark.parametrize("gain", [.7, .8, .9, 1., 1.1])
def test_dim_selection_uses_local_brightness(gain):
    f = (scene()*gain).astype(np.uint8)
    o = MotionOverlay(BOX, f)
    project(o, f, 0)
    second = f.copy()
    second[0, 0] = 0
    assert project(o, second, 1).mask[210, 133]
    assert o.tracker_name == 'CappedPen'
