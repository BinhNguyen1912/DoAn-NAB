"""Motion 43: đổi sáng, nối có bằng chứng, chặn ảnh lặp và vật thay thế."""
import cv2
import numpy as np

from src.adaptive_panel import AdaptivePanel
from src.panel_backlit import BacklitPanel

BOX = (40, 40, 105, 205)
POINTS = np.float32([[40, 43], [100, 40], [104, 200], [44, 204]])


def scene(value=90):
    frame = np.full((260, 260, 3), 35, np.uint8)
    frame[40:205, 40:105] = value
    frame[51:91, 49:96] = 24
    for y in range(112, 196, 21):
        for x in (53, 72, 92):
            cv2.circle(frame, (x, y), 6, (37, 37, 37), -1)
    return frame


def setup_panel(monkeypatch, hits):
    hits = iter(hits)
    seen = []

    def update(self, frame, now, fresh, blocked):
        seen.append((frame.copy(), blocked))
        return None if blocked else next(hits)

    monkeypatch.setattr(BacklitPanel, 'update', update)
    return AdaptivePanel(BOX), seen


def test_gain_only_changes_private_image_and_skips_repeats(monkeypatch):
    panel, seen = setup_panel(monkeypatch, [POINTS])
    frame = scene()
    panel.update(frame, 10, True, False)
    assert 1 < panel.gain <= 1.48
    assert seen[0][0].mean() > frame.mean()
    assert np.array_equal(frame, scene())
    assert panel.update(frame, 10.04, False, False) is not None
    assert panel.update(frame, 10.16, False, False) is None
    assert len(seen) == 1


def test_bright_input_is_unchanged(monkeypatch):
    panel, seen = setup_panel(monkeypatch, [POINTS])
    panel.update(scene(160), 1, True, False)
    assert panel.gain == 1
    assert np.array_equal(seen[0][0], scene(160))


def test_bridge_preserves_rotation_and_never_renews_itself(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS, None, None, None])
    frame = scene()
    panel.update(frame, 1, True, False)
    moved = np.roll(frame, 8, axis=1)
    for now in (1.05, 1.2):
        assert np.allclose(panel.update(moved, now, True, False), POINTS + [8, 0])
    assert panel.update(moved, 1.24, True, False) is None


def test_bridge_compares_masked_pixels_as_images(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS])
    frame = scene()
    panel.update(frame, 1, True, False)
    match = cv2.matchTemplate
    shapes = []

    def require_images(image, template, method):
        assert image.ndim == template.ndim == 2
        shapes.append(template.shape)
        return match(image, template, method)

    monkeypatch.setattr(cv2, "matchTemplate", require_images)
    assert np.allclose(panel._bridge(np.roll(frame, 8, axis=1)), POINTS + [8, 0])
    assert (panel.interior.sum(), 1) in shapes


def test_no_bridge_onto_blank_or_across_block(monkeypatch):
    panel, seen = setup_panel(monkeypatch, [POINTS, None, None])
    panel.update(scene(), 0, True, False)
    assert panel.update(np.full_like(scene(), 96), .06, True, False) is None
    assert panel.update(scene(), .08, False, True) is None
    assert seen[-1][1]
    assert panel.update(scene(), .12, True, False) is None


def test_reacquisition_requires_two_fresh_hits(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS, POINTS, POINTS])
    panel.update(scene(), 0, True, False)
    assert panel.update(scene(), 1, True, False) is None
    assert panel.update(scene(), 1.03, False, False) is None
    assert np.array_equal(panel.update(scene(), 1.08, True, False), POINTS)


def test_implausible_growth_cannot_cover_background(monkeypatch):
    huge = np.float32([[0, 0], [259, 0], [259, 259], [0, 259]])
    panel, _ = setup_panel(monkeypatch, [POINTS, huge])
    panel.update(scene(), 0, True, False)
    assert panel.update(np.zeros_like(scene()), .07, True, False) is None


