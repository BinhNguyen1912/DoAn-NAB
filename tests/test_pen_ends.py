"""Ca bút thân nhạt, chống đổi vật và đo nhịp hiển thị."""
import cv2
import numpy as np
import pytest

from src.motion_overlay import MotionOverlay
from src.pen_ends import MotionRates, PenEnds
from src.pen_recovery import PenRecovery
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult

BOX = (120, 60, 140, 294)


def pen(x=120, color=(170, 75, 40), cover=False):
    frame = np.full((400, 540, 3), 90, np.uint8)
    frame[60:119, x:x+20] = color
    if not cover:
        frame[119:235, x:x+20] = 180
        frame[235:294, x:x+20] = color
    return frame


def tracker(frame):
    return PenEnds.create(frame[60:294, 120:140], BOX)


@pytest.mark.parametrize("step", [.1, .3])
def test_pen_recovery_uses_new_frames_and_rechecks_before_reset(monkeypatch, step):
    clock = [0.]
    monkeypatch.setattr("src.pen_recovery.time.monotonic", lambda: clock[0])
    obj = PenRecovery(tracker(pen()), BOX)
    mask = np.zeros((400, 540), bool)
    mask[:50, 20:60] = True
    wall = TrackingResult(0, mask, (20, 0, 60, 50), 5, 100)
    for i in range(3):
        clock[0] += step
        assert obj.update(pen(120+i), i, False) is None
        obj.observe(wall, False)
    assert obj.bad == 2
    assert obj.update(pen(122), 4, False) is None
    obj.observe(wall, False)
    clock[0] += .1
    box = obj.update(pen(130), 5, False)
    assert box and abs((box[0]+box[2])/2 - 140) <= 1
    for i in range(5):
        clock[0] += .1
        assert obj.update(pen(131+i), 6+i, False) is None
        obj.observe(wall, i == 4)
    assert obj.bad == 0
    assert obj.update(np.full_like(pen(), 90), 12, True) is None


def test_body_only_and_crossing():
    obj = PenRecovery(tracker(pen()), BOX)
    mask = np.zeros((400, 540), bool)
    mask[119:235, 120:140] = True
    for i in range(4):
        assert obj.update(pen(120+i), i, False) is None
        obj.observe(TrackingResult(i, mask, (120, 119, 140, 235), 4, 100), False)
        assert not obj.bad
    obj.last_pair = np.array([[45., 177.], [221., 177.]])
    obj.bad = 2
    assert obj.update(pen(124), 5, False) is None
    assert obj.bad == 0


def test_healthy_mask_never_reanchored():
    obj = PenRecovery(tracker(pen()), BOX)
    for i in range(10):
        f = pen(120+i)
        assert obj.update(f, i, True) is None
        obj.observe(TrackingResult(i, f[:, :, 0] > 100, BOX, 5, 100), False)
        assert not obj.bad


def test_inner_segment_is_not_an_end_or_another_pen():
    a, b = (50, 80, 600, 42, 16), (210, 80, 700, 42, 16)
    inner = (170, 80, 180, 20, 9)
    assert PenEnds._outer_regions([a, inner, b], 230) == [a, b]
    off_axis = (170, 120, 180, 20, 9)
    assert len(PenEnds._outer_regions([a, off_axis, b], 230)) == 3


def test_horizontal_shrink_limited_but_center_current():
    obj = tracker(pen())
    obj._display_points(np.array([[80., 100.], [280., 100.]]), 0.)
    pts = obj._display_points(np.array([[110., 110.], [250., 110.]]), .05)
    assert np.allclose(pts.mean(axis=0), [180., 110.])
    assert np.linalg.norm(pts[1]-pts[0]) >= 190


def test_covered_tail_needs_colored_shaft_and_expires():
    obj = tracker(pen())
    for i in range(4):
        assert obj.update(pen(120+i), .05*i, True, False)
    covered = pen(123, cover=True)
    covered[119:238, 123:143] = (166, 148, 138)
    obj.update(covered, .2, True, False)
    assert obj.update(covered, .31, True, False)
    assert obj.reason == 'ends_cap_tail'
    assert obj.update(covered, .60, True, False) is None
    assert obj.update(pen(123, cover=True), .7, True, False) is None


