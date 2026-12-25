"""Motion 77 — tìm lại bút ngoài mặt và theo thân dưới tay."""
from dataclasses import replace

import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


def lost():
    frame = np.full((400, 480, 3), 92, np.uint8)
    frame[80:120, 105:135] = (145, 53, 23)
    frame[120:160, 105:135] = (198, 112, 53)
    frame[160:320, 105:135] = 233
    box = (101, 80, 139, 320)
    overlay = MotionOverlay(box, frame)
    model = TrackingResult(1, np.ones(frame.shape[:2], bool), box, 5., 100)
    for i in range(4):
        image = frame.copy()
        image[0, 0] = i
        overlay.observe(i, image)
        stamp = StampedResult(i, model, i/30, input_seq=i, input_frame=image)
        overlay.project(stamp, image, now=i/30)
    assert overlay.capped.last
    overlay.capped.update(frame, .2, True, True)
    wrong = replace(model, bbox=(260, 260, 390, 399))
    return overlay, frame, replace(stamp, seq=30, input_seq=30, input_frame=frame, result=wrong,
                                    bam_mat=True, face_seq=30, faces=((260, 260, 130, 150),), computed_at=1.)


def test_return_requires_two_new_measurements():
    overlay, frame, stamp = lost()
    before = overlay.capped.confirmed
    overlay.observe(30, frame)
    assert overlay.project(stamp, frame, now=1.).mask is None
    assert overlay.face_pending is not None
    assert overlay.project(stamp, frame, now=1.01).mask is None
    assert overlay.capped.confirmed == before
    image = np.roll(frame, 5, axis=1)
    overlay.observe(31, image)
    result = overlay.project(stamp, image, now=1.04)
    assert overlay.reason == 'capped_off_face'
    assert result.mask[205, 125] and not result.mask[:, 250:].any()
    assert overlay.capped.confirmed == 1.04 and overlay.face_pending is None
    assert stamp.result.mask.all() and stamp.bam_mat


@pytest.mark.parametrize("case", ["face", "blue_tail", "flat", "late", "stale", "blocked", "switch", "jump", "blank"])
def test_invalid_second_image_cannot_unlock(case):
    overlay, frame, stamp = lost()
    before = overlay.capped.confirmed
    overlay.observe(30, frame)
    overlay.project(stamp, frame, now=1.)
    image = np.roll(frame, 140 if case == "jump" else 6, axis=1)
    if case == "face":
        stamp = replace(stamp, faces=stamp.faces+((75, 120, 120, 150),))
    if case == "flat":
        image[80:160, 111:141] = (147, 62, 23)
    if case == "blue_tail":
        image[285:360, 111:141] = (168, 96, 43)
    if case == "blank":
        image[:] = 80
    overlay.observe(44 if case == "stale" else 31, image)
    result = overlay.project(stamp, image, now=1.25 if case == "late" else 1.04,
                             blocked=case == "blocked", model_switch=case == "switch")
    assert result.mask is None and overlay.capped.confirmed == before


def covered():
    pen = CappedPen(190, (114, 168, 130), 140)
    pen.cap_delta = pen.dim_delta = 32.
    pen.profile = np.linspace(140, 100, 7)
    pen.confirmed = 1.
    frame = np.full((400, 480, 3), 145, np.uint8)
    frame[80:201, 100:240] = (66, 85, 123)
    frame[201:289, 154:174] = np.linspace(146, 78, 20)[None, :, None]
    pen.hand_pose = 1., 1., np.array([164., 289.]), np.array([0., 1.]), 55., 20., 2.43
    return pen, frame


def test_shaft_keeps_length_but_does_not_learn_hand():
    pen, frame = covered()
    box, mask = pen.update(frame, 1.05, True, False)
    assert 139 <= box[3]-box[1] <= 190
    assert mask[240, 164] and not mask[:180].any()
    assert pen.confirmed == 1. and pen.anchor is None and not pen.warning_ok
    assert not pen.update(frame, 1.2, False, False)


