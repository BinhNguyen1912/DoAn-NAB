"""Test trace ghép ảnh→kết quả→lần vẽ (`src/box_trace.py`) và scorer bám sát.

Vì sao có (plan 05-12, `docs/plan/05-12-2026-demoip-box-bam-sat-vat.md`): mọi tuyên bố "ô bám sát
hơn" trên đường `--smooth` phải chứng minh được bằng số của CHÍNH khung hình người xem thấy.
Ba lỗi mà bộ test này khoá lại, đều đã bị review độc lập bắt ở mức tài liệu:

1. **Ẩn ô xấu làm median đẹp lên** — fixture `ẩn 2/100 ô lỗi 0,1` phải ra `inconclusive`, không
   phải "cải thiện".
2. **`0` giả khi chưa đo** — `u_live`/`None` và `frame_pair_gap_am` phải phân biệt với 0 thật.
3. **Trace không được đổi hành vi** — bật `--box-trace` phải KHÔNG đổi kết quả track, và tắt thì
   `summary.box_trace is None` (không phải `0`).

Input  : fixture tổng hợp, không model, không GUI (CODING_STANDARDS.md: UI/logic phải test headless).
Output : assert trên file JSONL do `BoxTrace` ghi + dict scorer trả về.
Lưu ý  : không gọi `cv2.namedWindow` (SIGABRT khi không có display); dùng file video tạm.
"""
import json

import numpy as np
import pytest

from src.box_trace import BoxTrace, ms


class TestBoxTrace:
    def test_tat_thi_none_va_khong_tao_file(self, tmp_path):
        # `mo(None)` là đường nơi gọi dùng: trả `None` để khỏi phải rẽ nhánh ở mọi chỗ ghi.
        assert BoxTrace.mo(None) is None
        assert BoxTrace.mo("") is None
        # `BoxTrace(path=None)` cũng là trạng thái TẮT, và không được tạo file.
        p = tmp_path / "khong.jsonl"
        trace = BoxTrace(None)
        assert trace.bat is False
        trace.publish(vos_seq=1)
        trace.close()
        assert not p.exists()
        assert trace.summary() == {"bat": False}

    def test_ghi_dung_schema_publish_va_render(self, tmp_path):
        p = tmp_path / "trace.jsonl"
        trace = BoxTrace(p)
        trace.publish(vos_seq=1, input_seq=7, bbox=[0, 0, 10, 10], bam_mat=False)
        trace.render(vos_seq=1, input_seq=8, drawn=True, bbox_draw=[0, 0, 10, 10])
        trace.render(vos_seq=1, input_seq=9, drawn=False, bbox_draw=None)
        trace.close()
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        assert [r["loai"] for r in rows] == ["publish", "render", "render"]
        assert rows[1]["drawn"] is True and rows[1]["bbox_draw"] == [0, 0, 10, 10]
        # drawn=False vẫn được GHI (mẫu số không được rơi) nhưng không đeo bbox
        assert rows[2]["drawn"] is False and rows[2]["bbox_draw"] is None
        assert trace.summary()["so_render"] == 2
        assert trace.summary()["so_render_co_o"] == 1

    def test_loi_ghi_khong_giet_phien(self, tmp_path, monkeypatch):
        trace = BoxTrace(tmp_path / "t.jsonl")
        trace.publish(vos_seq=1)

        def no(*_a, **_k):
            raise OSError("đĩa đầy")

        monkeypatch.setattr(trace._fh, "write", no)
        trace.publish(vos_seq=2)          # KHÔNG được ném
        assert trace.summary()["loi_ghi"] is True
        trace.close()

    def test_ms_none_la_chua_do_khong_phai_0(self):
        assert ms(None) is None
        assert ms(0) == 0.0
        assert ms(1_500_000) == 1.5


# --------------------------------------------------------------------------- scorer


def _row(**kw):
    base = {"loai": "render", "drawn": True}
    base.update(kw)
    return base


