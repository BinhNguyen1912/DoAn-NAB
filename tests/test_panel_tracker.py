"""Kiểm tra bộ dò điều khiển trên ảnh giả lập có danh tính biết trước."""

import cv2
import numpy as np

from src.motion_overlay import MotionOverlay
from src.panel_tracker import PanelTracker
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


def _remote(keys=True):
    patch = np.full((240, 80, 3), 228, np.uint8)
    patch[18:69, 12:68] = 100
    patch[80:96, 30:50] = (115, 120, 218)
    if keys:
        for y in range(114, 210, 17):
            for x in (16, 40, 64):
                cv2.circle(patch, (x, y), 7, (155, 155, 155), -1)
    return patch


def _scene(x=None):
    frame = np.full((360, 600, 3), 75, np.uint8)
    frame[50:290, 420:500] = _remote(False)
    if x is not None:
        frame[50:290, x : x + 80] = _remote()
    return frame


def test_panel_recovery_ignores_wrong_model_box_and_repeated_frames():
    frame = _scene(20)
    motion = MotionOverlay((20, 50, 100, 290), frame)
    assert motion.panel is not None
    mask = np.zeros((360, 600), bool)
    mask[50:290, 420:500] = True
    result = TrackingResult(0, mask, (420, 50, 500, 290), 6, 100)

    def render(i, img, blocked=False):
        motion.observe(i, img)
        stamp = StampedResult(i, result, 0, input_seq=i, input_frame=img)
        return motion.project(stamp, img, blocked, now=i / 20)

    assert render(1, frame).mask is None
    assert render(2, frame.copy()).mask is None
    assert render(3, _scene(30)).mask[120, 60]
    for i in range(4, 12):
        img = _scene()
        img[0, 0] = i
        assert render(i, img).mask is None
    assert render(12, _scene(210)).mask is None
    back = render(13, _scene(220))
    assert back.mask[120, 250] and not back.mask[120, 450]
    assert result.bbox == (420, 50, 500, 290) and result.mask[120, 450]
    assert render(14, _scene(230), True).mask is None
    assert render(15, _scene(240)).mask is None


def test_horizontal_fast_motion_and_repeat_timeout():
    tracker = PanelTracker.create(_remote())
    for i, x in enumerate((20, 85, 155, 220)):
        frame = _scene()
        frame[135:215, x : x + 240] = cv2.rotate(_remote(), cv2.ROTATE_90_CLOCKWISE)
        hit = tracker.update(frame, i / 20, True, False)
        if i:
            assert hit and abs(hit[0][0] - x) <= 3 and abs(hit[0][2] - x - 240) <= 3
    assert tracker.update(frame, 0.4, False, False) is None


def test_plain_remote_and_pen_do_not_activate_panel():
    assert PanelTracker.create(_remote(False)) is None
    assert PanelTracker.create(np.full((200, 40, 3), 235, np.uint8)) is None


def test_no_partial_substitution_in_center():
    tracker = PanelTracker.create(_remote())
    tracker.update(_scene(20), 0, True, False)
    assert tracker.update(_scene(21), 0.05, True, False)
    frame = _scene()
    frame[50:170, 20:100] = _remote(False)[:120]
    assert tracker.update(frame, 0.1, True, False) is None


def test_reject_short_keypad_even_with_identical_screen_and_button():
    tracker = PanelTracker.create(_remote())
    other = _remote(False)
    for x in (25, 55):
        for y in (120, 137, 154):
            cv2.circle(other, (x, y), 8, (115, 115, 115), -1)
    for i in range(4):
        frame = _scene()
        frame[50:290, 420:500] = other
        frame[0, 0] = i
        assert tracker.update(frame, i / 20, True, False) is None


def test_bridge_keeps_orientation_when_contours_merge_next_to_distractor():
    tracker = PanelTracker.create(_remote())
    tracker.update(_scene(20), 0, True, False)
    assert tracker.update(_scene(21), 0.05, True, False)
    frame = _scene(22)
    frame[50:290, 102:250] = 228
    hit = tracker.update(frame, 0.1, True, False)
    assert hit and hit[1][100, 60] and not hit[1][100, 180]
    assert tracker.update(frame, 0.3, True, False) is None


def _covered(x, screen=100, orange=False):
    frame = _scene()
    remote = _remote()
    remote[18:69, 12:68] = screen
    if orange:
        remote[80:96, 30:50] = (65, 160, 215)
    frame[50:290, x : x + 80] = remote
    frame[185:290, x - 3 : x + 85] = (110, 145, 189)
    return frame


