"""Bút lệch tâm trong ô rộng, vẫn phải xác minh trước khi đổi bộ bám."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (100, 50, 162, 282)


def scene(x=132):
    frame = np.full((360, 480, 3), 72, np.uint8)
    colors = cv2.cvtColor(np.uint8([[[115, 185, 85], [115, 185, 145]]]),
                          cv2.COLOR_HSV2BGR)[0]
    frame[50:91, x:x+28] = colors[0]
    frame[91:135, x:x+28] = colors[1]
    frame[135:282, x:x+28] = np.linspace(125, 165, 28, dtype=np.uint8)[None, :, None]
    return frame


def project(overlay, frame, i, *, wrong=False, weak=False, missing=False, partial=False, block=False, face=False, switch=False):
    mask = np.zeros(frame.shape[:2], bool)
    x = 300 if wrong else 132
    mask[50:282, x:x+28] = True
    if partial:
        mask[130:] = False
    result = TrackingResult(i, None if missing else mask, (x, 50, x+28, 282), 0. if weak else 5., 100)
    stamp = StampedResult(i, result, i*.05, input_seq=i, input_frame=frame, bam_mat=face)
    overlay.observe(i, frame)
    return overlay.project(stamp, frame, now=i*.05, blocked=block, model_switch=switch)


@pytest.mark.parametrize("horizontal", [False, True])
@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("left", [80, 100])
def test_fit_coordinates_and_cap_profile(horizontal, flip, left):
    patch = scene()[50:282, left:162]
    if flip:
        patch = patch[::-1]
    box = (left, 50, 162, 282)
    expected = [[132, 50], [160, 282]]
    if horizontal:
        patch = patch.transpose(1, 0, 2)
        box = (50, left, 282, 162)
        expected = [[50, 132], [282, 160]]
    p = CappedPen.probe_selection(patch, box)
    assert p.fitted and p.cap_delta > 20
    assert p.origin.tolist() == expected


def test_promote_only_after_two_distinct_frames():
    f = scene()
    o = MotionOverlay(BOX, f)
    assert o.tracker_name == 'generic'
    project(o, f, 0)
    project(o, f.copy(), 1)
    assert o.tracker_name == 'generic'
    shown = project(o, scene(131), 2)
    assert o.tracker_name == 'CappedPen'
    assert shown.mask[200, 145] and not shown.mask[200, 108]
    gone = project(o, np.full_like(f, 115), 3)
    assert gone.mask is None


@pytest.mark.parametrize("flag", ["wrong", "weak", "missing", "partial", "block", "face", "switch"])
def test_no_promotion_when_evidence_disagrees(flag):
    o = MotionOverlay(BOX, scene())
    project(o, scene(), 0, **{flag: True})
    for i in range(1, 4):
        project(o, scene(132-i), i)
    assert o.capped is None


def test_competing_caps_do_not_fit():
    f = scene()
    f[:, 100:126] = f[:, 132:158]
    assert CappedPen.probe_selection(f[50:282, 100:162], BOX) is None
