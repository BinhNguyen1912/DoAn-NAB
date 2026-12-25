"""Kiểm tra thân bút trắng khi lùi xa, xoay và đổi ánh sáng."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def pen_scene(*, small=False, background=155, ink=180, body=242, other=False):
    f = np.full((420, 420, 3), background, np.uint8)
    length, radius = (23, 5) if small else (72, 13)
    x, y = 205, 111
    color = cv2.cvtColor(np.uint8([[[113, ink, 148]]]), cv2.COLOR_HSV2BGR)[0, 0]
    f[y:y+length, x-radius:x+radius] = color
    f[y+length:y+3*length, x-radius:x+radius] = body
    if other:
        f[y+3*length:y+4*length, x-radius:x+radius] = color
    return f


def locked():
    f = pen_scene(background=83, body=176)
    p = CappedPen.create(f[107:333, 185:225], (185, 107, 225, 333))
    for i in range(3):
        hit = p.update(f, .04*i, True, False)
    assert hit
    return p


@pytest.mark.parametrize('rotate', range(4))
@pytest.mark.parametrize('background,body', [(155, 240), (239, 255)])
def test_distant_pen_both_ends(rotate, background, body):
    p = locked()
    f = np.rot90(pen_scene(small=True, background=background, body=body), rotate).copy()
    assert p.update(f, .50, True, False) is None
    assert p.update(f, .52, False, False) is None
    hit = p.update(f, .55, True, False)
    assert hit
    mask = np.rot90(hit[1], -rotate)
    assert mask[117, 205] and mask[172, 205] and not mask[200, 205]


@pytest.mark.parametrize('case', ['flat', 'blue', 'skin', 'other', 'blocked', 'no_seed'])
def test_distant_pen_rejects_false_positives(case):
    p = locked()
    f = pen_scene(small=True, other=case == 'other')
    if case == 'flat':
        f[134:] = 255
    elif case == 'blue':
        f[134:180, 200:210] = (235, 161, 120)
    elif case == 'skin':
        f[134:180, 200:210] = (105, 150, 200)
    elif case == 'no_seed':
        f0 = pen_scene(background=83, body=176)
        p = CappedPen.create(f0[107:333, 185:225], (185, 107, 225, 333))
    for i in range(6):
        assert p.update(f, .6+i*.04, True, case == 'blocked') is None


def test_adjust_axis_without_extending_into_skin():
    f = pen_scene(body=186, background=95)
    f[327:380, 185:225] = (92, 143, 182)
    center = np.array([205., 147.])
    hit = CappedPen._full_shaft(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), center,
                                np.array([.06, .998]), 72., 26., distant=False)
    assert hit
    axis, span = hit
    assert 308 <= (center+axis*span*72)[1] <= 329


def test_faded_stripe_does_not_create_two_caps():
    p = locked()
    f = pen_scene(small=True)
    pale = cv2.cvtColor(np.uint8([[[113, 72, 186]]]), cv2.COLOR_HSV2BGR)[0, 0]
    f[111:134, 204:206] = pale
    for i in range(4):
        hit = p.update(f, .5+i*.04, True, False)
    assert hit and hit[1][174, 205]
    assert p.conflict is None


def test_two_small_pens_remain_ambiguous():
    p = locked()
    f = pen_scene(small=True)
    f[:, 230:240] = f[:, 200:210]
    for i in range(4):
        assert p.update(f, .5+i*.04, True, False) is None


@pytest.mark.parametrize('remove_target', [True, False])
def test_recover_after_two_small_pens_separate(remove_target):
    p = locked()
    f = pen_scene(small=True, body=184, background=70)
    for i in range(3):
        hit = p.update(f, .5+i*.04, True, False)
    assert hit
    f[:, 240:250] = f[:, 200:210]
    assert p.update(f, .65, True, False) is None
    assert p.conflict is not None
    x = 200 if remove_target else 240
    f[:, x:x+10] = 70
    for i in range(6):
        hit = p.update(f, .7+i*.05, True, False)
        if remove_target:
            assert hit is None
    if not remove_target:
        assert hit and hit[1][174, 205]


def test_short_seed_keeps_area_cutoff_before_and_after_lock():
    p = CappedPen(90, (113, 185, 143), 170)
    p.profile = np.full(7, 170.)
    f = np.full((120, 120, 3), 60, np.uint8)
    f[30:43, 58:62] = pen_scene()[114, 205]
    f[43:65, 58:62] = 170
    assert p.update(f, 0., True, False) is None
    for i in range(1, 5):
        assert p.update(f, .04*i, True, False)


def test_isolated_light_after_body_does_not_extend_tail():
    f = np.full((200, 200, 3), 150, np.uint8)
    f[60:122, 94:106] = 220
    f[139:148, 94:106] = 220
    hit = CappedPen._full_shaft(cv2.cvtColor(f, cv2.COLOR_BGR2HSV), np.array([100., 40.]),
                                np.array([0., 1.]), 40., 13., distant=True)
    assert hit and hit[1] < 2.1


@pytest.mark.parametrize('turn', range(4))
def test_reject_faint_second_tip_on_ballpoint(turn):
    p = locked()
    f = pen_scene(small=True, body=197, background=85)
    pale = cv2.cvtColor(np.uint8([[[113, 65, 186]]]), cv2.COLOR_HSV2BGR)[0, 0]
    f[180:201, 200:210] = pale
    f = np.rot90(f, turn).copy()
    for i in range(5):
        assert p.update(f, .55+i*.04, True, False) is None


@pytest.mark.parametrize('offset', [0, 24])
def test_ballpoint_swapped_at_same_location(offset):
    p = locked()
    f = pen_scene(small=True, body=197, background=85)
    for t in (.4, .44, .48):
        hit = p.update(f, t, True, False)
    assert hit
    pale = cv2.cvtColor(np.uint8([[[113, 65, 186]]]), cv2.COLOR_HSV2BGR)[0, 0]
    f[180:201, 200+offset:210+offset] = pale
    for i in range(5):
        hit = p.update(f, .55+i*.04, True, False)
        assert (hit is None) == (offset == 0)