def test_half_covered_needs_two_new_images_and_keeps_visible_top():
    tracker = PanelTracker.create(_remote())
    assert tracker.update(_covered(100), 0, True, False) is None
    assert tracker.update(_covered(100), 0.03, False, False) is None
    for i in range(1, 16):
        x = 100 + i * 5
        hit = tracker.update(_covered(x), i / 20, True, False)
        assert hit and hit[1][95, x + 40] and not hit[1][245, x + 40]
        assert not hit[1][100, 450]
    assert tracker.update(_scene(), 0.8, True, False) is None


def test_orange_key_and_hand_are_not_the_target():
    tracker = PanelTracker.create(_remote())
    tracker.update(_covered(60), 0, True, False)
    assert tracker.update(_covered(61), 0.05, True, False)
    for i in range(2, 10):
        assert (
            tracker.update(_covered(60 + i, orange=True), i / 20, True, False) is None
        )


def test_screen_glare_does_not_extend_its_own_deadline():
    tracker = PanelTracker.create(_remote())
    tracker.update(_covered(60), 0, True, False)
    assert tracker.update(_covered(61), 0.05, True, False)
    assert tracker.update(_covered(62, 231), 0.1, True, False)
    assert tracker.update(_covered(63, 231), 0.15, True, False)
    assert tracker.update(_covered(64, 231), 0.2, True, False)
    assert tracker.update(_covered(65, 231), 0.25, True, False) is None


def test_cut_keypad_at_either_edge_does_not_transfer_to_plain_panel():
    for mirror in (True, False):
        tracker = PanelTracker.create(_remote())
        for i, width in enumerate([80, 76, 56, 39, 35, 32, 31, 30, 29, 28, 27, 26, 25]):
            frame = _scene()
            frame[50:290, :width] = _remote()[:, -width:]
            hit = tracker.update(
                cv2.flip(frame, 1) if mirror else frame, i / 20, True, False
            )
            if i:
                assert hit and hit[1][120, -10 if mirror else 10]
                assert hit[0][2] - hit[0][0] <= width + 3
        frame[50:290, :width] = _remote(False)[:, -width:]
        assert (
            tracker.update(cv2.flip(frame, 1) if mirror else frame, 0.65, True, False)
            is None
        )


def test_covered_plain_panel_with_same_red_key_is_rejected():
    for target in (True, False):
        tracker = PanelTracker.create(_remote())
        for i in range(5):
            frame = _covered(100 + 2 * i) if target else _scene()
            frame[185:290, 417:505] = (110, 145, 189)
            frame[0, 0] = i
            hit = tracker.update(frame, i / 20, True, False)
            if target and i:
                assert hit and hit[1][100, 140] and not hit[1][100, 450]
            else:
                assert hit is None


def test_two_identical_covered_candidates_do_not_confirm_each_other():
    tracker = PanelTracker.create(_remote())
    for i in range(4):
        frame = _covered(100)
        frame[50:290, 420:500] = frame[50:290, 100:180]
        frame[0, 0] = i
        assert tracker.update(frame, i / 20, True, False) is None


def test_plain_lid_is_not_a_keypad_or_an_upside_down_screen():
    for start in (160, 185, 225, 250):
        tracker = PanelTracker.create(_remote())
        for i in range(4):
            frame = _scene()
            frame[start:290, 417:505] = (110, 145, 189)
            frame[0, 0] = i
            assert tracker.update(frame, i / 20, True, False) is None


def _keypad_with_glare():
    panel = _remote()
    panel[18:69, 12:68] = 245
    for x in (16, 64):
        cv2.circle(panel, (x, 87), 7, (151, 151, 151), -1)
    return panel


def test_lcd_glare_requires_side_keys_and_lower_rows():
    target = _keypad_with_glare()
    for patch in (target, cv2.rotate(target, cv2.ROTATE_90_CLOCKWISE)):
        tracker = PanelTracker.create(patch)
        assert tracker is not None and tracker.glared
    plain = target.copy()
    plain[106:] = 228
    assert PanelTracker.create(plain) is None
    target[76:99, :26] = 228
    assert PanelTracker.create(target) is None


