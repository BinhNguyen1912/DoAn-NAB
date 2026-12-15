"""Test Visualizer — HUD đầy đủ: mask + ô bao + quỹ đạo + FPS/độ trễ + ghi video (ticket 06).

Spec testing decisions: Visualizer smoke test (không crash, ảnh đúng kích thước);
làm kỹ hơn: assert pixel từng lớp overlay + tràn deque không xảy ra + mp4 đọc lại được.
"""
import cv2
import numpy as np
import pytest

from src.tracker_engine import TrackingResult
from src.visualizer import Visualizer, find_vietnamese_font


def _frame(h=240, w=320, color=(40, 40, 40)):
    return np.full((h, w, 3), color, dtype=np.uint8)


def _result(frame_idx=0, bbox=(200, 200, 220, 220), mask_box=(100, 150, 140, 190),
            score=0.9, elapsed_ms=500.0, shape=(240, 320)):
    """TrackingResult với mask nằm ở vùng riêng, lệch khỏi bbox để tách lớp overlay."""
    mask = np.zeros(shape, dtype=bool)
    if mask_box is not None:
        x1, y1, x2, y2 = mask_box
        mask[y1:y2, x1:x2] = True
    return TrackingResult(
        frame_idx=frame_idx, mask=mask, bbox=bbox, score=score, elapsed_ms=elapsed_ms,
    )


BG = np.array([40, 40, 40])


def test_slow_video_writer_does_not_block_render_or_split_pairs(monkeypatch):
    import threading

    viz = Visualizer()
    gate = threading.Event()
    seen = []

    def slow(hud, raw, captured_at):
        assert gate.wait(5)
        seen.append((hud[0, 0, 0], raw[0, 0, 0], captured_at))

    monkeypatch.setattr(viz, "_write", slow)
    viz.open_recorder("unused.mp4", pace_realtime=True)
    viz.start_live_recording()
    try:
        frame = _frame()
        for i in range(12):
            frame[:] = i
            viz._enqueue_record(frame, frame)
        assert viz.record_dropped == 4
    finally:
        gate.set()
        viz.close_recorder()
    assert [(a, b) for a, b, _ in seen] == [(i, i) for i in range(8)]
    assert all(0 < t <= u for (_, _, t), (_, _, u) in zip(seen, seen[1:]))


def test_last_background_write_error_releases_both_writers(monkeypatch):
    from unittest.mock import Mock

    viz = Visualizer()
    viz.open_recorder("unused.mp4", pace_realtime=True)
    hud = viz._writer = Mock()
    raw = viz._raw_writer = Mock()
    monkeypatch.setattr(viz, "_write", Mock(side_effect=OSError("disk full")))
    viz.start_live_recording()
    viz._enqueue_record(_frame(), _frame())
    with pytest.raises(OSError, match="disk full"):
        viz.close_recorder()
    hud.release.assert_called_once()
    raw.release.assert_called_once()


def test_motion_confirmation_only_applies_to_current_render():
    viz = Visualizer()
    lost = _result(mask_box=None, score=-1)
    for _ in range(3):
        viz.consume(lost)
    found = _result(bbox=(100, 150, 140, 190), score=-1)
    viz.render(_frame(), found, motion_confirmed=True)
    assert viz.o_da_ve and not viz.dang_an
    assert viz.consecutive_lost == 3
    for flags in ({}, {"motion_confirmed": True, "bam_mat": True},
                  {"motion_confirmed": True, "switch_warning": True},
                  {"motion_confirmed": True, "chua_xac_minh": True}):
        viz.render(_frame(), found, **flags)
        assert not viz.o_da_ve
    viz.render(_frame(), lost, motion_confirmed=True)
    assert not viz.o_da_ve


class TestHud:
    def test_hud_dong_thu_ba_hien_diem_mo_hinh(self):
        """Dòng thứ ba là ĐIỂM MÔ HÌNH (11-12), không phải "độ tin cậy".

        Score là logits thô của SAM 2 (âm được — đo 24-11: ô phủ mặt −0,54…−1,00) nên gọi nó là
        "độ tin cậy" là bịa một đại lượng trong 0..1 mà hệ không có.
        """
        lines = Visualizer().hud_lines(score=8.26, fps=0.2, ms=5047.0)
        assert len(lines) == 3
        assert "Điểm mô hình" in lines[2]
        assert "8.26" in lines[2]

    def test_hud_giu_nguyen_fps_va_do_tre(self):
        lines = Visualizer().hud_lines(score=8.26, fps=0.2, ms=5047.0)
        assert "FPS" in lines[0] and "0.2" in lines[0]
        assert "Độ trễ" in lines[1] and "5047" in lines[1]

    def test_update_khong_crash_va_dung_kich_thuoc(self):
        img = Visualizer().update(_frame(), _result())
        assert img.shape == (240, 320, 3)
        assert img.dtype == np.uint8

    def test_mask_da_to_mau_ban_trong_suot(self):
        img = Visualizer().update(_frame(), _result(mask_box=(100, 150, 140, 190)))
        # pixel giữa mask bị đổi màu so với nền (alpha blend, không phải tô đặc)
        mid = img[170, 120].astype(int)
        assert not np.array_equal(mid, BG)
        # và không phải tô 100% màu overlay (0,140,255) — vẫn còn nền pha vào
        assert not np.array_equal(mid, np.array([0, 140, 255]))

    def test_bbox_co_o_bao_ke_do(self):
        img = Visualizer().update(_frame(), _result(bbox=(200, 200, 220, 220)))
        # cạnh trên của ô bao đổi màu so với nền
        assert not np.array_equal(img[200, 205:215].mean(axis=0).astype(int), BG)

    def test_hud_co_text_fps_va_do_tre(self):
        """11-12: thanh thông số mặc định TẮT — bật lại bằng `show_thanh=True` thì phải vẽ."""
        frame = _frame()
        img = Visualizer(show_thanh=True).update(frame, _result(bbox=(280, 280, 300, 300)))
        # vùng HUD góc trên trái có pixel khác frame gốc
        assert not np.array_equal(img[5:60, 5:250], frame[5:60, 5:250])

    def test_mac_dinh_KHONG_ve_thanh_thong_so(self):
        """Yêu cầu người dùng 11-12: *"bỏ thanh trên đi, số chạy lag quá"*.

        Đo: riêng thanh = **6,14 ms/frame = 89 %** chi phí vẽ HUD (font 24), vì `_do_rong_chu` nạp
        font từ đĩa 40 lần/frame. Đã cache font (còn ~0,94 ms) NHƯNG mặc định vẫn KHÔNG vẽ: người
        dùng không muốn thấy chữ số chạy. Số vẫn vào CSV/`status.json`.
        """
        frame = _frame()
        img = Visualizer().update(frame, _result(bbox=(280, 280, 300, 300)))
        assert np.array_equal(img[5:60, 5:250], frame[5:60, 5:250]), \
            "mặc định vẫn vẽ thanh thông số ⇒ trái yêu cầu; bật bằng `show_thanh=True`"

    def test_hud_fps_hieu_dung_tu_latency(self):
        viz = Visualizer()
        for ms in (500.0, 1500.0):
            viz.update(_frame(), _result(elapsed_ms=ms))
        # FPS hiệu dụng = 1000/mean(1000) = 1.0
        assert viz.effective_fps == pytest.approx(1.0)


class TestQuyDao:
    def _moving_result(self, i):
        """bbox di chuyển theo đường chéo: tâm (110+5i, 110+5i)."""
        return _result(
            frame_idx=i, bbox=(100 + 5 * i, 100 + 5 * i, 120 + 5 * i, 120 + 5 * i),
            mask_box=(300, 10, 310, 20),
        )

    def test_quy_dao_theo_tam_gioi_han_deque(self):
        viz = Visualizer(max_trajectory=50)
        for i in range(60):  # nhiều hơn maxlen
            viz.update(_frame(), self._moving_result(i))
        pts = viz.trajectory_points
        assert len(pts) == 50                          # không tràn bộ nhớ
        assert pts[-1] == (110 + 5 * 59, 110 + 5 * 59)  # tâm mới nhất
        # điểm cũ nhất còn giữ là của frame 10 (60 điểm - 50 maxlen)
        assert pts[0] == (110 + 5 * 10, 110 + 5 * 10)

    def test_khong_ve_polyline_ke_ca_khi_bat_co(self):
        """03-12 (lượt 2): đường quỹ đạo bị BỎ HẲN khỏi HUD, không chỉ tắt mặc định.

        Tên cũ `test_polyline_duoc_ve_giua_hai_tam` khẳng định ngược lại — giữ nó là để hành vi
        "đã bỏ" không có gì canh, và một lần ai thêm lại nhánh vẽ sẽ xanh oan.
        """
        viz = Visualizer(max_trajectory=10, show_trajectory=True)
        viz.update(_frame(), self._moving_result(0))     # tâm (110,110)
        img = viz.update(_frame(), self._moving_result(10))  # tâm (160,160)
        mid = img[135, 135].astype(int)
        assert np.array_equal(mid, BG), "vẫn vẽ polyline dù đã bỏ hẳn khỏi HUD"
        # Điểm VẪN phải được thu: ảnh quỹ đạo offline của báo cáo dựng từ deque này.
        assert len(viz.trajectory_points) == 2

    def test_mac_dinh_khong_ve_quy_dao(self):
        """03-12: người dùng yêu cầu bỏ 'đường tím' ⇒ mặc định KHÔNG vẽ (điểm vẫn được thu)."""
        viz = Visualizer(max_trajectory=10)
        assert viz.show_trajectory is False
        viz.update(_frame(), self._moving_result(0))
        img = viz.update(_frame(), self._moving_result(10))
        assert np.array_equal(img[135, 135].astype(int), BG), "vẫn còn đường tím khi mặc định"
        assert len(viz.trajectory_points) == 2, "vẫn phải THU điểm để bật lại được"

    def test_bbox_rong_khong_them_diem_quy_dao(self):
        viz = Visualizer()
        viz.update(_frame(), _result(bbox=(200, 200, 220, 220)))
        viz.update(_frame(), _result(bbox=(0, 0, 0, 0)))  # mask rỗng → bbox (0,0,0,0)
        assert len(viz.trajectory_points) == 1  # không thêm điểm rác (0,0)

    def test_reset_dua_quy_dao_ve_rong(self):
        """Chọn lại đối tượng (phím r) → quỹ đạo đối tượng cũ phải bị xoá."""
        viz = Visualizer()
        viz.update(_frame(), self._moving_result(0))
        viz.update(_frame(), self._moving_result(1))
        viz.reset()
        assert len(viz.trajectory_points) == 0
        assert viz.effective_fps == 0.0


class TestNhanTiengViet:
    def test_tim_font_tieng_viet(self):
        """Môi trường test phải tìm được font TTF hỗ trợ tiếng Việt (hoặc skip)."""
        font = find_vietnamese_font()
        if font is None:
            pytest.skip("máy không có font TTF phổ biến — fallback cv2.putText ASCII")
        assert font.endswith((".ttf", ".otf"))

    def test_nhan_tieng_viet_ve_duoc_ky_tu_co_dau(self):
        """"Độ trễ", "quỹ đạo" — PIL render được ký tự có dấu (không lỗi/toe)."""
        font = find_vietnamese_font()
        if font is None:
            pytest.skip("máy không có font TTF phổ biến")
        frame = _frame()
        # 11-12: thanh mặc định TẮT ⇒ bật tường minh để kiểm khả năng render dấu tiếng Việt
        img = Visualizer(show_thanh=True).update(frame, _result(bbox=(280, 280, 300, 300)))
        # HUD vẽ được — có pixel khác frame gốc trong vùng HUD
        assert not np.array_equal(img[5:60, 5:300], frame[5:60, 5:300])


