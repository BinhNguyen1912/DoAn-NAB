"""Bút trắng ở xa bị che giữa thân, xoay nhanh và đổi bút."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


BLUE = cv2.cvtColor(np.uint8([[[113, 180, 148]]]), cv2.COLOR_HSV2BGR)[0, 0]


def scene(small=False):
    f = np.full((420, 420, 3), 83, np.uint8)
    length, radius = (23, 5) if small else (72, 13)
    f[111:111+length, 205-radius:205+radius] = BLUE
    f[111+length:111+3*length, 205-radius:205+radius] = 212
    return f


def locked():
    f = scene()
    p = CappedPen.create(f[107:333, 185:225], (185, 107, 225, 333))
    for i in range(3):
        hit = p.update(f, .04*i, True, False)
    assert hit
    return p


@pytest.mark.parametrize("rotation", range(4))
@pytest.mark.parametrize("case", ["hand", "no_tail", "off_axis", "blue_tip", "blocked"])
def test_partial_shaft(rotation, case):
    p = locked()
    f = scene(small=True)
    for t in (.4, .44, .48):
        hit = p.update(np.rot90(f, rotation).copy(), t, True, False)
    assert hit
    f[148:161, 190:220] = (65, 82, 123)
    if case in ("no_tail", "off_axis"):
        f[161:] = 83
        if case == "off_axis":
            f[161:180, 215:225] = 212
    if case == "blue_tip":
        f[180:201, 200:210] = BLUE
    frame = np.rot90(f, rotation).copy()
    for t in (.52, .56, .60):
        hit = p.update(frame, t, True, case == "blocked")
        if case == "hand":
            assert hit and np.rot90(hit[1], -rotation)[174, 205]
        else:
            assert not hit
    assert not p.update(frame, .73, False, False)


@pytest.mark.parametrize("angle", [-55, 0, 55])
@pytest.mark.parametrize("case", ["turn", "late", "no_body", "conflict"])
def test_blurred_turn(angle, case):
    p = locked()
    f = scene()
    f[111:183, 185:225] = BLUE
    if case == "no_body":
        f[183:] = 83
    if case == "conflict":
        p.conflict = (p.last[1], [])
    mat = cv2.getRotationMatrix2D((205, 147), angle, 1.)
    f = cv2.warpAffine(f, mat, (420, 420))
    time = .27 if case == "late" else .12
    hit = p._turning(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), np.array([205., 147.]), 72., time)
    if case == "turn":
        assert hit and hit[0] @ mat[:, 1] > .97
        assert abs(hit[1]-p.last[4]) <= .121
    else:
        assert hit is None


def test_turn_must_not_refresh_confirmation():
    p = locked()
    p.scale_delta = 28.
    f = scene()
    f[111:183, 183:227] = BLUE
    start = p.confirmed
    for t in (.12, .16, .20):
        hit = p.update(f, t, True, False)
        assert hit and hit[1][310, 205] and p.bridged
        assert p.confirmed == start
    assert p.update(f, .33, False, False) is None


@pytest.mark.parametrize("saturation", [65, 180])
@pytest.mark.parametrize("cap_radius", [20, 24])
def test_second_tip_cannot_fall_back_to_normal_shaft(saturation, cap_radius):
    p = locked()
    p.scale_delta = 28.
    f = scene()
    f[111:183, 205-cap_radius:205+cap_radius] = BLUE
    pale = cv2.cvtColor(np.uint8([[[113, saturation, 186]]]), cv2.COLOR_HSV2BGR)[0, 0]
    f[330:380, 185:225] = pale
    start = p.confirmed
    for t in (.12, .16, .20, .24, .28):
        assert p.update(f, t, True, False) is None
        assert p.confirmed == start


@pytest.mark.parametrize("color", [(83, 83, 83), (60, 70, 83)])
def test_dark_background_between_two_white_patches_cannot_reacquire(color):
    p = locked()
    f = scene(small=True)
    f[153:163] = 83
    f[np.all(f == 83, axis=2)] = color
    for t in (1., 1.04, 1.08):
        assert p.update(f, t, True, False) is None


@pytest.mark.parametrize("shift,delay,accept", [(5, .08, True), (95, .08, False), (0, .2, False)])
def test_brief_block_requires_fresh_body_near_previous_cap(shift, delay, accept):
    p = locked()
    p.scale_delta = 28.
    f = np.roll(scene(), shift, axis=1)
    assert p.update(f, .12, True, True) is None
    assert p.update(f, .13, False, False) is None
    hit = p.update(f, .08+delay, True, False)
    assert bool(hit) == accept


def test_turn_cannot_freeze_scale_when_cap_grows():
    p = locked()
    f = cv2.cvtColor(scene(), cv2.COLOR_BGR2HSV)
    # Khi nắp đã lớn hơn rõ rệt phải đo lại, không mượn thước cũ.
    center = np.array([205., 147.])
    assert p._turning(f, center, 1.2*p.last[2], .12) is None