def test_lcd_reference_recovers_only_after_confirmed_keypad():
    patch = _keypad_with_glare()
    tracker = PanelTracker.create(patch)
    patch[18:69, 12:68] = 100
    for i in range(2):
        frame = _scene()
        frame[50:290, 40 + i : 120 + i] = patch
        hit = tracker.update(frame, i / 20, True, False)
        assert tracker.glared == (i == 0)
    assert hit and hit[1][90, 80] and not hit[1][90, 450]


def test_crossing_cream_panel_does_not_enlarge_box():
    patch = _keypad_with_glare()
    tracker = PanelTracker.create(patch)
    patch[18:69, 12:68] = 135
    for i in range(6):
        frame = _scene()
        frame[50:290, 210 + i : 290 + i] = patch
        frame[190:265, 100:340] = (198, 218, 225)
        hit = tracker.update(frame, i / 20, True, False)
        if i:
            assert hit and hit[1][95, 250]
            assert not hit[1][210, 160] and hit[0][3] < 202
            assert not tracker.independent


def test_panel_warning_keeps_face_veto_and_rejects_blank_frame():
    patch = _keypad_with_glare()
    frame = _scene()
    frame[50:290, 50:130] = patch
    motion = MotionOverlay((50, 50, 130, 290), frame)
    result = TrackingResult(0, np.zeros(frame.shape[:2], bool), (0, 0, 0, 0), -2, 100)
    for i in range(5):
        img = np.roll(frame, 18 * i, axis=1) if i < 4 else _scene()
        motion.observe(i, img)
        stamp = StampedResult(
            i, result, 0, input_seq=i, input_frame=img, bam_mat=i == 3
        )
        hit = motion.project(stamp, img, now=i / 20, model_switch=True)
        if i in (1, 2):
            assert hit.mask is not None and motion.reason == "panel_switch"
        else:
            assert hit.mask is None


def test_glared_target_rejects_orange_substitute_even_after_tracking():
    for level in (100, 245):
        tracker = PanelTracker.create(_keypad_with_glare())
        for i in range(2):
            img = _scene()
            img[50:290, 420:500] = _keypad_with_glare()
            img[0, 0] = i
            tracker.update(img, i / 20, True, False)
        assert tracker.independent
        other = _remote()
        other[80:96, 30:50] = (65, 160, 215)
        other[18:69, 12:68] = level
        for i in range(2, 10):
            img = _scene()
            img[50:290, 420:500] = other
            img[0, 0] = i
            assert tracker.update(img, i / 20, True, False) is None
            assert not tracker.independent


def test_same_red_button_without_neighbors_cannot_continue_warning():
    tracker = PanelTracker.create(_keypad_with_glare())
    for i in range(20):
        frame = _scene()
        frame[50:290, 420:500] = _keypad_with_glare() if i < 2 else _remote()
        frame[0, 0] = i
        hit = tracker.update(frame, i / 20, True, False)
        if i == 1:
            assert hit and tracker.independent
        if i >= 2:
            assert hit is None and not tracker.independent


def test_bright_background_and_crossing_follow_visible_keys():
    panel = _keypad_with_glare()
    panel[18:69, 12:68] = 130
    tracker = PanelTracker.create(panel)
    for i, x in enumerate((90, 125, 170, 135, 80, 140, 200)):
        frame = np.full((360, 600, 3), 208, np.uint8)
        frame[50:290, x : x + 80] = panel
        if i >= 3:
            frame[185:270, 45:390] = (200, 218, 232)
        hit = tracker.update(frame, i / 20, True, False)
        if i:
            assert hit and hit[1][110, x + 40]
            if i >= 3:
                assert hit[0][3] <= 190 and not tracker.independent
    assert tracker.update(_scene(), 0.36, True, False) is None


def test_key_anchor_requires_current_evidence_and_expires():
    panel = _keypad_with_glare()
    panel[18:69, 12:68] = 130
    tracker = PanelTracker.create(panel)
    for i, x in enumerate((120, 125, 185, 130, 95, 120, 160, 180)):
        frame = np.full((360, 600, 3), 75 if i < 2 else 228, np.uint8)
        frame[50:290, x : x + 80] = panel
        hit = tracker.update(frame, i / 10, True, False)
        if i in (2, 3, 4, 5):
            assert hit and abs(hit[0][0] - x) < 6
            assert not tracker.independent
        if i >= 6:
            assert hit is None
    assert tracker.update(frame, 0.8, True, True) is None
    assert tracker.key_anchor is None


