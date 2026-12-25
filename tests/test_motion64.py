"""Ô bút có nắp hai tông trước nền sáng và ở mép ảnh."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen


def scene(y=140, flat=False):
    f = np.full((420, 360, 3), 70, np.uint8)
    tip, collar = cv2.cvtColor(np.uint8([[[115, 185, 85], [115, 185, 145]]]),
                               cv2.COLOR_HSV2BGR)[0]
    f[y:y+45, 160:190] = tip
    f[y+45:y+90, 160:190] = tip if flat else collar
    f[y+90:y+240, 160:190] = np.linspace(120, 154, 30, dtype=np.uint8)[None, :, None]
    return f


def locked():
    pen = CappedPen.create(scene()[140:380, 160:190], (160, 140, 190, 380))
    assert pen.cap_delta > 20
    pen.update(scene(), 0., True, False)
    assert pen.update(scene(), .04, True, False)
    return pen


@pytest.mark.parametrize('rotate', [0, 1, 2, 3])
def test_paint_continues_beyond_cap(rotate):
    f = scene()
    f[:140, 160:190] = 190
    p = locked()
    f = np.rot90(f, rotate).copy()
    p.update(f, 1., True, False)
    hit = p.update(f, 1.04, True, False)
    assert hit
    mask = np.rot90(hit[1], -rotate)
    assert mask[310, 175] and not mask[90, 175]


def test_near_bottom_and_exit():
    p = locked()
    for i, y in enumerate([180, 220, 260, 275, 285, 285, 285, 285, 285, 285]):
        p.model_hint = (160, y, 190, min(419, y+240))
        hit = p.update(scene(y), .1+i*.05, True, False)
        assert hit and hit[0][1] >= y-15 and hit[0][3] >= 405
    assert p.update(np.full_like(scene(), 90), .62, True, False) is None


@pytest.mark.parametrize("bad", ["no_hint", "other_edge", "blocked", "flat", "hand", "expired"])
def test_clipped_body_rejects_weak_evidence(bad):
    p = locked()
    p.model_hint = (160, 285, 190, 419)
    f = scene(285, flat=bad == 'flat')
    if bad == "no_hint":
        p.model_hint = None
    elif bad == "other_edge":
        p.model_hint = (160, 285, 190, 396)
    elif bad == "blocked":
        p.conflict = object()
    elif bad == "hand":
        f[375:, 160:190] = (80, 105, 170)
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    assert p._edge_body(hsv, np.array([175, 330]), np.array([0., 1.]), 90, 30,
                        2 if bad == 'expired' else .08) is None


def test_uniform_cap_has_no_direction():
    p = CappedPen.create(scene(flat=True)[140:380, 160:190])
    assert p.cap_delta == 0



def test_neutral_wall_cannot_continue_short_shaft():
    p = locked()
    f = scene()
    f[256:] = 135
    for i in range(8):
        hit = p.update(f, .09+.05*i, True, False)
        assert not p.warning_ok and p.confirmed == .04
    assert hit is None


def test_plain_background_below_cap_at_edge():
    p = locked()
    p.model_hint = (160, 285, 190, 419)
    f = scene(285)
    f[375:] = 135
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    assert p._edge_body(hsv, np.array([175, 330]), np.array([0., 1.]), 90, 30, .08) is None


def test_clipped_wall_does_not_renew_confirmation():
    p = locked()
    f = scene(260)
    f[350:] = 135
    p.model_hint = (160, 260, 190, 419)
    for i in range(30):
        hit = p.update(f, .09+.05*i, True, False)
        assert p.confirmed == .04
    assert hit is None