class TestScorerChongSoDepGia:
    def _cham(self, renders, pub, gt):
        from scripts.measure_box_alignment import cham

        return cham(renders, pub, gt)

    def test_an_o_xau_KHONG_duoc_tinh_la_bam_sat_hon(self):
        """Ẩn ô xấu KHÔNG được biến thành "bám sát hơn" (P1 audit plan 05-12).

        Fixture: 49 ô lỗi 0 + 51 ô lỗi 0,1; nhánh B ẩn 20 ô lỗi 0,1 (đủ để mọi kiểu median/mean
        của riêng tập "có ô" đẹp lên rõ rệt). Điều phải giữ: lỗi all-visible KHÔNG tốt lên, phép so
        cặp chỉ chạy trên slot chung và không được `pass`.
        """
        a_rows, b_rows, gt = [], [], {}
        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        for i in range(100):
            gt[i] = [0.0, 0.0, 100.0, 100.0]
            d = 0.0 if i < 49 else 0.1 * cheo
            body = [0.0 + d, 0.0, 100.0 + d, 100.0]   # ô = GT dịch ĐÚNG `d` px theo trục x
            a_rows.append(_row(vos_seq=i, input_seq=i, drawn=True, bbox_draw=body))
            an = 49 <= i < 69                     # ẩn 20 ô lỗi 0,1
            b_rows.append(_row(vos_seq=i, input_seq=i, drawn=not an,
                               bbox_draw=None if an else body))
        a = self._cham(a_rows, {}, gt)
        b = self._cham(b_rows, {}, gt)
        from scripts.measure_box_alignment import so_cap

        # Trung bình lỗi CHỈ trên frame có ô của B đẹp hơn hẳn — đây là con số "đẹp giả".
        assert b["center_error_p50"] <= a["center_error_p50"]
        # Nhưng lỗi all-visible (20 ô bị phạt 1.0) KHÔNG được tốt lên.
        assert b["alignment_loss_all_visible"] > a["alignment_loss_all_visible"]
        cap = so_cap(a, b)
        assert cap["slot_chung_n"] == 80          # chỉ slot có ô ở CẢ HAI nhánh
        assert cap["ket_luan"] != "pass"          # không được tuyên bố cải thiện

    def test_gap_am_khong_bi_clamp_va_dem_rieng(self):
        renders = [
            _row(vos_seq=1, input_seq=5, input_ts_ns=1_000_000_000, render_ns=1_010_000_000),
            # ảnh đang vẽ CŨ hơn ảnh model đã ăn ⇒ mapping sai; phải đếm là gap ÂM, không clamp 0
            _row(vos_seq=2, input_seq=6, input_ts_ns=1_990_000_000, render_ns=2_010_000_000),
        ]
        pub = {1: {"vos_seq": 1, "input_ts_ns": 900_000_000, "publish_ns": 950_000_000,
                   "bbox": [0, 0, 10, 10]},
               2: {"vos_seq": 2, "input_ts_ns": 2_000_000_000, "publish_ns": 2_005_000_000,
                   "bbox": [0, 0, 10, 10]}}
        gt = {5: [0, 0, 10, 10], 6: [0, 0, 10, 10]}
        out = self._cham(renders, pub, gt)
        assert out["frame_pair_gap_am_n"] == 1
        assert out["frame_pair_gap_am_min"] == pytest.approx(-10.0)

    def test_khong_co_gt_khop_thi_cham_khong_duoc(self):
        out = self._cham([_row(vos_seq=1, input_seq=1, bbox_draw=[0, 0, 5, 5])], {}, {})
        assert out["center_error_p50_n"] == 0
        assert out["slot_thieu_gt"] == 1

    def test_vat_vang_ma_ve_o_thi_dem_false_overlay(self):
        renders = [_row(vos_seq=i, input_seq=i, bbox_draw=[0, 0, 5, 5]) for i in range(3)]
        gt = {0: "absent", 1: "absent", 2: "absent"}
        out = self._cham(renders, {}, gt)
        assert out["false_overlay_n"] == 3
        assert out["false_overlay_streak_max"] == 3
        assert out["slot_gt_absent"] == 3


class TestScorerMargin:
    def test_margin_tinh_tren_nguong_tuong_doi_khong_chi_delta(self):
        """Cùng Δ = −0,04 nhưng baseline khác nhau ⇒ margin 30% đổi dấu (plan 05-12)."""
        from scripts.measure_box_alignment import so_cap

        # GT1: baseline 0,10 → 0,06 (Δ −0,04, margin −0,01)
        gt1 = {i: [0.0, 0.0, 100.0, 100.0] for i in range(10)}
        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        a_rows, b_rows = [], []
        for i in range(10):
            d_a, d_b = 0.10 * cheo, 0.06 * cheo
            a_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_a, 0, 100 + d_a, 100]))
            b_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_b, 0, 100 + d_b, 100]))
        from scripts.measure_box_alignment import cham

        cap = so_cap(cham(a_rows, {}, gt1), cham(b_rows, {}, gt1))
        assert cap["p50_margin_30"] == pytest.approx(-0.01, abs=5e-3)
        assert cap["ket_luan"] == "pass"

    def test_baseline_lon_hon_thi_cung_delta_bi_inconclusive(self):
        from scripts.measure_box_alignment import cham, so_cap

        cheo = (100 ** 2 + 100 ** 2) ** 0.5
        gt2 = {i: [0.0, 0.0, 100.0, 100.0] for i in range(10)}
        a_rows, b_rows = [], []
        for i in range(10):
            d_a, d_b = 0.14 * cheo, 0.10 * cheo     # Δ = −0,04 như trên nhưng B lớn hơn
            a_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_a, 0, 100 + d_a, 100]))
            b_rows.append(_row(vos_seq=i, input_seq=i, bbox_draw=[d_b, 0, 100 + d_b, 100]))
        cap = so_cap(cham(a_rows, {}, gt2), cham(b_rows, {}, gt2))
        assert round(cap["p50_delta"], 3) == -0.04
        assert cap["p50_margin_30"] > 0
        assert cap["ket_luan"] == "fail"   # điểm estimate nằm trên ngưỡng ⇒ KHÔNG claim −30 %


