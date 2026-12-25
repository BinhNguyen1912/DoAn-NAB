"""Kiểm tra chọn bộ bám và chống đổi chai."""
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pytest

from src.motion_overlay import MotionOverlay

BOX = (80, 40, 148, 240)


def scene(x=80, silver=False):
    f = np.full((300, 480, 3), 90, np.uint8)
    f[40:110, x+20:x+48] = 228
    f[94:110, x+10:x+58] = 228
    f[110:240, x:x+68] = 160 if silver else (98, 41, 92)
    return f


@dataclass
class Result:
    bbox: tuple
    mask: np.ndarray


def show(o, f, i, lag=0, face=False, blocked=False):
    o.observe(i, f)
    stamp = SimpleNamespace(seq=i, input_seq=i-lag, input_frame=f, bam_mat=face,
                            result=Result((0, 0, 480, 300), np.ones(f.shape[:2], bool)))
    return o.project(stamp, f, blocked=blocked, now=i/30)


def new_frame(i, **kw):
    f = scene(**kw)
    f[0, 0] = i
    return f


def test_auto_label():
    assert MotionOverlay(BOX, scene()).tracker_name == 'LabelBottle'
    assert MotionOverlay(BOX, scene(silver=True)).bottle is None


def test_no_switch_and_return():
    o = MotionOverlay(BOX, scene())
    assert show(o, scene(), 0).mask is None
    assert show(o, scene(), 1).mask is None
    hit = show(o, new_frame(2), 2)
    assert hit.mask.any() and hit.bbox[2]-hit.bbox[0] < 100
    for i in range(3, 8):
        assert show(o, new_frame(i, silver=True), i).mask is None
    for i in (8, 9):
        both = new_frame(i, silver=True)
        both[:, 300:] = scene(340)[:, 300:]
        hit = show(o, both, i)
        if i == 8:
            assert hit.mask is None
    assert hit.bbox[0] > 300 and not hit.mask[:, :300].any()


@pytest.mark.parametrize('kw', [dict(lag=-1), dict(lag=31), dict(face=True), dict(blocked=True)])
def test_pause(kw):
    o = MotionOverlay(BOX, scene())
    show(o, scene(), 0)
    assert show(o, new_frame(1), 1).mask.any()
    assert show(o, new_frame(2), 2, **kw).mask is None
    assert show(o, new_frame(3), 3).mask is None


def test_wrong_start_and_ambiguous():
    o = MotionOverlay(BOX, scene())
    for i in range(4):
        f = new_frame(i, x=340)
        if i > 1:
            f[:, :200] = scene()[:, :200]
        assert show(o, f, i).mask is None


def test_purple_background():
    o = MotionOverlay(BOX, scene())
    show(o, scene(), 0)
    assert show(o, new_frame(1), 1).mask.any()
    for i in range(2, 6):
        f = new_frame(i, silver=True)
        f[110:240, :99] = (98, 41, 92)
        assert show(o, f, i).mask is None
