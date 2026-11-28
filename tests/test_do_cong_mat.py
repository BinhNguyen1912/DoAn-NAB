"""Test hàm THUẦN của `scripts/do_cong_mat.py` (đo cổng MẶT, 28-11-2026).

Không đụng video/CSV thật: `data/*.mp4` bị `.gitignore` ⇒ test phụ thuộc chúng sẽ XANH ở máy dev
và ĐỎ ở CI (bài học 25-11 trong AGENTS §6).
"""
import pytest

from scripts.do_cong_mat import (PROVENANCE_KEYS, chop, doan_lien_tiep, he_so_bu, loadavg_1m,
                                 map_frame_idx, o_tu_dong, provenance, tao_payload, tong_hop)


def _row(latency_ms, cx=100, cy=100, bw=40, bh=40, f=0):
    return {"frame_idx": str(f), "latency_ms": str(latency_ms),
            "center_x": str(cx), "center_y": str(cy),
            "bbox_w": str(bw), "bbox_h": str(bh)}


class TestMapFrameIdx:
    def test_cong_don_latency_khong_chia_deu(self):
        # Tổng latency KHỚP thời lượng video (3 s = 90 frame @30) ⇒ hệ số bù = 1,0, ánh xạ thuần
        # cộng dồn: 1 s ⇒ 30; 2 s ⇒ 60; 3 s ⇒ 89 (kẹp frame cuối). Chia ĐỀU 3 bước ra 0/45/89.
        rows = [_row(1000), _row(1000), _row(1000)]
        assert map_frame_idx(rows, 90) == [30, 60, 89]

    def test_bu_khi_tong_latency_hut_hon_video(self):
        # `latency_ms` chỉ là thời gian ENGINE: 3 bước × 100 ms = 0,3 s cho video 300 frame = 10 s
        # ⇒ phải bù 33,3×. Không bù thì bước cuối rơi vào frame 9 (hụt 2,9 s) — đúng lỗi P1 mà
        # review độc lập 28-11 bắt (đo trên 7 phiên thật: hụt 1,8–7,4 s).
        ra = map_frame_idx([_row(100), _row(100), _row(100)], 300)
        assert ra[-1] == 299, "bước cuối phải chạm frame cuối khi đã bù thời gian"
        assert ra == sorted(ra), "ánh xạ phải đơn điệu tăng"

    def test_kep_trong_so_frame(self):
        assert map_frame_idx([_row(10_000)], 5) == [4]

    def test_latency_rong_khong_nem(self):
        assert map_frame_idx([_row("")], 100) == [0]


class TestHeSoBu:
    def test_bang_mot_khi_tong_latency_khop_video(self):
        assert he_so_bu([_row(1000)], 30) == pytest.approx(1.0)

    def test_bang_mot_khi_khong_do_duoc(self):
        # Không có latency (hoặc không có frame) ⇒ KHÔNG bịa hệ số, trả 1,0 và để số sai lộ ra.
        assert he_so_bu([_row("")], 100) == pytest.approx(1.0)
        assert he_so_bu([], 100) == pytest.approx(1.0)
        assert he_so_bu([_row(100)], 0) == pytest.approx(1.0)

    def test_lon_hon_mot_khi_hut(self):
        assert he_so_bu([_row(100), _row(100), _row(100)], 300) == pytest.approx(300 / 9.0)


class TestOTuDong:
    def test_tam_va_co_o_ra_xywh(self):
        assert o_tu_dong(_row(100, cx=100, cy=50, bw=40, bh=20)) == pytest.approx((80, 40, 40, 20))

    def test_o_rong_tra_None(self):
        assert o_tu_dong(_row(100, bw=0)) is None
        assert o_tu_dong(_row(100, cx="")) is None


class TestDoanLienTiep:
    def test_ba_doan(self):
        assert doan_lien_tiep([0, 1, 1, 0, 1]) == [(1, 2), (4, 4)]

    def test_rong_va_toan_True(self):
        assert doan_lien_tiep([]) == []
        assert doan_lien_tiep([1, 1, 1]) == [(0, 2)]

    def test_chop_bo_doan_mot_buoc(self):
        # Bước ĐẦU của mỗi đoạn chỉ ĐẾM nhịp (`CongMat.kiem` ẩn từ bước thứ `so_buoc`) ⇒ đoạn dài
        # đúng 2 chỉ ẩn 1 bước. Bản đầu đánh dấu cả đoạn ⇒ số công bố cao hơn thực tế đúng bằng số
        # đoạn (review độc lập 28-11, P1).
        assert chop([1, 1, 0, 1, 0, 0]) == [False, True, False, False, False, False]
        assert chop([1, 0, 1], so_buoc=1) == [True, False, True]


class TestTongHop:
    def test_luat_moi_bo_ca_vat_dat_canh_mat(self):
        """`phu` cao nhưng tâm NGOÀI mặt / mặt không nằm trong ô ⇒ luật mới KHÔNG bắt (ca chai dầu)."""
        buoc = [{"f": 0, "phu": 0.6, "chua": 0.2, "tam": False},
                {"f": 1, "phu": 0.7, "chua": 0.9, "tam": True},
                {"f": 2, "phu": 0.7, "chua": 0.9, "tam": True}]
        kh = tong_hop(buoc)
        assert kh["n"] == 3 and kh["tho_n"] == 3 and kh["moi_n"] == 2
        assert kh["so_doan_moi"] == 1
        assert kh["sau_chop_n"] == 1, "đoạn 2 bước ⇒ ẩn đúng 1 bước (bước đầu chỉ đếm nhịp)"
        assert kh["doan_sau_chop"] == [(2, 2)]


