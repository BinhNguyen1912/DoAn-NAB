"""Hồi quy hình học bút, nhãn chai khuất nắp và vật gây nhiễu."""
import numpy as np

from src.label_bottle import LabelBottle
from src.pen_ends import PenEnds


def pen():
    f = np.full((400, 540, 3), 90, np.uint8)
    f[60:119, 120:140] = f[235:294, 120:140] = (170, 75, 40)
    f[119:235, 120:140] = 180
    return f


def test_small_pair_and_rotation():
    f = pen()
    tracker = PenEnds.create(f[60:294, 120:140], (120, 60, 140, 294))
    assert tracker.update(f, 0., True, False)
    small = np.ascontiguousarray(f[::3, ::3])
    for image in (small, np.ascontiguousarray(small.transpose(1, 0, 2))):
        for i in range(4):
            box = tracker.update(image, .5 + .05*i + (1 if image is not small else 0), True, False)
        assert box
        x, y, r, b = box
        assert 65 <= max(r-x, b-y) < 100
        assert (b-y > r-x) == (image is small)


def test_perpendicular_background_is_not_an_end():
    f = pen()
    tracker = PenEnds.create(f[60:294, 120:140], (120, 60, 140, 294))
    assert tracker.update(f, 0., True, False)
    f[:235] = 90
    f[280:305, 300:350] = (170, 75, 40)
    f[235:315:6, 160:285] = 180
    for i in range(8):
        box = tracker.update(f, .04*(i+1), True, False)
        assert box is None or box[2] < 200


def bottle(cap=True):
    f = np.full((300, 480, 3), 90, np.uint8)
    if cap:
        f[40:110, 100:128] = 228
        f[94:110, 90:138] = 228
    f[110:240, 80:148] = (98, 41, 92)
    f[110:240:4, 80:148] = (155, 75, 142)
    return f


def selected():
    f = bottle()
    obj = LabelBottle.create(f[40:240, 80:148], (80, 40, 148, 240))
    assert not obj.update(f, 0., True, False)
    assert obj.update(f, .05, True, False)
    return obj


def test_visible_label_requires_recent_confirmation():
    obj = selected()
    f = bottle(False)
    box = obj.update(f, .1, True, False)
    assert box and box[1] > 90 and box[3] >= 235
    assert not obj.update(f, .9, True, False)
    assert not obj.update(f, .95, True, False)
    assert not obj.update(f, 1., True, True)


def test_multiple_bottles_clear_partial_lock():
    obj = selected()
    f = bottle()
    f[:, 240:] = f[:, :240]
    assert not obj.update(f, .1, True, False)
    assert not obj.update(bottle(False), .15, True, False)


def test_gap_cannot_be_bridged_by_different_candidate():
    obj = selected()
    f = bottle(False)
    assert not obj.update(f, .28, True, False)
    assert not obj.update(np.roll(bottle(), 240, axis=1), .32, True, False)
    assert not obj.update(f, .36, True, False)
    assert obj.update(f, .4, True, False)


def test_dark_clothes_cannot_replace_label():
    obj = selected()
    f = bottle(False)
    f[110:240, 80:148] = (29, 21, 27)
    assert not obj.update(f, .1, True, False)


def test_aligned_middle_does_not_hide_outer_pair():
    import cv2
    f = pen()
    tracker = PenEnds.create(f[60:294, 120:140], (120, 60, 140, 294))
    f[134:169, 125:135] = (170, 75, 40)
    # Cô lập bước gộp cặp sau khi đã xác nhận thân.
    tracker._body = lambda frame, points: True
    pairs = tracker._aligned_pair(f, cv2.cvtColor(f, cv2.COLOR_BGR2HSV))
    assert len(pairs) == 1 and abs(pairs[0][1, 1]-pairs[0][0, 1]) > 150
    offset = f.copy()
    offset[134:169, 125:135] = 180
    offset[134:169, 138:148] = (170, 75, 40)
    assert len(tracker._aligned_pair(offset, cv2.cvtColor(offset, cv2.COLOR_BGR2HSV))) > 1
    f[:, 280:420] = f[:, :140]
    pairs = tracker._aligned_pair(f, cv2.cvtColor(f, cv2.COLOR_BGR2HSV))
    assert len(pairs) > 1
