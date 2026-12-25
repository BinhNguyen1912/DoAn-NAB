"""Chọn bộ bám từ ô thật và kiểm tra phản ứng khi gặp vật thay thế."""
from types import SimpleNamespace

import numpy as np

from src.motion_overlay import MotionOverlay


BOX = (80, 60, 170, 150)


def scene(level=84, seam=True):
    image = np.full((270, 360, 3), 188, np.uint8)
    image[60:150, 80:170] = level
    if seam:
        image[87:92, 80:170] = level-34
    return image


def test_dark_case_auto_route_and_confirm_on_new_image_only():
    image = scene()
    overlay = MotionOverlay(BOX, image)
    assert overlay.tracker_name == 'ShadedCase'
    tracker = overlay.shaded
    assert tracker.update(image, 0, True, False, BOX, BOX) is None
    assert tracker.update(image, .03, False, False, BOX, BOX) is None
    assert tracker.update(image, .06, True, False, BOX, BOX) == BOX
    assert tracker.update(image, .09, False, True, BOX, BOX) is None
    assert tracker.update(image, .12, False, False, BOX, BOX) is None


def test_plain_grey_patch_does_not_select_case():
    assert MotionOverlay(BOX, scene(seam=False)).tracker_name == 'generic'


def test_bright_case_keeps_original_route():
    assert MotionOverlay(BOX, scene(235)).tracker_name == 'CompactCase'


def test_bottom_shirt_and_full_width_mask_are_rejected():
    overlay = MotionOverlay(BOX, scene(seam=False))
    overlay.guard = SimpleNamespace(missing=True)
    assert overlay._implausible_box((0, 60, 358, 269), (270, 360))
    assert overlay._implausible_box((110, 218, 315, 269), (270, 360))
    assert not overlay._implausible_box((70, 50, 200, 185), (270, 360))


def test_dark_case_rejects_flat_wall_and_clipped_shirt():
    tracker = MotionOverlay(BOX, scene()).shaded
    for i in range(2):
        tracker.update(scene(), i*.06, True, False, BOX, BOX)
    for i in range(10):
        image = np.full_like(scene(), 84)
        image[225:, 100:320] = 150
        box = (100, 225, 320, 269) if i % 2 else BOX
        assert tracker.update(image, .12+i*.06, True, False, box, box) is None


def test_shaded_case_cannot_renew_identity_on_gradient():
    for projected in (BOX, None):
        tracker = MotionOverlay(BOX, scene()).shaded
        for i in range(2):
            tracker.update(scene(), i*.06, True, False, BOX, BOX)
        assert tracker.hit is not None
        wall = np.full_like(scene(), 188)
        wall[60:150, 80:170] = (62+np.arange(90)//2)[:, None, None]
        for i in range(12):
            tracker.update(wall, .12+i*.06, True, False, projected, BOX)
        assert tracker.hit is None


def test_shaded_case_needs_a_lid_after_short_gap():
    tracker = MotionOverlay(BOX, scene()).shaded
    for i in range(2):
        tracker.update(scene(), i*.06, True, False, BOX, BOX)
    assert tracker.update(np.zeros_like(scene()), .12, True, False) is None
    wall = np.full_like(scene(), 188)
    wall[60:150, 80:170] = (62+np.arange(90)//2)[:, None, None]
    assert tracker.update(wall, .18, True, False, BOX, BOX) is None


def test_generic_geometry_veto_also_clears_temporary_bridges():
    from src.smooth_display import StampedResult
    from src.tracker_engine import TrackingResult

    frame = scene(seam=False)
    overlay = MotionOverlay(BOX, frame)
    overlay.trusted_at = 0
    overlay.views.append((None, None))
    overlay.observe(1, frame)
    mask = np.zeros(frame.shape[:2], bool)
    mask[60:269, :358] = True
    result = TrackingResult(1, mask, (0, 60, 358, 269), 4, 90)
    stamp = StampedResult(1, result, 0, input_seq=1, input_frame=frame)
    shown = overlay.project(stamp, frame, now=.05)
    assert shown.mask is None and overlay.reason == 'geometry'
    assert overlay.trusted_at is None and not overlay.views


def test_dark_overlay_masks_actual_dark_pixels_then_hides_on_face_veto():
    from src.smooth_display import StampedResult
    from src.tracker_engine import TrackingResult

    frame = scene()
    overlay = MotionOverlay(BOX, frame)
    mask = np.zeros(frame.shape[:2], bool)
    mask[60:150, 80:170] = True
    result = TrackingResult(1, mask, BOX, 4, 90)
    for i in range(3):
        frame = frame.copy()
        frame[0, 0] = i
        overlay.observe(i, frame)
        stamp = StampedResult(i, result, 0, input_seq=i, input_frame=frame, bam_mat=i == 2)
        shown = overlay.project(stamp, frame, now=.06*i)
        if i == 1:
            assert shown.bbox == BOX and shown.mask.any()
        else:
            assert shown.mask is None
