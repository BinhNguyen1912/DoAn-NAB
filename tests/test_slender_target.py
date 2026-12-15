"""Vật trắng mảnh bên cạnh bàn tay và vật xanh."""
from dataclasses import replace

import numpy as np

from src.slender_target import SlenderTarget
from src.tracker_engine import TrackingResult


def capped_pen(x, color=245):
    frame = np.full((320, 480, 3), 75, np.uint8)
    frame[32:80, x:x+24] = (190, 166, 152)
    frame[80:240, x:x+24] = color
    return frame


def test_dim_pen_follows_fast_motion_without_waiting_for_model():
    target = SlenderTarget.create(capped_pen(60)[32:240, 60:84])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    for seq in range(8):
        x = 60 + seq * 45
        frame = capped_pen(x, (200, 184, 196))
        out, _ = target.refine(frame, seq, lost, False)
        if seq >= 2:
            assert out.mask[160, x + 12] and not out.mask[160, x - 33]
            assert abs((out.bbox[0] + out.bbox[2]) / 2 - x - 12) < 1
            assert target.confirmed_frames == seq + 1


def test_horizontal_pen_can_restore_display_after_model_loss():
    from src.visualizer import Visualizer

    target = SlenderTarget.create(capped_pen(130)[32:240, 130:154])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    viz = Visualizer()
    for _ in range(3):
        viz.consume(lost)
    for seq in (1, 1, 2, 3, 4):
        frame = np.rot90(capped_pen(130)).copy()
        # Đảo đầu nắp quanh cùng tâm thân.
        if seq == 4:
            frame = frame[:, ::-1].copy()
        out, _ = target.refine(frame, seq, lost, False)
        assert target.confirmed_frames == seq
        viz.render(frame, out, motion_confirmed=target.confirmed_frames >= 3)
        assert bool(viz.o_da_ve) == (seq >= 3)
        if seq >= 3:
            assert out.bbox[2] - out.bbox[0] > 150 and out.bbox[3] - out.bbox[1] < 40
            assert viz.consecutive_lost == 3 and out.score == -2


def test_missing_cap_cannot_restart_on_other_white_rod_or_wide_tube():
    frame = capped_pen(60)
    target = SlenderTarget.create(frame[32:240, 60:84])
    result = TrackingResult(0, np.ones(frame.shape[:2], bool), (60, 32, 84, 240), 3, 100)
    target.refine(frame, 0, result, False)
    target.refine(np.zeros_like(frame), 1, result, False)
    frame[32:80, 60:84] = 75
    for seq in range(2, 9):
        assert target.refine(frame, seq, result, False)[0].mask is None
    frame[80:240, 38:106] = (211, 196, 210)
    frame[80:240, 60:84] = 245
    frame[32:80, 60:84] = (190, 166, 152)
    for seq in range(9, 15):
        assert target.refine(frame, seq, result, False)[0].mask is None
    frame[:, 200:] = capped_pen(260)[:, 200:]
    for seq in range(15, 18):
        out, _ = target.refine(frame, seq, result, False)
    assert out.mask[160, 272] and not out.mask[160, 72]


def test_dim_pen_beats_white_rod_at_predicted_position():
    frame = capped_pen(60)
    target = SlenderTarget.create(frame[32:240, 60:84])
    result = TrackingResult(0, np.ones(frame.shape[:2], bool), (60, 32, 84, 240), 3, 100)
    target.refine(frame, 0, result, False)
    frame = capped_pen(145, (200, 184, 196))
    frame[80:240, 60:84] = 245
    out, _ = target.refine(frame, 1, result, False)
    assert out.mask[160, 157] and not out.mask[160, 72]
    # Nền trùng màu nắp, thanh trắng trơn không được tự xác nhận.
    frame[:] = (190, 166, 152)
    frame[80:240, 60:84] = 245
    assert target.detect(frame) is None


def test_blue_background_edge_cannot_replace_cap_after_loss():
    frame = capped_pen(60)
    target = SlenderTarget.create(frame[32:240, 60:84])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    for seq in range(3):
        target.refine(frame, seq, lost, False)
    target.refine(np.zeros_like(frame), 3, lost, False)
    frame[32:80, :84] = (190, 166, 152)
    for seq in range(4, 10):
        assert target.refine(frame, seq, lost, False)[0].mask is None
        assert target.confirmed_frames == 0


