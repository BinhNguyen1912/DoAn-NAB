"""Chức năng: kiểm tra nắp bị nhòe và tay che thân bút dưới ánh sáng thay đổi.
Input: mẫu hai tông và cảnh tổng hợp trong hệ màu HSV.
Output: ô bám tạm hoặc từ chối nếu bằng chứng không đủ.
Lưu ý: không cần webcam và không chạy SAM2.
"""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.pen_adaptive import compensate_dimming, follow


def scene(sat=56, brightness=120, hand=False):
    hsv = np.zeros((300, 320, 3), np.uint8)
    hsv[..., 2] = 185
    hsv[60:85, 145:163] = (116, sat, brightness-30)
    hsv[85:111, 145:163] = (110, sat, brightness)
    hsv[111:210, 145:163, 2] = brightness+12
    if hand:
        hsv[130:186, 110:195] = (8, 120, 100)
    pen = CappedPen(189, (116, 155, 130), 135)
    pen.signature = (117., 111.)
    pen.profile = np.linspace(159, 106, 7)
    pen.confirmed = 1.
    pen.pose = 49., np.array([0., 1.]), np.array([153., 85.])
    pen.model_hint = (109, 44, 205, 260)
    return pen, hsv


@pytest.mark.parametrize("brightness", [90, 120, 155])
@pytest.mark.parametrize("turn", [False, True])
def test_follow_faded_cap_on_current_frame(brightness, turn):
    pen, hsv = scene(brightness=brightness)
    if turn:
        hsv = np.rot90(hsv).copy()
        pen.pose = 49., np.array([1., 0.]), np.array([85., 166.])
    m = follow(pen, 1.05, hsv, None, None)
    box, mask = m.hit
    assert mask[166, 160] if turn else mask[160, 154]
    assert max(box[2]-box[0], box[3]-box[1]) >= 140
    assert not pen.backlit and pen.confirmed == 1.


def test_occluded_shaft_requires_neck_and_skin():
    pen, hsv = scene(160, hand=True)
    m = follow(pen, 1.03, hsv, None, None)
    assert m.hit[1][120, 154] and not m.hit[1][150, 154]
    hsv[111:] = (8, 120, 100)
    assert follow(pen, 1.07, hsv, m, None) is None


def test_integration_does_not_refresh_duplicate_or_cross_veto():
    pen, hsv = scene()
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    assert pen.update(frame, 1.03, True, False)
    assert pen.adaptive is not None
    assert pen.update(frame, 1.15, False, False) is None
    assert pen.update(frame, 1.2, False, True) is None
    assert pen.adaptive is None
    assert pen.update(frame, 1.23, True, False) is None


@pytest.mark.parametrize("case", ["flat", "tail", "conflict", "second", "wall", "edge", "no_hint",
                                  "veto", "late", "jump", "wrong_color", "other_tip", "no_signature"])
def test_veto(case):
    pen, hsv = scene()
    if case == "flat":
        hsv[60:111, 145:163, 2] = 120
    elif case == "tail":
        hsv[188:216, 146:162] = (112, 160, 130)
    elif case == "second":
        hsv[90:143, 100:113] = (111, 165, 105)
    elif case == "wall":
        hsv[111:] = (0, 0, 145)
    elif case == "edge":
        hsv[111:, :154] = (0, 0, 100)
        hsv[111:, 154:] = (0, 0, 155)
    elif case == "no_hint":
        pen.model_hint = None
    elif case == "conflict":
        pen.conflict = (pen.pose[2], 49., [])
    elif case == "veto":
        pen.blocked_anchor = 1.
    elif case == "jump":
        hsv = np.roll(hsv, 140, axis=1)
    elif case == "late":
        pen.confirmed = .1
    elif case == "wrong_color":
        hsv[60:111, 145:163, 0] = 100
    elif case == "other_tip":
        pen.other_tip_at = 1.
    else:
        pen.signature = None
    assert follow(pen, 1.05, hsv, None, None) is None


@pytest.mark.parametrize("above", [True, False])
def test_pale_second_end_blocks_reacquisition(above):
    pen, hsv = scene(165)
    hsv = np.pad(hsv, ((160, 0), (0, 0), (0, 0)), mode="edge")
    start = 95 if above else 365
    hsv[start:start+48, 146:162] = (113, 62, 119)
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    pen.model_hint = (120, 210, 175, 385)
    assert pen.update(frame, 5., True, False) is None
    assert pen.other_tip_at == 5.
    assert pen.update(np.roll(frame, 2, axis=1), 5.06, True, False) is None


def test_old_position_outside_resized_frame():
    pen, hsv = scene()
    pen.pose = 40., np.array([0., 1.]), np.array([573., 320.])
    assert pen.update(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), 1.03, True, False) is None


def test_pale_hand_cannot_supply_shaft():
    pen, hsv = scene()
    hsv[111:210, 145:163] = (8, 38, 145)
    assert pen.update(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), 1.03, True, False) is None


def test_no_mask_on_background_beyond_fingers():
    pen, hsv = scene(160, hand=True)
    hsv[154:] = (0, 0, 185)
    box, mask = follow(pen, 1.03, hsv, None, None).hit
    assert box[3] > 185 and mask[120, 154] and not mask[154:].any()


def test_dimming_compensates_only_uniform_change_without_relearning():
    _, hsv = scene()
    raw = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    _, ref = compensate_dimming(raw, None)
    dim = cv2.convertScaleAbs(raw, alpha=.75)
    saved = dim.copy()
    fixed, same = compensate_dimming(dim, ref)
    assert same is ref and np.array_equal(dim, saved)
    assert cv2.norm(fixed, raw, cv2.NORM_INF) <= 2
    for alpha in (.55, .95, 1.25):
        frame = cv2.convertScaleAbs(raw, alpha=alpha)
        assert compensate_dimming(frame, ref)[0] is frame
    dim[:180] = raw[:180]
    assert compensate_dimming(dim, ref)[0] is dim
    dim[:180] = cv2.convertScaleAbs(raw[:180], alpha=.5)
    assert compensate_dimming(dim, ref)[0] is dim


def test_no_exposure_reference_from_repeated_or_blocked_image():
    pen, hsv = scene()
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    pen.update(frame, 1.02, False, False)
    pen.update(frame, 1.04, True, True)
    assert pen.exposure is None
    pen.update(frame, 1.05, True, False)
    assert pen.exposure is not None
    cropped = frame[:150]
    original, resized = compensate_dimming(cropped, pen.exposure)
    assert original is cropped and resized.shape != pen.exposure.shape


@pytest.mark.parametrize("sat", [62, 82, 103])
def test_dimming_keeps_bright_second_blue_end(sat):
    pen, hsv = scene(165)
    hsv = np.pad(hsv, ((160, 0), (0, 0), (0, 0)), mode="edge")
    _, pen.exposure = compensate_dimming(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), None)
    hsv[..., 2] = hsv[..., 2]*.75
    hsv[365:413, 146:162] = (113, sat, 255)
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    pen.model_hint = (120, 210, 175, 385)
    for i, now in enumerate([5., 5.06, 5.12]):
        frame[0, 0] = i
        assert pen.update(frame, now, True, False) is None
        assert pen.other_tip_at == now
