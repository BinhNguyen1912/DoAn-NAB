"""Hộp tai nghe sáng có đường nắp, góc ảnh và che một phần."""
import numpy as np

from src.compact_case import CompactCase


BOX = (60, 50, 160, 130)


def sample(left=60, top=50, body=235):
    frame = np.full((240, 360, 3), 80, np.uint8)
    frame[top:top+80, left:left+100] = body
    frame[top:top+25, left:left+100] = 242
    frame[top+25:top+31, left:left+100] = 119
    return frame


def tracked():
    tracker = CompactCase(BOX)
    tracker.update(sample(), 0, True, False)
    assert tracker.update(sample(), .06, True, False) == BOX
    return tracker


def test_after_loss_no_recovery_on_shirt_touching_bottom_or_corner():
    tracker = tracked()
    tracker.update(np.zeros_like(sample()), .11, True, False)
    for left in (160, 260):
        for t in (1.1, 1.16, 1.22):
            assert tracker.update(sample(left, 160), t, True, False) is None


def test_visible_case_can_reach_an_edge_before_leaving():
    tracker = tracked()
    for i, x in enumerate([46, 25, 0]):
        assert tracker.update(sample(x), .12 + i*.06, True, False) is not None
    assert tracker.update(np.zeros_like(sample()), .33, True, False) is None


def test_dim_shell_survives_bright_lid_without_drawing_over_hand():
    tracker = tracked()
    for i in range(6):
        box = tracker.update(sample(body=182), .12+i*.06, True, False)
        assert box and box[3]-box[1] >= 72
    hand = sample()
    hand[80:130, 60:160] = (85, 115, 195)
    box = tracker.update(hand, .49, True, False)
    assert box is None or box[3] <= 84


def test_rotate_slim_visible_side_and_clear_when_blocked():
    tracker = tracked()
    side = np.full_like(sample(), 75)
    side[45:135, 85:135] = 230
    side[70:75, 85:135] = 125
    for t in (.12, .18, .24):
        box = tracker.update(side, t, True, False)
        assert box and box[3]-box[1] >= 80
    assert tracker.update(side, .30, True, True) is None
    assert tracker.update(side, .33, False, False) is None


def test_white_remote_replacing_case_cannot_renew_match():
    tracker = tracked()
    remote = np.full_like(sample(), 80)
    remote[20:180, 70:150] = 228
    remote[38:75, 79:141] = 116
    for y in range(89, 175, 20):
        for x in (90, 130):
            remote[y-4:y+4, x-4:x+4] = 95
    for i in range(25):
        assert tracker.update(remote, .12+i*.06, True, False) is None
    tracker.update(sample(), 1.7, True, False)
    assert tracker.update(sample(), 1.76, True, False) == BOX