def test_gain_returns_to_normal_and_can_increase_again(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS] * 25)
    gains = []
    for i, value in enumerate([90]*5 + [160]*15 + [90]*5):
        panel.update(scene(value), i/20, True, False)
        gains.append(panel.gain)
    assert gains[4] > 1
    assert gains[19] == 1
    assert gains[-1] > 1


def test_diagonal_panel_cannot_match_background_after_removal(monkeypatch):
    rng = np.random.default_rng(43)
    bg = rng.integers(68, 188, (360, 360), np.uint8)
    frame = cv2.cvtColor(bg, cv2.COLOR_GRAY2BGR)
    points = cv2.boxPoints(((180, 180), (74, 220), 45))
    first = frame.copy()
    cv2.fillConvexPoly(first, points.astype(np.int32), (128,)*3)
    panel, _ = setup_panel(monkeypatch, [points, None, None])
    panel.update(first, 0, True, False)
    assert panel.update(frame, .05, True, False) is None
    assert panel.update(frame, .13, True, False) is None


def test_bridge_rejects_a_colored_cover_even_with_matching_luminance(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS, None])
    frame = scene()
    panel.update(frame, 0, True, False)
    # Đổi sắc độ nhưng giữ mức xám gần như không đổi.
    covered = frame.copy()
    region = covered[115:195, 40:105]
    region[region[:, :, 1] == 90] = (20, 80, 136)
    assert panel.update(covered, .06, True, False) is None


def test_clipped_panel_uses_visible_area_and_not_lcd_for_exposure(monkeypatch):
    short = np.float32([[40, 185], [104, 185], [104, 340], [40, 340]])
    longer = np.float32([[40, 184], [104, 184], [104, 397], [40, 397]])
    panel, _ = setup_panel(monkeypatch, [short] + [longer]*6)
    frame = scene(160)
    frame[185:, 40:105] = 82
    assert panel.update(frame, 0, True, False) is not None
    for i in range(1, 7):
        assert panel.update(frame, i/20, True, False) is not None
    assert panel.gain == 1


def test_dark_probe_requires_a_unique_original(monkeypatch):
    monkeypatch.setattr(AdaptivePanel, "create", lambda patch, box: AdaptivePanel(box))
    monkeypatch.setattr(AdaptivePanel, "seed", lambda self, frame: None)
    frame = scene(76)
    patch = frame[40:205, 40:105]
    assert AdaptivePanel.probe_selection(frame, patch, BOX) is None
    monkeypatch.setattr(AdaptivePanel, "seed", lambda self, frame: setattr(self, "initial", patch))
    assert AdaptivePanel.probe_selection(frame, patch, BOX).initial is patch
    assert AdaptivePanel.probe_selection(frame, scene(160)[40:205, 40:105], BOX) is None


def test_late_probe_checks_next_new_frame_and_respects_block(monkeypatch):
    panel = AdaptivePanel(BOX)
    panel.started = 0.
    panel.attempts = 6
    calls = []

    def update(frame, now, fresh, blocked):
        calls.append(now)
        if now >= 1.25:
            panel.pending = (now,)

    monkeypatch.setattr(panel, 'update', update)
    frame = scene()
    for now in (1., 1.04, 1.12, 1.25):
        panel.probe(frame, now, True, False)
    assert calls == [1., 1.25]
    panel.probe(frame, 1.26, False, False)
    panel.probe(frame, 1.28, True, False)
    assert calls == [1., 1.25, 1.28]
    panel.probe(frame, 1.29, True, True)
    assert panel.pending is None
    panel.probe(frame, 1.31, True, False)
    assert len(calls) == 3


def test_weak_bridge_requires_matching_keyboard(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS])
    panel.retry_dark = True
    panel.template = np.ones((38, 26), np.uint8)
    frame = scene()
    panel.update(frame, 1, True, False)
    original = cv2.minMaxLoc

    def uncertain(scores):
        low, _, pos, best = original(scores)
        return low, .73, pos, best

    monkeypatch.setattr(cv2, "minMaxLoc", uncertain)
    monkeypatch.setattr(panel, "_similarity", lambda patch: .15)
    assert panel._bridge(frame) is None
    monkeypatch.setattr(panel, "_similarity", lambda patch: .51)
    assert panel._bridge(frame) is not None
    panel.retry_dark = False
    assert panel._bridge(frame) is None