class TestGhiVideo:
    def test_ghi_mp4_doc_lai_du_frame_dung_kich_thuoc(self, tmp_path, monkeypatch):
        out = tmp_path / "hud.mp4"
        # Đóng băng đồng hồ: từ ticket #44 nhịp ghi theo thời gian THỰC, nên test "1 lần update =
        # 1 frame" phải cố định thời gian, nếu không nó phụ thuộc tốc độ máy.
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: 0.0)
        viz = Visualizer()
        assert viz.open_recorder(str(out)) is True
        for i in range(3):
            img = viz.update(_frame(), self._moving_result_cls(i))
            assert img.shape == (240, 320, 3)
        viz.close_recorder()

        cap = cv2.VideoCapture(str(out))
        assert cap.isOpened()
        n = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            n += 1
            assert frame.shape == (240, 320, 3)
        cap.release()
        assert n == 3  # đúng luồng demo: mỗi frame overlay được ghi 1 lần

    @staticmethod
    def _moving_result_cls(i):
        mask = np.zeros((240, 320), dtype=bool)
        mask[10:20, 300:310] = True
        return TrackingResult(
            frame_idx=i, mask=mask, bbox=(100 + 5 * i, 100 + 5 * i, 120 + 5 * i, 120 + 5 * i),
            score=0.9, elapsed_ms=500.0,
        )

    def test_video_raw_giu_frame_nguon_truoc_overlay(self, monkeypatch, tmp_path):
        """Video raw phải giữ đúng pixel nguồn, còn video HUD vẫn ghi overlay như trước."""
        writers = []

        class FakeWriter:
            def __init__(self, *_args):
                self.frames = []
                writers.append(self)

            def isOpened(self):
                return True

            def write(self, frame):
                self.frames.append(frame.copy())

            def release(self):
                pass

        monkeypatch.setattr("src.visualizer.cv2.VideoWriter", FakeWriter)
        clock = [0.0]

        def advance_clock():
            clock[0] += 0.02
            return clock[0]

        monkeypatch.setattr("src.visualizer.time.monotonic", advance_clock)
        source_a = _frame(color=(20, 80, 140))
        source_b = _frame(color=(60, 120, 180))
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "hud.mp4"), fps=30,
                                 pace_realtime=True)
        assert viz.open_raw_recorder(str(tmp_path / "raw.mp4"), fps=30)

        viz.update(source_a, _result())
        viz.update(source_b, _result(frame_idx=1))

        assert len(writers) == 2
        assert len(writers[0].frames) == len(writers[1].frames) == 2
        assert np.array_equal(writers[1].frames[0], source_a)
        assert np.array_equal(writers[1].frames[1], source_b)
        assert not np.array_equal(writers[0].frames[0], source_a)
        assert viz.raw_recording is True
        viz.close_recorder()

    def test_recorder_nguon_sach_cho_frame_dau_chua_duoc_tinh_la_da_ghi(self, tmp_path):
        viz = Visualizer()
        assert viz.open_raw_recorder(str(tmp_path / "raw.mp4")) is True
        assert viz.raw_recording is False
        viz.close_recorder()
        assert viz.raw_recording is False

    def test_loi_mo_raw_khong_chan_ghi_hud(self, monkeypatch, tmp_path):
        writers = []

        class FakeWriter:
            def __init__(self, *_args):
                if writers:
                    raise RuntimeError("raw open failed")
                self.frames = []
                writers.append(self)

            def isOpened(self):
                return True

            def write(self, frame):
                self.frames.append(frame.copy())

            def release(self):
                pass

        monkeypatch.setattr("src.visualizer.cv2.VideoWriter", FakeWriter)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "hud.mp4"), frame_size=(320, 240))
        assert viz.open_raw_recorder(str(tmp_path / "raw.mp4"), frame_size=(320, 240)) is False

        viz.update(_frame(), _result())

        assert len(writers[0].frames) == 1
        assert viz.recording is True
        assert viz.raw_recording is False
        viz.close_recorder()

    def test_loi_ghi_raw_khong_chan_render_hud(self, monkeypatch, tmp_path):
        writers = []

        class FakeWriter:
            def __init__(self, *_args):
                self.frames = []
                self.is_raw = bool(writers)
                writers.append(self)

            def isOpened(self):
                return True

            def write(self, frame):
                if self.is_raw:
                    raise RuntimeError("raw write failed")
                self.frames.append(frame.copy())

            def release(self):
                pass

        monkeypatch.setattr("src.visualizer.cv2.VideoWriter", FakeWriter)
        viz = Visualizer()
        viz.open_recorder(str(tmp_path / "hud.mp4"), frame_size=(320, 240))
        viz.open_raw_recorder(str(tmp_path / "raw.mp4"), frame_size=(320, 240))

        rendered = viz.update(_frame(), _result())

        assert rendered.shape == (240, 320, 3)
        assert len(writers[0].frames) == 1
        assert viz.recording is True and viz.raw_recording is False
        viz.close_recorder()

    def test_close_recorder_van_dong_raw_neu_writer_hud_loi(self, monkeypatch, tmp_path):
        writers = []

        class FakeWriter:
            def __init__(self, *_args):
                self.released = False
                self.fail_release = len(writers) == 0
                writers.append(self)

            def isOpened(self):
                return True

            def release(self):
                self.released = True
                if self.fail_release:
                    raise RuntimeError("HUD release failed")

        monkeypatch.setattr("src.visualizer.cv2.VideoWriter", FakeWriter)
        viz = Visualizer()
        viz.open_recorder(str(tmp_path / "hud.mp4"), frame_size=(320, 240))
        viz.open_raw_recorder(str(tmp_path / "raw.mp4"), frame_size=(320, 240))

        with pytest.raises(RuntimeError, match="HUD release failed"):
            viz.close_recorder()

        assert all(writer.released for writer in writers)
        assert viz.recording is False and viz.raw_recording is False

    def test_ghi_mo_khong_duong_dan_khong_hop_le_tra_false(self, tmp_path):
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "khong-the" / "x.mp4"),
                                 frame_size=(320, 240)) is False

    def test_recording_chi_true_khi_da_ghi_duoc_frame(self, tmp_path):
        """`recording` = "đã ghi frame", không phải "writer đã mở".

        Vì sao cần: `run_live` chỉ chuyển mã bản H.264 khi `recording` — nếu mở writer mà chưa ghi
        frame nào thì file rỗng, và nếu mở LỖI mà file cùng tên từ lần trước còn đó thì sẽ chuyển mã
        bản CŨ rồi báo "phát được trên Chrome" (thành công giả, review 09-11).
        """
        viz = Visualizer()
        assert viz.recording is False                       # chưa mở gì

        path = tmp_path / "r.mp4"
        assert viz.open_recorder(str(path), fps=10, frame_size=(64, 48)) is True
        assert viz.recording is False, "mở writer chưa đủ — chưa có frame nào"

        frame = np.full((48, 64, 3), 100, np.uint8)
        viz.update(frame, TrackingResult(frame_idx=0, mask=None, bbox=(0, 0, 0, 0),
                                         score=0.0, elapsed_ms=1.0))
        assert viz.recording is True
        viz.close_recorder()
        assert viz.recording is False

    def test_close_recorder_khi_chua_mo_khong_crash(self):
        Visualizer().close_recorder()

    def test_chua_open_recorder_thi_update_khong_ghi(self, tmp_path):
        """Không bật ghi (config off) → vẫn update HUD bình thường, không tạo file."""
        viz = Visualizer()
        img = viz.update(_frame(), _result())
        assert img.shape == (240, 320, 3)
        assert not (tmp_path / "hud.mp4").exists()

class TestChiBaoMatDau:
    """Khi mask rỗng (mất dấu) phải có chỉ báo rõ — người dùng báo 18-10: mask biến mất
    im lặng sau khi chọn vào vùng nền, không biết đang mất dấu hay đang chạy đúng."""

    def test_dem_so_frame_mat_dau_va_chuoi_lien_tiep(self):
        viz = Visualizer()
        live = _result(frame_idx=0, bbox=(100, 100, 140, 140))
        lost = _result(frame_idx=1, bbox=(0, 0, 0, 0), mask_box=None)
        viz.update(_frame(), live)
        viz.update(_frame(), lost)
        viz.update(_frame(), lost)
        viz.update(_frame(), live)
        viz.update(_frame(), lost)
        assert viz.lost_frames == 3          # tổng số frame mất dấu
        assert viz.consecutive_lost == 1     # chuỗi hiện tại (reset sau frame bắt lại)

    def test_mat_dau_chi_co_CHAM_DO_goc_tren_trai_KHONG_chu(self):
        """12-12 (yêu cầu người dùng): *"bỏ các banner như mất dấu ... Khi mất dấu, có chấm đỏ phía
        trên bên trái thôi"*.

        Bản trước (11-12) đặt banner ở CHIP ĐÁY. Nay bỏ hẳn chữ; chỉ còn chấm đỏ ở góc trên-trái.
        Đảo nghĩa test cũ (nó khẳng định "vẫn vẽ chữ giữa khung" là SAI) thay vì xoá — nếu chỉ xoá
        thì không còn gì canh việc "đừng vẽ chữ trở lại".
        """
        frame = _frame()
        img = Visualizer().update(
            frame, _result(frame_idx=1, bbox=(0, 0, 0, 0), mask_box=None))
        # 1) KHÔNG chữ ở giữa khung (luật cũ, vẫn đúng)
        assert np.array_equal(img[100:140, 160:300], frame[100:140, 160:300]), \
            "vẫn vẽ chữ giữa khung"
        # 2) KHÔNG chip ở đáy khung (luật MỚI: bỏ hết banner)
        assert np.array_equal(img[480 - 60:480, 100:540], frame[480 - 60:480, 100:540]), \
            "vẫn còn chip/banner chữ ở đáy khung"
        # 3) CÓ chấm đỏ ở góc trên-trái
        goc = img[4:28, 4:28]
        do = ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum()
        assert do > 30, f"không thấy chấm đỏ ở góc trên-trái (đếm {do} px)"

    def test_dang_bam_thi_KHONG_cham_do(self):
        """Đối chứng ngược: đang bám bình thường thì góc trên-trái phải SẠCH.

        Không có test này thì một bản sửa sai (luôn vẽ chấm) vẫn xanh ở trên, mà chấm đỏ thường
        trực nghĩa là "lúc nào cũng mất dấu" — đúng loại chỉ báo vô nghĩa.
        """
        frame = _frame()
        img = Visualizer().update(frame, _result(frame_idx=0, bbox=(120, 120, 180, 180)))
        goc = img[4:28, 4:28]
        do = ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum()
        assert do == 0, f"đang bám mà vẫn có chấm đỏ ({do} px)"
        assert not np.array_equal(img[189:, 60:260], frame[189:, 60:260]), \
            "không có chip mất dấu ở đáy"

    def test_khong_ve_banner_khi_con_bam(self):
        frame = _frame()
        img = Visualizer().update(frame, _result(frame_idx=0, bbox=(100, 100, 140, 140)))
        assert np.array_equal(img[100:140, 160:300], frame[100:140, 160:300])
        # Dải đáy GIỮA khung: chỗ chip trạng thái sẽ chiếm. Hai mép có GÓC NGẮM (trang trí).
        assert np.array_equal(img[200:, 60:260], frame[200:, 60:260]), \
            "còn bám mà đã có chip trạng thái"

    def test_reset_xoa_bo_dem_mat_dau(self):
        viz = Visualizer()
        viz.update(_frame(), _result(frame_idx=0, bbox=(0, 0, 0, 0), mask_box=None))
        assert viz.lost_frames == 1
        viz.reset()
        assert viz.lost_frames == 0 and viz.consecutive_lost == 0


class TestAnQuyDao:
    """Người dùng hỏi: 'đường hồng chi vậy, ẩn được không' — đó là quỹ đạo (trajectory)."""

    def _res(self, i, bbox):
        from src.tracker_engine import TrackingResult

        mask = np.zeros((120, 160), dtype=bool)
        mask[0:10, 0:10] = True
        return TrackingResult(frame_idx=i, mask=mask, bbox=bbox, score=1.0, elapsed_ms=10.0)

    def test_mac_dinh_KHONG_ve_quy_dao(self):
        """03-12: mặc định ĐỔI — người dùng yêu cầu bỏ đường tím khỏi HUD.

        Bản cũ tên `test_mac_dinh_ve_quy_dao` và khẳng định ngược lại; đổi mặc định mà không đổi
        test là để hành vi mới không có test nào canh.
        """
        frame = np.zeros((120, 160, 3), np.uint8)
        viz = Visualizer(max_trajectory=10)
        viz.consume(self._res(0, (10, 10, 20, 20)))      # tâm (15,15)
        r2 = self._res(1, (130, 90, 140, 100))           # tâm (135,95)
        viz.consume(r2)                                  # cần ≥2 điểm mới có đường nối
        img = viz.render(frame, r2)
        assert np.array_equal(img[55, 75], frame[55, 75]), "vẫn vẽ đường tím khi mặc định"

    def test_co_show_trajectory_la_no_op(self):
        """03-12 (lượt 2): `show_trajectory=True` là **NO-OP** — giữ tham số chỉ để caller cũ không vỡ.

        Bản trước là "đối chứng dương" cho cờ; khi bỏ hẳn đường vẽ thì đối chứng đó phải đổi chiều,
        nếu không nó khoá đúng hành vi vừa bị xoá và sẽ đỏ vĩnh viễn.
        """
        frame = np.zeros((120, 160, 3), np.uint8)
        viz = Visualizer(max_trajectory=10, show_trajectory=True)
        viz.consume(self._res(0, (10, 10, 20, 20)))
        r2 = self._res(1, (130, 90, 140, 100))
        viz.consume(r2)
        img = viz.render(frame, r2)
        assert np.array_equal(img[55, 75], frame[55, 75]), "cờ True vẫn vẽ ⇒ chưa bỏ hẳn"

    def test_tat_quy_dao_thi_khong_ve_giua(self):
        frame = np.zeros((120, 160, 3), np.uint8)
        viz = Visualizer(max_trajectory=10, show_trajectory=False)
        viz.consume(self._res(0, (10, 10, 20, 20)))
        r2 = self._res(1, (130, 90, 140, 100))
        viz.consume(r2)
        img = viz.render(frame, r2)
        assert np.array_equal(img[55, 75], frame[55, 75])   # không có đường nối

    def test_tat_quy_dao_van_ve_mask_va_o_bao(self):
        img = Visualizer(show_trajectory=False).update(_frame(), _result())
        assert img.shape == (240, 320, 3)
        assert not np.array_equal(img[170, 120], np.array([40, 40, 40], np.uint8))  # mask vẫn tô