def test_partial_anchor_rejects_substitute_and_blank():
    panel = _keypad_with_glare()
    panel[18:69, 12:68] = 130
    lid = panel.copy()
    lid[106:] = 228
    blank_lcd = lid.copy()
    blank_lcd[:75] = 228
    for other in (_remote(), np.full_like(panel, 228), lid, blank_lcd):
        tracker = PanelTracker.create(panel)
        for i in range(3):
            frame = _scene()
            frame[50:290, 200:280] = panel if i < 2 else other
            frame[185:260, 100:340] = (198, 218, 225)
            hit = tracker.update(frame, i / 20, True, False)
            if i == 1:
                assert hit and tracker.key_anchor is not None
            if i == 2:
                assert hit is None


def test_merged_contour_keeps_recent_partial_width(monkeypatch):
    panel = _keypad_with_glare()
    panel[18:69, 12:68] = 130
    tracker = PanelTracker.create(panel)
    for i in range(2):
        frame = _scene()
        frame[50:290, 200:280] = panel
        frame[185:260, 100:340] = (198, 218, 225)
        tracker.update(frame, i / 20, True, False)
    stamp, pts, partial, _ = tracker.key_anchor
    assert partial
    merged = (pts - pts.mean(axis=0)) * 1.6 + pts.mean(axis=0)
    # Giả lập một đường bao gộp hai vỏ dù hàng phím còn rõ.
    sample = cv2.resize(panel, (40, 120))
    monkeypatch.setattr(
        tracker, "_best", lambda *args: (1, merged, False, sample, True)
    )
    moved = np.roll(frame, 21, axis=1)
    hit = tracker.update(moved, 0.1, True, False)
    assert hit and hit[1][110, 260]
    assert hit[0][2] - hit[0][0] < 90 and hit[0][3] < 190
    assert not tracker.independent and tracker.key_anchor[0] == stamp


def test_square_near_face_cannot_borrow_keys_below_contour(monkeypatch):
    from src import panel_parts

    tracker = PanelTracker.create(_remote())
    panel = _covered(60)[50:290, 60:140]
    patch = cv2.resize(panel, (40, 120), interpolation=cv2.INTER_AREA)
    assert panel_parts._head_score(patch, False, tracker.reference, False) > 0
    pts = np.float32([[60, 50], [140, 50], [140, 134], [60, 134]])
    candidate = pts, patch, False, False, [[0, 0], [39, 0], [39, 42]]
    monkeypatch.setattr(panel_parts, "_regions", lambda frame: [candidate])
    assert (
        panel_parts.locate_part(
            _covered(60), None, tracker.layout, tracker.reference, False
        )
        is None
    )


def test_keypad_rotation_without_closed_outline(monkeypatch):
    from src import panel_tracker

    # Chỉ giữ nhánh dò phím để tránh kết quả từ đường bao hoặc ô nối.
    monkeypatch.setattr(panel_tracker, "_panels", lambda *args, **kwargs: ())
    monkeypatch.setattr(panel_tracker, "locate_part", lambda *args: None)
    monkeypatch.setattr(PanelTracker, "_bridge", lambda *args: None)
    target = _keypad_with_glare()
    target[18:69, 12:68] = 118
    tracker = PanelTracker.create(target)
    for i, (x, angle) in enumerate(
        [(260, 0), (310, 0), (210, 45), (315, 90), (200, 45), (320, 0)]
    ):
        frame = np.full((480, 640, 3), 143, np.uint8)
        frame[120:360, x - 40 : x + 40] = target
        mat = cv2.getRotationMatrix2D((x, 240), angle, 1)
        frame = cv2.warpAffine(frame, mat, (640, 480))
        hit = tracker.update(frame, i / 20, True, False)
        if not i:
            assert hit is None
        else:
            assert hit and hit[1][240, x]
            assert tracker.independent
            if angle == 90:
                assert hit[0][2] - hit[0][0] > 200 and hit[0][3] - hit[0][1] < 110
    assert tracker.update(frame, 0.31, True, True) is None
    assert tracker.update(frame, 0.33, True, False) is None


def test_rotated_search_rejects_lid_and_skin():
    from src.panel_rotation import rotated_panels

    target = _keypad_with_glare()
    tracker = PanelTracker.create(target)
    for color in (228, (116, 148, 204)):
        other = target.copy()
        other[106:] = color
        frame = np.full((480, 640, 3), 130, np.uint8)
        frame[120:360, 200:280] = other
        assert not list(rotated_panels(frame, tracker.keys))


