"""Kiểm tra khôi phục bút khi che tay, lia nhanh và đi qua mặt."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.pen_continuation import PenContinuation
from src.pen_bridge import upright


def scene():
    hsv = np.zeros((360, 480, 3), np.uint8)
    hsv[..., 2] = 95
    hsv[60:95, 225:255] = (116, 170, 90)
    hsv[95:130, 225:255] = (110, 160, 130)
    hsv[130:270, 225:255] = (0, 0, 190)
    pen = CappedPen(210, (116, 155, 130), 135)
    pen.signature = (116., 110.)
    pen.profile = np.linspace(159, 106, 7)
    pen.confirmed = 1.
    pen.dim_delta = 60
    pen.pose = 70., np.array([0., 1.]), np.array([240., 95.])
    return PenContinuation(), pen, hsv


@pytest.mark.parametrize('fail', ['cap', 'body', 'other', 'flat', 'conflict', 'old', 'far', 'none'])
def test_return_after_absence(fail):
    tr, pen, hsv = scene()
    faces = ((20, 70, 80, 100),)
    if fail == 'cap':
        faces = ((200, 40, 90, 80),)
    if fail == 'body':
        faces = ((200, 110, 90, 170),)
    if fail == 'other':
        hsv[30:90, 110:130] = (115, 155, 115)
    if fail == 'flat':
        hsv[130:] = (0, 0, 95)
    if fail == 'conflict':
        pen.conflict = True
    if fail == 'far':
        pen.pose[2][0] = 20
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    now = 12. if fail == 'old' else 4.
    assert tr.project(pen, frame, now, True, None, faces) is None
    assert tr.project(pen, frame, now+.02, False, None, faces) is None
    got = tr.project(pen, np.roll(frame, 3, 1), now+.05, True, None, faces)
    assert bool(got) == (fail == 'none')
    assert pen.confirmed == 1.


@pytest.mark.parametrize('fail', ['no_hand', 'old', 'moved', 'two', 'none'])
def test_partial_cap_only_after_hand(fail):
    tr, pen, hsv = scene()
    pen.confirmed = .7
    hand = .7, 1.1, np.array([240., 259.5]), pen.pose[1], 70., 30.
    hsv[105:230, 185:290] = (8, 134, 160)
    if fail == 'no_hand':
        hsv[105:] = (0, 0, 110)
    if fail == 'moved':
        hsv = np.roll(hsv, 65, 1)
    if fail == 'two':
        hsv[80:140, 70:90] = (116, 175, 140)
    got = upright(hsv, pen, 1.5 if fail == 'old' else 1.13, hand)
    assert bool(got) == (fail == 'none')
    if got:
        assert not got[0][1][105:].any()
        tr.shape = hsv.shape
        tr.hand = (1., 1.9, *hand[2:])
        assert tr.project(pen, cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), 2., True, None) is None
        assert tr.hand is None


@pytest.mark.parametrize('fail', ['no_body', 'second', 'expired', 'none'])
def test_blurred_pen_needs_bright_shaft(fail):
    _, pen, hsv = scene()
    hsv[60:130, 210:270] = (119, 68, 114)
    if fail == 'no_body':
        hsv[130:] = (0, 0, 95)
    if fail == 'second':
        hsv[70:130, 40:60] = (115, 170, 114)
    assert bool(upright(hsv, pen, 1.4 if fail == 'expired' else 1.1, None)) == (fail == 'none')