def test_detached_blue_patch_cannot_restart_white_rod():
    frame = capped_pen(60)
    target = SlenderTarget.create(frame[32:240, 60:84])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    for seq in range(3):
        target.refine(frame, seq, lost, False)
    for seq in range(3, 6):
        target.refine(np.zeros_like(frame), seq, lost, False)
    frame[32:80, 60:84] = 75
    frame[46:61, 60:84] = (190, 166, 152)
    for seq in range(6, 12):
        assert target.refine(frame, seq, lost, False)[0].mask is None
        assert target.confirmed_frames == 0


def test_neutral_gray_end_cannot_keep_confirmation():
    frame = capped_pen(60)
    target = SlenderTarget.create(frame[32:240, 60:84])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    for seq in range(3):
        target.refine(frame, seq, lost, False)
    assert target.confirmed_frames == 3
    frame[32:80, 60:84] = 170
    for seq in range(3, 10):
        out, _ = target.refine(frame, seq, lost, False)
        assert target.confirmed_frames == 0
        if seq >= 6:
            assert out.mask is None


def test_glare_cap_crossing_and_separation_with_wrong_model_hint():
    frame = capped_pen(230)
    frame[32:80, 230:254] = (248, 234, 209)
    target = SlenderTarget.create(frame[32:240, 230:254])
    assert target.trace_fields()["cap_bgr"] == [248, 234, 209]
    wrong = TrackingResult(0, np.ones(frame.shape[:2], bool), (20, 130, 300, 165), 3, 100)
    for seq in range(3):
        target.refine(frame, seq, wrong, False)
    for seq, end in enumerate((300, 280, 250, 224, 210), 3):
        cross = frame.copy()
        cross[130:165, 20:end] = 245
        out, _ = target.refine(cross, seq, wrong, False)
        assert out.mask is not None and out.mask[100, 242] and not out.mask[150, 120]
        if end >= 280:
            assert target.trace_fields()["cap_axis"]
    target.refine(frame, 9, wrong, True)
    assert not target.trace_fields()["cap_verified"]
    assert target.confirmed_frames == 0


def test_cap_axis_rejects_two_equal_crossings_and_plain_white_sample():
    frame = capped_pen(90)
    target = SlenderTarget.create(frame[32:240, 90:114])
    frame[:, 230:] = capped_pen(300)[:, 230:]
    frame[130:165, 15:400] = 245
    assert target.detect(frame) is None and target.ambiguous
    frame[:] = 245
    assert SlenderTarget.create(frame[32:240, 90:114]).cap_color is None


def test_widened_cap_follows_sweep_only_on_active_track():
    frame = capped_pen(110)
    target = SlenderTarget.create(frame[32:240, 110:134])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    for seq in range(3):
        target.refine(frame, seq, lost, False)
    frame[:] = 75
    frame[32:80, 155:205] = (190, 166, 152)
    frame[80:220, 155:205] = (220, 201, 207)
    out, _ = target.refine(frame, 3, lost, False)
    assert target.from_cap and out.mask[160, 180]
    target.refine(frame, 4, lost, True)
    assert target.detect(frame) is None


def test_stationary_wide_replacement_cannot_use_sweep_or_restart():
    frame = capped_pen(110)
    target = SlenderTarget.create(frame[32:240, 110:134])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    for seq in range(3):
        target.refine(frame, seq, lost, False)
    frame[:] = 75
    frame[32:80, 97:147] = (190, 166, 152)
    frame[80:220, 97:147] = (220, 201, 207)
    for seq in range(3, 13):
        assert target.refine(frame, seq, lost, False)[0].mask is None
    frame = capped_pen(110)
    frame[80:240, 97:147] = 245
    for seq in range(13, 20):
        assert target.refine(frame, seq, lost, False)[0].mask is None