def test_size_filter_does_not_delay_center_or_smooth_across_rotation():
    obj = tracker(pen())
    sizes = []
    for i in range(24):
        center = np.array([80.+12*i, 185.])
        axis = np.array([(-1)**i * 6, 170 + (-1)**i * 10])
        left, right = obj._display_points(np.array([center-axis/2, center+axis/2]), i/30)
        assert np.allclose((left+right)/2, center)
        sizes.append(np.linalg.norm(right-left))
    assert max(abs(np.diff(sizes[5:]))) < 5
    horizontal = np.array([[130., 180.], [310., 180.]])
    points = obj._display_points(horizontal, .81)
    assert np.allclose(points[points[:, 0].argsort()], horizontal)


def test_no_pan_relaunch_after_blank_or_blocked_frame():
    for blocked in (False, True):
        obj = tracker(pen())
        for i in range(3):
            obj.update(pen(120+i*15), i*.05, True, False)
        assert obj.update(np.full_like(pen(), 90), .15, True, blocked) is None
        assert obj.pan is None and obj.pan_at is None
        other = pen(180)
        other[235:294, 180:200] = (170, 142, 132)
        obj.update(other, .2, True, False)
        assert obj.reason != 'ends_pan'


def test_pan_keeps_reference_and_expires_on_duplicate():
    obj = tracker(pen())
    for i in range(3):
        obj.update(pen(120+i*15), i*.05, True, False)
    f = pen(165)
    f[60:119, 165:185] = (170, 142, 132)
    f[235:294, 165:185] = (170, 75, 40)
    size = obj.scale
    assert obj.update(f, .15, True, False)
    assert obj.reason == 'ends_pan'
    assert obj.hits == 3 and obj.scale == size and obj.strong_at == .10
    assert obj.update(f, .26, False, False) is None


def test_pan_rejects_competing_pair_and_discards_unconfirmed_jump():
    obj = tracker(pen())
    for i in range(3):
        obj.update(pen(), i*.05, True, False)
    two = pen()
    two[:, 180:] = pen(190)[:, 180:]
    assert obj._pan_pair(two, cv2.cvtColor(two, cv2.COLOR_BGR2HSV), .15) is None
    # Một phép đo cục bộ đã thay ứng viên xa. Không giữ lượt xác nhận ở xa.
    mixed = pen(450)
    mixed[:, :200] = pen()[:, :200]
    mixed[60:119, 120:140] = (170, 142, 132)
    obj.update(mixed, .15, True, False)
    assert obj.reason == 'ends_pan' and obj.pending is None
    assert obj.update(pen(450), .20, True, False) is None
    assert obj.reason == 'ends_confirm'


def _zoom(length):
    f = np.full_like(pen(), 90)
    width = round(length * .085)
    top = 200 - length//2
    f[top:top+length, 130-width//2:130-width//2+width] = cv2.resize(
        pen()[60:294, 120:140], (width, length), interpolation=cv2.INTER_NEAREST)
    return f


def test_zoom_both_directions_and_duplicate_does_not_learn():
    obj = tracker(pen())
    lengths = list(range(234, 365, 4)) + list(range(362, 129, -4))
    for i, length in enumerate(lengths):
        frame = _zoom(length)
        box = obj.update(frame, i*.04, True, False)
        assert box and abs((box[3]-box[1])-length) < length*.16
        if i == 32:
            assert obj.scale > 1.3
        learned = obj.scale
        assert obj.update(frame, i*.04+.01, False, False) == box
        assert learned == obj.scale
    assert obj.scale < .8
    obj.update(frame, 4., True, True)
    assert obj.scale == 1 and not obj.spans and obj.anchor is None


@pytest.mark.parametrize('start,end', [(364, 130), (130, 364)])
def test_return_at_different_size_after_absence(start, end):
    obj = tracker(pen())
    for i in range(12):
        assert obj.update(_zoom(start), i*.05, True, False)
    assert obj.update(np.full_like(pen(), 90), .60, True, False) is None
    assert obj.update(_zoom(end), 1., True, False) is None
    for i in range(1, 9):
        assert obj.update(_zoom(end), 1+i*.05, True, False)