@pytest.mark.parametrize("case", ["absent", "no_hand", "blocked", "expired", "other_tip", "tail", "gap", "split", "jump", "short_blue", "bright"])
def test_shaft_needs_continuity_and_hand(case):
    pen, frame = covered()
    if case == "short_blue":
        frame[289:305, 154:174] = (177, 93, 36)
    if case == "bright":
        frame[201:289, 154:174] += 80
    if case == "split":
        frame[238:263] = 145
    if case == "jump":
        frame = np.roll(frame, 110, axis=1)
    if case == "absent":
        frame[201:] = 145
    if case == "no_hand":
        frame[:201] = 145
    if case == "tail":
        frame[270:310, 154:174] = (177, 93, 36)
    if case == "other_tip":
        pen.other_tip_at = 1.
    if case == "expired":
        pen.hand_pose = (-5., *pen.hand_pose[1:])
    assert pen.update(frame, 1.6 if case == "gap" else 1.04, True, case == "blocked") is None
    assert pen.confirmed == 1.


@pytest.mark.parametrize("with_pose", [True, False])
def test_short_blue_tail_also_blocks_bright_shaft_fallback(with_pose):
    pen, frame = covered()
    if not with_pose:
        pen.hand_pose = None
    pen.body_ref = 1., np.array([164., 240.6]), np.array([0., 1.]), 55., 20.
    pen.profile = np.linspace(170, 138, 7)
    frame[201:] = 92
    frame[201:289, 154:174] = np.linspace(176, 132, 20)[None, :, None]
    frame[289:305, 154:174] = (177, 93, 36)
    assert pen.update(frame, 1.04, True, False) is None
    assert not pen.warning_ok and pen.body_ref is None


@pytest.mark.parametrize("case", ["clear", "overlap", "late", "hard", "switch", "other"])
def test_hand_continuation_respects_face_and_veto(case):
    overlay, _, stamp = lost()
    pen, image = covered()
    overlay.capped = pen
    pen.hand_pose = .9, 1., *pen.hand_pose[2:]
    if case == "overlap":
        stamp = replace(stamp, faces=((135, 220, 135, 150),))
    if case == "other":
        image[289:305, 154:174] = (177, 93, 36)
    overlay.observe(30, image)
    result = overlay.project(stamp, image, now=1.41 if case == "late" else 1.04,
                             blocked=case == "hard", model_switch=case == "switch")
    if case == "clear":
        assert result.mask[240, 164] and not result.mask[:180].any()
        assert overlay.reason == "capped_off_face"
    elif case == "overlap":
        assert result.mask is None and overlay.capped.hand_pose[1] == 1.
        assert overlay.capped.body_hit is None
    else:
        assert result.mask is None and overlay.capped.hand_pose is None
    assert overlay.capped.confirmed == 1.


def test_blank_face_block_cannot_extend_hand_grace():
    overlay, _, stamp = lost()
    pen, image = covered()
    overlay.capped = pen
    pen.hand_pose = .9, 1., *pen.hand_pose[2:]
    overlay.observe(30, image)
    assert overlay.project(stamp, np.full_like(image, 130), now=1.04).mask is None
    assert pen.hand_pose[1] == 1.
    overlay.observe(31, image)
    assert overlay.project(stamp, image, now=1.08).mask is not None


@pytest.mark.parametrize("tail", [(55, 47, 42), (66, 49, 48)])
def test_dim_reflection_beside_bright_shaft_is_not_a_second_pen(tail):
    # Thân sáng trước tóc tối khi không có tư thế nắp gần đây (clip 56).
    pen, frame = covered()
    pen.hand_pose = None
    pen.body_ref = 1., np.array([164., 240.6]), np.array([0., 1.]), 55., 20.
    pen.profile = np.linspace(170, 138, 7)
    frame[201:] = 92
    frame[201:289, 154:174] = np.linspace(176, 132, 20)[None, :, None]
    frame[289:305, 154:174] = tail
    assert pen.update(frame, 1.04, True, False) is not None
