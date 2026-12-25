"""Xoay trong mặt phẳng ảnh, đổi tỷ lệ và loại vật thay thế."""
import cv2
import numpy as np

from src.label_bottle import LabelBottle


def bottle(angle=0, scale=1., color=(99, 40, 92)):
    f = np.full((400, 400, 3), 90, np.uint8)
    f[100:170, 185:215] = 228
    f[154:170, 176:224] = 228
    f[170:290, 166:234] = color
    f[170:290:6, 166:234] = 130
    f[290:300, 166:234] = 228
    return cv2.warpAffine(f, cv2.getRotationMatrix2D((200, 200), angle, scale), (400, 400))


def locked():
    f = bottle()
    p = LabelBottle.create(f[100:300, 166:234], (166, 100, 234, 300))
    p.update(f, 0., True, False)
    assert p.update(f, .05, True, False)
    return p


def test_three_turns_and_zoom():
    p = locked()
    hits = []
    for i in range(216):
        angle = i*5
        f = bottle(angle, 1+.24*np.sin(np.deg2rad(angle)))
        box = p.update(f, .1+i*.05, True, False)
        hits.append(box is not None)
        if box:
            x, y, r, b = box
            assert x < 200 < r and y < 200 < b
            assert max(r-x, b-y) > 105
    assert sum(hits) >= .95*len(hits)


def test_reject_replacement_and_block():
    p = locked()
    for i, color in enumerate([(215, 215, 215), (180, 135, 45), (62, 111, 167)]):
        assert not p.update(bottle(90, color=color), .1+i*.05, True, False)
    assert not p.update(bottle(90), .3, True, True)
    assert not p.update(bottle(90), .35, True, False)


def test_large_bright_background_is_not_a_nozzle():
    p = locked()
    f = np.full((400, 400, 3), 90, np.uint8)
    f[:, :145] = 228
    f[190:252, 145:265] = (99, 40, 92)
    for i in range(4):
        assert p.update(f, .1+i*.05, True, False) is None