def test_partial_body_requires_continuous_cap_and_crossing():
    frame = capped_pen(230)
    target = SlenderTarget.create(frame[32:240, 230:254])
    wrong = TrackingResult(0, None, (20, 110, 380, 180), -2, 100)
    partial = frame.copy()
    partial[110:180, 20:380] = 245
    partial[180:] = 75
    for seq in range(4):
        assert target.refine(partial, seq, wrong, False)[0].mask is None
    crossing = frame.copy()
    crossing[130:165, 20:380] = 245
    for seq in range(4, 9):
        target.refine(crossing, seq, wrong, False)
    for seq in range(9, 12):
        target.refine(np.zeros_like(frame), seq, wrong, False)
    assert target.cap_track is None
    for seq in range(12, 16):
        assert target.refine(partial, seq, wrong, False)[0].mask is None
    for seq in range(16, 21):
        target.refine(crossing, seq, wrong, False)
    for seq in range(21, 33):
        out, _ = target.refine(partial, seq, wrong, False)
        assert target.occluded and out.mask[95, 242]
        assert not out.mask[150, 242] and out.bbox[3] > 200
    partial[32:80] = 75
    assert target.refine(partial, 33, wrong, False)[0].mask is None
    assert target.refine(frame, 34, wrong, True)[0].mask is None
    assert target.cap_track is None


def test_trace_sweep_flag_serializes_numpy_comparison():
    import json

    target = SlenderTarget.create(capped_pen(110)[32:240, 110:134])
    target.sweeping = np.bool_(True)
    assert json.loads(json.dumps(target.trace_fields()))["cap_sweep"]


def test_sweep_needs_recent_track_blue_tip_and_bright_body():
    frame = capped_pen(110)
    target = SlenderTarget.create(frame[32:240, 110:134])
    lost = TrackingResult(0, None, (0, 0, 0, 0), -2, 100)
    cross = frame.copy()
    cross[130:165, 20:380] = 245
    for seq in range(5):
        target.refine(cross, seq, lost, False)
    assert target.cap_track is not None
    sweep = np.full_like(frame, 75)
    sweep[50:100, 130:192] = (177, 154, 150)
    sweep[100:220, 130:192] = (207, 183, 190)
    out, _ = target.refine(sweep, 5, lost, False)
    assert out.mask is not None and out.mask[145, 160]
    assert not out.mask[145, 120]
    for seq in range(6, 36):
        sweep[0, 0] = seq
        out, _ = target.refine(sweep, seq, lost, False)
        if seq >= 9:
            assert out.mask is None
    sweep[50:220, 130:192] = 235
    assert target.refine(sweep, 36, lost, False)[0].mask is None
    assert target.cap_track is None


def scene():
    frame = np.full((300, 400, 3), 95, np.uint8)
    frame[45:205, 83:101] = 240
    frame[205:290, 50:145] = (130, 175, 210)
    frame[40:240, 160:180] = (245, 180, 90)
    target = SlenderTarget.create(frame[20:220, 74:110])
    result = TrackingResult(0, np.ones(frame.shape[:2], bool), (50, 20, 180, 290), 3, 100)
    return frame, target, result


def test_pale_label_requires_saturated_part_of_pen():
    import cv2

    hsv = np.full((300, 400, 3), (122, 58, 100), np.uint8)
    hsv[40:240, 160:184] = (122, 65, 190)
    hsv[105:160, 160:184] = (122, 36, 215)
    hsv[190:240, 160:184] = (134, 155, 140)
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    target = SlenderTarget.create(frame[40:240, 160:184], hue=125)
    box, mask = target.detect(frame)
    assert box[1] <= 40 and box[3] >= 239 and mask[130, 170]
    hsv[40:240, 160:184] = (122, 40, 215)
    assert target.detect(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)) is None


def test_pale_pen_rejects_purple_and_tracks_moving_blur():
    import cv2

    def image(x, blurred=False, hue=120):
        hsv = np.zeros((300, 500, 3), np.uint8)
        if blurred:
            hsv[60:180, x:x+40] = (hue, 110, 200)
        else:
            hsv[40:240, x:x+24] = (hue, 65, 190)
            hsv[105:160, x:x+24] = (hue, 36, 215)
            hsv[190:240, x:x+24] = (hue, 155, 210)
        return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    target = SlenderTarget.create(image(30)[40:240, 30:54], hue=125)
    lost = TrackingResult(0, None, (0, 0, 0, 0), -1, 100)
    for seq in range(3):
        target.refine(image(30 + seq * 25), seq, lost, False)
    for seq in range(3, 9):
        x = 30 + seq * 25
        out, reason = target.refine(image(x, True), seq, lost, False)
        assert reason == "slender_blur"
        assert out.bbox[0] == x
    for seq in range(9, 14):
        assert target.refine(image(260, hue=133), seq, lost, False)[0].mask is None
    # Sau khi mất vật, vệt nhòe đơn lẻ không được tự khởi động lại.
    for seq in range(14, 19):
        assert target.refine(image(270, True), seq, lost, False)[0].mask is None
    for seq in range(19, 23):
        target.refine(image(270), seq, lost, False)
    assert target.refine(image(270, True), 23, lost, False)[0].mask is None


