"""Nhận lại hộp ở mép bên và tránh ghép nền khi lia."""
import numpy as np
import pytest

from src.compact_case import CompactCase


def frame(x=60, y=70, seam=True):
    image = np.full((300, 480, 3), 90, np.uint8)
    image[y:y+80, x:x+100] = 199
    image[y:y+27, x:x+100] = 237
    if seam:
        image[y+27:y+33, x:x+100] = 128
    return image


def leaving():
    case = CompactCase((60, 70, 160, 150))
    for i, x in enumerate((60, 60, 24, 0)):
        initial = frame(x)
        initial[initial == 199] = 225
        case.update(initial, .06*i, True, False)
    assert case.hit is not None
    assert case.update(np.zeros_like(frame()), .25, True, False) is None
    return case


def test_return_from_side_requires_two_fresh_frames():
    case = leaving()
    clipped = np.full_like(frame(), 90)
    clipped[:, :80] = frame()[:, 80:160]
    assert case.update(clipped, 1.4, True, False) is None
    assert case.update(clipped, 1.43, False, False) is None
    assert case.update(clipped, 1.46, True, False) == (0, 70, 80, 150)
    assert case.update(clipped, 1.5, True, True) is None


@pytest.mark.parametrize('image', [frame(0, seam=False), frame(0, 220), frame(380)])
def test_no_recovery_on_plain_white_corner_or_wrong_edge(image):
    case = leaving()
    for i in range(4):
        assert case.update(image, 1.3+i*.06, True, False) is None


def test_edge_memory_expires():
    case = leaving()
    for i in range(4):
        assert case.update(frame(0), 4+i*.06, True, False) is None


def test_no_streak_extension_into_grey_background():
    hsv = np.zeros((140, 200, 3), np.uint8)
    hsv[:, :, 2] = 169
    hsv[50:90, 40:90, 2] = 202
    hsv[50:64, 40:90, 2] = 230
    hsv[64:67, 40:90, 2] = 145
    hsv[55:58, 5:40, 2] = 225
    box = CompactCase._trim_streak(hsv, (10, 100, 180, 128))
    assert CompactCase._shell(hsv, box) == (80, 100, 180, 180)


def test_short_gap_still_needs_two_confirmations_at_edge():
    case = leaving()
    assert case.update(frame(0, seam=False), .31, True, False) is None
    assert case.update(frame(0), .355, True, False) is None
    assert case.update(frame(0), .415, True, False) is not None


@pytest.mark.parametrize('lcd_height', [16, 20])
def test_clipped_remote_cannot_replace_case(lcd_height):
    case = leaving()
    remote = np.full_like(frame(), 90)
    remote[60:170, :80] = 228
    remote[86:86+lcd_height, 6:74] = 116
    for y in range(115, 165, 18):
        for x in (20, 50):
            remote[y-3:y+3, x-3:x+3] = 95
    for i in range(8):
        assert case.update(remote, 1.4+i*.06, True, False) is None