def test_small_cap_fragment_requires_two_real_ends_and_expires():
    f = pen()
    obj = tracker(f)
    for i in range(4):
        assert obj.update(f, .05*i, True, False)
    origin = obj.scale
    covered = pen(cover=True)
    covered[260:268, 126:134] = f[240, 130]
    dots = covered.copy()
    covered[119:235, 120:140] = 180
    covered[165:189, :] = 225
    for i in range(4, 20):
        assert obj.update(covered, .05*i, True, False)
        assert obj.reason == 'ends_tip'
        assert obj.scale == origin and obj.hits == 4 and obj.evidence(covered) is None
    assert obj.update(covered, 1.05, False, False) is None
    assert obj.update(pen(cover=True), 1.10, True, False) is None
    assert obj.update(covered, 1.2, True, False) is None
    assert obj.update(f, 1.25, True, False) is None
    assert obj.update(f, 1.30, True, False)
    assert obj.update(f, 1.35, True, False)
    assert obj.update(dots, 1.45, True, False)
    assert obj.update(dots, 1.55, True, False) is None


def test_long_disconnected_color_regions_are_not_body_evidence():
    f = pen()
    obj = tracker(f)
    for i in range(3):
        assert obj.update(f, .05*i, True, False)
    dots = np.full_like(f, 90)
    dots[60:148, 120:140] = dots[206:294, 120:140] = f[70, 130]
    for i in range(3, 12):
        box = obj.update(dots, .05*i, True, False)
        if i >= 5:
            assert box is None
        assert obj.strong_at == .10


def test_model_support_cannot_rescue_blank_hand_or_broad_box():
    f = pen()
    obj = tracker(f)
    for i in range(3):
        obj.update(f, i*.05, True, False)
    dots = f.copy()
    dots[119:235, 120:140] = 90
    assert obj.update(dots, .28, True, False, BOX)
    assert obj.reason == 'ends_model' and obj.strong_at == .10
    assert obj.update(dots, .29, True, False, (0, 0, 380, 380)) is None
    assert obj.update(np.full_like(f, 180), .31, True, False, BOX) is None


@pytest.mark.parametrize("color", [(170, 75, 40), (30, 175, 40), (30, 30, 170)])
def test_selected_hue_and_rotation(color):
    f = pen(color=color)
    obj = tracker(f)
    assert obj is not None
    assert obj.update(f, 0, True, False)
    rotated = cv2.rotate(f, cv2.ROTATE_90_CLOCKWISE)
    box = obj.update(rotated, .05, True, False)
    assert box[2]-box[0] > 5*(box[3]-box[1])
    assert abs((box[2]+box[0])/2 - 223) < 3


def test_no_activation_on_uniform_body_or_white_single_cap():
    f = pen()
    f[119:235, 120:140] = f[60, 120]
    assert tracker(f) is None
    f[119:294, 120:140] = 240
    assert tracker(f) is None


def test_wide_selection_and_faint_color_cannot_start_alone():
    f = pen()
    obj = PenEnds.create(f[40:310, 106:154], (106, 40, 154, 310))
    assert obj is not None
    faint = pen(color=(170, 133, 119))
    assert obj.update(faint, 0, True, False) is None
    assert obj.update(f, .04, True, False)
    assert obj.update(faint, .09, True, False)
    assert obj.reason == 'ends_faint' and obj.hits == 1
    assert obj.update(faint, .23, True, False)
    assert obj.update(faint, .40, False, False) is None
    assert obj.evidence(faint) is None
    assert obj.update(faint, .50, True, False) is None


def test_partial_expires_no_ghost_on_empty_or_second_pen():
    f = pen()
    obj = tracker(f)
    for i in range(3):
        assert obj.update(pen(120+20*i), i*.05, True, False)
    assert obj.update(pen(180, cover=True), .15, True, False)
    assert obj.reason == 'ends_partial'
    assert obj.update(pen(180, cover=True), .30, True, False) is None
    assert obj.update(np.full_like(f, 200), .32, True, False) is None
    two = f.copy()
    two[:, 300:] = pen(350)[:, 300:]
    assert obj.update(two, .35, True, False) is None
    assert obj.reason == 'ends_ambiguous'


