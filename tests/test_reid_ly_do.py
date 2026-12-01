"""Test 02-12-2026: cột `ly_do` — cổng NÀO đã chặn ứng viên cuối cùng ở một frame tìm lại.

Vì sao phải có cột này: sáu cột ĐẾM (`cand_sinh_n`, `cand_n`, `cand_ncc_loai`, `vetoed`,
`cos_truoc_cong`, `register`) chỉ nói "bao nhiêu ứng viên bị loại", **không** nói cổng nào giết ứng
viên CUỐI CÙNG ⇒ câu "FP/FN sinh ở cosine, NCC hay hình học" không trả lời được trên artifact, và
"vật ở trong khung mà hệ không nhận lại" (recall) cũng không có số để soi.

Spec testing decisions: hàm `ly_do_khong_nhan` là hàm THUẦN ⇒ test không cần model, chạy trong làn
nhanh. Bốn giá trị đầu TRÙNG TÊN với lý do của `quyet_dinh_nhan_lai` là cố ý (một cột đọc được cả
hai đường), nên test khoá luôn sự trùng tên đó.

Ba bẫy đã đo phải khoá:
1. `cand_sinh_n > 0` mà `cand_n = 0` có HAI nghĩa (bán kính bỏ hết vs cổng NCC bỏ hết) — đúng P1
   review 23-11 (f113/f114 của `binh1`: `cand_sinh_n = 14`).
2. "Qua mọi cổng nhưng chưa đủ `reacquire_confirm` frame" KHÔNG phải "bị loại" — trạng thái thứ ba.
3. Không cổng nào đếm được ⇒ trả `None` (chưa giải thích được), KHÔNG bịa lý do.
"""
from __future__ import annotations

import csv

import numpy as np
import pytest

from src.metrics_logger import CSV_HEADER, FrameRecord, MetricsLogger
from src.reid import (LY_DO_BAN_KINH, LY_DO_BO_SINH_RONG, LY_DO_CHO_XAC_NHAN, LY_DO_DIEM_THAP,
                      LY_DO_HINH_HOC, LY_DO_MASK_THAP, LY_DO_NCC, LY_DO_NHAN, LY_DO_TRUNG_MAT,
                      LY_DO_XAC_MINH_TRUOT, ReIdSession, Step, ly_do_khong_nhan, quyet_dinh_nhan_lai)


