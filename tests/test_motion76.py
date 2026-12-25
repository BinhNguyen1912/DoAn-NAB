"""Motion 76 — bút nhỏ trước tường, xoay quanh tay và chặn mặt."""
from dataclasses import replace

import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


def tracker(size, center):
    pen = CappedPen(219, (113, 170, 185), 235)
    pen.scale_delta = pen.dim_delta = 42.
    pen.confirmed = .1
    pen.profile = np.linspace(150, 190, 7)
    pen.far_ready = True
    pen.pose = size, np.array([0., 1.]), np.array(center, float)
    pen.last = .1, pen.pose[2], size, pen.pose[1], 2.35
    return pen


def small(delta=10):
    f = np.full((320, 320, 3), 130, np.uint8)
    f[108:120, 155:165] = (105, 43, 23)
    f[120:132, 155:165] = (152, 62, 30)
    f[132:181, 155:165] = 130+delta
    return f


@pytest.mark.parametrize("delta", [7, 10, 13])
def test_small_pen_on_wall(delta):
    pen = tracker(24., (160, 120))
    f = small(delta)
    hit = pen.update(f, .16, True, False)
    assert hit and hit[1][170, 160]
    assert not pen.update(f, .31, False, False)


@pytest.mark.parametrize("case", ["wall", "wide_spots", "spots", "line", "tail", "other", "flat", "late", "blocked", "reverse"])
def test_small_pen_needs_matching_cap_and_body(case):
    pen = tracker(24., (160, 120))
    f = small()
    if case == "wide_spots":
        f = small(0)
        f[137:146, 155:165] = 148
        f[170:179, 155:165] = 148
    if case == "spots":
        f = small(0)
        f[137:143, 155:165] = 148
        f[170:176, 155:165] = 148
    if case == "line":
        f = small(0)
        f[132:181, 160] = 149
    if case == "wall":
        f[132:] = 130
    if case == "tail":
        f[167:192, 154:166] = (170, 124, 102)
    if case == "other":
        f[:, 210:230] = f[:, 150:170]
    if case == "flat":
        f[108:132, 155:165] = (150, 63, 30)
    if case == "reverse":
        f[108:132] = f[108:132][::-1]
    assert pen.update(f, 1.5 if case == "late" else .16, True, case == "blocked") is None


def test_far_jump_needs_another_measurement():
    pen = tracker(24., (160, 120))
    assert not pen.update(np.full_like(small(), 130), .15, True, False)
    shifted = np.roll(small(), 140, axis=1)
    assert not pen.update(shifted, .78, True, False)
    assert pen.confirmed == .1
    assert pen.update(shifted, .82, True, False)


def rotating():
    f = np.full((400, 400, 3), 108, np.uint8)
    f[186:214, 50:110] = (150, 115, 108)
    f[189:211, 110:222] = 216
    return f


def test_rotation_remeasures_shaft_without_extending_lock():
    pen = tracker(60., (182, 98))
    f = rotating()
    hit = pen.update(f, .16, True, False)
    assert hit and hit[1][200, 193] and not hit[1][100, 182]
    assert pen.bridged and pen.confirmed == .1
    assert not pen.update(f, .3, False, False)


@pytest.mark.parametrize("case", ["no_shaft", "tail", "late", "conflict"])
def test_rotation_rejects_unverified_pen(case):
    pen = tracker(60., (182, 98))
    f = rotating()
    if case == "no_shaft":
        f[:, 110:] = 108
    if case == "tail":
        f[190:210, 187:220] = (166, 123, 107)
    if case == "conflict":
        pen.conflict = pen.pose[2], 60., []
    assert not pen.update(f, .41 if case == "late" else .16, True, False)


def face_scene():
    f = np.full((400, 480, 3), 92, np.uint8)
    f[80:120, 105:135] = (145, 53, 23)
    f[120:160, 105:135] = (198, 112, 53)
    f[160:320, 105:135] = 233
    box = (101, 80, 139, 320)
    overlay = MotionOverlay(box, f)
    mask = np.zeros(f.shape[:2], bool)
    mask[80:320, 105:135] = True
    for i in range(4):
        frame = f.copy()
        frame[0, 0] = i
        overlay.observe(i, frame)
        stamp = StampedResult(i, TrackingResult(i, mask, box, 5., 100), i/30,
                              input_seq=i, input_frame=frame)
        overlay.project(stamp, frame, now=i/30)
    assert overlay.capped and overlay.capped.last
    overlay.observe(4, f)
    face = (260, 120, 130, 150)
    wrong = replace(stamp.result, bbox=(260, 120, 390, 270), mask=np.ones_like(mask))
    return overlay, f, replace(stamp, seq=4, input_seq=4, input_frame=f, result=wrong,
                               bam_mat=True, face_seq=4, faces=(face,), computed_at=4/30)


def test_face_separate_from_pen():
    overlay, f, stamp = face_scene()
    hit = overlay.project(stamp, f, now=4/30)
    assert overlay.reason == "capped_off_face"
    assert hit.mask[200, 120] and not hit.mask[:, 250:].any()
    assert stamp.bam_mat and stamp.result.mask.all()
    assert overlay.project(stamp, f, now=5/30).mask is not None
    assert overlay.project(stamp, f, now=9/30).mask is None


@pytest.mark.parametrize("case", ["overlap", "invalid", "missing", "old", "switch", "blocked", "vanished"])
def test_face_rejects_unsafe_candidate(case):
    overlay, f, stamp = face_scene()
    if case == "overlap":
        stamp = replace(stamp, faces=stamp.faces+((70, 80, 130, 180),))
    if case == "invalid":
        stamp = replace(stamp, faces=((np.nan, 70, 132, 142),))
    if case == "missing":
        stamp = replace(stamp, faces=())
    if case == "old":
        overlay.observe(18, f)
    if case == "vanished":
        f = np.full_like(f, 92)
    previous = overlay.capped.confirmed
    hit = overlay.project(stamp, f, now=4/30, blocked=case == "blocked", model_switch=case == "switch")
    assert hit.mask is None and overlay.reason == "blocked"
    assert overlay.capped.confirmed == previous
