"""Đo sai số trên ảnh có vị trí vật biết trước, không cần webcam."""
import numpy as np

from src.motion_overlay import MotionOverlay
from src.smooth_display import StampedResult
from src.tracker_engine import TrackingResult


def test_repeated_camera_image_cannot_confirm_cap_or_advance_velocity():
    frame = np.full((320, 480, 3), 75, np.uint8)
    frame[32:80, 110:134] = (190, 166, 152)
    frame[80:240, 110:134] = 245
    motion = MotionOverlay((110, 32, 134, 240), frame)
    lost = TrackingResult(0, np.zeros(frame.shape[:2], bool), (0, 0, 0, 0), -2, 100)
    stamp = StampedResult(1, lost, 0, input_seq=1, input_frame=frame)
    for i in range(1, 5):
        motion.observe(i, frame.copy())
        motion.project(stamp, frame.copy())
        assert motion.slender.confirmed_frames == 1
        assert not motion.slender.velocity.any()
    assert motion.slender.distinct_images == 1
    assert motion.slender.repeat_image
    assert motion.history[-1][0] == 4
    shifted = np.roll(frame, 15, axis=1)
    motion.observe(5, shifted)
    motion.project(stamp, shifted)
    assert motion.slender.distinct_images == 2
    assert motion.slender.confirmed_frames == 2
    assert motion.slender.velocity[0] == 7.5
    assert not motion.slender.repeat_image
    shifted = np.roll(frame, 30, axis=1)
    motion.observe(6, shifted)
    assert motion.project(stamp, shifted).mask is not None
    assert motion.slender.confirmed_frames == 3


def test_face_veto_is_rechecked_on_independent_object_only():
    from dataclasses import replace

    frame = np.full((300, 400, 3), 80, np.uint8)
    frame[50:210, 40:58] = 245
    motion = MotionOverlay((35, 40, 65, 225), frame)
    face = (200, 40, 120, 170)
    result = TrackingResult(1, np.ones(frame.shape[:2], bool), (200, 40, 320, 210), 7, 100)
    stamp = StampedResult(1, result, 0, input_seq=1, input_frame=frame,
                          bam_mat=True, faces=(face,), face_seq=1)
    for i in (1, 1, 2):
        motion.observe(i, frame)
        assert motion.project(stamp, frame).mask is None
    motion.observe(3, frame)
    shown = motion.project(stamp, frame)
    assert shown.mask[100, 45] and not shown.mask[100, 250]
    assert motion.reason == "slender_off_face" and motion.model_missing
    assert motion.project(replace(stamp, faces=((0, 40, 120, 170),)), frame).mask is None
    motion.observe(4, frame)
    assert motion.project(replace(stamp, faces=(face, (28, 50, 50, 155))), frame).mask is None
    motion.observe(5, frame)
    assert motion.project(replace(stamp, faces=()), frame).mask is None
    motion.observe(6, frame)
    assert motion.project(stamp, frame, blocked=True).mask is None
    motion.observe(20, frame)
    assert motion.project(replace(stamp, input_seq=19), frame).mask is None
    assert motion.reason == "blocked" and motion.slender.hits == 0


def test_extremely_thin_selection_keeps_model():
    frame = np.full((320, 320, 3), 75, np.uint8)
    frame[10:310, 120:132] = (220, 160, 30)
    assert MotionOverlay((120, 10, 132, 310), frame).slender is None


def test_same_color_different_thickness_and_disjoint_mask():
    frame = np.full((320, 320, 3), 75, np.uint8)
    frame[70:250, 150:180] = (220, 160, 30)
    target = MotionOverlay((150, 70, 180, 250), frame).slender
    mask = np.zeros(frame.shape[:2], bool)
    mask[:, :80] = True
    result = TrackingResult(0, mask, (0, 0, 300, 300), 3, 100)
    assert target.refine(frame, 0, result, False)[0].mask is None
    mask[70:250, 150:180] = True
    right = TrackingResult(1, mask, (150, 70, 180, 250), 3, 100)
    assert target.refine(frame, 1, right, False)[0].mask is not None
    frame[70:250, 160:180] = 75
    mask[:] = False
    mask[70:250, 150:160] = True
    wrong = TrackingResult(2, mask, (150, 70, 160, 250), 3, 100)
    for seq in range(2, 7):
        assert target.refine(frame, seq, wrong, False)[0].mask is None