class TestLyDoKhongNhan:
    """Hàm THUẦN: mỗi nhánh + thứ tự ưu tiên (cổng SÂU NHẤT thắng)."""

    def test_bo_sinh_rong(self):
        assert ly_do_khong_nhan(cand_sinh_n=0, sau_ban_kinh=0) == LY_DO_BO_SINH_RONG

    def test_ban_kinh_bo_het(self):
        """Có ô nhưng `_filter_by_radius` bỏ hết — ca 23-11 f113/f114 (`cand_sinh_n = 14`,
        `cand_n = 0`): đọc thành "bộ sinh rỗng" là sai, đọc thành "NCC loại" cũng sai."""
        assert ly_do_khong_nhan(cand_sinh_n=14, sau_ban_kinh=0) == LY_DO_BAN_KINH

    def test_ncc(self):
        assert ly_do_khong_nhan(cand_sinh_n=20, sau_ban_kinh=20, ncc_loai=20) == LY_DO_NCC

    def test_diem_thap_sau_hon_ncc(self):
        """Ứng viên bị loại ở CẢ hai cổng ⇒ lý do là cổng SÂU hơn (cosine), không phải NCC.

        Thứ tự trong `_match_object` là NCC → veto → cosine → hình học, nên cổng sâu hơn là bằng
        chứng CUỐI CÙNG đã chặn vật — đúng đại lượng cần đọc khi chẩn FN.
        """
        assert ly_do_khong_nhan(cand_sinh_n=20, sau_ban_kinh=20, ncc_loai=5,
                                diem_thap=3) == LY_DO_DIEM_THAP

    def test_hinh_hoc_sau_cung(self):
        assert ly_do_khong_nhan(cand_sinh_n=20, sau_ban_kinh=20, ncc_loai=5, diem_thap=3,
                                hinh_hoc=2) == LY_DO_HINH_HOC

    def test_trung_mat_sau_hon_ncc(self):
        assert ly_do_khong_nhan(cand_sinh_n=20, sau_ban_kinh=20, ncc_loai=4,
                                trung_mat=2) == LY_DO_TRUNG_MAT

    def test_qua_cong_la_cho_xac_nhan_khong_phai_bi_loai(self):
        """Trạng thái THỨ BA: qua mọi cổng mà chưa đủ `reacquire_confirm` frame cùng chỗ.

        Đọc nó thành "cổng chặn" là biến một FN của XÁC NHẬN thành phán quyết sai của cổng.
        """
        assert ly_do_khong_nhan(cand_sinh_n=20, sau_ban_kinh=20, ncc_loai=4, qua_cong=1) \
            == LY_DO_CHO_XAC_NHAN

    def test_chua_giai_thich_duoc_thi_tra_none(self):
        """Có ô, không cổng nào đếm được ⇒ KHÔNG bịa lý do (`None` = chưa giải thích được)."""
        assert ly_do_khong_nhan(cand_sinh_n=5, sau_ban_kinh=5) is None

    def test_trung_mat_thua_diem_thap(self):
        """`trung_mat` (veto mặt) chạy TRƯỚC cosine ở `_match_object` ⇒ cổng cos sâu hơn thắng.

        Thiếu ca này thì đảo `trung_mat` ↔ `diem_thap` KHÔNG test nào đỏ (diễn tập mutation của
        review 02-12).
        """
        assert ly_do_khong_nhan(cand_sinh_n=9, sau_ban_kinh=9, trung_mat=2,
                                diem_thap=3) == LY_DO_DIEM_THAP

    def test_qua_cong_thang_ca_hinh_hoc(self):
        """`qua_cong > 0` là ưu tiên SỐ 1: có ứng viên sống qua mọi cổng thì lý do là "chờ xác nhận",
        kể cả khi có ứng viên khác chết ở cổng hình học cùng frame."""
        assert ly_do_khong_nhan(cand_sinh_n=9, sau_ban_kinh=9, hinh_hoc=2,
                                qua_cong=1) == LY_DO_CHO_XAC_NHAN

    @pytest.mark.parametrize("dem,kwargs_qd", [
        ({"trung_mat": 1}, {"trung_mat": True}),
        ({"diem_thap": 1}, {"cos": 0.1}),
        ({"hinh_hoc": 1}, {"cos": 0.9, "hinh_hoc_ok": False}),
        ({"ncc_loai": 1}, {"cos": 0.9, "ncc": 0.1, "ncc_min": 0.4}),
    ])
    def test_bon_gia_tri_trung_ten_voi_quyet_dinh_nhan_lai(self, dem, kwargs_qd):
        """Cùng một cột CSV đọc được cả "cổng nào loại ứng viên tốt nhất" (hàm quyết định) và "cả
        frame không còn ứng viên" (hàm đếm) ⇒ hai từ vựng phải TRÙNG tên, nếu không người phân tích
        phải nhớ hai bảng ánh xạ."""
        kw = dict(kwargs_qd)     # bản sao: `pop` trên dict tham số hoá làm hỏng lần chạy thứ hai
        ly_do_qd = quyet_dinh_nhan_lai(kw.pop("cos", 0.9), kw.pop("ncc", -1.0),
                                       cos_min=0.75, ncc_min=kw.pop("ncc_min", 0.0),
                                       **kw)[1]
        assert ly_do_khong_nhan(cand_sinh_n=9, sau_ban_kinh=9, **dem) == ly_do_qd


def _vao_lost(session, frame, toi_da=6):
    """Đẩy session sang LOST rồi trả Step của frame ĐI QUA vòng tìm lại.

    Ca `set_suspicious(True)`: frame đầu bị `_auto_recover()` nuốt (trả Step LOST), frame sau mới là
    frame tìm lại — test gọi 1 lần sẽ assert vào frame không có `ly_do` và xanh/đỏ vô nghĩa.
    """
    for _ in range(toi_da):
        if session.state == "lost":
            return session.step(frame)
        session.step(frame)
    raise AssertionError(f"không vào được LOST (state={session.state})")