def test_red_noise_limits_rotation_work(monkeypatch):
    from src import panel_rotation

    frame = np.full((480, 640, 3), 216, np.uint8)
    for y in range(15, 450, 40):
        for x in range(15, 610, 40):
            frame[y : y + 18, x : x + 16] = (115, 120, 218)
    count = 0
    remap = cv2.remap

    def measure(*args, **kwargs):
        nonlocal count
        count += 1
        return remap(*args, **kwargs)

    monkeypatch.setattr(cv2, "remap", measure)
    tracker = PanelTracker.create(_keypad_with_glare())
    assert not list(panel_rotation.rotated_panels(frame, tracker.keys))
    assert 0 < count <= 3


def test_short_panel_cannot_borrow_lcd_from_background():
    target = _keypad_with_glare()
    target[18:69, 12:68] = 100
    tracker = PanelTracker.create(target)
    other = target.copy()
    other[:75] = 130
    other[102:] = 228
    for x in (16, 40):
        for y in range(114, 210, 17):
            cv2.circle(other, (x, y), 7, (155, 155, 155), -1)
    for i in range(4):
        frame = np.full((480, 640, 3), 130, np.uint8)
        frame[120:360, 200:280] = other
        frame[0, 0] = i
        assert tracker.update(frame, i / 20, True, False) is None
        assert not tracker.independent


def _dim_remote():
    target = _keypad_with_glare()
    target[18:69, 12:68] = 70
    # Tỷ lệ giữa LCD và nút chính của điều khiển dài.
    target[70:106] = 228
    for x in (16, 64):
        cv2.circle(target, (x, 98), 7, (143, 143, 143), -1)
    target[91:105, 30:50] = (115, 120, 218)
    return target


def test_backlit_remote_changes_direction_and_disappears():
    target = _dim_remote()
    tracker = PanelTracker.create(target)
    assert tracker and tracker.has_cluster
    for i, x in enumerate((40, 130, 240, 110, 30)):
        frame = np.full((480, 640, 3), 48, np.uint8)
        frame[80:320, x : x + 80] = (target * 0.63).astype(np.uint8)
        hit = tracker.update(frame, i / 20, True, False)
        if i:
            assert hit and hit[1][173, x + 40] and hit[1][260, x + 40]
        else:
            assert hit is None
    frame[:] = 48
    assert tracker.update(frame, 0.26, True, False) is None


def test_dark_screen_with_horizontal_obstruction_needs_real_keys():
    target = _dim_remote()
    tracker = PanelTracker.create(target)
    for i in range(4):
        frame = np.full((480, 640, 3), 48, np.uint8)
        frame[80:320, 180:260] = (target * 0.66).astype(np.uint8)
        frame[193:270, 90:355] = (145, 158, 170)
        frame[210:260, 192:246] = 95
        if i >= 2:
            frame[169:187, 180:260] = 150
        hit = tracker.update(frame, i / 20, True, False)
        if i == 1:
            assert hit and hit[1][123, 220] and not hit[1][232, 220]
            assert not tracker.independent
        if i >= 2:
            assert hit is None


def test_new_screen_path_respects_face_and_repeat():
    target = _dim_remote()
    tracker = PanelTracker.create(target)
    frame = np.full((480, 640, 3), 48, np.uint8)
    frame[80:320, 180:260] = (target * 0.63).astype(np.uint8)
    assert tracker.update(frame, 0, True, False) is None
    assert tracker.update(frame, 0.05, False, False) is None
    assert tracker.update(frame, 0.1, True, False)
    assert tracker.update(frame, 0.15, True, True) is None
    assert tracker.anchor is None
    assert tracker.update(frame, 0.2, True, False) is None


def test_margin_needs_both_screen_and_key_rows():
    from src.panel_screen import track_margin

    target = _dim_remote()
    gray = cv2.cvtColor(target, cv2.COLOR_BGR2GRAY)
    anchor = (
        0.0,
        np.float32([[540, 80], [620, 80], [620, 320], [540, 320]]),
        gray,
        540,
        80,
    )
    frame = np.full((480, 640, 3), 48, np.uint8)
    frame[80:320, 600:] = target[:, :40]
    assert track_margin(frame, anchor, 0.2) is not None
    assert track_margin(frame, anchor, 1.2) is None
    frame[190:320, 600:] = 228
    assert track_margin(frame, anchor, 0.3) is None