def test_ambiguous_detection_cancels_even_a_matching_bridge(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS])
    frame = scene()
    panel.update(frame, 1, True, False)
    panel.last = (1, None, 160)
    assert panel._bridge(frame) is not None

    def ambiguous(self, *args):
        self.ambiguous = True
        self.last = None

    monkeypatch.setattr(BacklitPanel, 'update', ambiguous)
    assert panel.update(frame, 1.04, True, False) is None
    assert panel.pattern is None and panel.confirmed_at is None
    assert panel.update(frame, 1.08, True, False) is None


def test_block_during_late_confirmation_clears_pose():
    panel = AdaptivePanel(BOX)
    panel.template = np.ones((38, 26), np.uint8)
    panel.last = panel.pose = panel.head = (1, None, 160)
    panel.candidate = (1, BOX)
    assert panel.probe(scene(), 1.05, False, True) is None
    assert panel.last is panel.pose is panel.head is panel.candidate is None


def test_two_keys_require_one_center_and_one_shell_edge():
    points = np.float32([[0, 0], [40, 0], [40, 120], [0, 120]])
    check = AdaptivePanel._single_key
    assert check(points, np.float32([[20, 46], [2, 42]]))
    assert not check(points, np.float32([[20, 46], [21, 47]]))
    assert not check(points, np.float32([[20, 46], [62, 46]]))
    assert not check(None, np.float32([[20, 46], [2, 42]]))


def test_overlay_switches_once_and_never_falls_back_to_unverified_mask(monkeypatch):
    from src.motion_overlay import MotionOverlay
    from src.smooth_display import StampedResult
    from src.tracker_engine import TrackingResult

    frame = np.full((260, 260, 3), 35, np.uint8)
    overlay = MotionOverlay(BOX, frame)
    assert overlay.tracker_name == 'generic'
    panel = AdaptivePanel(BOX)
    overlay.panel_probe = panel
    result = TrackingResult(0, np.ones(frame.shape[:2], bool), (0, 0, 260, 260), 8, 100)
    stamp = StampedResult(1, result, 0, input_seq=1, input_frame=frame)
    monkeypatch.setattr(overlay, '_project', lambda *args: result)
    seen = []

    def update(frame, now, fresh, blocked):
        seen.append(now)
        if len(seen) == 2:
            panel.template = np.ones((38, 26), np.uint8)
            return POINTS

    monkeypatch.setattr(panel, 'update', update)
    overlay.project(stamp, frame, now=0.)
    overlay.project(stamp, frame.copy(), now=.03)
    overlay.project(stamp, frame + 1, now=.06, model_switch=True)
    assert seen == [0.] and overlay.tracker_name == 'generic'
    assert overlay.project(stamp, frame + 2, now=.09).mask[60, 60]
    assert seen == [0., .09] and overlay.panel_probe is None
    assert overlay.project(stamp, frame + 3, now=.12).mask is None
    assert overlay.backlit is panel


def test_second_ambiguous_frame_must_recheck_keys_after_last_was_cleared(monkeypatch):
    panel, _ = setup_panel(monkeypatch, [POINTS])
    frame = scene()
    panel.update(frame, 1, True, False)
    panel.last = (1, None, 160)
    pairs = iter([[[20, 46], [2, 42]], [[20, 46], [21, 47]]])

    def conflict(self, *args):
        self.ambiguous = True
        self.last = None
        transform = cv2.getAffineTransform(np.float32([[0, 0], [40, 0], [40, 120]]), POINTS[:3])
        self.conflicting_keys = cv2.transform(np.float32([next(pairs)]), transform)[0]

    monkeypatch.setattr(BacklitPanel, "update", conflict)
    assert panel.update(frame, 1.04, True, False) is not None
    assert panel.update(frame, 1.08, True, False) is None
    assert panel.pattern is None