def test_colored_rod_rotation_and_loss():
    import cv2

    for color in ((220, 160, 30), (10, 10, 210), (30, 195, 20)):
        frame = np.full((320, 320, 3), 75, np.uint8)
        frame[70:250, 150:170] = color
        motion = MotionOverlay((146, 65, 174, 255), frame)
        lost = TrackingResult(0, np.zeros(frame.shape[:2], bool), (0, 0, 0, 0), -1, 100)
        stamp = StampedResult(0, lost, 0, input_seq=0, input_frame=frame)
        for i, angle in enumerate((0, 0, 0, 45, 90)):
            rotated = cv2.warpAffine(frame, cv2.getRotationMatrix2D((160, 160), angle, 1), (320, 320))
            motion.observe(i, rotated)
            shown = motion.project(stamp, rotated)
            if i < 2:
                assert shown.mask is None
            else:
                assert shown.mask[160, 160]
        assert shown.bbox[2] - shown.bbox[0] >= 175
        other = frame.copy()
        other[70:250, 150:170] = 245
        other[30:110, 20:100] = color
        for i in range(5, 10):
            motion.observe(i, other)
            assert motion.project(stamp, other).mask is None


def sample(i, other=False):
    frame = np.zeros((160, 320, 3), np.uint8)
    x = 30 + i * 5
    mask = np.zeros(frame.shape[:2], bool)
    mask[40:100, x:x + 60] = True
    texture = np.random.default_rng(7).integers(100, 255, (3600, 3), dtype=np.uint8)
    frame[mask] = texture if not other else texture // 6
    result = TrackingResult(i, mask, (x, 40, x + 59, 99), 5.0, 400)
    return StampedResult(i, result, 0, input_seq=i, input_frame=frame)


def test_lag_and_replacement():
    start = sample(0)
    motion = MotionOverlay(start.result.bbox, start.input_frame)
    errors = []
    for i in range(22):
        current = sample(i)
        motion.observe(i, current.input_frame)
        if i >= 8:
            shown = motion.project(start if i < 16 else sample(8), current.input_frame)
            errors.append(abs(shown.bbox[0] - (30 + 5 * i)))
            assert shown.mask[65, 60 + 5 * i]
    assert max(errors) <= 2
    assert start.result.bbox == (30, 40, 89, 99)
    for i in range(22, 30):
        other = sample(i, True)
        motion.observe(i, other.input_frame)
        shown = motion.project(sample(8) if i == 22 else other, other.input_frame)
        assert shown.bbox == (0, 0, 0, 0)
    for i in (30, 31):
        target = sample(i)
        motion.observe(i, target.input_frame)
        shown = motion.project(target, target.input_frame)
        assert (shown.mask is not None) == (i == 31)


def test_block_and_stale_frame():
    start = sample(0)
    for seq, blocked in ((0, True), (35, False)):
        motion = MotionOverlay(start.result.bbox)
        motion.observe(seq, start.input_frame)
        assert motion.project(start, start.input_frame, blocked).mask is None


def test_nearby_fallback_rejects_dark_copy(monkeypatch):
    from src.light_tracker import LkBoxTracker

    monkeypatch.setattr(LkBoxTracker, "update", lambda self, gray: (None, False))
    first = sample(0)
    motion = MotionOverlay(first.result.bbox, first.input_frame)
    for i in range(3):
        current = sample(i, other=i == 2)
        motion.observe(i, current.input_frame)
        drawn = motion.project(first, current.input_frame)
        if i < 2:
            assert drawn.bbox == current.result.bbox
        else:
            assert drawn.mask is None