def test_independent_confirmation_needs_three_distinct_matches():
    import cv2

    hsv = np.zeros((300, 400, 3), np.uint8)
    hsv[40:240, 160:184] = (120, 65, 190)
    hsv[105:160, 160:184] = (120, 36, 215)
    hsv[190:240, 160:184] = (120, 155, 210)
    frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    target = SlenderTarget.create(frame[40:240, 160:184], hue=125)
    result = TrackingResult(0, hsv[:, :, 2] > 0, (160, 40, 184, 240), 2, 100)
    lost = replace(result, mask=None, bbox=(0, 0, 0, 0), score=-2)
    target.refine(frame, 1, result, False)
    for seq in (1, 2, 2):
        target.refine(frame, seq, lost, False)
        assert target.confirmed_frames < 3
    out, reason = target.refine(frame, 3, lost, False)
    assert target.confirmed_frames == 3 and reason == "slender_return"
    assert out.score == -2 and lost.mask is None
    assert target.refine(frame, 4, lost, True)[0].mask is None
    assert target.confirmed_frames == 0
    # Thay bằng thanh cùng sắc độ và kích thước nhưng không có thân nhạt.
    hsv[40:240, 160:184] = (120, 155, 210)
    other = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    for seq in range(5, 11):
        assert target.refine(other, seq, lost, False)[0].mask is None
        assert target.confirmed_frames == 0
    # Có cả hai màu, nhưng 90% là màu nắp thay vì 25% của mẫu.
    hsv[40:60, 160:184] = (120, 65, 190)
    other = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    for seq in range(11, 16):
        assert target.refine(other, seq, lost, False)[0].mask is None
        assert target.confirmed_frames == 0


def test_white_crossing_preserves_both_ends_without_painting_occluder():
    import cv2

    frame = np.full((320, 320, 3), 90, np.uint8)
    frame[151:169, 80:240] = 245
    target = SlenderTarget.create(frame[142:178, 60:260])
    frame[70:250, 147:173] = (230, 80, 20)
    for angle in (0, 30, 60, 90):
        rotated = cv2.warpAffine(frame, cv2.getRotationMatrix2D((160, 160), angle, 1), (320, 320))
        box, mask = target.detect(rotated)
        assert mask.sum() > 1900 and not mask[160, 160]
        assert box[0] < 160 < box[2] and box[1] < 160 < box[3]
    # Hai đoạn rời trên nền trống không đủ bằng chứng để nối lại.
    frame[70:250, 147:173] = 90
    assert target.detect(frame) is None


def test_reject_pink_glare_even_with_model_hint():
    frame, target, result = scene()
    frame[45:205, 83:101] = (230, 211, 229)
    for i in range(5):
        assert target.refine(frame, i, result, False)[0].mask is None


def test_bright_stripe_on_wide_tube_cannot_steal_white_target():
    frame, target, result = scene()
    assert target.refine(frame, 1, result, False)[0].mask is not None
    frame[:] = 95
    # Nhãn hơi xám có một dải phản sáng giống hệt vật đã chọn.
    frame[40:210, 200:268] = (211, 196, 210)
    frame[45:205, 222:240] = 240
    wrong = replace(result, bbox=(220, 40, 246, 210))
    for i in range(2, 8):
        assert target.refine(frame, i, wrong, False)[0].mask is None
    frame[45:205, 83:101] = 240
    for i in (8, 9, 10):
        shown, _ = target.refine(frame, i, wrong, False)
    assert shown.mask[90, 90] and not shown.mask[90, 230]
    frame[45:205, 83:101] = 95
    assert target.refine(frame, 11, wrong, False)[0].mask is None