def test_edge_requires_one_keyboard_and_rejects_orange():
    from src.panel_edge import locate

    rng = np.random.default_rng(43)
    panel = np.full((120, 40, 3), 178, np.uint8)
    panel[40:52, 15:25] = (76, 85, 190)
    panel[55:106] = rng.integers(80, 199, (51, 40, 1), np.uint8)
    ref = panel[61:99, 7:33, 1].copy()
    frame = np.full((160, 130, 3), 46, np.uint8)
    frame[20:140, :40] = panel
    center, axis = np.float32([45, 66]), np.float32([40, 0])
    hit = locate(frame, center, axis, ref)
    assert hit is not None and abs(hit[:, 0].mean() - 20) < 3
    frame[20:140, 50:90] = panel
    assert locate(frame, center, axis, ref) is None
    frame[20:140, 50:90] = 46
    # Giữ cột giữa, thay hai cột ngoài bằng nhiễu.
    for col in (6, 26):
        frame[76:126, col:col+8] = rng.integers(80, 199, (50, 8, 1), np.uint8)
    assert locate(frame, center, axis, ref) is None
    frame[20:140, :40] = panel
    frame[75:140, :40] = np.roll(panel[55:], 18, axis=0)
    assert locate(frame, center, axis, ref) is None
    frame[20:140, :40] = panel
    frame[60:72, 15:25] = (70, 150, 190)
    assert locate(frame, center, axis, ref) is None


def test_edge_cannot_restart_after_gap_or_extend_forever(monkeypatch):
    panel = AdaptivePanel(BOX)
    panel.template = np.ones((38, 26), np.uint8)
    panel.corners = POINTS
    monkeypatch.setattr('src.adaptive_panel.locate', lambda *args: POINTS)
    panel.display_at = .4
    assert panel._edge(scene(), .4) is None
    panel.display_at = .2
    assert panel._edge(scene(), .2) is not None
    for i in range(3, 8):
        panel.display_at = i / 10
        assert panel._edge(scene(), i / 10) is not None
    panel.display_at = .8
    assert panel._edge(scene(), .8) is None
    panel.update(scene(), .81, True, True)
    assert panel.edge_at is panel.edge_axis is None


def test_edge_miss_breaks_late_chain(monkeypatch):
    panel = AdaptivePanel(BOX)
    panel.template = np.ones((38, 26), np.uint8)
    panel.corners = POINTS
    hits = iter([POINTS, None, POINTS])
    monkeypatch.setattr('src.adaptive_panel.locate', lambda *args: next(hits))
    panel.display_at = .22
    assert panel._edge(scene(), .22) is not None
    panel.display_at = .25
    assert panel._edge(scene(), .25) is None
    panel.display_at = .28
    assert panel._edge(scene(), .28) is None


def _right_scene():
    # Nút đỏ sát mép phải, màn hình đã nằm ngoài khung.
    rng = np.random.default_rng(431)
    panel = np.full((120, 40, 3), 145, np.uint8)
    panel[41:52, 15:25] = (70, 75, 185)
    panel[56:106] = rng.integers(88, 166, (50, 40, 1), np.uint8)
    frame = np.full((280, 320, 3), 44, np.uint8)
    frame[100:180, 80:] = cv2.rotate(cv2.resize(panel, (80, 240)), cv2.ROTATE_90_CLOCKWISE)
    corners = np.float32([[320, 100], [320, 180], [80, 180], [80, 100]])
    return frame, corners


def test_side_view_tracks_keyboard_without_lcd_and_expires():
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 1., corners)
    assert view is not None
    for i in range(1, 4):
        shifted = np.roll(frame, 16*i, axis=1)
        shifted[:, :16*i] = 44
        hit = view.follow(shifted, 1+i/10)
        assert hit is not None
        assert np.allclose(hit, corners + [16*i, 0], atol=3)
    assert view.follow(shifted, 1.34) is not None
    assert view.follow(shifted, 1.4) is not None
    assert view.follow(shifted, 1.47) is None


def test_side_view_does_not_follow_replacement_or_restart_after_miss():
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    other = frame.copy()
    other[100:180, 106:210] = 145
    assert view.follow(other, .03) is None
    assert view.follow(frame, .06) is None
    assert SideView.capture(frame, 0., corners).follow(frame, .14) is None


