"""Nhãn còn lộ khi tay che chai và cắt sát mép."""
import numpy as np

from src.label_bottle import LabelBottle


def scene():
    f = np.full((300, 480, 3), 90, np.uint8)
    f[40:110, 100:128] = 228
    f[94:110, 90:138] = 228
    f[110:240, 80:148] = (98, 41, 92)
    f[110:240:4, 80:148] = (155, 75, 142)
    return f


def locked():
    f = scene()
    obj = LabelBottle.create(f[40:240, 80:148], (80, 40, 148, 240))
    obj.update(f, 0., True, False)
    assert obj.update(f, .05, True, False)
    return obj


def test_hand_below_cap_no_training_or_permanent_hold():
    obj = locked()
    f = scene()
    f[132:260, 40:200] = (82, 117, 175)
    for t in np.arange(.1, 3., .05):
        hit = obj.update(f, t, True, False)
        assert hit and hit[3]-hit[1] > 165
    assert obj.full_at == .05
    assert not obj.update(f, 4.2, True, False)


def test_other_color_and_block_do_not_extend():
    obj = locked()
    f = scene()
    f[110:240, 80:148] = (165, 158, 49)
    assert not obj.update(f, .1, True, False)
    assert not obj.update(f, .12, True, True)
    f = scene()
    f[132:260] = 90
    assert not obj.update(f, .15, True, False)


def test_narrow_edge_label_and_exit():
    obj = locked()
    for i, shift in enumerate((40, 75, 100, 128)):
        f = np.full_like(scene(), 90)
        f[:, :-shift] = scene()[:, shift:]
        hit = obj.update(f, .1+i*.05, True, False)
    assert hit and hit[0] == 0 and hit[2] <= 35
    assert not obj.update(np.full_like(f, 90), .32, True, False)


def test_wide_striped_background_at_both_edges():
    for flip in (False, True):
        f = scene()
        if flip:
            f = f[:, ::-1].copy()
        x = 332 if flip else 80
        obj = LabelBottle.create(f[40:240, x:x+68], (x, 40, x+68, 240))
        obj.update(f, 0., True, False)
        assert obj.update(f, .05, True, False)
        f[:] = 90
        f[115:231, :280] = (98, 41, 92)
        f[115:231:4, :280] = (155, 75, 142)
        if flip:
            f = f[:, ::-1].copy()
        assert not obj.update(f, .1, True, False)


def test_off_center_uses_only_selected_pixels():
    patch = np.full((246, 80, 3), 90, np.uint8)
    patch[30:90, 56:] = 235
    patch[100:230, 56:] = (98, 41, 92)
    box = (0, 0, 80, 246)
    assert LabelBottle.create(patch, box) is None
    assert LabelBottle.off_center(patch, box)
    patch[:, :24] = patch[:, -24:]
    assert LabelBottle.off_center(patch, box) is None
    patch[:] = 90
    assert LabelBottle.off_center(patch, box) is None


def test_partial_selection_cannot_lock_outside_strip():
    from src.motion_overlay import MotionOverlay

    f = np.roll(scene(), 30, axis=1)
    f[30:90, 60:80] = 235
    f[100:230, 56:80] = (98, 41, 92)
    tracker = MotionOverlay((0, 0, 80, 246), f).bottle
    assert tracker is not None
    for i in range(3):
        assert tracker.update(f, .05*i, True, False) is None