class TestNghiaCuaTrong:
    """TRỐNG của `ly_do` có BỐN nghĩa — hai nghĩa dễ đọc sai nhất được khoá ở đây.

    Nếu comment chỉ ghi "TRỐNG = frame không đi qua vòng tìm lại", người phân tích sẽ lọc bỏ đúng
    những ca FN mà cột này sinh ra để phơi (review 02-12, P2).
    """

    def test_cue_mat_khong_cham_descriptor_nao(self):
        from tests.test_reid import FakeEmbedder, FakeEngine, _hit, _vec

        embedder = FakeEmbedder([_hit((10, 10, 60, 60), _vec(1))])
        session = ReIdSession(engine=FakeEngine(masks=[True]), embedder=embedder,
                              threshold=0.5, lost_after_frames=1)
        session.start(np.zeros((8, 8, 3), np.uint8), (0, 0, 100, 100))
        assert session.step(np.zeros((8, 8, 3), np.uint8)).state == "lost"
        embedder.hits = []                                   # không ai khớp
        step = session.step(np.zeros((8, 8, 3), np.uint8))
        assert step.state == "reacquiring"
        assert step.ly_do is None, "cue MẶT: không có vòng chấm descriptor ⇒ TRỐNG là ĐÚNG"

    def test_co_o_ma_khong_cong_nao_dem_duoc(self):
        """`object_signature` trả None ⇒ mọi ứng viên bị `continue` mà không tăng bộ đếm nào.

        Đây đúng là ca FN cần thấy: `cand_sinh_n > 0` mà `ly_do` TRỐNG — đọc TRỐNG thành "bộ sinh
        rỗng" hay "không đi qua vòng tìm lại" đều sai.
        """
        import src.reid as reid_mod
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session.set_suspicious(True)                    # frame sau bỏ track ⇒ vào LOST
        goc = reid_mod.object_signature
        try:
            reid_mod.object_signature = lambda frame, mask: None
            step = _vao_lost(session, _obj_frame())
        finally:
            reid_mod.object_signature = goc
        assert step.state == "reacquiring"
        assert step.ly_do is None
        assert (step.cand_sinh_n or 0) > 0, "phải CÓ ô do bộ sinh đưa ra — nếu 0 thì test vô nghĩa"


class TestBackstopVetoMatGhiLyDo:
    def test_backstop_ghi_trung_mat_khong_phai_cho_xac_nhan(self):
        """Nhánh chốt chặn veto mặt ở `step()` phải ghi lý do THẬT.

        Nếu để `ly_do_khong_nhan` suy từ bộ đếm thì `_cand_qua_cong ≥ 1` ⇒ ra `cho_xac_nhan`, tức
        báo "chờ xác nhận" cho frame mà lý do thật là bị veto mặt (P2 review 02-12).
        """
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session.set_suspicious(True)
        session._match_object = lambda frame: (0.9, (20, 20, 60, 60), 0.5)   # ứng viên "qua cổng"
        session._trung_mat = lambda frame, bbox, faces=None: True            # backstop bắn
        step = _vao_lost(session, _obj_frame())
        assert step.reacquired is False
        assert step.ly_do == LY_DO_TRUNG_MAT


class TestKhongRoSoBoDem:
    """Frame KHÔNG chấm ứng viên phải báo `None` (chưa đo), không phải `0` và không phải số cũ.

    P3 review 02-12: bộ đếm `cand_*` reset bên trong khối cue vật thể ⇒ frame TRACKING / frame mất
    `_obj_refs` mang số của frame TRƯỚC ra, tức dòng CSV tự mâu thuẫn ("có 5 ô" mà `ly_do` trống).
    """

    def test_frame_tracking_sau_frame_tim_lai_khong_mang_so_cu(self):
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session.set_suspicious(True)
        tim = _vao_lost(session, _obj_frame())          # frame CÓ chấm ứng viên
        assert (tim.cand_sinh_n or 0) > 0, "cần frame tìm lại có ô để phép so là thật"
        sau = _vao_lost(session, _obj_frame()) if session.state == "lost" else session.step(
            _obj_frame())
        assert sau.cand_n is None, "TRACKING ⇒ 'chưa đo' (`None`), KHÔNG phải 0 hay số của frame trước"
        assert sau.cand_sinh_n is None

    def test_mat_obj_refs_thi_bo_dem_la_none(self):
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session.set_suspicious(True)
        assert (_vao_lost(session, _obj_frame()).cand_sinh_n or 0) > 0
        session._obj_refs.clear()                       # mất hết mẫu ⇒ cue vật thể không chạy
        step = session.step(_obj_frame())
        assert step.cand_n is None and step.cand_sinh_n is None