class TestProvenance:
    """AGENTS §6: artifact số đo phải có `git_rev` + `lenh` + `do_luc` + `loadavg`.

    Bản artifact 28-11 lúc 10:43 ghi thiếu cả 5 khoá ⇒ không ai biết số sinh từ mã nào. Đây là
    vòng khoá để lỗi đó không quay lại.
    """

    NGUONG = {"phu": 0.5, "chua": 0.6, "so_buoc": 2}

    def test_du_khoa_bat_buoc(self):
        prov = provenance(["demoip_1127-220109"], False, self.NGUONG)
        for k in PROVENANCE_KEYS:
            assert k in prov, f"thiếu khoá provenance {k}"
        assert isinstance(prov["git_dirty"], bool)
        assert isinstance(prov["git_dirty_code"], bool)
        assert prov["nguong"] == self.NGUONG and prov["chi_tiet_buoc"] is False

    def test_lenh_ghi_dung_co_da_truyen(self):
        assert provenance([], False, self.NGUONG)["lenh"] == "scripts/do_cong_mat.py"
        co = provenance(["a", "b"], True, self.NGUONG)["lenh"]
        assert co == "scripts/do_cong_mat.py a b --chi-tiet"

    def test_dirty_code_hep_hon_dirty(self):
        """`git_dirty_code` bỏ `data/` ⇒ nó chỉ có thể False khi `git_dirty` True (không ngược lại)."""
        prov = provenance([], False, self.NGUONG)
        assert not (prov["git_dirty_code"] and not prov["git_dirty"])

    def test_loadavg_khong_no_tren_he_khong_co(self, monkeypatch):
        def nem():
            raise OSError("no loadavg here")
        monkeypatch.setattr("os.getloadavg", nem)
        assert loadavg_1m() is None

    def test_payload_co_provenance_va_tong_hop(self):
        prov = provenance([], False, self.NGUONG)
        payload = tao_payload({"phien_A": {"n": 7}}, ["hong_B"], prov)
        for k in PROVENANCE_KEYS:
            assert payload[k] == prov[k]
        assert payload["schema"] == 1
        assert payload["phien"] == {"phien_A": {"n": 7}} and payload["video_hong"] == ["hong_B"]
        assert len(payload["ngay"]) == 10  # YYYY-MM-DD


class TestChopKhopCongMat:
    """`chop()` phải khớp TỪNG BƯỚC với `CongMat.kiem` THẬT — không chỉ "trông đúng".

    Lỗi bản đầu (review độc lập 28-11, P1): `chop` đánh dấu CẢ đoạn `[a, b]`, còn `CongMat.kiem` chỉ
    ẩn từ bước THỨ `so_buoc` (bước đầu mới đếm nhịp) ⇒ bảng số công bố cao hơn thực tế đúng bằng SỐ
    ĐOẠN (5/4/9/5/4/2/0 bước ở 7 phiên). Test này nối hai bên bằng cổng THẬT + model mặt GIẢ.
    """

    @staticmethod
    def _cong(day):
        """`CongMat` với bộ dò giả: bước thứ `i` có mặt ⇔ `day[i]`."""
        from src.face_guard import CongMat

        class _BoDo:
            def __init__(self):
                self.i = -1

            def detect(self, frame):
                self.i += 1
                return [(100.0, 100.0, 40.0, 40.0)] if day[self.i] else []

            @property
            def hieu_luc(self):
                return True

        return CongMat(bo_do=_BoDo(), moi_buoc=1, so_buoc=2)

    @pytest.mark.parametrize("day", [
        [False, False, False],
        [True, True, True],
        [True, False, True, True],
        [True] * 5,
        [False, True, True, False, True, False, True, True, True],
        [True, True, False, False, True, True, True],
    ])
    def test_tung_buoc_khop_voi_kiem(self, day):
        import numpy as np

        cong = self._cong(day)
        frame = np.zeros((240, 320, 3), np.uint8)
        bbox = (100, 100, 140, 140)          # trùng khít ô mặt giả ⇒ phu = chua = 1,0

        that = [bool(cong.kiem(frame, bbox)) for _ in day]

        assert that == chop(day, so_buoc=2), (
            f"chop lệch CongMat.kiem: chop={chop(day, so_buoc=2)} that={that}")
        assert sum(that) == sum(chop(day, so_buoc=2))

    def test_so_doan_moi_bang_chenh_lech(self):
        """`moi_n - sau_chop_n` đúng bằng số ĐOẠN ⇒ đọc kèm cột `so_doan_moi`, không đoán."""
        buoc = ([{"f": i, "phu": 1.0, "chua": 1.0, "tam": True} for i in range(3)]
                + [{"f": 3, "phu": 0.0, "chua": 0.0, "tam": False}]
                + [{"f": i, "phu": 1.0, "chua": 1.0, "tam": True} for i in (4, 5)])
        ra = tong_hop(buoc)

        assert ra["moi_n"] == 5
        assert ra["so_doan_moi"] == 2
        assert ra["sau_chop_n"] == 3, "mỗi đoạn mất đúng 1 bước để đếm nhịp"
        assert ra["moi_n"] - ra["sau_chop_n"] == ra["so_doan_moi"]