class TestTraceKhongDoiHanhVi:
    def test_bat_trace_khong_doi_ket_qua_va_trace_co_dong(self, tmp_path, write_video):
        from src.live_pipeline import QUIT_KEYS
        from src.prompt_selector import PromptSelector
        from src.smooth_display import run_smooth_display
        from src.synthetic_video import generate_tracking_sequence
        from src.tracker_engine import TrackingResult

        class Eng:
            def __init__(self):
                self.calls = 0

            def start(self, frame, bbox):
                self.calls += 1
                return self._res()

            def process(self, frame):
                self.calls += 1
                return self._res()

            def reset(self):
                pass

            def _res(self):
                mask = np.zeros((120, 200), bool)
                mask[20:60, 20:60] = True
                return TrackingResult(frame_idx=0, mask=mask, bbox=(20, 20, 60, 60),
                                      score=1.0, elapsed_ms=20.0)

        fx = generate_tracking_sequence(num_frames=12, frame_size=(120, 200),
                                        square_size=40, start=(20, 20))
        path = write_video(tmp_path / "seq.avi", fx.frames, fps=30)

        def chay(trace_path):
            state = {"d": 0}

            def display(img, mode):
                state["d"] += 1
                return list(QUIT_KEYS)[0] if state["d"] >= 10 else -1

            return run_smooth_display(source=str(path), engine=Eng(),
                                      selector=PromptSelector(frame_shape=(120, 200, 3)),
                                      display=display, preselect_bbox=(20, 20, 60, 60),
                                      trace_path=trace_path)

        khong = chay(None)
        assert khong.box_trace is None          # tắt ⇒ None, KHÔNG phải "0 dòng"
        co = chay(str(tmp_path / "trace.jsonl"))
        assert co.box_trace and co.box_trace["bat"] is True
        assert co.box_trace["so_render"] >= 5
        assert co.box_trace["so_publish"] >= 1
        # cùng nguồn + cùng engine giả ⇒ số lần suy luận không được đổi vì bật trace
        assert co.processed == khong.processed


class TestPacedVideoSource:
    def test_phat_dung_nhip_va_khong_mat_frame(self, tmp_path):
        """Nguồn paced phải CHẬM theo đồng hồ thực (đây là thứ làm A/B hiển thị có nghĩa)."""
        import time

        import cv2

        from scripts.replay_paced import PacedVideoSource

        path = tmp_path / "v.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 20, (64, 48))
        for i in range(10):
            writer.write(np.full((48, 64, 3), i * 8 % 255, np.uint8))
        writer.release()

        src = PacedVideoSource(str(path)).open()
        t0 = time.monotonic()
        frames = []
        while True:
            frame = src.read()
            if frame is None:
                break
            frames.append(frame)
        dt = time.monotonic() - t0
        src.close()
        assert len(frames) == 10            # không mất frame nào
        assert dt >= 0.35                   # 10 frame @20 fps = 0,5 s; cho phép máy nhanh
        assert frames[0] is not None and frames[-1] is not None


class TestCoTraceDiDuongCauHinh:
    """Cờ CLI phải ĐI ĐƯỢC vào config — bài học "cờ chết" đã gặp 2 lần (03-12, 04-12).

    Test này khoá đúng lỗi đó cho `--box-trace`: parser nhận cờ là chưa đủ, `_cfg_tu_cli` phải
    có khoá, và `run_info` phải echo giá trị HIỆU LỰC.
    """

    def test_box_trace_vao_cfg_va_run_info(self, tmp_path):
        from tools import run_live

        ap = run_live.build_parser()
        args = ap.parse_args(["--box-trace", str(tmp_path / "t.jsonl")])
        cfg = run_live._cfg_tu_cli(args)
        assert cfg.get("box_trace") == str(tmp_path / "t.jsonl")

    def test_tat_thi_echo_none_khong_phai_false(self):
        from tools import run_live

        args = run_live.build_parser().parse_args([])
        cfg = run_live._cfg_tu_cli(args)
        # Không truyền ⇒ None (chưa nói gì), KHÔNG phải False — ba trạng thái như `reid_enabled`.
        assert cfg.get("box_trace") is None

    def test_va_trace_in_lenh_co_paced_va_tep_trace(self, tmp_path):
        import cv2

        from scripts.va_trace import lenh_ab

        path = tmp_path / "v.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 25, (64, 48))
        for _ in range(5):
            writer.write(np.zeros((48, 64, 3), np.uint8))
        writer.release()

        dong = lenh_ab(str(path), "1,2,3,4")
        assert len(dong) == 2
        # nguồn file thuần bị bỏ qua ⇒ phải đi qua replay_paced, và phải đổi tau giữa hai nhánh
        assert all("scripts/replay_paced.py" in d for d in dong)
        assert "--box-smooth-tau-ms 60" in dong[0] and "--box-smooth-tau-ms 0" in dong[1]
        assert all("--box-trace" in d for d in dong)