def test_screen_rejects_missing_lower_rows():
    target = _dim_remote()
    tracker = PanelTracker.create(target)
    target[164:] = 228
    for i in range(4):
        frame = np.full((480, 640, 3), 48, np.uint8)
        frame[80:320, 240:320] = (target * 0.63).astype(np.uint8)
        assert tracker.update(frame, i / 20, True, False) is None
        assert not tracker.independent


def test_margin_does_not_ignore_visible_button_change():
    for x in (40, 540):
        for replacement in (228, (65, 160, 215)):
            target = _dim_remote()
            tracker = PanelTracker.create(target)
            for i in range(6):
                frame = np.full((480, 640, 3), 48, np.uint8)
                if i >= 2:
                    target[91:105, 30:50] = replacement
                frame[80:320, x : x + 80] = (target * 0.63).astype(np.uint8)
                hit = tracker.update(frame, i / 20, True, False)
                if i == 1:
                    assert hit
                if i >= 2:
                    assert hit is None


def test_blurred_bridge_rejects_missing_flanks():
    for x in (40, 240, 540):
        target = _dim_remote()
        tracker = PanelTracker.create(target)
        for i in range(12):
            if i == 2:
                target[88:109, :25] = 228
                target[88:109, 55:] = 228
            frame = np.full((480, 640, 3), 48, np.uint8)
            frame[80:320, x : x + 80] = (target * 0.63).astype(np.uint8)
            hit = tracker.update(frame, i / 20, True, False)
            if i == 1:
                assert hit
            if i >= 2:
                assert hit is None


def test_partial_display_does_not_stretch_and_never_holds_blank():
    target = _dim_remote()
    tracker = PanelTracker.create(target)
    for i in range(13):
        frame = np.full((480, 640, 3), 48, np.uint8)
        frame[80:320, 180:260] = (target * 0.66).astype(np.uint8)
        if i < 2:
            frame[193:270, 90:355] = (145, 158, 170)
            frame[210:260, 192:246] = 95
        hit = tracker.update(frame, i / 20, True, False)
        if i in (1, 2):
            assert hit and hit[0][3] < 220 and not tracker.independent
        if i == 12:
            assert hit and hit[0][3] > 270
    frame[:] = 48
    assert tracker.update(frame, 0.65, True, False) is None


def _side_scene():
    panel = _keypad_with_glare()
    panel[18:69, 12:68] = 100
    panel[:, :, 0] += 10
    tracker = PanelTracker.create(panel)
    frame = np.full((360, 600, 3), 75, np.uint8)
    frame[135:215, 120:360] = cv2.rotate(panel, cv2.ROTATE_90_CLOCKWISE)
    tracker.update(frame, 0, True, False)
    assert tracker.update(frame, 0.04, True, False)
    assert tracker.side is not None
    return tracker, frame


def test_side_keys_keep_axis_without_confirming_model_switch():
    tracker, frame = _side_scene()
    frame[65:305, 220:360] = (175, 194, 210)
    hit = tracker.update(frame, 0.08, True, False)
    assert hit and hit[0][2] - hit[0][0] > 2 * (hit[0][3] - hit[0][1])
    assert hit[1][177, 178] and not tracker.independent
    assert tracker.anchor[0] == 0.04
    assert tracker.update(frame, 0.09, False, True) is None
    assert tracker.side is None
    assert tracker.update(frame, 0.10, True, False) is None


def test_side_lcd_needs_current_evidence_and_expires():
    tracker, frame = _side_scene()
    frame[:, :270] = 75
    side = tracker.side
    assert side.locate(frame, 0.08) is not None
    assert side.locate(np.full_like(frame, 220), 0.12) is None
    assert side.locate(frame, 0.25) is None
    assert side.stamp == 0.08


def test_side_partial_cannot_renew_full_reference():
    tracker, frame = _side_scene()
    frame[:, 220:] = 75
    for i in range(1, 40):
        assert tracker.side.locate(frame, 0.04 + i / 10) is not None
    assert tracker.side.locate(frame, 4.05) is None
    assert not tracker.update(frame, 4.1, True, False)


def test_side_rejects_visible_blank_lid_or_orange_key():
    for start, stop, color in (
        (120, 284, (238, 228, 228)),
        (286, 360, (238, 228, 228)),
        (264, 280, (65, 160, 215)),
    ):
        tracker, frame = _side_scene()
        if start == 264:
            frame[165:185, start:stop] = color
        else:
            frame[135:215, start:stop] = color
        for i in range(8):
            frame[0, 0] = i
            assert tracker.update(frame, 0.08 + i / 10, True, False) is None