class TestCanhBaoDoiDoiTuong:
    """Cảnh báo khi nghi bám sang đối tượng khác (chọn mặt A, A trốn → nhảy sang B)."""

    def test_co_canh_bao_thi_khong_ve_chu(self):
        """27-11: trạng thái NGHI **không còn chữ** trên HUD (banner `NGHI DOI TUONG` đã bỏ).

        Dải `96:112` là chỗ banner cũ vẽ (y=104). Ô nét đứt vẫn được vẽ nhưng nằm ở `bbox` của kết
        quả — `_result()` mặc định `(200,200,220,220)` nên không rơi vào dải đang soi.
        """
        frame = np.zeros((240, 320, 3), np.uint8)
        img = Visualizer().update(frame, _result(), switch_warning=True)
        assert np.array_equal(img[96:112, :260], frame[96:112, :260])

    def test_khong_canh_bao_thi_khong_ve(self):
        frame = np.zeros((240, 320, 3), np.uint8)
        img = Visualizer().update(frame, _result(), switch_warning=False)
        assert np.array_equal(img[96:112, :260], frame[96:112, :260])


class TestTrangThaiTaiNhanDien:
    """HUD hiện trạng thái đang tìm lại + điểm khớp (ADR-0003, ticket 09)."""

    def _result(self, mask=True):
        from src.tracker_engine import TrackingResult
        m = np.ones((240, 320), bool) if mask else np.zeros((240, 320), bool)
        return TrackingResult(frame_idx=0, mask=m, bbox=(10, 10, 50, 50),
                              score=0.9, elapsed_ms=1.0)

    def test_trang_thai_reacquiring_ve_duoc_khong_crash(self, tmp_path):
        from src.visualizer import Visualizer
        vis = Visualizer()
        frame = np.zeros((240, 320, 3), np.uint8)
        img = vis.update(frame, self._result(mask=False),
                         reid_state="reacquiring", reid_score=0.42)
        assert img.shape == frame.shape and img.dtype == np.uint8

    def test_khong_co_trang_thai_van_nhu_cu(self):
        from src.visualizer import Visualizer
        vis = Visualizer()
        frame = np.zeros((240, 320, 3), np.uint8)
        img = vis.update(frame, self._result())
        assert img.shape == frame.shape


class TestToiUuVeChu:
    """Tối ưu 05-11-2026: chữ HUD render vào canvas nhỏ + cache, không chuyển cả khung sang PIL.

    Vì sao có test: cách cũ tốn 2,4 ms/dòng (tới 16,5 ms/render đủ HUD+banner) vì mỗi dòng
    phải `cvtColor` cả khung 640x480 sang PIL rồi chuyển lại. Test này khoá lại 2 tính chất
    quan trọng: (1) cùng một dòng chữ chỉ render glyph MỘT lần (cache hit), (2) chữ vẫn vẽ
    đúng chỗ và đúng màu như trước.
    """

    def test_cung_dong_chu_chi_render_glyph_mot_lan(self):
        from src import visualizer as vz

        font = find_vietnamese_font()
        if font is None:
            pytest.skip("máy không có font TTF phổ biến")
        vz._glyph_bgr.cache_clear()
        img = _frame()
        visualizer = Visualizer(font_path=font)
        visualizer._put_text(img, "Độ trễ: 223 ms/frame", (8, 20))
        hit_after_first = vz._glyph_bgr.cache_info()
        visualizer._put_text(img, "Độ trễ: 223 ms/frame", (8, 20))
        after_second = vz._glyph_bgr.cache_info()
        assert hit_after_first.misses == 1
        assert after_second.hits == 1

    def test_chu_ve_dung_mau_trang_o_dung_toa_do(self):
        """Chữ trắng trên nền tối: phải có pixel sáng trong vùng vẽ, ngoài vùng thì không."""
        font = find_vietnamese_font()
        if font is None:
            pytest.skip("máy không có font TTF phổ biến")
        img = _frame()
        Visualizer(font_path=font)._put_text(img, "Độ trễ: 223 ms/frame", (8, 20))
        assert img[20:40, 8:200].max() > 150          # có chữ
        assert np.array_equal(img[200:, :], _frame()[200:, :])   # không lem ra toàn khung


class TestKhongVeOChungKhiMatDau:
    """21-11: banner "MAT DAU" và một ô bao trên ảnh là **hai câu nói ngược nhau**.

    Đường worker (`live_tracking._annotate`) đã ẩn ô khi `bam = no_evidence`; CLI phải giống, nếu không
    buổi demo trên `./run demoip` lại vẽ ô của SAM 2 khi mask đã rỗng — đúng kiểu "ô ma" mà người xem
    không phân biệt được với "đang bám".
    """

    def test_masked_va_o_bao_khong_ve_khi_mat_dau(self):
        from src.live_tracking import _BAM_NO_EVIDENCE_FRAMES

        viz = Visualizer()
        for _ in range(_BAM_NO_EVIDENCE_FRAMES):     # cùng ngưỡng với worker live (2 frame)
            viz.update(_frame(), _result(frame_idx=0, bbox=(0, 0, 0, 0), mask_box=None))
        assert viz.consecutive_lost == _BAM_NO_EVIDENCE_FRAMES
        frame = _frame()
        # bbox KHÁC rỗng (SAM 2 vẫn trả bbox khi mask rỗng) → nếu vẽ thì sẽ thấy viền.
        # 11-12: kiểm bằng ĐIỂM GỌI vẽ ô, không bằng pixel — chip trạng thái ở đáy khung phủ lên
        # đúng vùng ô trong fixture 240×320 nên so pixel sẽ báo nhầm.
        from src import hud_style
        ve_o = []
        that_o = hud_style.ve_o_vien_tron
        hud_style.ve_o_vien_tron = lambda *a, **k: (ve_o.append(a[1:5]), that_o(*a, **k))[1]
        try:
            viz.render(frame, _result(frame_idx=1, bbox=(200, 200, 220, 220),
                                      mask_box=None))
        finally:
            hud_style.ve_o_vien_tron = that_o
        assert ve_o == [], "mất dấu mà vẫn vẽ ô bao ⇒ chip 'MẤT DẤU' và ảnh nói hai chuyện ngược nhau"

    def test_dung_sai_mot_frame_van_ve_o(self):
        """Dung sai MỘT frame mất dấu là BẮT BUỘC (cùng lý do `MISS_MIN` của watchdog): ẩn ô ngay frame
        đầu làm ô nhấp nháy khi model "chớp" mất vật 1 frame."""
        viz = Visualizer()
        viz.update(_frame(), _result(frame_idx=0, bbox=(0, 0, 0, 0), mask_box=None))
        frame = _frame()
        img = viz.render(frame, _result(frame_idx=1, bbox=(120, 120, 180, 180), mask_box=None))
        assert not np.array_equal(img[120:180, 120:180], frame[120:180, 120:180])

    def test_ve_lai_khi_co_bang_chung(self):
        viz = Visualizer()
        viz.update(_frame(), _result(frame_idx=0, bbox=(120, 120, 180, 180)))   # mask non-rỗng
        assert viz.consecutive_lost == 0
        frame = _frame()
        img = viz.render(frame, _result(frame_idx=1, bbox=(120, 120, 180, 180)))
        assert not np.array_equal(img[120:180, 120:180], frame[120:180, 120:180]), \
            "có bằng chứng mà không vẽ ô ⇒ test vô nghĩa"


class TestCanhBaoOChonPhuMat:
    """21-11: cảnh báo "ô chọn phủ khuôn mặt" phải VẼ LÊN ẢNH, không chỉ in console.

    Đo thật: console đã in `IoU 0.76` mà người dùng vẫn chọn ô trùm mặt 3 phiên liền ⇒ khoanh đỏ ô mặt
    là thứ không thể bỏ qua. Vẽ tự hết hạn để không che HUD cả phiên.
    """

    def test_KHONG_ve_vien_do_va_chu_quanh_o_mat(self):
        """12-12: cảnh báo "ô chọn phủ khuôn mặt" (viền đỏ + 2 dòng chữ) đã BỎ cùng mọi banner.

        Vì sao bỏ được mà không mất thông tin: cổng MẶT vẫn hoạt động (nó chặn VẼ mask/ô trên mặt),
        chỉ không nói bằng chữ nữa. Cảnh báo này trước đây vẽ 2 dòng tiếng Việt không dấu giữa khung
        — đúng loại "text phía trên" người dùng yêu cầu bỏ.
        """
        from src.visualizer import Visualizer

        viz = Visualizer()
        viz.canh_bao_o_chon_phu_mat((100, 60, 80, 90), giay=30)
        frame = _frame()
        img = viz.render(frame, _result(frame_idx=0, bbox=(200, 200, 220, 220)))
        vien = img[60:63, 100:180]
        do = ((vien[:, :, 2] > 200) & (vien[:, :, 1] < 80) & (vien[:, :, 0] < 80)).sum()
        assert do == 0, f"vẫn vẽ viền đỏ cảnh báo (đếm {do} px)"
        assert np.array_equal(img[48:120, 100:400], frame[48:120, 100:400]), "vẫn vẽ chữ cảnh báo"

    def test_tu_het_han(self):
        from src.visualizer import Visualizer

        viz = Visualizer()
        viz.canh_bao_o_chon_phu_mat((100, 60, 80, 90), giay=0.0)   # hết hạn ngay
        frame = _frame()
        img = viz.render(frame, _result(frame_idx=0, bbox=(200, 200, 220, 220)))
        vien = img[60:63, 100:180]
        do = ((vien[:, :, 2] > 200) & (vien[:, :, 1] < 80) & (vien[:, :, 0] < 80)).sum()
        assert do == 0, "hết hạn rồi mà vẫn vẽ ⇒ cảnh báo sẽ che HUD cả phiên"

    def test_none_thi_khong_ve(self):
        from src.visualizer import Visualizer

        viz = Visualizer()
        viz.canh_bao_o_chon_phu_mat(None)
        img = viz.render(_frame(), _result(frame_idx=0, bbox=(200, 200, 220, 220)))
        assert img is not None


class TestHudNoiDungKhiVeto:
    """P1 review 21-11: khi ứng viên bị BỎ vì trùng khuôn mặt, HUD phải nói ĐÚNG lý do.

    Trước đó HUD in "DANG TIM LAI... (khop 0.90 / can 0.75)" ⇒ người xem (và hội đồng) hiểu
    NGƯỢC là "hệ đủ điểm mà không nhận = hệ hỏng", trong khi lý do thật là veto.
    """

    def _render(self, monkeypatch, **kw):
        viz = Visualizer()
        texts = []
        # 11-12: MỌI chữ đi qua `_chu` (một cửa) ⇒ spy phải bám cửa đó, không phải `_put_text`.
        monkeypatch.setattr(viz, "_chu", lambda img, text, org, mau=None, size=None:
                            texts.append(str(text)))
        viz.render(_frame(), _result(), **kw)
        return texts

    def test_bi_veto_KHONG_con_chu_nao(self, monkeypatch):
        """12-12: chip "ĐANG TÌM LẠI... (BỎ: trùng KHUÔN MẶT)" đã bị bỏ cùng mọi banner khác.

        Lý do gốc (P1 21-11) vẫn đúng nhưng nay vô hiệu: không còn câu "khớp X / cần Y" nào để mà
        hiểu ngược. Lý do veto vẫn đi vào CSV/`status.json`, chỉ không vẽ lên ảnh.
        """
        texts = self._render(monkeypatch, reid_state="reacquiring",
                             reid_score=0.90, reid_vetoed=True)
        hud = " | ".join(texts)
        assert "KHUON MAT" not in hud
        assert "can 0.7" not in hud

    def test_khong_veto_cung_KHONG_con_chu(self, monkeypatch):
        viz = Visualizer()
        viz.reid_threshold = 0.75
        texts = []
        monkeypatch.setattr(viz, "_chu", lambda img, text, org, mau=None, size=None:
                            texts.append(str(text)))
        viz.render(_frame(), _result(), reid_state="reacquiring",
                   reid_score=0.62, reid_vetoed=False)
        hud = " | ".join(texts)
        assert "khop 0.62" not in hud and "can 0.75" not in hud


