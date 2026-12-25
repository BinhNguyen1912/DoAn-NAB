'''Kiểm tra nối thân có điều kiện và chặn nhận nhầm.'''
import numpy as np
import pytest

from src.capped_pen import CappedPen


def pen(x=100, hand=False, cap=(150, 60, 30)):
    f = np.full((360, 480, 3), 86, np.uint8)
    f[50:140, x:x+30] = cap
    f[140:290, x:x+30] = np.arange(165, 195)[None, :, None]
    if hand:
        f[42:155, x-45:x+75] = (76, 109, 166)
    return f


def locked():
    p = CappedPen.create(pen()[50:290, 100:130])
    assert not p.update(pen(), 0., True, False)
    assert p.update(pen(), .05, True, False)
    return p


def test_visible_body_under_hand_then_return():
    p = locked()
    for i in range(1, 14):
        x = 100+i*2
        box, mask = p.update(pen(x, True), .05+i*.05, True, False)
        assert mask[250, x+15] and box[2]-box[0] < 40
        assert p.confirmed == .05
    assert p.update(pen(130), .75, True, False)
    assert p.confirmed == .75


def test_no_extension_without_fresh_measurement():
    p = locked()
    assert p.update(pen(hand=True), .1, True, False)
    assert not p.update(pen(hand=True), .24, False, False)
    assert not p.update(pen(hand=True), .27, True, False)
    assert not p.update(pen(hand=True), .30, True, False)


@pytest.mark.parametrize("case", ["lamp", "second", "wall", "blue", "blocked"])
def test_unsafe_bridge(case):
    p = locked()
    f = pen(hand=True)
    if case == "lamp":
        f[:155] = 86
    elif case == "second":
        f[:, 220:] = pen(320)[:, 220:]
    elif case == "wall":
        f[155:, :] = 180
    elif case == "blue":
        f[155:290, 100:130] = (150, 60, 30)
    assert not p.update(f, .1, True, case == "blocked")
    assert not p.update(pen(hand=True), .15, True, False)


def test_blurred_cap_requires_body():
    f = pen(235, cap=(166, 138, 121))
    p = locked()
    assert p.update(f, .1, True, False)
    assert p.confirmed == .05
    f[140:] = 86
    assert not p.update(f, .15, True, False)


def test_hand_evidence_expires_and_never_starts_a_track():
    p = locked()
    for i in range(1, 38):
        p.update(pen(hand=True), .05+i*.05, True, False)
    assert not p.hit
    assert not p.update(pen(), 2., True, False)
    assert p.update(pen(), 2.05, True, False)


def test_flat_replacement_expires():
    p = locked()
    f = pen(hand=True)
    f[155:290, 100:130] = 180
    assert p.update(f, .1, True, False)
    for t in (.16, .21, .26, .31, .4, .5):
        result = p.update(f, t, True, False)
        if t > .2:
            assert not result


@pytest.mark.parametrize("cap", [(150, 60, 30), (166, 138, 121)])
def test_nearby_parallel_pen_cannot_take_over(cap):
    p = locked()
    f = pen(hand=True)
    f[:, 166:] = pen(170, cap=cap)[:, 166:]
    assert not p.update(f, .10, True, False)