def test_motion_display_loop(tmp_path, write_video):
    import time

    from src.prompt_selector import PromptSelector
    from src.smooth_display import run_smooth_display
    from src.visualizer import Visualizer

    first = sample(0)
    path = write_video(tmp_path / "motion.avi", np.stack([first.input_frame] * 40), fps=30)

    class Engine:
        def start(self, frame, bbox):
            return self.process(frame)

        def process(self, frame):
            time.sleep(0.07)
            return first.result

        def reset(self):
            pass

    viz = Visualizer()
    drawn = []

    def display(img, mode):
        drawn.append(getattr(viz, "o_da_ve", False))
        return ord("q") if len(drawn) >= 30 else -1

    run_smooth_display(str(path), Engine(), PromptSelector(frame_shape=first.input_frame.shape),
                       display, visualizer=viz, preselect_bbox=first.result.bbox,
                       source_max_fps=30, motion_box=True, max_frames=4)
    assert any(drawn)


def test_short_gap_requires_current_evidence_and_expires():
    from dataclasses import replace

    first = sample(0)
    motion = MotionOverlay(first.result.bbox, first.input_frame)
    motion.observe(0, first.input_frame)
    motion.project(first, first.input_frame, now=0)
    weak = replace(first, seq=1, result=replace(first.result, score=-1))
    frame = sample(2).input_frame
    motion.observe(2, frame)
    shown = motion.project(weak, frame, now=0.08)
    assert shown.bbox[0] == 40
    assert shown.mask is None
    assert motion.reason == "bridge_no_target"
    assert motion.project(weak, frame, now=0.16).bbox == (0, 0, 0, 0)


def test_bridge_rejects_distractor_and_veto():
    from dataclasses import replace

    first = sample(0)
    for blocked in (True, False):
        motion = MotionOverlay(first.result.bbox, first.input_frame)
        motion.observe(0, first.input_frame)
        motion.project(first, first.input_frame, now=0)
        frame = sample(1, other=not blocked).input_frame
        motion.observe(1, frame)
        weak = replace(first, seq=1, result=replace(first.result, score=-1))
        assert motion.project(weak, frame, blocked, now=0.05).bbox == (0, 0, 0, 0)


def test_color_evidence_moves_expires_and_rejects_ambiguity():
    from dataclasses import replace

    first = sample(0)
    first.input_frame[first.result.mask] = (130, 25, 95)
    motion = MotionOverlay(first.result.bbox, first.input_frame)
    motion.observe(0, first.input_frame)
    motion.project(first, first.input_frame, now=0)
    weak = replace(first, seq=1, result=replace(first.result, score=-1))
    moved = np.roll(first.input_frame, 18, axis=1)
    motion.observe(1, moved)
    shown = motion.project(weak, moved, now=0.24)
    assert abs(shown.bbox[0] - 48) <= 2
    assert shown.mask is None and motion.reason == "color_patch_no_target"
    other = moved.copy()
    other[40:100, 48:108] = (20, 150, 120)
    motion.observe(2, other)
    assert motion.project(weak, other, now=0.32).bbox == (0, 0, 0, 0)
    motion.observe(3, moved)
    assert motion.project(weak, moved, now=0.85).bbox == (0, 0, 0, 0)


def test_marker_refuses_two_equally_close_patches():
    from src.motion_overlay import ColorPatch, _colors

    template = np.full((120, 40, 3), (130, 25, 95), np.uint8)
    marker = ColorPatch(template)
    frame = np.zeros((180, 260, 3), np.uint8)
    frame[30:150, 70:110] = template
    frame[30:150, 150:190] = template
    assert marker.locate(frame, (110, 30, 150, 150), _colors(template)) is None


def test_first_mask_must_match_manual_selection():
    first = sample(0)
    for wrong in (True, False):
        motion = MotionOverlay(first.result.bbox, first.input_frame)
        original = motion.guard
        stamp = sample(0, other=wrong)
        motion.observe(0, stamp.input_frame)
        shown = motion.project(stamp, stamp.input_frame)
        assert (motion.guard is original) == wrong
        assert (shown.mask is None) == wrong