def test_white_pen_stays_visible_against_bright_wall_and_lower_exposure():
    frame, target, result = scene()
    frame[:] = 190
    frame[45:205, 83:101] = 240
    assert target.refine(frame, 1, result, False)[0].mask is not None
    frame[45:205, 83:101] = 232
    assert target.refine(frame, 2, result, False)[0].mask is not None


def test_white_reappearance_requires_distinct_frames_even_with_model_hint():
    frame, target, result = scene()
    target.refine(frame, 1, result, False)
    target.refine(np.zeros_like(frame), 2, result, False)
    for seq in (3, 3, 4):
        assert target.refine(frame, seq, result, False)[0].mask is None
    assert target.refine(frame, 5, result, False)[0].mask is not None


def test_remove_hand_and_blue():
    frame, target, result = scene()
    out, reason = target.refine(frame, 1, result, False)
    assert reason == "slender_refine"
    assert out.mask[75, 90] and not out.mask[230, 100] and not out.mask[150, 170]
    assert out.bbox[2] - out.bbox[0] < 30
    assert out.bbox[3] < 210
    assert result.mask.all()


def test_return_needs_fresh_frames_and_respects_veto():
    frame, target, result = scene()
    lost = replace(result, mask=None, bbox=(0, 0, 0, 0))
    for i in (1, 1, 2):
        assert target.refine(frame, i, lost, False)[0].mask is None
    assert target.refine(frame, 3, lost, False)[1] == "slender_return"
    assert target.refine(frame, 4, result, True)[0].mask is None
    frame[45:205, 83:101] = 95
    for i in range(5, 10):
        assert target.refine(frame, i, result, False)[0].mask is None


def test_skip_other_shapes_and_ambiguous_pair():
    frame, target, result = scene()
    assert SlenderTarget.create(frame[40:240, 160:180]) is None
    assert SlenderTarget.create(frame[:200, :200]) is None
    frame[45:205, 240:258] = 240
    for i in range(4):
        assert target.refine(frame, i, result, False)[0].mask is None


def test_narrow_box_on_blue_cannot_bypass_check():
    frame, target, result = scene()
    frame[45:205, 83:101] = 95
    mask = np.zeros(frame.shape[:2], bool)
    mask[40:240, 160:180] = True
    wrong = replace(result, bbox=(160, 40, 180, 240), mask=mask)
    assert target.refine(frame, 1, wrong, False)[0].mask is None


def test_rotation_and_horizontal_selection():
    import cv2

    frame = np.full((320, 320, 3), 75, np.uint8)
    frame[151:169, 80:240] = 240
    target = SlenderTarget.create(frame[142:178, 60:260])
    assert target is not None
    for angle in range(0, 181, 15):
        rotated = cv2.warpAffine(frame, cv2.getRotationMatrix2D((160, 160), angle, 1), (320, 320))
        box, mask = target.detect(rotated)
        x, y, right, bottom = box
        assert mask[160, 160]
        assert 2600 < mask.sum() < 3100
        if angle in (0, 180):
            assert right - x >= 155 and bottom - y < 30
        if angle == 90:
            assert bottom - y >= 155 and right - x < 30


def test_recent_track_wins_over_second_white_object_then_expires():
    frame, target, result = scene()
    target.refine(frame, 1, result, False)
    frame[45:205, 240:258] = 240
    # Khi mô hình nhảy sang vật mới, ưu tiên quỹ đạo cũ.
    wrong = replace(result, bbox=(236, 40, 262, 210))
    for i in range(2, 6):
        out, _ = target.refine(frame, i, wrong, False)
        assert out.mask is not None and out.mask[90, 90] and not out.mask[90, 250]
    for i in range(6, 9):
        target.refine(np.zeros_like(frame), i, result, False)
    assert target.refine(frame, 9, result, False)[0].mask is None


def test_horizontal_glare_cannot_restart_after_loss():
    frame, target, result = scene()
    target.refine(frame, 0, result, False)
    frame[:] = 95
    for i in (1, 2, 3):
        target.refine(frame, i, result, False)
    frame[100:132, 65:185] = 245
    glare = replace(result, bbox=(65, 100, 185, 132))
    assert target.refine(frame, 4, glare, False)[0].mask is None
