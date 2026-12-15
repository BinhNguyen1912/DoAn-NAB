"""Hồi quy cho bút hai đầu có thêm dải màu gần nắp."""
import numpy as np

from src.pen_ends import PenEnds
from src.pen_recovery import PenRecovery

BOX = (88, 40, 112, 240)
BLUE = (180, 65, 35)


def scene(*centers, distractor=False):
    frame = np.full((300, 460, 3), 80, np.uint8)
    for x in centers:
        frame[40:240, x-12:x+12] = 185
        frame[40:80, x-12:x+12] = BLUE
        frame[94:113, x-10:x+10] = BLUE
        frame[200:240, x-12:x+12] = BLUE
    if distractor:
        frame[40:240, 92:108] = 180
        frame[40:80, 92:108] = BLUE
    return frame


def selected():
    frame = scene(100)
    obj = PenEnds.create(frame[40:240, 88:112], BOX)
    assert obj.band_ratio is not None
    assert obj.update(frame, 0., True, False)
    return obj


def test_reject_single_cap_and_recover_selected_pen():
    obj = selected()
    assert not obj.update(scene(), .5, True, False)
    for t in (.6, .7, .8):
        assert not obj.update(scene(distractor=True), t, True, False)
    both = scene(315, distractor=True)
    assert not obj.update(both, .9, True, False)
    assert not obj.update(both, .93, False, False)
    box = obj.update(both, 1., True, False)
    assert box and box[0] > 250 and box[0] < 315 < box[2]


def test_two_matching_bands_are_ambiguous():
    obj = selected()
    assert obj.update(scene(100, 320), .1, True, False) is None
    assert obj.reason == 'ends_ambiguous'


def test_recovery_keeps_template_but_has_independent_history():
    obj = selected()
    recovery = PenRecovery(obj, BOX)
    assert recovery.detector.band_ratio == obj.band_ratio
    assert recovery.detector.band_at is None
    assert not recovery.detector.update(scene(distractor=True), 1., True, False)


def test_rotated_pen_and_blocked_reset():
    obj = selected()
    rotated = np.ascontiguousarray(scene(100).transpose(1, 0, 2))
    box = obj.update(rotated, .06, True, False)
    assert box and box[2]-box[0] > box[3]-box[1]
    assert obj.update(rotated, .1, True, True) is None
    assert obj.band_at is None

