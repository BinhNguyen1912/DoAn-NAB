"""Hộp nhỏ, sáng màu. Tách quyết định hiện hộp khỏi dự đoán của SAM 2."""
import cv2
import numpy as np

from src.compact_case import CompactCase
from src.motion_overlay import MotionOverlay

BOX = (60, 50, 160, 130)


def sample(x=60, lid=True):
    f = np.full((240, 360, 3), 83, np.uint8)
    f[50:130, x:x+100] = 239
    if lid:
        f[75:81, x:x+100] = 133
    return f


def tracker():
    case = MotionOverlay(BOX, sample()).case
    assert case is not None
    return case


def test_plain_selection_keeps_generic_tracker():
    assert CompactCase.create(sample(lid=False)[50:130, 60:160], BOX) is None


def test_confirm_only_distinct_images_after_return():
    case = tracker()
    frame = sample()
    assert case.update(frame, 0, True, False) is None
    assert case.update(frame, .03, False, False) is None
    assert case.update(frame, .06, True, False) == BOX
    assert case.update(frame, .09, False, False) == BOX
    assert case.update(frame, .12, False, True) is None
    assert case.update(frame, .15, False, False) is None
    assert case.update(sample(220), 1.5, True, False) is None
    assert case.update(sample(220), 1.56, True, False) == (220, 50, 320, 130)


def test_no_box_on_white_remote_or_shirt():
    case = tracker()
    case.update(sample(), 0, True, False)
    case.update(sample(), .06, True, False)
    for i in range(24):
        f = np.full_like(sample(), 82)
        if i < 12:
            f[20:225, 65:155] = 227
            f[40:85, 75:145] = 125
            for y in range(100, 208, 22):
                cv2.circle(f, (110, y), 6, (90, 90, 90), -1)
        else:
            f[185:, 20:350] = 245
        assert case.update(f, .12 + i*.06, True, False) is None


def test_hand_covers_top_without_old_box_persisting_on_empty_frame():
    case = tracker()
    case.update(sample(), 0, True, False)
    case.update(sample(), .06, True, False)
    frame = sample()
    frame[50:89, 60:160] = (95, 140, 204)
    for i in range(8):
        box = case.update(frame, .12 + i*.06, True, False)
        assert box and box[1] >= 86 and box[3] <= 132
    assert case.update(np.zeros_like(frame), .65, True, False) is None


def test_return_requires_lid_not_just_another_white_rectangle():
    case = tracker()
    for i in range(3):
        case.update(sample(), i*.06, True, False)
    assert case.update(sample(), .42, False, False) is None
    for i in range(8):
        assert case.update(sample(220, lid=False), 1+i*.06, True, False) is None


def test_respect_selection_then_decline_two_equivalent_candidates():
    case = tracker()
    pair = np.maximum(sample(), sample(220))
    case.update(pair, 0, True, False)
    assert case.update(pair, .06, True, False) == BOX
    assert case.update(np.zeros_like(pair), .12, True, False) is None
    for t in (1.2, 1.26, 1.32):
        assert case.update(pair, t, True, False) is None
    assert case.update(sample(220), 1.38, True, False) is None
    assert case.update(sample(220), 1.44, True, False) == (220, 50, 320, 130)


def test_near_plain_replacement_cannot_renew_lid_evidence():
    case = tracker()
    case.update(sample(), 0, True, False)
    assert case.update(sample(), .05, True, False) == BOX
    for i in range(1, 24):
        box = case.update(sample(lid=False), .05+i*.05, True, False)
    assert box is None


def test_dim_case_makes_a_brighter_duplicate_ambiguous_after_loss():
    case = tracker()
    case.update(sample(), 0, True, False)
    case.update(sample(), .05, True, False)
    case.update(np.zeros_like(sample()), .1, True, False)
    pair = np.maximum(np.minimum(sample(), 205), sample(220))
    for t in (1.1, 1.16, 1.22):
        assert case.update(pair, t, True, False) is None


def test_yellow_lid_cannot_replace_white_case():
    case = tracker()
    case.update(sample(), 0, True, False)
    case.update(sample(), .05, True, False)
    yellow = sample()
    yellow[50:130, 60:160] = (80, 240, 240)
    yellow[75:81, 60:160] = 95
    for t in (.11, .17, .23, .29):
        assert case.update(yellow, t, True, False) is None