def test_side_view_rejects_two_matching_keyboards():
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    both = frame.copy()
    both[55:135] = both[145:225] = frame[100:180]
    both[135:145] = 44
    assert view.follow(both, .04) is None


def test_ambiguous_match_never_retries_a_smaller_region(monkeypatch):
    from src.panel_edge import SideView, locate

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    panel = cv2.resize(cv2.rotate(frame[100:180, 80:], cv2.ROTATE_90_COUNTERCLOCKWISE), (40, 120))
    ref = panel[61:99, 7:33, 1]
    both = np.full((330, 320, 3), 44, np.uint8)
    both[76:156] = both[212:292] = frame[100:180]

    def forbidden(*args):
        raise AssertionError('ambiguous keyboard')

    with monkeypatch.context() as patch:
        patch.setattr(view, 'follow', forbidden)
        assert locate(both, np.float32([228, 140]), np.float32([0, 80]), ref, view, .04) is None
    assert view.follow(frame, .06) is None


def test_side_view_requires_structure_in_both_columns():
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    frame[100:133, 104:215] = frame[147:180, 104:215] = 145
    assert SideView.capture(frame, 0., corners) is None


def test_blur_at_right_edge_requires_visual_evidence():
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    shifted = np.roll(frame, 35, axis=1)
    shifted[:, :35] = 44
    for color, keep_keys in [((70, 75, 185), True), ((70, 75, 185), False),
                             ((70, 150, 190), True)]:
        view = SideView.capture(frame, 1., corners)
        for now in (1.1, 1.2, 1.3):
            assert view.follow(shifted, now) is not None

        current = shifted.copy()
        # Nhòe ngang theo chiều rộng và giữ các viền còn thấy.
        current[100:180, 143:241] = cv2.blur(current[100:180, 143:241], (1, 11))
        if not keep_keys:
            current[100:180, 143:241] = 145
        current[128:151, 251:273] = color
        hit = view.follow(current, 1.34)
        assert (hit is not None) == (keep_keys and color == (70, 75, 185))


def test_second_blurred_keyboard_outside_follow_radius_blocks_the_box(monkeypatch):
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    view.recent = corners + np.float32([35, 0])
    anchor = view.recent[:2].mean(axis=0) + (46/120)*(view.recent[3]-view.recent[0])
    near = anchor + [0, 10]
    far = anchor + [0, 70]
    monkeypatch.setattr('src.panel_edge._blurred_pose', lambda *args: view.recent)
    assert view._blurred(frame, [near], anchor, 80) is not None
    assert view._blurred(frame, [near, far], anchor, 80) is None


def test_border_padding_does_not_count_as_a_shell_edge():
    from src.panel_edge import _visible_band

    inverse = np.float64([[1, 0, 266], [0, 1, 2]])
    assert _visible_band(inverse, (280, 320, 3), 6, 53, 18, 101)
    assert not _visible_band(inverse, (280, 320, 3), 46, 53, 59, 101)


def test_distinct_sharp_and_blurred_matches_stop_side_view(monkeypatch):
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    view.last = .3
    view.recent = corners + np.float32([35, 0])
    monkeypatch.setattr(view, '_sharp', lambda *args: view.recent)
    monkeypatch.setattr(view, '_blurred', lambda *args: view.recent + np.float32([0, 35]))
    assert view.follow(frame, .34) is None
    assert view.last is None


