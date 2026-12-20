"""Phối hợp SAM2 và hai đầu bút chỉ để vẽ, không học từ ảnh tạm."""
import cv2
import numpy as np
import pytest

from src.pen_ends import PenEnds


def setup_pen():
    frame = np.full((400, 460, 3), 77, np.uint8)
    frame[60:340, 210:232] = 199
    frame[60:105, 210:232] = (210, 160, 149)
    frame[265:340, 210:232] = (160, 54, 34)
    pen = PenEnds(280, 116, 104, (201, 60, 241, 340))
    pen.cap_color = np.array([151., 141.])
    pen.anchor = np.array([[221., 90.], [221., 300.]])
    pen.strong_at = 1.
    return pen, frame


@pytest.mark.parametrize("horizontal", [True, False])
def test_recover_full_pen_from_stale_position(horizontal):
    pen, frame = setup_pen()
    proposal = (262, 60, 302, 340)
    if horizontal:
        frame = cv2.transpose(frame)
        proposal = (60, 262, 340, 302)
        pen.anchor = pen.anchor[:, ::-1]
    hit = pen.supported_box(frame, proposal, 1.15)
    assert hit is not None
    x, y, r, b = hit
    if horizontal:
        x, y, r, b = y, x, b, r
    assert x < 221 < r and y <= 90 and b >= 315
    assert pen.strong_at == 1.


@pytest.mark.parametrize("case", ["lamp", "other", "parallel", "uniform", "hand", "confirm", "old", "blocked"])
def test_no_borrowed_box(case):
    pen, frame = setup_pen()
    if case == "lamp":
        frame[60:105, 210:232] = 255
    elif case == "other":
        frame[265:340, 210:232] = (209, 175, 32)
    elif case == "parallel":
        frame[:, 245:267] = frame[:, 210:232]
    elif case == "uniform":
        frame[60:340, 210:232] = (160, 54, 34)
    elif case == "hand":
        frame[105:265, 210:232] = (72, 105, 172)
    elif case == "confirm":
        pen.reason = "ends_confirm"
    elif case == "old":
        pen.strong_at = 0.
    else:
        pen.update(frame, 1.05, True, True)
    assert pen.supported_box(frame, (201, 60, 241, 340), 1.1) is None


def test_initial_proposal_cannot_pick_up_neighbor():
    pen, frame = setup_pen()
    pen.strong_at = pen.anchor = None
    proposal = (201, 60, 241, 340)
    assert pen.supported_box(frame, proposal, 0.) is not None
    shifted = np.roll(frame, 150, axis=1)
    assert pen.supported_box(shifted, proposal, 0.) is None
