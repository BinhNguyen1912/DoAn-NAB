"""Motion 79 — đo đầu thuôn và thân trắng trên ảnh mới sau khi tháo nắp."""
import cv2
import numpy as np
import pytest

from src.capped_pen import CappedPen
from src.marker_return import cap_signature


def marker():
    frame = np.full((300, 300, 3), 170, np.uint8)
    cv2.fillConvexPoly(frame, np.array([[147, 50], [153, 50], [160, 78], [140, 78]]), (95, 39, 18))
    frame[78:96, 140:161] = (136, 74, 22)
    frame[96:206, 140:161] = np.linspace(100, 70, 21)[None, :, None]
    pen = CappedPen(195, (114, 155, 125), 123)
    pen.signature = (115, 110)
    pen.confirmed = 1.
    pen.pose = 60., np.array([0., 1.]), np.array([120., 74.])
    pen.model_hint = (110, 45, 202, 261)
    return pen, frame


def test_signature_ignores_padding_but_not_flat_cap():
    tip = np.zeros((60, 10, 3), np.uint8)
    tip[10:36] = (115, 153, 91)
    tip[36:59] = (110, 162, 133)
    blue = tip[..., 1] > 95
    assert cap_signature(tip, blue) == (115., 110.)
    tip[36:59, :, 2] = 91
    assert cap_signature(tip, blue) is None
    assert cap_signature(tip, ~blue) is None


@pytest.mark.parametrize("horizontal", [True, False])
def test_uncapped_two_new_images_after_long_gap(horizontal):
    pen, frame = marker()
    if horizontal:
        frame = np.rot90(frame).copy()
        pen.model_hint = (45, 96, 229, 168)
    assert pen.update(frame, 50., True, False) is None
    assert pen.update(frame, 50.03, False, False) is None
    assert pen.recovery.time == 50.
    box, mask = pen.update(np.roll(frame, 2, axis=1), 50.06, True, False)
    assert box[0] < 150 < box[2] and box[1] < 150 < box[3]
    assert mask[150, 150] and not mask[10, 10]
    assert pen.confirmed == 1. and pen.signature == (115, 110)
    assert pen.update(frame, 50.17, False, False) is None
    assert pen.update(frame, 50.18, True, True) is None
    assert pen.recovery is None
    assert pen.update(frame, 50.20, True, False) is None


@pytest.mark.parametrize("case", ["tail", "other", "wall", "no_hint", "conflict", "flat", "far", "no_seed"])
def test_do_not_reacquire_from_colour_alone(case):
    pen, frame = marker()
    if case == "tail":
        frame[182:222, 141:160] = (119, 53, 11)
    elif case == "other":
        frame[55:101, 55:70] = (119, 53, 11)
    elif case == "wall":
        frame[96:] = 170
    elif case == "no_hint":
        pen.model_hint = None
    elif case == "conflict":
        pen.conflict = pen.pose[2], 60., [np.array([80., 55.])]
    elif case == "flat":
        frame[50:96, 140:161] = (119, 53, 11)
    elif case == "far":
        pen.model_hint = (0, 0, 25, 20)
    elif case == "no_seed":
        pen.signature = None
    for i in range(3):
        pen.update(frame, 30.+i*.05, True, False)
        assert pen.recovery is None


def test_vanished_marker_drops_immediately():
    pen, frame = marker()
    for t in (20., 20.05):
        hit = pen.update(frame, t, True, False)
    assert hit
    assert pen.update(np.full_like(frame, 170), 20.08, True, False) is None
    assert pen.recovery is None


@pytest.mark.parametrize("turn", [False, True])
def test_far_capped_marker_across_rotation(turn):
    pen, _ = marker()
    pen.pose = 36., np.array([0., 1.]), np.array([142., 106.])
    frame = np.full((300, 300, 3), 167, np.uint8)
    frame[90:108, 145:156] = (95, 39, 18)
    frame[108:122, 145:156] = (136, 74, 22)
    frame[122:184, 145:156] = np.linspace(100, 70, 11)[None, :, None]
    if turn:
        frame = np.rot90(frame).copy()
    box, _ = pen.update(frame, 1.12, True, False)
    assert pen.recovery is not None
    if turn:
        assert box[0] <= 91 and box[2] >= 179 and box[1] < 150 < box[3]
    else:
        assert box[1] <= 91 and box[3] >= 179 and box[0] < 150 < box[2]
    assert pen.confirmed == 1.
    assert pen.update(frame, 4., True, False) is None


@pytest.mark.parametrize("reset", ["veto", "late", "backwards", "jump", "no_hint"])
def test_pending_cannot_cross_interruption(reset):
    pen, frame = marker()
    assert pen.update(frame, 6., True, False) is None
    assert pen.recovery is not None
    if reset == "veto":
        assert pen.update(frame, 6.02, False, True) is None
    if reset == "no_hint":
        pen.model_hint = None
    if reset == "jump":
        frame = np.roll(frame, 95, axis=1)
    stamp = {"late": 6.4, "backwards": 5.95}.get(reset, 6.06)
    assert pen.update(frame, stamp, True, False) is None


@pytest.mark.parametrize("other, expected", [
    (((98., 45.), (40., 10.), -90.), True),
    (((160., 47.), (27., 10.), -65.), True),
    (((98., 45.), (40., 10.), 0.), False),
    (((210., 45.), (40., 10.), -90.), False),
    (((98., 45.), (8., 5.), -90.), False),
])
def test_blurred_ballpoint_has_two_aligned_ends(other, expected):
    from src.marker_return import paired_ends

    center = np.array([100., 250.])
    axis = np.array([.08, -.997])
    assert paired_ends(center, axis, 65., 27., [(other, 260.)]) is expected


def test_no_shortcut_from_pose_before_block():
    pen, frame = marker()
    assert pen.update(frame, 1.01, False, True) is None
    frame = np.rot90(frame).copy()
    pen.model_hint = (45, 96, 229, 168)
    assert pen.update(frame, 1.16, True, False) is None
    assert pen.update(frame, 1.18, False, False) is None
    assert pen.update(np.roll(frame, 2, axis=1), 1.22, True, False)


def test_flat_dark_band_does_not_replace_shaded_white_shaft():
    pen, frame = marker()
    pen.profile = np.linspace(153, 93, 7)
    frame[96:206, 140:161] = 62
    for i in range(3):
        assert pen.update(np.roll(frame, i, axis=1), 90.+i*.05, True, False) is None
        assert pen.recovery is None
