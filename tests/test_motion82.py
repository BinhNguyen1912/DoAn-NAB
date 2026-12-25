"""Chức năng: kiểm tra phần bút lộ ở mép, trước mặt và dưới tay.
Input: ảnh HSV dựng có hai tông nắp, tư thế và cờ chặn.
Output: ô và mặt nạ kiểm chứng trên từng ảnh mới.
Lưu ý: không cần webcam hoặc trọng số.
"""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.pen_continuation import PenContinuation


def scene():
    hsv = np.zeros((300, 320, 3), np.uint8)
    hsv[..., 2] = 185
    hsv[60:85, 145:163] = (116, 160, 90)
    hsv[85:111, 145:163] = (110, 160, 120)
    hsv[111:210, 145:163, 2] = 132
    pen = CappedPen(189, (116, 155, 130), 135)
    pen.signature = (117., 111.)
    pen.profile = np.linspace(159, 106, 7)
    pen.confirmed = 1.
    pen.dim_delta = 40
    pen.pose = 49., np.array([0., 1.]), np.array([153., 85.])
    return PenContinuation(), pen, hsv


def bgr(hsv):
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


@pytest.mark.parametrize("turn", range(4))
def test_follow_to_boundary_without_original_anchor(turn):
    track, pen, hsv = scene()
    hsv = hsv[:150]
    direction, point = pen.pose[1:]
    for _ in range(turn):
        x, y = point
        point = np.array([y, hsv.shape[1]-1-x])
        direction = np.array([direction[1], -direction[0]])
        hsv = np.rot90(hsv)
    pen.pose = 49., direction, point
    box, mask = track.project(pen, bgr(hsv), 1.02, True, None)
    x, y, r, b = box
    h, w = mask.shape
    assert 0 <= x < r <= w and 0 <= y < b <= h
    assert (b == h, r == w, y == 0, x == 0)[turn]
    assert np.rot90(mask, -turn)[126, 154]
    assert pen.confirmed == 1. and pen.anchor is None


def test_no_mask_on_flat_background_after_collar():
    track, pen, hsv = scene()
    hsv[119:] = (0, 0, 185)
    _, mask = track.project(pen, bgr(hsv[:160]), 1.02, True, None)
    assert mask[115, 154] and not mask[123:].any()


def test_no_box_on_detached_cap_with_flat_stripe_and_hand():
    track, pen, hsv = scene()
    hsv[111:] = (8, 110, 92)
    hsv[111:118] = (0, 0, 185)
    assert track.project(pen, bgr(hsv), 1.02, True, None) is None
    assert track.hand is None


def test_hand_keeps_length_and_excludes_skin():
    track, pen, hsv = scene()
    hsv[130:186, 110:195] = (8, 120, 100)
    box, mask = track.project(pen, bgr(hsv), 1.03, True, None)
    assert box[3] >= 195 and not mask[130:186].any()
    assert not track.project(pen, bgr(hsv), 1.15, False, None)


def test_recovery_needs_two_fresh_measurements():
    track, pen, hsv = scene()
    frame = bgr(hsv[:146])
    assert track.project(pen, frame, 1.02, True, None)
    track.clear()
    pen.blocked_anchor = pen.confirmed
    assert track.project(pen, frame, 1.08, True, None) is None
    assert track.project(pen, frame, 1.10, False, None) is None
    assert track.project(pen, np.roll(frame, 1, 1), 1.14, True, None)
    assert track.project(pen, frame[:110], 1.16, False, None) is None


@pytest.mark.parametrize("face,ok", [((100, 70, 100, 130), False), ((105, 111, 100, 129), False),
                                    ((105, 162, 100, 129), True)])
def test_face_requires_independent_shaft_and_two_images(face, ok):
    track, pen, hsv = scene()
    frame = bgr(hsv)
    assert track.project(pen, frame, 1.02, True, None, (face,)) is None
    assert track.project(pen, frame, 1.04, False, None, (face,)) is None
    hit = track.project(pen, np.roll(frame, 1, 1), 1.06, True, None, (face,))
    assert bool(hit) == ok
    if ok:
        assert not hit[1][162:].any()
        assert track.project(pen, frame, 1.07, False, None, (face,)) is None


@pytest.mark.parametrize("mode", ["second", "faded", "conflict", "early", "stale", "wrong", "flat"])
def test_no_transfer(mode):
    track, pen, hsv = scene()
    now = 1.02
    if mode == "second":
        hsv[60:90, 191:206] = (115, 160, 120)
    elif mode == "faded":
        hsv[60:111, 145:163, 1] = 90
    elif mode == "conflict":
        pen.conflict = True
    elif mode == "early":
        now = .91
    elif mode == "stale":
        now = 3.
    elif mode == "wrong":
        pen.signature = (99, 98)
    elif mode == "flat":
        hsv[111:] = (0, 0, 160)
    assert track.project(pen, bgr(hsv[:150]), now, True, None) is None


def test_tilted_close_pen_in_reverse_after_short_gap():
    track, pen, hsv = scene()
    hsv = cv2.resize(hsv, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
    pen.pose = 99., np.array([0., 1.]), np.array([307., 171.])
    hsv[340:] = (8, 130, 100)
    frame = bgr(hsv)
    first, _ = track.project(pen, frame, 1.02, True, None)
    reverse, _ = track.project(pen, frame[::-1], 1.31, True, None)
    assert first[3]-first[1] > 200 and reverse[3]-reverse[1] > 200


def test_face_requires_edges_outside_face_not_just_projected_pixels():
    track, pen, hsv = scene()
    hsv[111:150] = (0, 0, 185)
    frame = bgr(hsv)
    for now in (1.02, 1.06):
        assert track.project(pen, frame, now, True, None, ((105, 150, 100, 129),)) is None


def test_repeated_face_block_invalidates_prior_display():
    track, pen, hsv = scene()
    frame = bgr(hsv[:150])
    assert track.project(pen, frame, 1.02, True, None)
    assert track.project(pen, frame, 1.04, False, None, ((100, 70, 100, 70),)) is None
    pen.update(frame, 1.04, False, True)
    assert track.project(pen, frame, 1.06, False, None) is None


def test_near_lens_ignores_isolated_highlight_beyond_fingers():
    track, pen, hsv = scene()
    hsv = cv2.resize(hsv, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
    pen.pose = 99., np.array([0., 1.]), np.array([307., 171.])
    hsv[280:] = (8, 130, 100)
    reference, _ = track.project(pen, bgr(hsv), 1.02, True, None)
    hsv[365:380, 290:326] = (0, 0, 165)
    actual, mask = track.project(pen, bgr(hsv), 1.05, True, None)
    assert actual == reference and not mask[365:].any()
    hit = ((280, 110, 334, 295), np.zeros(hsv.shape[:2], dtype=bool))
    assert track.project(pen, bgr(hsv), 1.08, True, hit) is hit