def test_confirm_only_on_new_images_and_recheck_block():
    f = pen()
    obj = tracker(f)
    assert obj.update(f, 0, True, False)
    assert obj.update(f, .01, False, True) is None
    assert obj.update(f, .04, True, False) is None
    assert obj.update(f, .06, False, False) is None
    assert obj.update(f, .08, True, False)
    assert obj.update(f, .5, False, False) is None


def test_ai_never_receives_overlay_or_stale_mask():
    f = pen()
    overlay = MotionOverlay(BOX, f)
    result = TrackingResult(0, np.ones(f.shape[:2], bool), (0, 0, 539, 399), 2, 100)
    stamp = StampedResult(1, result, 0, input_seq=1, input_frame=f)
    overlay.observe(1, f)
    shown = overlay.project(stamp, f, now=0)
    assert shown.mask is None and shown.bbox[2] < 160
    assert result.mask.all() and result.bbox[2] == 539
    assert overlay.project(stamp, f, blocked=True, now=.03).bbox == (0, 0, 0, 0)
    assert MotionOverlay(BOX, f).rates.values == {}


def test_fps_counts_observed_images_paints_and_model_steps():
    rates = MotionRates()
    for i in range(61):
        rates.update(np.full((8, 8, 3), i*2//3, np.uint8), i*8//30, i/30)
    assert rates.values == dict(new_fps=20., draw_fps=30., sam_fps=8.)
    img = np.zeros((100, 400, 3), np.uint8)
    rates.draw(img)
    assert img.any()


def test_separate_patches_cannot_start_or_recover():
    f = pen()
    obj = tracker(f)
    dots = f.copy()
    dots[119:235, 120:140] = 90
    assert obj.update(dots, 0, True, False) is None
    assert obj.update(f, .04, True, False)
    assert obj.update(f, .08, True, False)
    assert obj.update(dots, .10, True, False)
    assert obj.reason == 'ends_occluded'
    assert obj.hits == 2 and obj.evidence(dots) is None
    assert obj.update(dots, .30, False, False) is None
    assert obj.update(dots, .31, True, False) is None
    assert obj.update(dots, .33, True, False) is None


def test_duplicate_does_not_extend_partial():
    f = pen()
    obj = tracker(f)
    assert obj.update(f, 0, True, False)
    assert obj.update(f, .05, True, False)
    assert obj.update(pen(cover=True), .10, True, False)
    assert obj.update(pen(cover=True), .25, False, False) is None


def test_verified_pair_can_draw_after_model_loss():
    from src.visualizer import Visualizer

    f = pen()
    overlay = MotionOverlay(BOX, f)
    lost = TrackingResult(0, np.zeros(f.shape[:2], bool), (0, 0, 0, 0), -2, 100)
    viz = Visualizer()
    for i in range(3):
        frame = pen(120 + 5*i)
        viz.consume(lost)
        stamp = StampedResult(i+1, lost, 0, input_seq=i+1, input_frame=frame)
        overlay.observe(i+1, frame)
        shown = overlay.project(stamp, frame, now=.05*i)
    assert overlay.reason == "ends_pair" and shown.mask.any()
    viz.render(frame, shown, motion_confirmed=True)
    assert viz.o_da_ve and viz.consecutive_lost == 3
    viz.render(frame, shown, motion_confirmed=True, bam_mat=True)
    assert not viz.o_da_ve


def test_split_tail_requires_alignment_and_consecutive_evidence(monkeypatch):
    obj = tracker(pen())
    for i in range(4):
        obj.update(pen(), .05*i, True, False)
    monkeypatch.setattr(obj, "_regions", lambda *args: [(130, 90, 900, 20, 59)])

    def check(frame, now):
        return obj._cap_tail(frame, cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), now)

    f = pen()
    f[255:268, 120:140] = 90
    assert check(f, .6) is None
    assert check(np.full_like(f, 90), .64) is None
    assert check(f, .68) is None
    pair = check(f, .72)
    assert pair is not None and 258 < pair[1, 1] < 270
    f[268:294, 120:140] = 90
    f[268:294, 133:153] = (170, 75, 40)
    assert check(f, .76) is None
    assert check(f, .80) is None


def textured_cap(x=120):
    f = pen(x, cover=True)
    f[60:119, x:x+8] = (135, 64, 39)
    return f


def start_cap():
    obj = tracker(pen())
    for i in range(4):
        assert obj.update(pen(), i*.05, True, False)
    return obj


def test_cap_stays_local_and_never_teaches_model():
    obj = start_cap()
    anchor = obj.anchor.copy()
    for i in range(100):
        f = textured_cap(120+i)
        box = obj.update(f, .2+i*.05, True, False)
        assert obj.reason == 'ends_cap' and box[3] < 130
        assert abs((box[0]+box[2])/2 - (130+i)) <= 1
        assert obj.evidence(f).any() and np.array_equal(obj.anchor, anchor)
    assert obj.update(f, 5.3, False, False) is None
    assert obj.update(f, 5.6, True, False) is None


@pytest.mark.parametrize('kind', ['hand', 'blank', 'far', 'solid', 'two', 'blocked'])
def test_cap_rejects_distractors(kind):
    obj = start_cap()
    f = textured_cap()
    assert obj.update(f, .2, True, False)
    if kind == 'hand':
        f[45:200, 80:170] = (125, 160, 203)
    elif kind == 'blank':
        f[:] = 90
    elif kind == 'far':
        f = textured_cap(360)
    elif kind == 'solid':
        f = pen(cover=True)
    elif kind == 'two':
        f[:, 190:] = textured_cap(230)[:, 190:]
    assert obj.update(f, .25, True, kind == 'blocked') is None
    if kind in ('blank', 'solid'):
        assert obj.update(textured_cap(190), .30, True, False) is None
    assert obj.update(textured_cap(), .65, True, False) is None


def test_cap_cannot_start_without_pair():
    obj = tracker(pen())
    for i in range(6):
        assert obj.update(textured_cap(120+i), i*.05, True, False) is None


def test_cap_display_during_model_loss_and_switch():
    from src.visualizer import Visualizer

    overlay = MotionOverlay(BOX, pen())
    viz = Visualizer()
    lost = TrackingResult(0, np.zeros((400, 540), bool), (0, 0, 0, 0), -2, 100)
    for i in range(12):
        frame = pen(120+i) if i < 4 else textured_cap(120+i)
        viz.consume(lost)
        stamp = StampedResult(i+1, lost, 0, input_seq=i+1, input_frame=frame)
        overlay.observe(i+1, frame)
        switch = 6 <= i < 9
        shown = overlay.project(stamp, frame, now=.05*i, blocked=switch)
        if i < 4:
            continue
        if switch:
            assert shown.mask is None and shown.bbox == (0, 0, 0, 0)
            continue
        assert overlay.reason == 'ends_cap' and shown.mask.any()
        assert not shown.mask[120:].any()
        viz.render(frame, shown, motion_confirmed=True)
        assert viz.o_da_ve and viz.consecutive_lost == i+1
        viz.render(frame, shown, motion_confirmed=True, bam_mat=True)
        assert not viz.o_da_ve


def test_switch_timeout_and_blank_remove_cap():
    for blank in (True, False):
        obj = start_cap()
        for i in range(28):
            f = textured_cap(120+i)
            if blank and i == 2:
                f[:] = 90
            obj.during_switch(f, .2+i*.05, True)
            if blank and i == 2:
                assert obj.anchor is None
        assert obj.update(textured_cap(149), 1.61, True, False) is None


def test_cap_circular_hue():
    hsv = np.zeros((400, 540, 3), np.uint8)
    hsv[:, :, 2] = 90
    hsv[60:119, 120:130] = (179, 153, 160)
    hsv[60:119, 130:140] = (1, 183, 180)
    cap = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    f = cap.copy()
    f[119:235, 120:140] = 180
    f[235:294, 120:140] = f[60:119, 120:140]
    obj = tracker(f)
    for i in range(4):
        assert obj.update(f, i*.05, True, False)
    assert obj.update(cap, .2, True, False) and obj.reason == 'ends_cap'


def test_switch_disallows_cumulative_cap_drift():
    obj = start_cap()
    obj.update(textured_cap(), .2, True, False)
    for i in range(1, 4):
        obj.during_switch(textured_cap(120+70*i), .2+i*.05, True)
    assert obj.update(textured_cap(330), .4, True, False) is None


def test_narrow_tail_and_background_spot():
    obj = tracker(pen())
    f = pen()
    f[235:294, 120:140] = 90
    f[253:279, 126:133] = f[80, 125]
    f[30:50, 260:280] = f[80, 125]
    for i in range(4):
        assert obj.update(f, .05*i, True, False)
        assert obj.reason == 'ends_pair'
    assert obj.clutter
    empty = f.copy()
    empty[:, :240] = 90
    assert obj.update(empty, .2, True, False) is None
    assert obj.update(empty, .3, True, False) is None
    f[119:235, 120:140] = 90
    assert tracker(pen()).update(f, 0, True, False) is None


def test_background_filter_preserves_new_and_long_objects():
    obj = tracker(pen())
    spot = (270, 40, 400, 20, 20)
    assert obj._exclude_background([spot]) == []
    other = (380, 40, 400, 20, 20)
    tip = (270, 40, 800, 16, 50)
    assert obj._exclude_background([spot, other, tip]) == [other, tip]


@pytest.mark.parametrize("warm", [True, False])
def test_long_patch_cannot_supply_its_own_shaft(warm):
    obj = tracker(pen())
    f = np.full_like(pen(), 90)
    if warm:
        for i in range(4):
            assert obj.update(pen(), i*.05, True, False)
        assert obj.update(f, .25, True, False) is None
    f[40:178, 122:138] = f[218:244, 125:135] = pen()[80, 125]
    for i in range(4):
        assert obj.update(f, 1+i*.05, True, False) is None


def stable_cap():
    obj = start_cap()
    for i in range(5):
        assert obj.update(textured_cap(120+i), .20+.05*i, True, False)
    return obj


def test_recover_cap_after_edge_gap_needs_two_new_frames():
    obj = stable_cap()
    blank = np.full_like(pen(), 90)
    assert obj.update(blank, .45, True, False) is None
    assert obj.update(textured_cap(152), .54, True, False) is None
    assert obj.update(textured_cap(152), .58, False, False) is None
    box = obj.update(textured_cap(155), .61, True, False)
    assert box and box[3] <= 130 and obj.reason == 'ends_cap'
    assert obj.hits == 0 and obj.strong_at == pytest.approx(.15)
    assert obj.update(blank, .65, True, False) is None
    assert obj.update(textured_cap(160), .69, True, False) is None
    assert obj.update(blank, .72, True, False) is None
    assert obj.update(textured_cap(161), .75, True, False) is None


@pytest.mark.parametrize('kind', ['far', 'timeout', 'hand', 'switch', 'face', 'competing'])
def test_recover_cap_never_from_untrusted_image(kind):
    obj = stable_cap()
    blank = np.full_like(pen(), 90)
    assert obj.update(blank, .45, True, kind == 'face') is None
    start = 1.2 if kind == 'timeout' else .5
    f = textured_cap(390 if kind == 'far' else 140)
    if kind == 'hand':
        f[40:180, 100:200] = (108, 157, 201)
    if kind == 'competing':
        f[:, 200:] = textured_cap(270)[:, 200:]
    for i in range(4):
        if kind == 'switch':
            obj.during_switch(f, start+i*.05, True)
            assert obj.cap_box is None
        else:
            assert obj.update(f, start+i*.05, True, False) is None


def test_still_cap_cannot_jump_after_gap_or_accept_single_frame():
    obj = stable_cap()
    assert obj.update(pen(cover=True), .45, True, False) is None
    assert obj.update(textured_cap(170), .50, True, False) is None
    obj = stable_cap()
    assert obj.update(np.full_like(pen(), 90), .45, True, False) is None
    for i in range(3):
        assert obj.update(textured_cap(270), .70+i*.05, True, False) is None


def test_pan_cannot_extend_search_across_motion_axis():
    obj = stable_cap()
    assert obj.update(textured_cap(144), .45, True, False)
    assert obj.update(np.full_like(pen(), 90), .50, True, False) is None
    other = np.roll(textured_cap(145), 130, axis=0)
    for t in (.70, .75):
        assert obj.update(other, t, True, False) is None
