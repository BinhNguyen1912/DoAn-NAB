"""Bút có dải màu gần nắp và phần đuôi bị cắt bởi vùng chọn."""
import numpy as np

from src.pen_ends import PenEnds

BLUE = (180, 65, 35)


def marker():
    frame = np.full((300, 400, 3), 90, np.uint8)
    frame[40:220, 88:112] = 190
    frame[40:76, 88:112] = BLUE
    frame[90:110, 89:110] = BLUE
    frame[170:220, 88:112] = BLUE
    return frame


def selected():
    frame = marker()
    obj = PenEnds.create(frame[40:190, 88:112], (88, 40, 112, 190))
    assert obj is not None and obj.band_ratio is not None
    return obj


def test_clipped_end_keeps_band_in_both_orientations():
    selected()
    patch = marker()[40:190, 88:112].transpose(1, 0, 2)
    assert PenEnds.create(patch, (40, 88, 190, 112)).band_ratio is not None


def test_hidden_tail_needs_two_observations_and_expires():
    obj = selected()
    frame = marker()
    frame[120:] = 90
    assert obj.update(frame, 0., True, False) is None
    assert obj.update(frame, .03, False, False) is None
    box = obj.update(frame, .07, True, False)
    assert box and box[1] <= 40 and 108 <= box[3] < 125
    assert obj.evidence(frame).any()
    assert obj.update(frame, .25, False, False) is None
    assert obj.update(frame, .28, True, True) is None
    assert obj.update(frame, .29, True, False) is None


def test_nearby_vertical_caps_are_not_one_horizontal_pen():
    obj = selected()
    frame = np.full_like(marker(), 90)
    frame[40:76, 88:112] = BLUE
    frame[40:76, 141:155] = BLUE
    for t in (0., .05, .1):
        assert obj.update(frame, t, True, False) is None


def test_two_pens_keep_selected_body_and_reject_decoy_after_exit():
    obj = selected()
    frame = marker()
    frame[40:200, 250:266] = 180
    frame[40:80, 250:266] = BLUE
    for t in (0., .05, .1):
        box = obj.update(frame, t, True, False)
        assert box and box[2] < 140
    frame[:, :200] = 90
    for t in (.6, .65, .7):
        assert obj.update(frame, t, True, False) is None


def test_detached_color_patches_after_absence():
    obj = selected()
    assert obj.update(marker(), 0., True, False)
    frame = np.full_like(marker(), 90)
    assert obj.update(frame, .5, True, False) is None
    frame[80:120, 300:324] = BLUE
    frame[135:161, 301:318] = BLUE
    for now in (1., 1.07, 1.14):
        assert obj.update(frame, now, True, False) is None