class TestStepLyDo:
    def test_truong_moi_mac_dinh_none(self):
        assert Step(result=None, state="lost").ly_do is None

    def test_reacquire_ghi_ly_do_nhan(self):
        """`_reacquire` là đường DUY NHẤT ghi `nhan` (mọi cue: mặt, vật, detector)."""
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3)
        session.start(_obj_frame(), (20, 20, 60, 60))
        step = session._reacquire(_obj_frame(), (20, 20, 60, 60), 0.9)
        assert step.reacquired is True
        assert step.ly_do == LY_DO_NHAN

    def test_verify_truot_ghi_ly_do_va_cos(self):
        """Cổng xác minh loại lần nhận lại ⇒ `ly_do = xac_minh_truot` + `verify_cos` của lần đó.

        Ca ĐÁNG SOI NHẤT là ca này (23-11: bản đầu trả Step không mang cos ⇒ CSV trống đúng chỗ cần).
        """
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.75)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session._last_verify_cos = 0.31
        step = session._abandon_reacquire()
        assert step.ly_do == LY_DO_XAC_MINH_TRUOT
        assert step.verify_cos == pytest.approx(0.31)
        assert session._last_verify_cos is None      # đã lấy đi ⇒ không rò sang frame sau


class TestCsvLyDo:
    def test_header_co_cot_ly_do_o_cuoi(self):
        assert CSV_HEADER[-1] == "ly_do"
        assert CSV_HEADER.count("ly_do") == 1

    def test_ghi_gia_tri_va_trong_khi_none(self, tmp_path):
        logger = MetricsLogger()
        logger.log(FrameRecord(frame_idx=0, latency_ms=100.0, score=0.9, center=(10, 10),
                               state="reacquiring", ly_do=LY_DO_DIEM_THAP))
        logger.log(FrameRecord(frame_idx=1, latency_ms=110.0, score=0.9, center=(11, 10),
                               state="tracking"))
        out = tmp_path / "m.csv"
        logger.write_csv(str(out))
        with open(out, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert rows[0]["ly_do"] == LY_DO_DIEM_THAP
        # TRỐNG = frame không đi qua vòng tìm lại, KHÔNG phải chuỗi "None".
        assert rows[1]["ly_do"] == ""

    @pytest.mark.parametrize("ly_do", [LY_DO_XAC_MINH_TRUOT, LY_DO_CHO_XAC_NHAN, LY_DO_NHAN,
                                      LY_DO_BAN_KINH, LY_DO_MASK_THAP])
    def test_moi_ly_do_ghi_nguyen_van(self, tmp_path, ly_do):
        logger = MetricsLogger()
        logger.log(FrameRecord(frame_idx=0, latency_ms=1.0, score=1.0, center=(0, 0),
                               ly_do=ly_do))
        out = tmp_path / "m2.csv"
        logger.write_csv(str(out))
        with open(out, newline="", encoding="utf-8") as f:
            assert next(csv.DictReader(f))["ly_do"] == ly_do


class TestDemLyDo:
    """02-12 (P2 review vòng 3): đếm `ly_do` ngay trong `ReIdSession.step` ⇒ `run_info` tự khai được

    chi phí tìm lại (`mask_thap`/`nghi_goi_lai`/…) thay vì phải đọc CSV. Đếm ở vòng hiển thị thì số
    phụ thuộc nhịp vẽ (bài học `cong_mat_cham_n`, 30-11) — đếm ở đây thì một lượt `step()` = một dòng.
    """

    def _phien(self):
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = ReIdSession(engine=FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3,
                              goi_lai_nghi_buoc=2)
        session.start(_obj_frame(), (20, 20, 60, 60))
        return session

    def test_tracking_dem_vao_khoa_rong(self):
        """Frame TRACKING không có lý do ⇒ khoá `""` (y như cột CSV), KHÔNG phải khoá `None`."""
        from tests.test_reid import _obj_frame

        session = self._phien()
        step = session.step(_obj_frame())
        assert step.ly_do is None
        assert session.ly_do_dem == {"": 1}

    def test_nghi_goi_lai_duoc_dem_rieng(self):
        """`nghi_goi_lai` phải đếm được ⇒ "chưa thử" nhìn thấy được từ artifact, không chỉ từ CSV."""
        import numpy as np

        from tests.test_reid import _obj_frame, FakeEngineMasks

        empty = np.zeros((96, 96), bool)
        session = ReIdSession(engine=FakeEngineMasks([empty, empty], shape=(96, 96)),
                              embedder=None, cue="object", lost_after_frames=1,
                              obj_threshold=0.3, goi_lai_nghi_buoc=2)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session.step(_obj_frame())          # mask rỗng ⇒ bước này vẫn là tracking
        session._nghi_goi_lai = 2
        session.step(_obj_frame())          # vào nhánh LOST ⇒ cổng nghỉ, KHÔNG dò
        assert session.ly_do_dem.get("nghi_goi_lai") == 1
        assert session.ly_do_dem.get("") == 1, "bước nghỉ KHÔNG được đếm như frame tracking"

    def test_moi_luot_step_dem_dung_mot_lan(self):
        """Một lượt `step()` = một dòng CSV ⇒ đếm đúng MỘT lần (không đếm ở cả wrapper lẫn thân)."""
        from tests.test_reid import _obj_frame

        session = self._phien()
        session._nghi_goi_lai = 5
        for _ in range(3):
            session.step(_obj_frame())
        assert sum(session.ly_do_dem.values()) == 3

    def test_reset_khong_xoa_bo_dem(self):
        """`reset()` (chọn lại giữa phiên) KHÔNG xoá `ly_do_dem` — bộ đếm là của CẢ phiên.

        Review vòng 4: thêm `self.ly_do_dem.clear()` vào `reset()` mà 3 file test vẫn XANH ⇒ quyết định
        "cố ý không xoá" không được test nào giữ. Cùng lớp `veto_mat_n` (`_reid_veto_n`), cũng cộng dồn
        qua các lần chọn lại.
        """
        from tests.test_reid import _obj_frame

        session = self._phien()
        session.step(_obj_frame())
        session.reset()
        assert session.ly_do_dem == {"": 1}

    def test_frame_chuyen_sang_lost_dem_vao_khoa_rong(self):
        """Frame ĐẦU của chuỗi LOST mang `ly_do = ""` (nghĩa (e)) ⇒ đếm vào khoá `""`, không phải None.

        Đo 02-12 trên `clip_be2`: 2 frame như vậy (`frame_idx` 253 và 342) nằm trong nhóm `""` ⇒ đọc
        `""` thành "số frame tracking" là sai. Test khoá hiện trạng đó.
        """
        import numpy as np

        from tests.test_reid import _obj_frame, FakeEngineMasks

        empty = np.zeros((96, 96), bool)
        session = ReIdSession(engine=FakeEngineMasks([empty, empty], shape=(96, 96)),
                              embedder=None, cue="object", lost_after_frames=1, obj_threshold=0.3)
        session.start(_obj_frame(), (20, 20, 60, 60))
        step = session.step(_obj_frame())        # mask rỗng lần đầu: vẫn tracking, chưa có lý do
        assert step.ly_do is None
        assert step.state == "lost"
        assert session.ly_do_dem == {"": 1}


class TestChiPhiBiVu:
    """02-12 (nợ từ review vòng 4): hai nhánh VỨT kết quả của model phải khai chi phí THẬT.

    `_abandon_reacquire` trả `LostResult` với `elapsed_ms = 0.0` ⇒ `metrics_logger.summary` chỉ đưa
    frame frozen vào `search_mean_ms` khi `latency_ms > 0`, nên **đúng những bước đắt nhất**
    (`engine.start()` ~80 ms bị vứt vì `mask_thap`, hay `engine.process()` của frame xác minh trượt)
    bị loại khỏi thống kê chi phí tìm lại — và comment "vì KHÔNG gọi model" ở đó thành sai.
    """

    def _phien(self, eng=None, **kw):
        from tests.test_reid import FakeEngineMasks

        session = ReIdSession(engine=eng or FakeEngineMasks([], shape=(96, 96)), embedder=None,
                              cue="object", lost_after_frames=1, obj_threshold=0.3, **kw)
        return session

    def test_mask_thap_mang_chi_phi_engine_start(self):
        """Nhánh `mask_thap`: `elapsed_ms` = thời gian `engine.start()` + chấm mask, KHÔNG phải 0."""
        import time

        from tests.test_reid import FakeEngineMasks, _obj_frame

        eng = FakeEngineMasks([], shape=(96, 96))
        goc = eng.start

        def start_cham(frame, bbox, **kw):
            time.sleep(0.012)                 # đóng vai `engine.start()` thật (~80 ms, rút ngắn)
            return goc(frame, bbox)

        eng.start = start_cham
        session = self._phien(eng)
        session._mask_cos = lambda *a, **k: 0.0      # < obj_threshold ⇒ cổng NHẬN loại
        step = session._reacquire(_obj_frame(), (20, 20, 60, 60), 0.9)
        assert step.ly_do == "mask_thap"
        assert step.result.elapsed_ms >= 8.0, (
            f"chi phí bị vứt phải vào elapsed_ms, đang là {step.result.elapsed_ms}")

    def test_nhan_lai_thanh_cong_giu_elapsed_cua_engine(self):
        """Đường THÀNH CÔNG không được ghi đè `elapsed_ms` bằng số đo của `_reacquire`."""
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = self._phien(FakeEngineMasks([], shape=(96, 96)), accept_mask_check=False)
        step = session._reacquire(_obj_frame(), (20, 20, 60, 60), 0.9)
        assert step.reacquired and step.result.elapsed_ms == 1.0, (
            "elapsed của engine (1.0 ở fake) phải giữ nguyên, không bị thay bằng chi phí tìm lại")

    def test_xac_minh_truot_mang_chi_phi_process(self):
        """Nhánh xác minh trượt: `elapsed_ms` phải có chi phí `engine.process()` vừa bị vứt."""
        import time

        from tests.test_reid import FakeEngineMasks, _obj_frame

        eng = FakeEngineMasks([], shape=(96, 96))
        goc = eng.process

        def process_cham(frame):
            time.sleep(0.02)                 # đóng vai VOS thật (~80-150 ms, rút ngắn)
            return goc(frame)

        eng.process = process_cham
        session = self._phien(eng)
        session.start(_obj_frame(), (20, 20, 60, 60))
        session._verify_left = 1
        session._verify_ok = lambda *a, **k: False
        step = session.step(_obj_frame())
        assert step.ly_do == "xac_minh_truot"
        assert step.result.elapsed_ms >= 15.0, (
            f"phải mang chi phí process() bị vứt, đang là {step.result.elapsed_ms}")

    def test_elapsed_am_khong_duoc_ghi_am(self):
        """CSV không được có `latency_ms` âm (đồng hồ lệch / giá trị truyền tay)."""
        from tests.test_reid import FakeEngineMasks

        session = self._phien(FakeEngineMasks([], shape=(96, 96)))
        step = session._abandon_reacquire(elapsed_ms=-9.0)
        assert step.result.elapsed_ms == 0.0


    def test_mask_thap_do_tu_dau_BUOC_khong_chi_engine_start(self):
        """P1 review vòng 5: dòng `mask_thap` phải gồm cả việc TÌM trước `engine.start()`.

        Trước: `_t0` đặt ngay trước `engine.start()` ⇒ dòng `mask_thap` hụt 31-45 % so với các dòng
        LOST khác (cùng một cột `latency_ms`, cùng bị `search_mean_ms` gộp). Nay mốc là `_t0_buoc`.
        """
        import time

        from src.reid import STATE_LOST
        from tests.test_reid import FakeEngineMasks, _obj_frame

        session = self._phien(FakeEngineMasks([], shape=(96, 96)))
        session.start(_obj_frame(), (20, 20, 60, 60))     # học MẪU tham chiếu (`_obj_refs`)
        session._state = STATE_LOST
        session._confirm = lambda bbox: True
        session._mask_cos = lambda *a, **k: 0.0          # dưới ngưỡng ⇒ cổng NHẬN loại

        def match_cham(frame):
            time.sleep(0.025)                           # `_match_object` chạy TRƯỚC `engine.start()`
            return 0.9, (20, 20, 60, 60), 0.8

        session._match_object = match_cham
        step = session.step(_obj_frame())
        assert step.ly_do == "mask_thap"
        assert step.result.elapsed_ms >= 20.0, (
            "chi phí tìm TRƯỚC engine.start() phải nằm trong elapsed_ms, đang là "
            f"{step.result.elapsed_ms}")