def test_rotating_panel_only_resolves_a_weak_oversize_reflection(monkeypatch):
    tracker = AdaptivePanel(BOX)
    tracker.template = np.zeros((38, 26), np.uint8)
    tracker.last = (.98, np.float32([72, 108]), 160)
    panel, glare = (np.random.default_rng(seed).integers(70, 180, (120, 40, 3), np.uint8)
                    for seed in (507, 508))
    monkeypatch.setattr('src.adaptive_panel._key_cluster', lambda patch: True)
    confidence = {id(panel): .54, id(glare): .15}
    monkeypatch.setattr(tracker, "_similarity", lambda sample: confidence[id(sample)])
    target = POINTS, panel, np.float32([84, 108]), 168
    reflection = POINTS, glare, np.float32([45, 124]), 305
    assert tracker._resolve_reflection([reflection, target], 1.) is not None
    assert tracker._resolve_reflection([reflection, target], 1.12) is None
    remote = POINTS, glare, np.float32([145, 124]), 305
    assert tracker._resolve_reflection([remote, target], 1.) is None
    confidence[id(glare)] = .45
    assert tracker._resolve_reflection([reflection, target], 1.) is None


def test_lcd_bridge_requires_the_screen_and_red_key():
    from src.panel_edge import _lcd_at_edge

    size = (320, 280)
    corners = np.float32([[295, 60], [322, 127], [125, 206], [98, 139]])
    anchor = corners[:2].mean(axis=0) + (46/120)*(corners[3]-corners[0])
    # Góc dưới của vỏ cắt mép, LCD và phần viền kiểm chứng vẫn thấy.
    mat = cv2.getAffineTransform(np.float32([[0, 0], [40, 0], [40, 120]]), corners[:3])
    panel = np.full((120, 40, 3), 145, np.uint8)
    panel[12:32, 11:29] = 65
    panel[41:52, 14:26] = (80, 80, 164)
    assert _lcd_at_edge(cv2.warpAffine(panel, mat, size), corners, anchor, anchor) is not None
    panel[41:52, 14:26] = (70, 148, 184)
    assert _lcd_at_edge(cv2.warpAffine(panel, mat, size), corners, anchor, anchor) is None
    panel[41:52, 14:26] = (80, 80, 164)
    panel[12:32, 11:29] = 145
    assert _lcd_at_edge(cv2.warpAffine(panel, mat, size), corners, anchor, anchor) is None


def test_lcd_bridge_needs_consecutive_blur_matches(monkeypatch):
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 1., corners)
    view.recent = corners + np.float32([35, 0])
    center = view.recent[:2].mean(axis=0) + (46/120)*(view.recent[3]-view.recent[0])
    monkeypatch.setattr('src.panel_edge._buttons', lambda *args: [center])
    monkeypatch.setattr(view, '_sharp', lambda *args: None)
    monkeypatch.setattr(view, '_blurred', lambda *args: None)
    monkeypatch.setattr('src.panel_edge._lcd_at_edge', lambda *args: view.recent)
    view.last = 1.43
    view.blur_streak = 1
    assert view.follow(frame, 1.47) is None
    view.last = 1.43
    view.blur_streak = 2
    assert view.follow(frame, 1.47) is not None
    assert view.blur_streak == 0


def test_shell_exit_requires_lcd_and_expires_without_renewal(monkeypatch):
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    view.recent = corners
    view.last = .45
    monkeypatch.setattr("src.panel_edge._shell_exit", lambda *args: corners)
    assert view.exit_shell(frame, .48) is None
    view.last = .45
    view.lcd_used = True
    view.lcd_at = .45
    assert view.exit_shell(frame, .48) is not None
    assert view.exit_shell(frame, .51) is not None
    assert view.exit_shell(frame, .54) is None


def test_shell_exit_rejects_blank_skin_and_parallel_background():
    from src.panel_edge import _shell_exit

    _, corners = _right_scene()
    for color in [(100, 100, 100), (84, 115, 157), (110, 100, 110)]:
        frame = np.full((280, 320, 3), 30, np.uint8)
        frame[100:180, 80:] = color
        frame[100:110, 80:] = 220
        assert _shell_exit(frame, corners) is None


def test_later_match_does_not_reset_lcd_exit_deadline(monkeypatch):
    from src.panel_edge import SideView

    frame, corners = _right_scene()
    view = SideView.capture(frame, 0., corners)
    view.lcd_used = True
    view.lcd_at = .4
    view.recent = corners
    view.last = .46
    monkeypatch.setattr("src.panel_edge._shell_exit", lambda *args: corners)
    assert view.exit_shell(frame, .49) is None