class TestBannerNoiDungTheoReId:
    """Ticket #43 — banner mất dấu phải nói ĐÚNG khả năng của hệ.

    Bối cảnh đo: phiên `demoip_1123-144505` (re-ID TẮT, `git_rev 42efc56`) có 13 frame mất dấu và
    banner in "MẤT DẤU — TỰ TÌM LẠI"; hệ **không có re-ID** nên không tự tìm lại được gì. Câu đó
    nằm trong `_web.mp4` nộp bài ⇒ người xem được hứa một việc hệ không làm được.
    """

    def test_khong_reid_thi_noi_viec_he_DANG_CHO(self):
        """28-11: bản 23-11 bắt banner in "bấm r chọn lại" vì cho rằng không re-ID thì hệ không tự
        nhận lại được. Đo lại trên `docs/gt/vat_be_vaolai` (`data/clip_be2.mp4`, 441 frame,
        `--no-reid`, `git_rev be6e12f`): vật vắng 82 bước mask 0 px, vật về bám lại trong 1–2 bước,
        mIoU 0,8764 ⇒ câu đúng là việc hệ ĐANG CHỜ, không mời người dùng bấm `r`."""
        from src.visualizer import lost_banner_text
        assert "chờ vật" in lost_banner_text(False)
        assert "bấm r" not in lost_banner_text(False)
        assert "TỰ TÌM LẠI" not in lost_banner_text(False)

    def test_co_reid_thi_noi_viec_DANG_LAM_khong_hua_ket_qua(self):
        """P2 review 23-11: "TỰ TÌM LẠI" là LỜI HỨA; ca `--reid --reid-cue face` bám vật thì kho mẫu
        rỗng ⇒ không bao giờ nhận lại (đo: 201 frame, 180 mất dấu, `reid_score = -1` cả phiên).
        Câu đúng là việc ĐANG LÀM."""
        from src.visualizer import lost_banner_text
        assert lost_banner_text(True) == "MẤT DẤU — ĐANG TÌM LẠI"

    def test_ban_ascii_khi_khong_co_font(self):
        from src.visualizer import lost_banner_text
        assert lost_banner_text(False, co_font=False) == "MAT DAU - CHO VAT VAO LAI"
        assert lost_banner_text(True, co_font=False) == "MAT DAU - DANG TIM LAI"

    def test_mac_dinh_visualizer_la_khong_reid(self):
        """Không ai nói gì ⇒ KHÔNG được hứa 'tự tìm lại' (mặc định an toàn)."""
        assert Visualizer().reid_enabled is False

    def test_render_KHONG_con_goi_banner(self, monkeypatch):
        """12-12: `render` không còn gọi `_draw_lost_banner` — banner chữ đã bị bỏ.

        Giữ test này (thay vì xoá) để khoá đúng việc "đừng nối lại banner": nếu ai gọi lại
        `_draw_lost_banner` trong `render` thì đỏ ngay.
        """
        viz = Visualizer()
        da_nhan = []
        monkeypatch.setattr(viz, "_draw_lost_banner", lambda img, tu_tim_lai=None:
                            da_nhan.append(tu_tim_lai))
        for co_reid in (False, True):
            viz.reid_enabled = co_reid
            viz.update(_frame(), _result(frame_idx=1, bbox=(0, 0, 0, 0), mask_box=None))
        assert da_nhan == [], f"banner mất dấu vẫn được vẽ: {da_nhan}"


class TestGhiVideoDungThoiGianThuc:
    """Ticket #44 — file video phải DÀI ĐÚNG bằng thời gian phiên chạy.

    Bối cảnh đo (phiên `demoip_1123-144505`): thời gian suy luận thật **30,76 s** nhưng `_web.mp4`
    chỉ **20,83 s** (625 frame @30 fps) ⇒ video chạy nhanh **1,48×**. Nguyên nhân: ghi 1 frame cho
    mỗi frame HIỂN THỊ, mà nhịp hiển thị thật của live chỉ ~20 fps trong khi nhãn fps là 30.

    Hệ quả nếu không sửa: mọi tuyên bố "quỹ đạo theo thời gian thực" trong video nộp bài đều sai
    thời lượng, và mọi phân tích chuyển động (nhanh/chậm, độ trễ) trên video bị lệch 1,5×.
    """

    @staticmethod
    def _clock(monkeypatch, start=0.0):
        """Đồng hồ giả: trả giá trị do test đặt vào."""
        hop = {"t": start}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        return hop

    def test_muoi_frame_hien_thi_trong_mot_giay_voi_fps30_ra_30_frame(self, tmp_path, monkeypatch):
        hop = self._clock(monkeypatch)
        viz = Visualizer()
        out = tmp_path / "nhip.mp4"
        assert viz.open_recorder(str(out), fps=30.0, frame_size=(160, 120),
                                 pace_realtime=True) is True
        for i in range(10):
            hop["t"] = i * 0.1                 # 10 frame hiển thị trong đúng 1,0 s
            viz.update(np.full((120, 160, 3), 50, np.uint8),
                       TrackingResult(frame_idx=i, mask=None, bbox=(0, 0, 0, 0),
                                      score=0.0, elapsed_ms=1.0))
        viz.close_recorder()
        n = viz._frames_written
        # Mốc so là frame CUỐI ĐƯỢC HIỂN THỊ (t = 0,9 s), không phải 1,0 s: file chỉ dài tới frame
        # cuối đó. Dung sai 2 frame (làm tròn `int(...) + 1` + 1 frame giữ cuối).
        dai = n / 30.0
        assert abs(dai - 0.9) <= 2 / 30.0, \
            f"file dài {dai:.2f} s cho phiên hiển thị 0,90 s ({n} frame @30 fps)"

    def test_nhip_hien_thi_cham_hon_khong_lam_video_ngan_lai(self, tmp_path, monkeypatch):
        """Đúng ca đã đo: hiển thị 20 fps (thực tế live) với nhãn 30 fps → file vẫn đủ 30 frame/s."""
        hop = self._clock(monkeypatch)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "c.mp4"), fps=30.0, frame_size=(160, 120),
                                 pace_realtime=True) is True
        for i in range(20):                    # 20 frame trong 1,0 s = 20 fps thật
            hop["t"] = i * 0.05
            viz.update(np.full((120, 160, 3), 50, np.uint8),
                       TrackingResult(frame_idx=i, mask=None, bbox=(0, 0, 0, 0),
                                      score=0.0, elapsed_ms=1.0))
        viz.close_recorder()
        assert 29 <= viz._frames_written <= 31, \
            f"{viz._frames_written} frame — 1,0 s @30 fps phải là ~30, không phải 20"

    def test_treo_dai_khong_bom_frame_va_khong_tich_no(self, tmp_path, monkeypatch):
        """Treo 10 s không được đẩy 300 frame lặp, và các lần ghi SAU không bị dính trần."""
        from src.visualizer import _MAX_LAP_FRAMES
        hop = self._clock(monkeypatch)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "treo.mp4"), fps=30.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        img = np.full((120, 160, 3), 50, np.uint8)
        res = TrackingResult(frame_idx=0, mask=None, bbox=(0, 0, 0, 0), score=0.0, elapsed_ms=1.0)
        viz.update(img, res)
        truoc = viz._frames_written
        hop["t"] = 10.0                       # máy treo 10 s
        viz.update(img, res)
        assert viz._frames_written - truoc <= _MAX_LAP_FRAMES
        # Sau khi rebase, nhịp lại đúng: thêm 1 s ⇒ thêm ~30 frame (không phải 60/lần nữa)
        trước2 = viz._frames_written
        hop["t"] = 11.0
        viz.update(img, res)
        assert 25 <= viz._frames_written - trước2 <= 35, "rebase hỏng ⇒ mọi lần ghi sau dính trần"
        viz.close_recorder()


class TestNghiDoiTuongVeONetDut:
    """Ticket #45 (đường CLI) — khi `switch_warning` thì vẽ ô NÉT ĐỨT, không tô mask.

    Số đo: phiên `demoip_1123-144505`, cổng nghi bật ở f144 và không tự xoá ⇒ 25,8 % phiên trắng;
    đường worker đã đổi theo cùng luật (`live_tracking._annotate`), CLI phải giống để buổi demo
    không nói hai chuyện.
    """

    def test_co_o_net_dut_va_khong_to_mask(self):
        viz = Visualizer()
        frame = _frame()
        img = viz.render(frame, _result(frame_idx=0, bbox=(100, 100, 200, 180)),
                         switch_warning=True)
        # viền trên của ô: ĐỎ cảnh báo (0,0,255) từ 03-12 (trước là vàng (0,215,255))
        vien = img[100, 100:200]
        assert (vien[:, 2] > 200).any() and (vien[:, 1] < 60).all(), "thiếu ô nét đứt đỏ khi nghi"
        # bên trong ô: không được có mask cam (G≈140) trộn với nền (40) — phải là nền thuần
        trong = img[120:160, 120:180]
        assert np.allclose(trong, frame[120:160, 120:180]), "mask bị tô khi đang nghi"

    def test_o_sat_dai_hud_thi_khong_dan_nhan_de_len_mask(self):
        """25-11: nhãn ngắn ở `y1 - 6` rơi vào dải HUD ⇒ **chữ đè chữ** với banner dài.

        Đo phiên `demoip_1125-100334` t≈37,8 s: "CHUA XAC MINH" (nhãn của ô) chồng lên
        "CHUA XAC MINH — c: van dung..." (banner ở y=104). Banner vẽ từ `y=104` XUỐNG nên nó chiếm
        tới ~y=122 ở khung 480p; ô có đỉnh ~115 ⇒ hai dòng cùng câu đè nhau.

        Luật: đỉnh ô nằm trong dải HUD ⇒ BỎ nhãn ngắn (banner đã nói cùng câu), KHÔNG dán xuống
        trong ô. Kiểm bằng spy để không phụ thuộc điểm ảnh (banner vẫn được phép đè lên viền ô).

        27-11: ca này chuyển sang `chua_xac_minh=True` vì trạng thái NGHI không còn nhãn/banner nữa
        (`test_khong_con_chu_NGHI_tren_hud`).
        """
        viz = Visualizer()
        goi = []
        viz._chu = lambda img, text, org, mau=None, size=None: goi.append((text, org))   # spy
        frame = _frame()
        # 11-12: thanh thông số gọn còn ~1 hàng ⇒ mốc "có chỗ dán" là ĐÁY THANH + cao chip
        # (khung 240 px, cỡ chữ 16 ⇒ ~63 px), không còn là 130 của layout 3 dòng.
        viz.render(frame, _result(frame_idx=0, bbox=(100, 48, 200, 180)), chua_xac_minh=True)
        assert not [t for t, _ in goi if t.strip() == "CHƯA XÁC MINH"], \
            f"nhãn ngắn vẫn được dán khi đỉnh ô nằm trong dải HUD: {goi}"

        # 12-12: bỏ HẲN nhãn, kể cả khi có chỗ dán — người dùng yêu cầu không còn chữ nào trên ảnh.
        goi.clear()
        frame2 = np.full((480, 640, 3), 40, dtype=np.uint8)
        viz.render(frame2, _result(frame_idx=0, bbox=(100, 300, 200, 420)), chua_xac_minh=True)
        assert not [t for t, _ in goi if t.strip() == "CHƯA XÁC MINH"], \
            f"nhãn 'CHƯA XÁC MINH' vẫn được dán: {goi}"

    def test_khong_con_chu_NGHI_tren_hud(self):
        """27-11: bỏ HẲN chữ "NGHI" khỏi HUD đường CLI (nhãn trên ô + banner).

        Lý do đo được (phiên `demoip_1127-180352`): cổng nghi KHÔNG bật lần nào (`nghi_doi_tuong`
        0/490) trong khi ô+mask bám vào đầu người 34 bước ⇒ chữ "NGHI" là lời thú nhận không kèm
        hành động nào người xem làm được. Trạng thái vẫn nhìn thấy được: ô NÉT ĐỨT còn, phím `c`/`r`
        vẫn chạy.
        """
        viz = Visualizer()
        goi = []
        viz._chu = lambda img, text, org, mau=None, size=None: goi.append((text, org))   # spy
        frame = _frame()
        # đỉnh ô trong dải HUD (nhãn cũ bị bỏ vì chỗ) và đỉnh ô có chỗ dán (nhãn cũ được vẽ)
        viz.render(frame, _result(frame_idx=0, bbox=(100, 100, 200, 180)), switch_warning=True)
        frame2 = np.full((480, 640, 3), 40, dtype=np.uint8)
        viz.render(frame2, _result(frame_idx=0, bbox=(100, 300, 200, 420)), switch_warning=True)
        assert not [t for t, _ in goi if "NGHI" in t], f"còn chữ NGHI trên HUD: {goi}"

        # Bỏ chữ KHÔNG được bỏ luôn ô nét đứt — nếu không thì người xem không biết đang nghi.
        img = Visualizer().render(frame2, _result(frame_idx=0, bbox=(100, 300, 200, 420)),
                                  switch_warning=True)
        vien = img[300, 100:200]
        assert (vien[:, 2] > 200).any(), "mất luôn ô nét đứt đỏ khi bỏ chữ NGHI"

    def test_mat_dau_that_thi_khong_ve_gi(self):
        """Mất dấu thật (mask rỗng) KHÁC nghi: không có gì để vẽ ⇒ giữ nguyên như cũ."""
        viz = Visualizer()
        frame = _frame()
        img = viz.render(frame, _result(frame_idx=1, bbox=(0, 0, 0, 0), mask_box=None),
                         switch_warning=False)
        assert np.array_equal(img[100:180, 100:200], frame[100:180, 100:200])


