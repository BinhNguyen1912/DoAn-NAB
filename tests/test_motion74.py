"""Motion 74 — chọn bút khi ngược sáng, xoay và đổi hướng nhanh."""

import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def scene(angle=0, dx=0, fault=None):
    image = np.full((480, 640, 3), 182, np.uint8)
    image[120:160, 306:334] = (100, 44, 27)
    image[160:200, 306:334] = (151, 80, 45)
    image[200:360, 306:334] = 119
    if fault != 'seed':
        image[120:160, 306:334] = (48, 32, 31)
        image[160:200, 306:334] = (82, 58, 56)
        image[200:360, 306:334] = 77
    if fault == 'hand':
        image[200:360, 306:334] = (58, 69, 101)
    elif fault == 'second':
        image[120:200, 140:168] = image[120:200, 306:334]
    elif fault == 'tail':
        image[305:360, 306:334] = (115, 62, 28)
    elif fault == 'wall':
        image[200:] = 77
    elif fault == 'blur':
        image[120:160, 306:334] = image[160:200, 306:334]
    mat = cv2.getRotationMatrix2D((320, 240), angle, 1.)
    mat[0, 2] += dx
    return cv2.warpAffine(image, mat, (640, 480), borderValue=(182,)*3)


def locked(light=119):
    f = scene(fault='seed')
    box = (298, 120, 342, 360)
    f[200:360, 306:334] = light
    patch = f[120:360, 298:342]
    p = CappedPen.create(patch, box) or CappedPen.probe_selection(patch, box)
    assert p.backlit == (light <= 120) and p.dim_delta == 51
    for i in range(4):
        hit = p.update(f, i/30, True, False)
    assert hit is not None
    return p


@pytest.mark.parametrize('level', [119, 126])
def test_follow_backlit_pen_through_turn(level):
    p = locked(level)
    for i, (angle, dx) in enumerate([(30, 0), (60, 10), (90, 55), (90, 0), (90, -60), (60, -10)], 4):
        hit = p.update(scene(angle, dx), i/30, True, False)
        assert hit is not None
        (x, y, r, b), mask = hit
        assert mask[240, 320+dx]
        for end in (-106, 106):
            assert x <= 320+dx+end*np.sin(np.deg2rad(angle)) <= r
            assert y <= 240+end*np.cos(np.deg2rad(angle)) <= b


@pytest.mark.parametrize('fault', ['hand', 'second', 'tail', 'wall'])
def test_reject_ambiguous_measurements(fault):
    p = locked()
    for t in (.14, .17, .2):
        assert not p.update(scene(fault=fault), t, True, False)


def test_end_on_then_reacquire_requires_two_frames():
    p = locked()
    end = np.full((480, 640, 3), 175, np.uint8)
    cv2.circle(end, (300, 250), 16, (82, 58, 56), -1)
    for i in range(4, 16):
        assert not p.update(end, i/30, True, False)
    assert not p.update(scene(90), .55, True, False)
    assert p.update(scene(90), .59, True, False)
    assert not p.update(scene(90), .61, True, True)


def test_blur_cannot_renew_confirmation():
    p = locked()
    f = scene(fault='blur')
    assert p.update(f, .14, True, False)
    assert p.bridged and p.confirmed == .1
    assert not p.update(f, .26, True, False)
    assert not p.update(f, .27, False, False)


@pytest.mark.parametrize('level', [119, 126])
@pytest.mark.parametrize('fault', ['tail48', 'tail51', 'flipped', 'stripe'])
def test_dim_recovery_checks_identity_and_both_edges(level, fault):
    p = locked(level)
    f = scene(dx=180 if fault == 'stripe' else 0)
    if fault == 'stripe':
        f[200:360, 486:514] = 182
        f[200:360, 495:505] = 77
    elif fault == 'flipped':
        f[120:200, 306:334] = f[120:200, 306:334][::-1]
        f[:120, 306:334] = 77
    else:
        f[305:360, 306:334] = (80, 67, 65 if fault == 'tail48' else 64)
    for t in (.14, .17, .20, .24, .28, .7):
        hit = p.update(f, t, True, False)
        assert not hit
        assert p.confirmed == .1


@pytest.mark.parametrize('angle', [-6, -3, 3, 6])
@pytest.mark.parametrize('level', [119, 126])
def test_blur_rejects_tilted_stripe(angle, level):
    p = locked(level)
    f = scene(dx=180)
    f[200:360, 486:514] = 182
    f[200:360, 495:505] = 77
    mat = cv2.getRotationMatrix2D((320, 240), angle, 1.)
    f = cv2.warpAffine(f, mat, (640, 480), borderValue=(182,)*3)
    for t in (.14, .17, .20, .24, .28, .7):
        assert not p.update(f, t, True, False)
        assert p.confirmed == .1
