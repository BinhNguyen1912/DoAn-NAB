"""Phục hồi bút bi có vạch giữa khi xoay nghiêng."""
import cv2
import numpy as np
import pytest

from src.ink_pair import InkPair, measure_axis
from src.pen_ends import PenEnds


def scene(degrees, shaft=True):
    hsv = np.full((400, 480, 3), (0, 0, 172), np.uint8)
    if shaft:
        hsv[85:288, 197:204] = (114, 67, 96)
    hsv[68:130, 190:210] = (115, 132, 136)
    hsv[245:293, 190:210] = (115, 166, 139)
    transform = cv2.getRotationMatrix2D((200, 180), degrees, 1)
    return cv2.warpAffine(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), transform, (480, 400))


@pytest.mark.parametrize('angle', [-120, -45, 0, 35, 90, 155])
def test_axis_rotation(angle):
    frame = scene(angle)
    points = measure_axis(frame, 115, 225)
    assert points is not None
    assert np.linalg.norm(points.mean(axis=0)-[200, 180]) < 6
    assert 145 < np.linalg.norm(points[1]-points[0]) < 174


@pytest.mark.parametrize('case', ['missing', 'white', 'two', 'face', 'single'])
def test_reject_other_targets(case):
    f = scene(0, shaft=case != 'missing')
    faces = ()
    if case == 'white':
        f[130:245, 190:210] = 236
    if case == 'single':
        f[130:310, 190:210] = 237
    if case == 'two':
        f[:, 330:370] = f[:, 180:220]
    if case == 'face':
        faces = ((100, 40, 230, 315),)
    assert measure_axis(f, 115, 225, faces) is None


def test_confirm_only_on_new_frame_and_clear_after_loss():
    m = InkPair()
    pen = PenEnds(225, 115, 104, (190, 68, 210, 293))
    pen.band_ratio = .26
    f = scene(42)
    assert m.recover(pen, f, 1., True, ()) is None
    assert m.recover(pen, f, 1.02, False, ()) is None
    box, mask = m.recover(pen, scene(43), 1.06, True, ())
    assert box[0] < 150 and box[2] > 250 and mask.any()
    assert m.recover(pen, np.zeros_like(f), 1.11, True, ()) is None
    assert m.recover(pen, f, 1.15, False, ()) is None


def test_long_blue_blocks_cannot_supply_their_own_shaft():
    f = np.full((400, 480, 3), 172, np.uint8)
    f[70:178, 190:210] = f[190:298, 190:210] = (170, 65, 25)
    assert measure_axis(f, 115, 225) is None