class TestNguonFileKhongBiKeoDai:
    """Ticket #44, chiều NGƯỢC LẠI — nguồn FILE phải ghi 1:1, không bị kéo dài theo tốc độ model.

    Vì sao cần test: `pace_realtime` bật cho MỌI nguồn sẽ làm clip 333 frame @30 fps (11 s) thành
    ~29 s vì model chạy 11,5 bước/s — video demo hoá slideshow. Cờ này chỉ được bật cho nguồn live.
    """

    def test_mac_dinh_khong_pace_thi_moi_lan_ve_la_mot_frame(self, tmp_path, monkeypatch):
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "f.mp4"), fps=30.0,
                                 frame_size=(160, 120)) is True     # pace_realtime mặc định TẮT
        for i in range(10):
            hop["t"] = i * 0.1          # chậm hơn fps khai báo — nhưng KHÔNG được lặp frame
            viz.update(np.full((120, 160, 3), 50, np.uint8),
                       TrackingResult(frame_idx=i, mask=None, bbox=(0, 0, 0, 0),
                                      score=0.0, elapsed_ms=1.0))
        viz.close_recorder()
        assert viz._frames_written == 10


class TestPhatStats:
    """Ticket #44, phần ARTIFACT: phiên phải TỰ KHAI nhịp phát.

    Vì sao: bug "video ngắn hơn thực 1,48×" sống nhiều tuần **chỉ vì** không file nào trong repo có
    số về nhịp phát — phải mở mp4 bằng ffprobe mới biết. `ti_le_thoi_luong ≈ 1,0` là điều kiện
    kiểm được (và `democheck` mục 10 đọc chính field này).
    """

    def test_chua_ve_gi_thi_khong_khai(self):
        assert Visualizer().phat_stats() == {}

    def test_ti_le_bang_1_khi_ghi_dung_thoi_gian_thuc(self, tmp_path, monkeypatch):
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "ok.mp4"), fps=30.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        for i in range(10):                 # 10 lần vẽ trong 1,0 s, pace bật
            hop["t"] = i * 0.1
            viz.update(np.full((120, 160, 3), 50, np.uint8),
                       TrackingResult(frame_idx=i, mask=None, bbox=(0, 0, 0, 0),
                                      score=0.0, elapsed_ms=1.0))
        st = viz.phat_stats()
        viz.close_recorder()
        assert st["frames_rendered"] == 10
        assert st["frames_written"] >= 28
        assert 0.9 <= st["ti_le_thoi_luong"] <= 1.1, st

    def test_ti_le_0_68_dung_ca_phien_144505(self, tmp_path, monkeypatch):
        """Ca thật: 625 frame @30 fps = 20,83 s trong phiên 30,76 s ⇒ 0,677."""
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "x.mp4"), fps=30.0,
                                 frame_size=(160, 120)) is True   # KHÔNG pace: ghi 1:1
        for i in range(10):
            hop["t"] = i * 0.1
            viz.update(np.full((120, 160, 3), 50, np.uint8),
                       TrackingResult(frame_idx=i, mask=None, bbox=(0, 0, 0, 0),
                                      score=0.0, elapsed_ms=1.0))
        st = viz.phat_stats()
        viz.close_recorder()
        # 10 frame ghi / 0,9 s ⇒ 0,37 — cùng bản chất với 0,677 (video ngắn hơn thực)
        assert st["ti_le_thoi_luong"] < 0.95


