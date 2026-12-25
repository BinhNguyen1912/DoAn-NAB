"""Bút bi có ruột màu, chống nhầm bút thân trắng cùng màu nắp."""
import cv2
import numpy as np
import pytest

from src.pen_ends import PenEnds

BOX = (110, 60, 150, 300)
BLUE = (148, 67, 43)


def scene(x=130, faint=False, white=False):
    frame = np.full((390, 520, 3), 110, np.uint8)
    frame[60:300, x-9:x+9] = 235 if white else 160
    if not white:
        frame[100:260, x-4:x+4] = (155, 132, 130)
        frame[245:300, x-9:x+9] = BLUE
    frame[60:115, x-9:x+9] = BLUE
    if faint:
        frame[60:115, x-9:x+9] = 162
        frame[74:94, x-4:x+4] = (168, 142, 135)
    return frame


def locked():
    frame = scene()
    p = PenEnds.create(frame[60:300, 110:150], BOX)
    assert p.ink_core
    for i in range(4):
        assert p.update(frame, i*.04, True, False)
    return p


def test_faint_end_measures_current_center_and_preserves_anchor():
    p = locked()
    initial = p.anchor.copy()
    frame = scene(226, faint=True)
    box = p.update(frame, .16, True, False)
    assert box and box[1] < 100 and box[3] > 270
    assert abs((box[0]+box[2])/2-226) <= 5
    assert np.array_equal(initial, p.anchor)
    assert p.strong_at == .12
    assert p.update(frame, .31, False, False) is None


@pytest.mark.parametrize("kind", ["white", "blank", "extra", "no_ink", "switch", "late", "blocked"])
def test_reject_unverified_pair(kind):
    p = locked()
    f = scene(180, faint=True)
    if kind == "white":
        f = scene(145, white=True)
    elif kind == "blank":
        f.fill(110)
    elif kind == "extra":
        f[:, 270:] = scene(310)[:, 270:]
    elif kind == "no_ink":
        f[115:245] = 173
    elif kind == "switch":
        p.switch_at = .15
    elif kind == "blocked":
        assert p.update(f, .15, True, True) is None
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    assert p._thin_pair(f, hsv, 1.4 if kind == "late" else .17) is None


def test_withdraw_selected_pen_leaving_white_cap():
    p = locked()
    for i in range(8):
        f = scene(132+i, white=True)
        f[60:115, 124+i:130+i] = (115, 54, 32)
        assert p.update(f, .16+i*.04, True, False) is None


def test_white_pen_alongside_is_not_an_endpoint():
    p = locked()
    f = scene(150, faint=True)
    f[:, 200:] = scene(250, white=True)[:, 200:]
    box = p.update(f, .16, True, False)
    assert box is None or box[2] < 200


def test_jump_or_blank_does_not_relaunch_from_single_image():
    p = locked()
    assert p.update(scene(470), .32, True, False) is None
    p = locked()
    assert p.update(np.full_like(scene(), 110), .16, True, False) is None
    assert p.update(scene(470, faint=True), .42, True, False) is None
    assert p.update(scene(470, faint=True), .43, False, False) is None


def test_no_learning_white_body_with_blue_background_patch():
    p = locked()
    f = scene(130, white=True)
    f[245:300, 121:139] = BLUE
    assert p.update(f, .16, True, False) is None
    assert p.strong_at == .12


def test_duplicate_cannot_extend_thin_deadline():
    p = locked()
    f = scene(130, faint=True)
    for i in range(11):
        assert p.update(f, .16+i*.08, True, False)
    assert p.reason == 'ends_thin'
    assert p.update(f, 1.01, False, False) is None

def test_recent_faint_observation_supports_clear_return_at_same_location():
    p = locked()
    assert p.update(np.full_like(scene(), 110), .16, True, False) is None
    assert p.update(scene(160, faint=True), .32, True, False) is None
    assert p.update(scene(160, faint=True), .36, True, False)
    assert p.reason == 'ends_thin'
    assert p.update(scene(161), .40, True, False)
    assert p.reason == 'ends_pair'


def test_recent_thin_observation_cannot_authorize_another_pen():
    p = locked()
    assert p.update(scene(130, faint=True), .28, True, False)
    assert p.update(scene(470), .32, True, False) is None
    assert p.update(scene(470), .34, False, False) is None
