"""Motion 78 — đo trên ảnh mới khi SAM2 còn gợi ý nhưng thân bị hụt."""
import numpy as np
import pytest

from src.capped_pen import CappedPen


def scene(kind="hand"):
    pen = CappedPen(192, (114, 155, 135), 135)
    pen.dim_delta = 38.
    pen.profile = np.linspace(150, 104, 7)
    pen.confirmed = 1.
    frame = np.full((320, 400, 3), 180, np.uint8)
    size, width, top = {"edge": (66, 22, 233), "far": (20, 8, 100),
                        "hand": (66, 22, 65)}[kind]
    x = 200-width//2
    pen.pose = size, np.array([0., 1.]), np.array([200., top+size/2])
    frame[top:top+size//2, x:x+width] = (121, 58, 23)
    frame[top+size//2:top+size, x:x+width] = (167, 92, 36)
    frame[top+size:top+3*size, x:x+width] = np.linspace(149, 85, width)[None, :, None]
    if kind == "hand":
        frame[137:180, 145:211] = (55, 75, 115)
    pen.model_hint = (180, top, 220, min(319, top+size*3))
    if kind == "far":
        pen.model_hint = (189, 90, 310, 319)
    return pen, frame


@pytest.mark.parametrize("kind", ["hand", "far", "edge"])
def test_support_keeps_visible_shaft(kind):
    pen, frame = scene(kind)
    box, mask = pen.update(frame, 1.05, True, False)
    assert box[0] <= 200 < box[2] <= 217
    if kind == "hand":
        assert box[3] >= 250 and mask[235, 200] and not mask[155, 200]
    elif kind == "far":
        assert 150 <= box[3] <= 168 and mask[150, 200]
    else:
        assert box[3] >= 318 and mask[310, 200]


@pytest.mark.parametrize("case", ["flat", "blank", "old", "no_hint", "jump", "other", "split",
                                  "tail", "conflict", "blocked", "no_history", "no_tone"])
def test_support_cannot_unlock_ambiguous_pen(case):
    pen, frame = scene()
    if case == "flat":
        frame[180:] = 180
    if case == "blank":
        frame[:] = 180
    if case == "no_hint":
        pen.model_hint = None
    if case == "jump":
        frame = np.roll(frame, 150, axis=1)
    if case == "other":
        pen.other_tip_at = 1.
    if case == "split":
        frame[65:131, 149:171] = (121, 58, 23)
    if case == "tail":
        frame[243:280, 189:211] = (122, 60, 23)
    if case == "conflict":
        pen.conflict = (np.array([200., 98.]), 66., [])
    if case == "no_history":
        pen.pose = pen.confirmed = None
    if case == "no_tone":
        pen.dim_delta = 0.
    pen.update(frame, 5. if case == "old" else 1.05, True, case == "blocked")
    assert pen.assist is None


def test_duplicate_does_not_refresh_or_learn():
    pen, frame = scene("edge")
    assert pen.update(frame, 1.04, True, False)
    assert pen.assist is not None and pen.confirmed == 1.
    assert pen.update(frame, 1.08, False, False)
    assert not pen.update(frame, 1.14, False, False)
    assert pen.confirmed == 1.
    assert not pen.update(frame, 1.16, True, True)
    assert pen.assist is None
    other, _ = scene("hand")
    assert other.assist is None and not other.update(frame, 1.17, False, False)


@pytest.mark.parametrize("top", [273, 286, 300])
def test_small_pen_clipped_at_edge(top):
    pen, source = scene("far")
    frame = np.full_like(source, 180)
    frame[top:] = source[100:420-top]
    pen.pose = 20., np.array([0., 1.]), np.array([200., top+10.])
    pen.model_hint = (194, top, 215, 319)
    result = pen.update(frame, 1.03, True, False)
    if top == 300:
        assert result is None  # Chỉ còn nắp trong ảnh.
    else:
        box, mask = result
        assert 190 < box[0] < 200 < box[2] < 210 and box[3] == 320
        assert mask[317, 200]


def test_faded_cap_cannot_renew_tone_indefinitely():
    pen, image = scene("far")
    assert pen.update(image, 1.03, True, False)
    assert pen.assist is not None
    image[100:120, 196:204] = (135, 68, 27)
    for t in (1.08, 1.13, 1.18):
        assert pen.update(image, t, True, False)
        assert pen.assist[4] == 1.03
    pen.update(image, 1.21, True, False)
    assert pen.assist is None or pen.assist[-1] is None


@pytest.mark.parametrize("kind", ["hand", "far", "edge"])
def test_sustained_support_needs_live_measurements(kind):
    pen, frame = scene(kind)
    for j in range(1, 81):
        assert pen.update(np.roll(frame, 2*(j % 2), axis=1), 1+j*.05, True, False)
    assert pen.confirmed == 1.
    assert pen.update(np.full_like(frame, 180), 5.05, True, False) is None
    assert pen.update(frame, 5.10, True, False) is None
