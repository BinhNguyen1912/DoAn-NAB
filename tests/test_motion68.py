"""Bút trắng hai tông khi xoay, đổi khoảng cách và gặp bút bi xanh."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def scene(scale=1, *, level=210, plain=False, background=85):
    frame = np.full((540, 540, 3), background, np.uint8)
    tip, band = cv2.cvtColor(np.uint8([[[114, 180, 103], [110, 155, 174]]]),
                             cv2.COLOR_HSV2BGR)[0]
    x, y = 240, 40
    right = x + 20*scale
    frame[y:y+30*scale, x:right] = tip
    frame[y+30*scale:y+60*scale, x:right] = tip if plain else band
    frame[y+60*scale:y+160*scale, x:right] = np.linspace(
        level-15, level+15, 20*scale, dtype=np.uint8)[None, :, None]
    return frame


def locked():
    f = scene()
    pen = CappedPen.create(f[40:200, 240:260], (240, 40, 260, 200))
    assert pen.update(f, 0., True, False) is None
    assert pen.update(f, .04, True, False)
    return pen


def test_approach_and_retreat():
    pen = locked()
    for i, scale in enumerate((1, 2, 2, 1, 1)):
        f = scene(scale, level=125, background=205)
        pen.model_hint = (240, 40, 240+20*scale, 40+160*scale)
        hit = pen.update(f, .12+i*.05, True, False)
        if i in (2, 4):
            assert hit and hit[1][140*scale, 250]
            assert abs(hit[0][3]-(40+160*scale)) < 40
    assert pen.length == 160


@pytest.mark.parametrize('rotate', range(4))
def test_large_cap_after_loss_needs_two_fresh_frames(rotate):
    pen = locked()
    f = np.rot90(scene(2, level=125, background=205), rotate).copy()
    pen.model_hint = [(240, 40, 280, 360), (40, 260, 360, 300),
                      (260, 180, 300, 500), (180, 240, 500, 280)][rotate]
    assert pen.update(f, .6, True, False) is None
    assert pen.update(f, .61, False, False) is None
    hit = pen.update(f, .65, True, False)
    assert hit
    mask = np.rot90(hit[1], -rotate)
    assert mask[60, 260] and mask[310, 260] and not mask[415, 260]
    assert pen.update(f, .80, False, False) is None


def test_horizontal_dim_body_when_turning_without_sam():
    pen = locked()
    for i, angle in enumerate(range(0, 91, 10)):
        mat = cv2.getRotationMatrix2D((250, 120), angle, 1.)
        f = cv2.warpAffine(scene(level=125, background=205), mat, (540, 540),
                           borderMode=cv2.BORDER_REPLICATE)
        hit = pen.update(f, .08+i*.04, True, False)
        assert hit and hit[1][120, 250]
    assert hit[0][2]-hit[0][0] > 135


@pytest.mark.parametrize('case', ['no_hint', 'wrong', 'hand', 'wall', 'flat_cap', 'blocked', 'two_tips'])
def test_no_unverified_closeup(case):
    pen = locked()
    f = scene(2, level=125, background=205, plain=case == 'flat_cap')
    pen.model_hint = (240, 40, 280, 360)
    if case == 'no_hint':
        pen.model_hint = None
    elif case == 'wrong':
        pen.model_hint = (30, 40, 75, 360)
    elif case == 'hand':
        f[160:360, 240:280] = (85, 120, 173)
    elif case == 'wall':
        f[160:] = 205
    elif case == 'two_tips':
        f[310:420, 240:280] = f[40:150, 240:280]
    for i in range(5):
        assert pen.update(f, .65+i*.04, True, case == 'blocked') is None


@pytest.mark.parametrize("start", [.08, .45])
def test_ballpoint_replaces_white_pen(start):
    pen = locked()
    f = scene()
    f[170:220, 240:260] = f[40:90, 240:260]
    pen.model_hint = (240, 40, 260, 220)
    for i in range(10):
        assert pen.update(f, start+i*.04, True, False) is None


def test_separate_ballpoint_does_not_hide_white_pen():
    pen = locked()
    f = scene()
    f[40:90, 100:120] = f[40:90, 240:260]
    f[160:210, 100:120] = f[40:90, 240:260]
    for i in range(5):
        hit = pen.update(f, .08+i*.04, True, False)
        assert hit and hit[1][130, 250] and not hit[1][130, 110]


@pytest.mark.parametrize("horizontal", [False, True])
@pytest.mark.parametrize("white", [False, True])
def test_reacquire_small_pen_requires_neutral_body(horizontal, white):
    pen = locked()
    f = np.full((540, 540, 3), 75, np.uint8)
    small = cv2.resize(scene()[40:200, 240:260], (12, 96))
    if not white:
        # Đủ sáng và có biên giống thân trắng, nhưng ruột bút làm thân ngả xanh.
        small[36:] = (215, 185, 178)
    f[210:306, 260:272] = small
    if horizontal:
        f = f.transpose(1, 0, 2).copy()
    assert pen.update(f, .65, True, False) is None
    for i in range(3):
        hit = pen.update(f, .69+i*.04, True, False)
        assert (hit is not None) == white