class TestPacingBien_Review2311:
    """5 ca biên do review độc lập 23-11 chỉ ra là THIẾU test (mỗi ca là một cách file nói sai
    thời lượng mà không ai biết).
    """

    @staticmethod
    def _clock(monkeypatch, start=0.0):
        hop = {"t": start}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        return hop

    @staticmethod
    def _ve(viz, i=0):
        viz.update(np.full((120, 160, 3), 50, np.uint8),
                   TrackingResult(frame_idx=i, mask=None, bbox=(0, 0, 0, 0),
                                  score=0.0, elapsed_ms=1.0))

    def test_fps_khai_bao_15_thi_ghi_15_frame_moi_giay(self, tmp_path, monkeypatch):
        """P1 review: `_recorder_fps` từng KHÔNG được gán ⇒ luôn 30 ⇒ `--record-fps 15` cho file
        DÀI GẤP 2 LẦN thực."""
        hop = self._clock(monkeypatch)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "f15.mp4"), fps=15.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        for i in range(10):
            hop["t"] = i * 0.1
            self._ve(viz, i)
        n = viz._frames_written
        viz.close_recorder()
        assert 14 <= n <= 16, f"{n} frame — 0,9 s @15 fps phải là ~14, không phải ~27"

    def test_nhan_fps_thap_hon_nhip_ve_thi_khong_phinh_file(self, tmp_path, monkeypatch):
        """Chiều ngược lại (review P2): nhãn 10 fps mà vẽ 30 lần/s ⇒ phải ghi ~10 frame/s."""
        hop = self._clock(monkeypatch)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "f10.mp4"), fps=10.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        for i in range(30):
            hop["t"] = i / 30.0
            self._ve(viz, i)
        n = viz._frames_written
        viz.close_recorder()
        assert n <= 12, f"{n} frame — 1,0 s @10 fps không được vượt ~10"

    def test_dong_hoc_nhay_lui_khong_no(self, tmp_path, monkeypatch):
        hop = self._clock(monkeypatch, start=10.0)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "lui.mp4"), fps=30.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        for i in range(5):
            hop["t"] = 10.0 + i * 0.033
            self._ve(viz, i)
        truoc = viz._frames_written
        hop["t"] = 5.0                       # đồng hồ LÙI (NTP/test)
        self._ve(viz, 9)
        sau = viz._frames_written
        viz.close_recorder()
        assert sau - truoc <= 1, "đồng hồ lùi không được đẩy hàng loạt frame"
        assert truoc >= 3, "5 lần vẽ trong 0,13 s phải đã ghi được ≥3 frame"

    def test_mo_lai_recorder_khong_thua_frame_tu_file_truoc(self, tmp_path, monkeypatch):
        """P2 review: `_rec_t0` rò ⇒ file MỚI bắt đầu bằng hàng chục frame lặp."""
        hop = self._clock(monkeypatch)
        viz = Visualizer()
        assert viz.open_recorder(str(tmp_path / "a.mp4"), fps=30.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        for i in range(5):
            hop["t"] = i * 0.1
            self._ve(viz, i)
        viz.close_recorder()
        hop["t"] = 0.45                     # mở lại NGAY (< 1 frame sau)
        assert viz.open_recorder(str(tmp_path / "b.mp4"), fps=30.0,
                                 frame_size=(160, 120), pace_realtime=True) is True
        self._ve(viz, 99)
        n = viz._frames_written
        viz.close_recorder()
        assert n == 1, f"file mới có {n} frame ngay từ lần vẽ đầu — mốc thời gian bị rò"

    def test_o_net_dut_bien_va_o_1px_va_dai_0(self):
        import numpy as np
        from src.visualizer import ve_o_net_dut

        img = np.zeros((30, 40, 3), np.uint8)
        ve_o_net_dut(img, 0, 0, 39, 29)              # chạm đúng biên phải/dưới
        assert img.sum() > 0
        img2 = np.zeros((30, 40, 3), np.uint8)
        ve_o_net_dut(img2, 5, 5, 6, 6)               # ô 1×1
        ve_o_net_dut(img2, 5, 5, 6, 6, dai=0)        # dai=0 KHÔNG được ném
        img3 = np.zeros((30, 40, 3), np.uint8)
        ve_o_net_dut(img3, 5, 5, 10_000, 10_000)     # bbox hỏng: phải clamp, không treo
        assert img3.shape == (30, 40, 3)


class TestQuyDaoTheoThoiGian:
    """Plan 24-11 việc 5 — quỹ đạo phải dài theo THỜI GIAN, không theo SỐ ĐIỂM.

    Cùng deque 100 điểm mang nghĩa khác nhau theo tốc độ máy: **16 s** ở 6,3 bước/s nhưng **32 s** ở
    3,1 bước/s. Yêu cầu 5 của đề cương là "quỹ đạo theo thời gian thực" ⇒ đổi nghĩa theo máy là
    không bảo vệ được.
    """

    def test_cua_so_5_giay_cat_diem_cu(self, monkeypatch):
        hop = {"t": 100.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer(max_trajectory=100, trajectory_seconds=5.0)
        for i in range(40):                    # 40 bước, mỗi bước 0,16 s = 6,4 s
            hop["t"] = 100.0 + i * 0.16
            viz.consume(TrackingResult(frame_idx=i, mask=np.ones((10, 10), bool),
                                       bbox=(10 + i, 10, 20 + i, 20), score=1.0, elapsed_ms=100.0))
        # 5 s / 0,16 s ≈ 31 điểm, phải ÍT hơn 40 và nhiều hơn 20
        assert 20 <= len(viz.trajectory_points) <= 34, len(viz.trajectory_points)

    def test_cung_5_giay_nhung_nhip_khac_nhau_ra_cung_do_dai_thoi_gian(self, monkeypatch):
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        dem = {}
        for nhip in (0.16, 0.32):             # 6,3 bước/s và 3,1 bước/s
            viz = Visualizer(max_trajectory=200, trajectory_seconds=5.0)
            for i in range(40):
                hop["t"] = i * nhip
                viz.consume(TrackingResult(frame_idx=i, mask=np.ones((10, 10), bool),
                                           bbox=(10, 10, 20, 20), score=1.0, elapsed_ms=100.0))
            dem[nhip] = len(viz.trajectory_points)
        # cùng 5 giây ⇒ số điểm tỉ lệ nghịch với nhịp (≈31 và ≈16)
        assert dem[0.16] > dem[0.32], dem
        assert abs(dem[0.16] / dem[0.32] - 2.0) < 0.4, dem

    def test_mac_dinh_van_theo_so_diem(self, monkeypatch):
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer(max_trajectory=10)
        for i in range(50):
            hop["t"] = i * 0.01
            viz.consume(TrackingResult(frame_idx=i, mask=np.ones((10, 10), bool),
                                       bbox=(10, 10, 20, 20), score=1.0, elapsed_ms=100.0))
        assert len(viz.trajectory_points) == 10

    def test_reset_xoa_ca_moc_thoi_gian(self, monkeypatch):
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer(trajectory_seconds=5.0)
        viz.consume(TrackingResult(frame_idx=0, mask=np.ones((10, 10), bool),
                                   bbox=(10, 10, 20, 20), score=1.0, elapsed_ms=100.0))
        viz.reset()
        assert len(viz.trajectory_points) == 0 and len(viz._traj_ts) == 0


class TestBienP2_Review2411:
    """3 lỗi biên do review 24-11 chỉ ra (mỗi lỗi làm quỹ đạo "đổi nghĩa" mà không ai biết)."""

    def test_cua_so_thoi_gian_khong_bi_tran_so_diem_cat(self, monkeypatch):
        """`max_trajectory=100` từng âm thầm cắt cửa sổ 5 s xuống 3,33 s ở 30 bước/s."""
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer(max_trajectory=100, trajectory_seconds=5.0)
        for i in range(180):                  # 30 bước/s × 6 s
            hop["t"] = i / 30.0
            viz.consume(TrackingResult(frame_idx=i, mask=np.ones((10, 10), bool),
                                       bbox=(10, 10, 20, 20), score=1.0, elapsed_ms=33.0))
        assert len(viz.trajectory_points) >= 140, len(viz.trajectory_points)

    def test_cua_so_cuc_nho_khong_lam_rong_quy_dao(self, monkeypatch):
        hop = {"t": 0.0}
        monkeypatch.setattr("src.visualizer.time.monotonic", lambda: hop["t"])
        viz = Visualizer(trajectory_seconds=1e-6)
        for i in range(5):
            hop["t"] = 100.0 + i
            viz.consume(TrackingResult(frame_idx=i, mask=np.ones((10, 10), bool),
                                       bbox=(10, 10, 20, 20), score=1.0, elapsed_ms=1.0))
            assert len(viz.trajectory_points) >= 1


class TestChuaXacMinh:
    """24-11: trạng thái THỨ BA — vẫn VẼ nhưng KHÁC kiểu (`chua_xac_minh`).

    Vì sao: phiên `demoip_1124-125109` — cổng báo đúng ở f137 rồi hệ tự bám lại đúng vật ở t≈40 s,
    nhưng latch chỉ xoá được bằng `r`/`c`/reacquire (re-ID tắt) ⇒ 109/246 = 44,3 % phiên trắng.
    Không thể ẩn tiếp (mất buổi demo) và KHÔNG thể vẽ y như đã kiểm (ca 21-11 bám sang cửa/tường
    cùng tông, 65 frame) ⇒ vẽ viền nét đứt, không tô, không quỹ đạo.
    """

    # 11-12: chạy trên khung 640×480 như buổi demo (chip trạng thái có thể 2 dòng ⇒ ở fixture
    # 320×240 nó phủ lên vùng mask, và test sẽ đo "chip" chứ không đo "mask").
    BOX = (260, 300, 340, 380)

    def test_mask_chi_ve_vien_khong_to(self):
        viz = Visualizer()
        frame = _frame(480, 640)
        r = _result(frame_idx=0, bbox=self.BOX, mask_box=self.BOX, shape=(480, 640))
        img = viz.render(frame, r, chua_xac_minh=True)
        giua = img[330:360, 280:320]
        assert np.allclose(giua, frame[330:360, 280:320]), "mask bị TÔ như đã kiểm"
        vien = img[300:303, 260:340]
        assert (vien[:, 2] > 200).any(), "không vẽ viền mask ⇒ không thấy vùng đang bám"

    def test_mask_tin_cay_van_to_day(self):
        """Đối chứng: cùng kết quả, KHÔNG chua_xac_minh ⇒ phải tô (nếu không, test trên vô nghĩa)."""
        viz = Visualizer()
        frame = _frame(480, 640)
        r = _result(frame_idx=0, bbox=self.BOX, mask_box=self.BOX, shape=(480, 640))
        img = viz.render(frame, r)
        giua = img[330:360, 280:320]
        assert not np.allclose(giua, frame[330:360, 280:320]), "mask tin cậy phải được tô"

    def test_khong_ve_quy_dao_khi_chua_xac_minh(self):
        """03-12: mọi frame đều không có quỹ đạo (đã bỏ hẳn) — kể cả khi đang "chưa xác minh"."""
        viz = Visualizer()
        for i in range(4):
            viz.consume(_result(frame_idx=i, bbox=(200 + i * 40, 300, 280 + i * 40, 380),
                                mask_box=(200 + i * 40, 300, 280 + i * 40, 380),
                                shape=(480, 640)))
        frame = _frame(480, 640)
        r = _result(frame_idx=9, bbox=(380, 300, 460, 380), mask_box=(380, 300, 460, 380),
                    shape=(480, 640))
        img = viz.render(frame, r, chua_xac_minh=True)
        # Điểm "giữa" của đường nối cũ (tâm cũ → tâm mới) phải vẫn là nền.
        assert np.array_equal(img[340, 330], frame[340, 330]), "vẫn còn vệt quỹ đạo"

    def test_chua_xac_minh_doc_bang_HINH_khong_chu(self):
        """12-12: bỏ chữ (yêu cầu người dùng) nhưng KHÔNG được để người xem tưởng mask đã kiểm.

        Tín hiệu chuyển sang HÌNH: ô nét đứt màu HỔ PHÁCH thay vì ô xanh liền 4 góc. Test kiểm màu
        hổ phách ở viền ô — nếu ai xoá luôn ô nét đứt thì test này đỏ.
        """
        viz = Visualizer()
        frame = _frame(480, 640)
        img = viz.render(frame, _result(frame_idx=0, bbox=(260, 300, 340, 380),
                                       mask_box=(260, 300, 340, 380),
                                       shape=(480, 640)), chua_xac_minh=True)
        vien = img[300:303, 260:340]
        ho_phach = ((vien[:, :, 2] > 180) & (vien[:, :, 1] > 120) & (vien[:, :, 1] < 200)).any()
        assert ho_phach, "không thấy viền nét đứt HỔ PHÁCH ⇒ không phân biệt được với ô đã kiểm"
        # và KHÔNG chữ nào được vẽ
        da_ve = []
        viz2 = Visualizer()
        viz2._chu = lambda img, chu, pos, mau=None, size=None: da_ve.append(chu)
        viz2.render(frame, _result(frame_idx=0, bbox=(260, 300, 340, 380),
                                  mask_box=(260, 300, 340, 380), shape=(480, 640)),
                    chua_xac_minh=True)
        assert not any("XÁC MINH" in str(c) or "XAC MINH" in str(c) for c in da_ve), da_ve

    def test_nghi_thi_khong_in_chong_banner_mat_dau(self, monkeypatch):
        """24-11: phiên thật t≈47 s có 2 banner cùng lúc (NGHI + MẤT DẤU) — hai câu nói hai chuyện.

        REVIEW vòng 2 (P2): bản đầu đặt `consecutive_lost = 0` ⇒ banner KHÔNG BAO GIỜ được vẽ kể cả
        khi bỏ hẳn điều kiện `not switch_warning` ⇒ test vô nghĩa. Đúng ca bug phải là
        `consecutive_lost > 0` **VÀ** đang NGHI.
        """
        viz = Visualizer()
        viz.consecutive_lost = 3
        goi = []
        monkeypatch.setattr(viz, "_draw_lost_banner", lambda img, tu_tim: goi.append(tu_tim))
        viz.render(_frame(), _result(frame_idx=0, bbox=(100, 150, 140, 190),
                                     mask_box=(100, 150, 140, 190)), switch_warning=True)
        assert goi == [], "đang NGHI thì không vẽ banner MẤT DẤU"

    def test_mat_dau_that_KHONG_goi_banner_nua(self, monkeypatch):
        """12-12: mất dấu thật cũng không gọi banner — báo bằng chấm đỏ thay thế."""
        viz = Visualizer()
        viz.consecutive_lost = 3
        goi = []
        monkeypatch.setattr(viz, "_draw_lost_banner", lambda img, tu_tim: goi.append(tu_tim))
        viz.render(_frame(), _result(frame_idx=1, bbox=(0, 0, 0, 0), mask_box=None))
        assert goi == []


class TestGuardMaskKhacCo:
    """24-11 (review vòng 2, P3): mask khác kích thước frame KHÔNG được vẽ (vẽ là sai toạ độ).

    `cv2.findContours`/`drawContours` không ném khi mask nhỏ hơn frame ⇒ bỏ guard là vẽ lệch trong
    im lặng, nên phải có test bắt.
    """

    def test_mask_nho_hon_frame_khong_ve_gi(self, monkeypatch):
        viz = Visualizer()
        frame = np.zeros((200, 320, 3), np.uint8)
        mask = np.zeros((48, 64), bool)
        mask[10:30, 10:30] = True
        # ô bao đặt XA vùng mask (mask 48×64 nằm ở góc trên-trái): nếu vẽ mask lệch cỡ thì pixel
        # xuất hiện đúng ở (10..30, 10..30), còn ô nét đứt thì ở (200..240, 100..160)
        r = TrackingResult(frame_idx=0, mask=mask, bbox=(200, 100, 240, 160),
                           score=1.0, elapsed_ms=1.0)
        goi = []
        monkeypatch.setattr("cv2.drawContours", lambda *a, **k: goi.append(1))
        viz.render(frame, r, chua_xac_minh=True)
        # Chỉ assert ĐIỂM GỌI vẽ: HUD (chữ FPS/ô nét đứt) cũng vẽ lên ảnh nên so pixel ở vùng mask
        # nhỏ sẽ dính chữ HUD — đúng cái bẫy làm test cũ vô nghĩa.
        assert goi == [], "mask khác cỡ frame vẫn được vẽ ⇒ sai toạ độ trong im lặng"
        # đối chứng: mask ĐÚNG cỡ thì phải vẽ (nếu không, test trên vô nghĩa)
        dung_co = np.zeros((200, 320), bool)
        dung_co[150:190, 20:60] = True
        r2 = TrackingResult(frame_idx=0, mask=dung_co, bbox=(20, 150, 60, 190),
                            score=1.0, elapsed_ms=1.0)
        viz.render(frame, r2, chua_xac_minh=True)
        assert goi, "mask đúng cỡ mà không vẽ viền ⇒ test trên không chứng minh được gì"


class TestCongMat:
    """Cổng MẶT 28-11: vùng đang bám là khuôn mặt (ô chọn không phải mặt) ⇒ không vẽ mask/ô.

    Vì sao khoá bằng pixel: người dùng báo đúng ca này ("focus vật mà nó focus vào mặt tao") và
    phiên `demoip_1127-220109` cho thấy hệ vẽ mask LÊN MẶT suốt 83 bước. Test phải chứng minh
    KHÔNG còn lớp overlay nào ở vùng mask/ô, và banner nói đúng lý do.
    """

    def test_khong_to_mask_khong_ve_o(self):
        from src import hud_style

        frame = _frame(480, 640)
        # mask ở (100,150)-(140,190); ô ở (240,240)-(360,360): hai vùng tách rời, và vùng mask nằm
        # TRÊN dải chip đáy (h=480) nên phép so pixel không dính chip.
        ve_o = []
        that_o = hud_style.ve_o_vien_tron
        hud_style.ve_o_vien_tron = lambda *a, **k: (ve_o.append(a[1:5]), that_o(*a, **k))[1]
        try:
            img = Visualizer().update(frame, _result(bbox=(240, 240, 360, 360), shape=(480, 640)),
                                      bam_mat=True)
        finally:
            hud_style.ve_o_vien_tron = that_o
        assert np.array_equal(img[150:190, 100:140], frame[150:190, 100:140])   # không tô mask
        assert ve_o == [], "cổng MẶT mà vẫn vẽ ô bao"

    def test_bam_mat_KHONG_con_chip_chi_cham_do(self):
        """12-12: chip "vùng bám là KHUÔN MẶT" bị bỏ; còn lại CHẤM ĐỎ góc trên-trái."""
        frame = _frame()
        img = Visualizer().update(frame, _result(bbox=(200, 200, 220, 220)), bam_mat=True)
        assert np.array_equal(img[189:, 60:260], frame[189:, 60:260]), \
            "vẫn còn chip chữ ở đáy khung"
        # Chấm đỏ DÀNH RIÊNG cho "mất dấu": cổng MẶT ẩn mask vì lý do KHÁC (vùng này là mặt người),
        # nên không chấm — nếu chấm thì người xem đọc "mất dấu" trong khi hệ thấy rõ mặt.
        goc = img[4:28, 4:28]
        do = ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum()
        assert do == 0, f"cổng MẶT mà vẫn vẽ chấm đỏ (đếm {do} px)"

    def test_bam_mat_False_thi_ve_binh_thuong(self):
        frame = _frame()
        img = Visualizer().update(frame, _result(bbox=(200, 200, 220, 220)), bam_mat=False)
        assert not np.array_equal(img[150:190, 100:140], frame[150:190, 100:140])   # mask được tô


class TestCuaSoDoTreChiGhiMauDoDuoc:
    """`_latencies` chỉ nhận bước CÓ đo thời gian engine (`elapsed_ms > 0`) — 02-12.

    Bối cảnh: từ 02-12 các bước bị cổng NHẬN loại mang chi phí THẬT (`mask_thap` median 123–140 ms)
    nên chúng phải vào cửa sổ. Nhưng bước nghỉ dò lại (`nghi_goi_lai`) trả `elapsed_ms = 0.0` vì
    không chạy model — gộp số 0 đó vào `mean` thì `effective_fps = 1000/mean` **tăng vọt** đúng lúc
    hệ đang mất dấu (bẫy "0 ≠ đo được 0", AGENTS §6).
    """

    def _nghi(self, elapsed_ms=0.0):
        from src.reid import LostResult
        return LostResult(frame_idx=5, elapsed_ms=elapsed_ms)

    def test_buoc_nghi_0ms_khong_keo_tut_mean(self):
        viz = Visualizer()
        viz.consume(_result(elapsed_ms=100.0))
        viz.consume(self._nghi(0.0))            # bước nghỉ: KHÔNG chạy model
        assert viz.mean_latency_ms == 100.0
        assert viz.effective_fps == 10.0         # 1000/100, không phải 20 (bản cũ: 1000/50)

    def test_buoc_bi_loai_CO_chi_phi_van_vao_cua_so(self):
        viz = Visualizer()
        viz.consume(_result(elapsed_ms=100.0))
        viz.consume(self._nghi(130.0))           # `mask_thap`: chạy engine.start rồi vứt
        assert viz.mean_latency_ms == 115.0       # HUD tụt là ĐÚNG: máy đang bận dò lại
        assert viz.effective_fps == pytest.approx(1000.0 / 115.0)

    def test_toan_mau_0_thi_fps_0_khong_chia_cho_0(self):
        viz = Visualizer()
        for _ in range(5):
            viz.consume(self._nghi(0.0))
        assert viz.mean_latency_ms == 0.0
        assert viz.effective_fps == 0.0           # KHÔNG báo FPS vô cực


def test_raw_sidecar_warning_does_not_raise_on_closed_console(monkeypatch):
    def broken_pipe(*_args, **_kwargs):
        raise BrokenPipeError("closed stdout")

    monkeypatch.setattr("builtins.print", broken_pipe)
    from src.visualizer import _safe_warning

    _safe_warning("warning")


class TestHudKieuTrinhPhat:
    """11-12: HUD kiểu "trình phát video" — nay đã THU GỌN theo yêu cầu buổi tối.

    Sáng 11-12 (nguyên văn): *"tăng chữ xấu quá, tôi vẽ UI, mày làm lại giúp tôi"* + *"không cần các
    button đó đâu, tập trung làm ui cho đẹp"*.
    Tối 11-12 (nguyên văn): *"bỏ thanh trên đi, số chạy lag quá, với focus đối tượng là box thôi, bỏ
    text đối tượng ... gì đi"* ⇒ bỏ thanh thông số + bỏ chip tên/điểm trên ô.

    Khoá những gì người xem CÒN thấy:
    1. **không** thanh thông số (bật lại được bằng `show_thanh=True` — xem `TestThanhBatLai`);
    2. **không** chữ trên ô — chỉ còn box;
    3. ô đối tượng **XANH** khi bám bình thường (đỏ chỉ còn nghĩa "có chuyện");
    4. mặt nạ vẫn được tô (bằng chứng bám) — bỏ HUD không được bỏ mask.
    """

    def _render(self, frame, viz=None, **kw):
        viz = viz or Visualizer()
        return viz.render(frame, _result(frame_idx=0, bbox=(60, 120, 160, 200),
                                         mask_box=(60, 120, 160, 200)), **kw)

    def test_thanh_tren_co_nen_toi_ban_trong_suot(self):
        """Thanh KHÔNG vẽ mặc định (11-12 tối) ⇒ test này bật `show_thanh=True` để kiểm panel."""
        frame = np.full((240, 320, 3), 220, np.uint8)      # nền SÁNG: chữ trắng vô hình nếu không có panel
        img = self._render(frame, viz=Visualizer(show_thanh=True))
        thanh = img[8:40, 12:200]
        assert thanh.mean() < 160, "không có nền tối ⇒ chữ trắng chìm vào nền sáng"
        # bán trong suốt: nền sáng vẫn còn nhìn thấy dưới thanh (không tô đặc 24,24,26)
        assert thanh.mean() > 40, "panel tô ĐẶC ⇒ che mất hình khi vật đi vào vùng thanh"

    def test_thanh_tren_khong_che_het_khung(self):
        frame = np.full((480, 640, 3), 220, np.uint8)
        img = self._render(frame, viz=Visualizer(show_thanh=True))
        assert np.array_equal(img[240:430, :], frame[240:430, :]), "HUD chiếm cả khung"

    def test_o_doi_tuong_mau_xanh_khi_bam_binh_thuong(self):
        frame = _frame()
        img = self._render(frame)
        canh_tren = img[120, 70:150]
        # xanh lá: kênh G nổi trội so với R
        assert (canh_tren[:, 1] > 140).any(), "ô không màu xanh khi đang bám"
        assert canh_tren[:, 1].max() > canh_tren[:, 2].max(), "ô vẫn màu đỏ như bản cũ"

    def test_KHONG_con_chu_nao_tren_o_chi_box(self):
        """Yêu cầu 11-12 tối: *"focus đối tượng là box thôi, bỏ text đối tượng ... gì đi"*.

        Bản sáng có chip `Đối tượng #1 · 0.90` ở đỉnh ô (theo ảnh mẫu). Nay BỎ: chip đó làm ô trông
        như widget trang trí và đè lên vật khi vật ở nửa trên khung; bản thân box xanh đã nói "đây
        là thứ đang bám". Điểm mô hình vẫn vào CSV + `status.json`.
        """
        frame = _frame()
        viz = Visualizer()
        goi = []
        that = viz._chu
        viz._chu = lambda img, text, org, mau=None, size=None: (
            goi.append((str(text), org)), that(img, text, org, mau, size))[1]
        img = self._render(frame, viz=viz)
        nhan = [t for t, _ in goi if "Target" in t or "Đối tượng" in t]
        assert not nhan, f"vẫn còn chữ trên ô: {nhan}"
        # nhưng MASK vẫn phải được tô — bỏ HUD không được bỏ bằng chứng bám
        assert not np.array_equal(img[130:190, 70:150], frame[130:190, 70:150]), "mask phải được tô"

    def test_nhan_chua_xac_minh_KHONG_con_dan(self):
        """12-12: nhãn "CHUA XAC MINH" trên ô cũng bị bỏ (yêu cầu: *"bỏ các banner"*).

        Ngoại lệ 11-12 ("nhãn này không phải tên đối tượng") không còn giá trị: người dùng muốn
        KHÔNG có chữ nào trên ảnh. Trạng thái vẫn đọc được qua ô nét đứt HỔ PHÁCH.
        """
        frame = _frame()
        viz = Visualizer()
        goi = []
        that = viz._chu
        viz._chu = lambda img, text, org, mau=None, size=None: (
            goi.append(str(text)), that(img, text, org, mau, size))[1]
        self._render(frame, viz=viz, chua_xac_minh=True)
        assert not any("CHƯA XÁC MINH" in t or "CHUA XAC MINH" in t for t in goi), goi

    def test_diem_mo_hinh_khong_goi_la_do_tin_cay(self):
        """Score của SAM 2 là logits thô (âm được, thang không phải 0..1) ⇒ KHÔNG được gọi là xác suất.

        Đo 24-11: frame bám đúng có score trung vị 3,85 / p05 0,76, còn ô phủ mặt có score −0,54…−1,00
        ⇒ gọi nó là "độ tin cậy 0.96" (như ảnh mẫu) là bịa một đại lượng hệ không có.
        """
        viz = Visualizer()
        thanh = viz.thanh_tren(score=3.85, fps=8.4, ms=118.0)
        chu = " | ".join(str(o) for o in thanh)
        assert "Điểm mô hình" in chu
        assert "tin cậy" not in chu.lower()

    def test_o_canh_bao_van_do_va_net_dut(self):
        frame = _frame()
        img = self._render(frame, switch_warning=True)
        canh_tren = img[120, 70:150]
        do = (canh_tren[:, 2] > 140) & (canh_tren[:, 1] < 120)
        assert do.any(), "cảnh báo không còn màu đỏ"

    def test_khong_ve_nut_bam_gia(self):
        """Người dùng: *"không cần các button đó đâu"* ⇒ không được vẽ nút ⏸ ⏹ ⛶ trên ảnh.

        Kiểm bằng pixel ở dải dưới khung (thanh trình phát của ảnh mẫu) khi bám bình thường: KHÔNG có
        gì được vẽ. Đây là test chống "AI tự thêm tính năng người dùng đã từ chối".
        """
        frame = np.full((480, 640, 3), 90, np.uint8)
        img = Visualizer().render(frame, _result(frame_idx=0, bbox=(260, 120, 360, 300),
                                                 mask_box=(260, 120, 360, 300)))
        assert np.array_equal(img[420:, 60:580], frame[420:, 60:580]), \
            "có thanh nút dưới khung"


class TestThanhDuoiKhiCoChuyen:
    """Thanh dưới chỉ xuất hiện khi thực sự có việc để nói (mất dấu / đang tìm lại / chưa xác minh).

    Vì sao tách khỏi thanh trên: người xem cần phân biệt "thông số" (luôn đúng, không cần làm gì) với
    "hành động" (cần người quyết). Gộp một chỗ thì banner mất dấu bị đọc như một chỉ số nữa.
    """

    def test_binh_thuong_thi_khong_co_thanh_duoi(self):
        frame = np.full((480, 640, 3), 90, np.uint8)
        img = Visualizer().render(frame, _result(frame_idx=0, bbox=(260, 120, 360, 300),
                                                 mask_box=(260, 120, 360, 300)))
        assert np.array_equal(img[400:, 60:580], frame[400:, 60:580])

    def test_mat_dau_thi_CO_CHAM_o_goc_KHONG_chip(self):
        """12-12: mất dấu báo bằng CHẤM ĐỎ góc trên-trái — thanh dưới KHÔNG còn chữ nào."""
        viz = Visualizer()
        viz.consecutive_lost = 3
        frame = np.full((480, 640, 3), 90, np.uint8)
        img = viz.render(frame, _result(frame_idx=1, bbox=(0, 0, 0, 0), mask_box=None))
        assert np.array_equal(img[400:, 60:580], frame[400:, 60:580]), \
            "vẫn còn chip/banner ở thanh dưới (yêu cầu 12-12: bỏ hết banner)"
        goc = img[4:28, 4:28]
        do = ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum()
        assert do > 30, f"mất dấu mà không có chấm đỏ ở góc (đếm {do} px)"

    def test_reacquiring_KHONG_con_chu_trong_thanh_duoi(self):
        """12-12: bỏ luôn chip "ĐANG TÌM LẠI... (khớp 0.62 / cần 0.75)" — nó là banner chữ.

        Số `reid_score` KHÔNG mất: vẫn vào CSV + `status.json`; panel web đọc từ đó.
        """
        from src.visualizer import Visualizer as V

        viz = V()
        viz.reid_threshold = 0.75
        texts = []
        that = viz._chu
        viz._chu = lambda img, text, org, mau=None, size=None: (
            texts.append(str(text)), that(img, text, org, mau, size))[1]
        frame = np.full((480, 640, 3), 90, np.uint8)
        img = viz.render(frame, _result(frame_idx=0, bbox=(260, 120, 360, 300),
                                        mask_box=(260, 120, 360, 300)),
                         reid_state="reacquiring", reid_score=0.62)
        assert not any("khop" in t for t in texts), f"vẫn còn chip chữ: {texts}"
        assert img.shape == (480, 640, 3)


_BAM_NO_EVIDENCE_FRAMES = 2     # cùng ngưỡng `visualizer._BAM_NO_EVIDENCE_FRAMES`


class TestTrangThaiNghiKhongBaoGioImLang:
    """11-12 (review độc lập P1-2, ĐÃ ĐO BẰNG MÁY): "nghi" + mất mask ≥2 bước phải CÒN dấu hiệu.

    Bất biến AGENTS §6: `nghi` ⇒ ẩn mask nhưng **còn dấu hiệu** để người xem biết phải bấm gì.
    Trước bản sửa, ba nhánh chip/chữ đều loại trừ nhau:

        dang_mat_dau  = lost >= 2 or switch_warning      (True)
        dang_nghi     = switch_warning and lost <  2      (False)
        dang_chua_xac_minh = ... and not dang_mat_dau ...  (False)

    ⇒ `elif consecutive_lost > 0 and not switch_warning` cũng False ⇒ **không chip, không banner,
    không ô, không mask**: chỉ còn thanh thông số. Đo trên bản cũ:
    `render(lost=3, switch_warning=True)` cho `[]` chữ trạng thái. Đây là chuỗi BÌNH THƯỜNG của
    `--no-reid` (latch bật → vật rời khung) và latch chỉ tắt bằng `r`/`c` ⇒ màn hình trắng mà
    người xem không biết phải bấm gì.
    """

    @staticmethod
    def _chu_cua_render(consecutive_lost, switch_warning, mask=True):
        viz = Visualizer()
        viz.consecutive_lost = consecutive_lost
        texts = []
        that = viz._chu
        viz._chu = lambda img, text, org, mau=None, size=None: (
            texts.append(str(text)), that(img, text, org, mau, size))[1]
        m = (260, 120, 360, 300) if mask else None
        viz.render(np.full((480, 640, 3), 90, np.uint8),
                   _result(frame_idx=1, bbox=(260, 120, 360, 300), mask_box=m),
                   switch_warning=switch_warning)
        return texts

    @pytest.mark.parametrize("lost", [2, 5, 40])
    def test_nghi_van_con_DAU_HIEU_khong_im_lang(self, lost):
        """12-12: câu chữ bị bỏ (yêu cầu người dùng), nhưng BẤT BIẾN cũ vẫn phải giữ:

        "nghi" + mất mask ≥2 bước KHÔNG được im lặng hoàn toàn — trước đây là khoảng trống thật
        (đo: `render(lost=3, switch_warning=True)` cho `[]` chữ). Nay dấu hiệu là **chấm đỏ**; đổi
        TÍN HIỆU chứ không được đổi BẤT BIẾN "không im lặng".
        """
        viz = Visualizer()
        viz.consecutive_lost = lost
        frame = np.full((480, 640, 3), 90, np.uint8)
        img = viz.render(frame, _result(frame_idx=1, bbox=(260, 120, 360, 300), mask_box=None),
                         switch_warning=True)
        # ⚠ `lost < 2` ⇒ ô nét đứt đỏ. `lost >= 2` ⇒ KHÔNG còn ô (luật 11-12: mất dấu thật), nên
        # dấu hiệu phải là CHẤM ĐỎ — đây đúng là khoảng TRỐNG mà bản 11-12 vá bằng chữ
        # ("NGHI ĐỔI ĐỐI TƯỢNG · c: … r: …"); nay chữ bị bỏ nên phải vá bằng chấm.
        vien = img[120, 260:360]
        co_o_net_dut = (vien[:, 2] > 200).any() and (vien[:, 1] < 60).all()
        goc = img[4:28, 4:28]
        co_cham = ((goc[:, :, 2] > 200) & (goc[:, :, 1] < 90) & (goc[:, :, 0] < 90)).sum() > 30
        assert co_o_net_dut or co_cham, \
            f"lost={lost} + switch_warning: HUD im lặng hoàn toàn (không ô nét đứt, không chấm)"
        if lost >= _BAM_NO_EVIDENCE_FRAMES:
            assert co_cham, f"lost={lost}: không có ô nét đứt thì PHẢI có chấm đỏ"

    @pytest.mark.parametrize("lost", [0, 1])
    def test_nghi_chua_mat_mask_khong_them_chu(self, lost):
        """27-11 (có test khoá riêng): `nghi` mà mask CÒN ⇒ chỉ ô nét đứt, KHÔNG thêm chữ.

        Bản sửa 11-12 đừng nới sang ca này: `test_khong_con_chu_NGHI_tren_hud` da khoá quyết định
        "câu trần NGHI không nói người xem làm được gì".
        """
        texts = self._chu_cua_render(lost, switch_warning=True)
        assert not any("NGHI" in t for t in texts), texts

    def test_khong_con_banner_nao_du_dang_nghi(self):
        """12-12: bỏ hết banner ⇒ ca "nghi" cũng không còn câu "MẤT DẤU" nào (trước là luật 24-11)."""
        texts = self._chu_cua_render(5, switch_warning=True)
        assert not any("MẤT DẤU" in t for t in texts), texts

    def test_mat_dau_thuan_KHONG_con_chu(self):
        """12-12: mất dấu thuần (không nghi) cũng KHÔNG còn chữ — chỉ chấm đỏ."""
        texts = self._chu_cua_render(3, switch_warning=False)
        assert not any("MẤT DẤU" in t for t in texts), texts

    def test_binh_thuong_khong_co_cau_trang_thai(self):
        texts = self._chu_cua_render(0, switch_warning=False)
        assert not any("MẤT DẤU" in t or "NGHI ĐỔI" in t for t in texts), texts


class TestOVosLayTuKetQua:
    """11-12 (review độc lập P2-2): ô "VOS" của thanh thông số phải có ĐƯỜNG NỐI thật.

    ⚠ Thanh mặc định TẮT từ 11-12 tối (yêu cầu người dùng) ⇒ mọi test ở đây dùng
    `Visualizer(show_thanh=True)`: chúng kiểm NỘI DUNG thanh, không kiểm việc thanh có hiện hay không.
    

    Trước bản sửa: `render` đọc `getattr(self, "vos_fps", None)` / `getattr(self, "lk_pct", None)`
    mà **không chỗ nào trong repo gán** hai thuộc tính đó (`grep 'vos_fps'` chỉ ra
    `live_tracking._stats.vos_fps` — của đường WEB) ⇒ hai ô không bao giờ hiện = đúng lớp "cờ chết"
    AGENTS §6 đã ghi 2 lần (`show_trajectory` 03-12, `min_obj_score_draw` 04-12).

    Nay tính `1000/result.elapsed_ms` — `TrackingResult` KHÔNG có trường `vos_ms`, nên đọc tên đó
    sẽ luôn ra 0 và ô VOS lại thành cờ chết trên đường demo (đo: ô không hiện trên bản ghi thật
    14:46). KHÔNG in "0.0 /s" khi chưa đo (bẫy 0/None).
    """

    def test_o_vos_hien_khi_ket_qua_co_vos_ms(self):
        r = _result(elapsed_ms=125.0)          # 1000/125 = 8.0 lần/giây
        texts = []
        viz = Visualizer(show_thanh=True)
        that = viz._chu
        viz._chu = lambda img, text, org, mau=None, size=None: (
            texts.append(str(text)), that(img, text, org, mau, size))[1]
        viz.render(np.full((480, 640, 3), 90, np.uint8), r)
        assert any(t == "VOS" for t in texts), f"ô VOS không hiện — thanh chỉ có {texts}"
        assert any("8.0 /s" in t for t in texts), texts

    def test_khong_co_vos_ms_thi_bo_o_khong_in_0(self):
        texts = []
        viz = Visualizer(show_thanh=True)
        that = viz._chu
        viz._chu = lambda img, text, org, mau=None, size=None: (
            texts.append(str(text)), that(img, text, org, mau, size))[1]
        viz.render(np.full((480, 640, 3), 90, np.uint8), _result(elapsed_ms=0.0))
        assert not any(t == "VOS" for t in texts), f"chưa đo mà vẫn hiện ô VOS: {texts}"
        assert not any("/s" in t for t in texts), texts

    def test_thanh_tren_khong_in_so_0_gia_cho_o_phu(self):
        viz = Visualizer()
        o = viz.thanh_tren(score=3.85, fps=0.0, ms=0.0, cam_bay=0.0, ti_le_cham=0.0)
        nhan = [x[0] for x in o]
        assert "VOS" not in nhan and "LK" not in nhan, o
        gia_tri = {x[0]: x[1] for x in o}
        assert gia_tri["FPS"] == "—", "FPS chưa đo phải là '—', không phải 0.0"
        assert gia_tri["Độ trễ"] == "—", "độ trễ chưa đo phải là '—'"
        assert gia_tri["Điểm mô hình"] == "3.85", "score = logits thô, in đúng số model cho"


class TestVienMaskCungMauVoiOChuaXacMinh:
    """11-12 (review độc lập P2-4): cùng trạng thái ⇒ cùng màu.

    "Chưa xác minh" là **hổ phách** (`hud_style.MAU_XAC_NHAN`) — ô nét đứt và chip đã dùng màu đó,
    nhưng `_ve_vien_mask` lại vẽ viền bằng `_COLOR_NGHI` = ĐỎ ⇒ một frame mang hai màu cho một
    trạng thái, và người xem đọc "viền đỏ" thành cảnh báo nặng hơn chính cái ô.
    """

    def test_vien_mask_ho_phach_khong_phai_do(self):
        from src import hud_style

        viz = Visualizer()
        frame = np.full((240, 320, 3), 40, np.uint8)
        viz.render(frame, _result(frame_idx=0, bbox=(100, 100, 200, 200),
                                  mask_box=(120, 120, 180, 180)), chua_xac_minh=True)
        # đọc màu trên chính đường viền contour: màu "được phép" phải gần MAU_XAC_NHAN
        mau_hop_le = np.array(hud_style.MAU_XAC_NHAN, dtype=int)
        mau_do = np.array(hud_style.MAU_CANH_BAO, dtype=int)
        # quét cả khung, tìm pixel "hổ phách" vs "đỏ thuần"
        h, w, _ = frame.shape
        vung = np.full((h, w, 3), 40, np.uint8)
        viz._ve_vien_mask(vung, _result(mask_box=(120, 120, 180, 180)) .mask)
        da_ve = vung.reshape(-1, 3).astype(int)
        da_ve = da_ve[np.abs(da_ve - 40).sum(axis=1) > 5]
        assert len(da_ve) > 0, "không vẽ được viền mask nào"
        gan_hop_le = np.abs(da_ve - mau_hop_le).sum(axis=1)
        gan_do = np.abs(da_ve - mau_do).sum(axis=1)
        assert gan_hop_le.min() <= gan_do.min(), (
            "viền mask 'chưa xác minh' phải dùng MÀU HỔ PHÁCH như ô/chip, không phải màu ĐỎ của "
            f"cảnh báo (khoảng cách {gan_hop_le.min()} vs {gan_do.min()})")


class TestChiPhiVeThanhVaCacheFont:
    """11-12 tối: vì sao thanh thông số bị BỎ mặc định, khoá bằng đo chứ không bằng cảm tính.

    Người dùng: *"bỏ thanh trên đi, số chạy lag quá"*. Đo trên máy này (font 24, khung 640×480,
    `render` đầy đủ, 40 lần chạy sau khi warm):

        trước khi cache font : render 6,91 ms · **riêng thanh 6,14 ms = 89 %**
        sau khi cache font    : render 2,90 ms · riêng thanh ~0,94 ms
        tắt thanh (mặc định)  : render 1,96 ms

    Gốc của chi phí: `ImageFont.truetype()` mở font từ ĐĨA mỗi lần gọi (**0,52 ms**) và thanh gọi
    `_do_rong_chu` **40 lần/frame**. `_glyph_bgr` đã cache glyph; phần ĐO chữ thì chưa — đúng kiểu
    rò "tính lại thứ bất biến mỗi frame".
    """

    def test_do_rong_chu_duoc_cache(self):
        """Gọi 200 lần cùng (text, size) phải nhanh hơn hẳn 200 lần nạp font từ đĩa."""
        import time

        from src.visualizer import Visualizer

        viz = Visualizer(font_size=24)
        if viz._font_path is None:
            pytest.skip("máy không có font TTF")
        viz._do_rong_chu("Điểm mô hình", 24)          # warm
        t = time.perf_counter()
        for _ in range(200):
            viz._do_rong_chu("Điểm mô hình", 24)
        nong = (time.perf_counter() - t) / 200 * 1000

        from PIL import ImageFont

        t = time.perf_counter()
        for _ in range(200):
            ImageFont.truetype(viz._font_path, 24).getbbox("Điểm mô hình")
        nguoi = (time.perf_counter() - t) / 200 * 1000
        assert nong < nguoi / 3, (
            f"`_do_rong_chu` không cache: {nong:.4f} ms/lần so với nạp font {nguoi:.4f} ms/lần")

    def test_thanh_ton_kem_hon_khi_bat(self):
        """Bật thanh phải ĐO ĐƯỢC là tốn thêm — nếu không, con số 89 % ở trên là bịa."""
        import time

        import numpy as np

        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        mask = np.zeros((480, 640), bool)
        mask[150:350, 200:400] = True
        r = TrackingResult(frame_idx=1, mask=mask, bbox=(200, 150, 400, 350),
                           score=1.09, elapsed_ms=110.0)

        def _do(show_thanh):
            viz = Visualizer(font_size=24, show_thanh=show_thanh)
            for _ in range(8):
                viz.render(frame.copy(), r)
            n = 40
            t = time.perf_counter()
            for _ in range(n):
                viz.render(frame.copy(), r)
            return (time.perf_counter() - t) / n * 1000

        co = _do(True)
        khong = _do(False)
        assert co > khong, f"bật thanh không tốn thêm gì ({co:.2f} vs {khong:.2f} ms) — đo lại"


class TestPhaNhipKhongHuuHan:
    """12-12 (review độc lập P2-1): một `elapsed_ms = inf` làm `_pha_nhip` thành NaN VĨNH VIỄN.

    `inf > 0` là True ⇒ bản cũ nhận; `inf / 1200 % 1.0 = nan`, và `nan % 1` vẫn `nan` ⇒ mọi frame
    sau đều ném ở `ve_nhip_bam`. Đo được: bản TRƯỚC thay đổi này cũng ném y hệt ở lớp vẽ, nên đây
    là lỗ hổng cũ — nay vá ở CẢ hai tầng (gốc `_pha_nhip` + `ve_nhip_bam`).
    """

    def test_elapsed_inf_khong_lam_pha_thanh_nan(self):
        import math

        from src.tracker_engine import TrackingResult
        from src.visualizer import Visualizer

        viz = Visualizer()
        r = TrackingResult(frame_idx=0, mask=np.zeros((40, 60), bool), bbox=(0, 0, 0, 0),
                           score=1.0, elapsed_ms=float("inf"))
        viz.consume(r)
        assert math.isfinite(viz._pha_nhip), f"pha thành {viz._pha_nhip} ⇒ phiên sẽ chết"
        assert not viz._latencies, "elapsed = inf không được vào cửa sổ độ trễ"

        # và render() sau đó KHÔNG được ném
        img = viz.render(np.zeros((240, 320, 3), np.uint8),
                         TrackingResult(frame_idx=1, mask=np.zeros((240, 320), bool),
                                        bbox=(40, 40, 200, 200), score=1.0, elapsed_ms=1.0))
        assert img.shape == (240, 320, 3)


def test_panel_warning_only_draws_dashed_with_fresh_evidence():
    viz = Visualizer()
    lost = _result(mask_box=None, score=-1)
    for _ in range(3):
        viz.consume(lost)
    found = _result(bbox=(100, 150, 140, 190), score=-1)
    viz.render(_frame(), found, switch_warning=True, panel_warning=True)
    assert viz.o_da_ve and viz.dang_nghi and viz.consecutive_lost == 3
    for result, flags in [(lost, {}), (found, {"bam_mat": True}), (found, {"reid_vetoed": True})]:
        viz.render(_frame(), result, switch_warning=True, panel_warning=True, **flags)
        assert not viz.o_da_ve
    viz.render(_frame(), found, switch_warning=True)
    assert not viz.o_da_ve
