"""Test hàm thuần của `scripts/do_hieu_qua_cong_mat.py` (không nạp SAM, không đọc video).

Trọng tâm: bảng đếm recall/chính xác của cổng MẶT — và bẫy "0 ≠ None" của repo: chưa có bước nào
phủ mặt thì `recall` phải là **None** (chưa đo được), không phải 0,0 (đo được 0).
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from scripts.do_hieu_qua_cong_mat import _ghi_chu, _tong_hop  # noqa: E402


def _b(**kw):
    """Một bước tổng hợp: mặc định có ô, không mặt, cổng không bật."""
    d = {"co_o": True, "co_mat": False, "phu_mat": None, "bam_mat": False,
         "mask_area": 0.0, "nghi": False}
    d.update(kw)
    return d


class TestTongHop:
    def test_cong_bat_dung_va_an_duoc_mask(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mask_area=12000.0),
            _b(co_mat=True, phu_mat=0.7, bam_mat=True, mask_area=8000.0),
        ])
        assert (t["cong_bat"], t["cong_bat_dung"], t["cong_bat_oan"], t["cong_bo_sot"]) == (2, 2, 0, 0)
        assert t["dien_tich_mask_bi_an"] == 20000.0
        assert t["buoc_bi_an_con_mask"] == 2, "cổng chặn việc VẼ trong khi model vẫn trả mask"
        assert t["buoc_phu_mat_do_duoc"] == 2
        assert t["recall"] == 1.0 and t["chinh_xac"] == 1.0

    def test_an_oan_khi_o_khong_phu_mat(self):
        t = _tong_hop([_b(co_mat=True, phu_mat=0.1, bam_mat=True, mask_area=500.0)])
        assert (t["cong_bat"], t["cong_bat_dung"], t["cong_bat_oan"]) == (1, 0, 1)
        assert t["chinh_xac"] == 0.0
        assert t["recall"] is None, "không bước nào phủ mặt ⇒ recall CHƯA ĐO ĐƯỢC (None), không phải 0"

    def test_bo_sot_khi_phu_mat_ma_cong_khong_bat(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.8, bam_mat=False, mask_area=9000.0),
            _b(co_mat=True, phu_mat=0.6, bam_mat=True, mask_area=1000.0),
        ])
        assert (t["cong_bo_sot"], t["cong_bat_dung"]) == (1, 1)
        assert t["recall"] == 0.5  # bắt 1/2 ca phủ mặt

    def test_nguong_phu_dung_dau_bang(self):
        t = _tong_hop([_b(co_mat=True, phu_mat=0.5, bam_mat=False),
                       _b(co_mat=True, phu_mat=0.49, bam_mat=False)], nguong_phu=0.5)
        assert t["buoc_phu_mat"] == 1, "0.5 phải TÍNH (>=), 0.49 thì không"

    def test_cot_bam_mat_trong_la_KHONG_AN_chu_khong_phai_chua_cham(self):
        """`bam_mat` trống = cổng im lặng (`CSV_HEADER`: "Trống = không ẩn") ⇒ đó là **bỏ sót** khi ô
        phủ mặt, không phải "chưa chấm". Đây là lỗi tôi tự mắc ở bản đầu: đếm cả 120/120 bước là
        "chưa chấm" trong khi cổng thật sự im lặng."""
        t = _tong_hop([_b(co_mat=True, phu_mat=0.9, bam_mat=None),
                       _b(co_mat=True, phu_mat=0.9, bam_mat=None)])
        assert (t["cong_chua_cham"], t["cong_bat"], t["cong_bo_sot"]) == (0, 0, 2)
        assert t["buoc_phu_mat_do_duoc"] == 2
        assert t["recall"] == 0.0, "đo được: cổng bỏ sót 2/2"

    def test_phien_doi_chung_khong_co_phan_quyet_nao(self):
        """Đối chứng (không cổng) ⇒ recall = None, KHÔNG phải 0."""
        t = _tong_hop([_b(co_mat=True, phu_mat=0.9, bam_mat=None),
                       _b(co_mat=True, phu_mat=0.9, bam_mat=None)], co_cong=False)
        assert t["cong_chua_cham"] == 2 and t["cong_bat"] == 0
        assert t["buoc_phu_mat_do_duoc"] == 0
        assert t["recall"] is None and t["chinh_xac"] is None

    def test_phu_mat_co_mask_doi_mask_va_khong_doi_trang_thai_nghi(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mask_area=4000.0),          # ca thấy được
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mask_area=0.0),             # mask rỗng
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mask_area=4000.0, nghi=True),  # đang nghi
        ])
        assert t["buoc_phu_mat"] == 3
        assert t["buoc_phu_mat_co_mask"] == 1

    def test_buoc_khong_co_o_van_dem_vao_tong(self):
        """Bước có mặt nhưng CSV không có tâm/wh ⇒ `phu_mat = None`, KHÔNG được coi là 'phủ mặt'."""
        t = _tong_hop([_b(co_o=False, co_mat=True, phu_mat=None, bam_mat=False)])
        assert (t["buoc_tong"], t["buoc_co_o"], t["buoc_co_mat"], t["buoc_phu_mat"]) == (1, 0, 1, 0)


class TestGhiChu:
    def test_ba_dieu_kien_cua_ca_nguoi_dung_thay(self):
        assert _ghi_chu(True, False, 500.0, False) is True
        assert _ghi_chu(True, False, 0.0, False) is False
        assert _ghi_chu(True, False, 500.0, True) is False
        assert _ghi_chu(False, False, 500.0, False) is False

class TestCoCongHieuLuc:
    """Cổng tự tắt ở `chon()` khi Ô CHỌN đã phủ mặt ⇒ không được đếm thành "bỏ sót".

    Đo 29-11: `binh2` (ô chai `330,330,150,360` cầm trước ngực, mặt nằm trọn trong ô) bị script báo
    "bỏ sót = 44", "recall = 0.0" — trong khi cổng đã bị `chon()` TẮT từ frame 2. Quy lỗi cho cổng
    đúng là lớp bug "cổng tự tắt thì phải tự khai" (28-11).
    """

    @staticmethod
    def _cong(o_mat):
        import numpy as np

        from src.face_guard import CongMat

        class _BoCoDinh:
            def __init__(self, o):
                self.o = o

            def detect(self, _frame):
                return list(self.o)

        return CongMat(bo_do=_BoCoDinh([o_mat])), np.zeros((480, 640, 3), np.uint8)

    def test_chon_o_phu_mat_thi_tu_tat(self):
        cong, frame = self._cong((200, 100, 100, 120))
        assert cong.cho_phep_bam_mat is False, "mặc định: cổng BẬT (chưa chọn ô)"
        assert cong.chon(frame, (200, 100, 300, 220)) is True
        assert cong.cho_phep_bam_mat is True, "ô chọn phủ mặt ⇒ người dùng cố ý ⇒ cổng TẮT"

    def test_chon_o_tren_vat_thi_van_bat(self):
        cong, frame = self._cong((200, 100, 100, 120))
        assert cong.chon(frame, (40, 300, 140, 460)) is False, "ô chọn trên vật ⇒ không tắt cổng"
        assert cong.cho_phep_bam_mat is False, "cổng vẫn BẬT ⇒ script KHÔNG được báo 'tắt do ô chọn'"


class TestBuocMatDanLai:
    """30-11: bước mà cổng KHÔNG dò mặt lại (`mat_moi = 0`) không được dùng chấm recall.

    Ca sinh ra ticket `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md`: `moi_buoc = 2` ⇒ nửa số bước so
    ô với danh sách mặt của **bước trước**; một "bỏ sót" ở bước đó có thể là artefact dán lại, không
    phải lỗi luật. Hai số phải cùng tồn tại: `recall` (chỉ bước dò tươi) và `recall_gop` (như mọi
    artifact trước 30-11) — không được im lặng đổi mẫu số.
    """

    def test_bo_sot_o_buoc_dan_lai_khong_vao_bo_sot(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mat_moi=True),    # bỏ sót THẬT
            _b(co_mat=True, phu_mat=0.9, bam_mat=False, mat_moi=False),   # số dán lại
        ])
        assert t["cong_bo_sot"] == 1
        assert t["cong_bo_sot_dan_lai"] == 1
        assert t["buoc_phu_mat_do_duoc"] == 1, "mẫu số recall chỉ gồm bước dò tươi"
        assert t["buoc_phu_mat_dan_lai"] == 1
        assert t["recall"] == 0.0 and t["recall_n"] == 1
        assert t["recall_gop"] == 0.0 and t["recall_gop_n"] == 2

    def test_an_dung_o_buoc_dan_lai_van_hien_o_so_gop(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=True, mask_area=100.0),
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=False, mask_area=100.0),
        ])
        assert (t["cong_bat"], t["cong_bat_moi"], t["cong_bat_dung"]) == (2, 1, 1)
        assert t["cong_bat_dung_dan_lai"] == 1
        assert t["recall"] == 1.0 and t["recall_gop"] == 1.0
        # `chinh_xac` dùng mẫu số bước tươi; `chinh_xac_gop` dùng mọi phán quyết.
        assert (t["chinh_xac"], t["chinh_xac_gop"]) == (1.0, 1.0)
        # Diện tích mask bị ẩn là chuyện ĐÃ XẢY RA ⇒ cộng cả bước dán lại.
        assert t["dien_tich_mask_bi_an"] == 200.0 and t["buoc_bi_an_con_mask"] == 2

    def test_csv_khong_co_cot_thi_giu_hanh_vi_cu(self):
        """Artifact trước 30-11 không có `mat_moi` ⇒ không được lặng lẽ đổi mẫu số."""
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True),
            _b(co_mat=True, phu_mat=0.9, bam_mat=False),
        ])
        assert t["mat_moi_co_cot"] is False
        assert (t["buoc_mat_moi"], t["buoc_mat_dan_lai"]) == (0, 0)
        assert t["buoc_phu_mat_do_duoc"] == 2 and t["recall"] == 0.5
        assert t["cong_bo_sot"] == 1 and t["cong_bo_sot_dan_lai"] == 0

    def test_buoc_dan_lai_ma_cong_an_oan_dem_rieng(self):
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.1, bam_mat=True, mat_moi=False, mask_area=900.0),
        ])
        assert (t["cong_bat_oan"], t["cong_bat_oan_dan_lai"]) == (0, 1)
        assert t["chinh_xac"] is None, "không có phán quyết ở bước tươi ⇒ CHƯA ĐO ĐƯỢC (None)"
        assert t["chinh_xac_gop"] == 0.0


class TestKhoaCuaDongBuoc:
    """P0 review độc lập 30-11: `_do()` dựng dict với khoá `mat_moi_csv` còn `_tong_hop()` đọc `mat_moi`
    ⇒ trên đường chạy thật `tuoi` luôn `True` và việc "chỉ chấm bước dò tươi" là **no-op** (test cũ
    xanh vì tự dựng dict bằng khoá khác). Nay CẢ HAI dùng `_buoc_chi_tiet()`.
    """

    @staticmethod
    def _rec(**kw):
        from types import SimpleNamespace

        d = {"frame_idx": 7, "bam_mat": False, "mask_area": 1200, "nghi_doi_tuong": False,
             "latency_ms": 100.0, "mat_phu": 0.9, "mat_chua": 0.9, "mat_tam": True, "mat_moi": True}
        d.update(kw)
        return SimpleNamespace(**d)

    def test_buoc_do_sinh_ra_dung_khoa_ma_tong_hop_doc(self):
        from scripts.do_hieu_qua_cong_mat import _buoc_chi_tiet

        buoc = _buoc_chi_tiet(0, self._rec(), o=(0, 0, 10, 10), phu=0.9, co_mat=True)
        assert "mat_moi" in buoc, "khoá phải khớp `_tong_hop` (P0: `mat_moi_csv` làm việc sửa thành no-op)"
        assert buoc["mat_moi"] is True

        t = _tong_hop([buoc])
        assert t["mat_moi_co_cot"] is True and t["buoc_mat_moi"] == 1

    def test_buoc_dan_lai_sinh_ra_bo_sot_rieng(self):
        from scripts.do_hieu_qua_cong_mat import _buoc_chi_tiet

        buoc = _buoc_chi_tiet(0, self._rec(mat_moi=False), o=(0, 0, 10, 10), phu=0.9, co_mat=True)
        t = _tong_hop([buoc])
        assert (t["cong_bo_sot"], t["cong_bo_sot_dan_lai"]) == (0, 1)
        assert t["buoc_phu_mat_do_duoc"] == 0, "mẫu số recall KHÔNG được chứa bước dán lại"

    def test_csv_co_cot_ma_buoc_khong_cham_thi_khong_vao_mau_so(self):
        """`mat_moi = None` trên CSV CÓ cột nghĩa là cổng KHÔNG chấm ⇒ không phải 'tươi' (P2 review)."""
        from scripts.do_hieu_qua_cong_mat import _buoc_chi_tiet

        rec = self._rec(mat_moi=None, bam_mat=None)
        t = _tong_hop([_buoc_chi_tiet(0, rec, o=(0, 0, 10, 10), phu=0.9, co_mat=True),
                       _buoc_chi_tiet(1, self._rec(), o=(0, 0, 10, 10), phu=0.9, co_mat=True)])
        assert t["mat_moi_co_cot"] is True
        assert t["buoc_phu_mat_do_duoc"] == 1 and t["buoc_phu_mat_khong_cham"] == 1
        assert t["buoc_phu_mat_khong_cham"] == 1
        assert t["cong_bo_sot_khong_cham"] == 1, "bước cổng KHÔNG chấm không được đếm là bỏ sót"


class TestGopArtifact:
    """`scripts/gop_cong_mat_theo_buoc.doi_chieu` — bảng "bước triệu chứng" vs "bước đạt luật cổng"."""

    def test_tach_duoc_buoc_le_va_buoc_bi_tieu_chi_chan(self):
        from scripts.gop_cong_mat_theo_buoc import doi_chieu

        chi_tiet = [
            {"buoc": 0, "da_cham": True, "tam": True, "phu": 0.9, "chua": 0.9, "bam_mat": True},
            {"buoc": 1, "da_cham": True, "tam": True, "phu": 0.9, "chua": 0.9, "bam_mat": True},
            {"buoc": 2, "da_cham": True, "tam": True, "phu": 0.9, "chua": 0.30, "bam_mat": False},
            {"buoc": 3, "da_cham": True, "tam": True, "phu": 0.9, "chua": 0.9, "bam_mat": False},
        ]
        t = doi_chieu(chi_tiet, [0, 1, 2, 3], nguong_phu=0.5, nguong_chua=0.6)
        assert t["dat_luat_cong"] == [0, 1, 3]
        assert t["bi_tieu_chi_chan_n"] == 1, "bước 2 chỉ trượt ngưỡng `chua` ⇒ bị TIÊU CHÍ chặn"
        assert t["dat_luat_le_tung_buoc"] == [3]
        assert t["dat_luat_ma_khong_an"] == [3]


class TestBaNhanhVaCongCam:
    """Vòng 2 review: ba trạng thái phải BA nhánh, và cổng CÂM cả phiên không được ra `recall = 0`."""

    def test_khong_cham_ma_cong_an_khong_vao_dan_lai(self):
        """Tổ hợp có thật: `bam_mat = 1` (bước N+1) + `mat_moi` trống (bước N mask rỗng)."""
        t = _tong_hop([
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=None, mask_area=100.0),
            _b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=True, mask_area=100.0),
            _b(co_mat=True, phu_mat=0.0, bam_mat=True, mat_moi=None),
        ])
        assert t["cong_bat_khong_cham"] == 2
        assert t["cong_bat_dung_dan_lai"] == 0 and t["cong_bat_oan_dan_lai"] == 0
        assert t["recall_gop"] <= 1.0 and t["chinh_xac_gop"] <= 1.0
        assert t["cong_bat"] == 3

    def test_cong_cam_ca_phien_thi_recall_la_None(self):
        from scripts.do_hieu_qua_cong_mat import _ap_cong_cam

        t = _tong_hop([_b(co_mat=True, phu_mat=0.9, bam_mat=False) for _ in range(5)])
        assert t["recall"] == 0.0, "trước khi áp cờ: 0 = 'đo được 0 bắt đúng'"
        _ap_cong_cam(t, co_cong=True, hieu_luc=False)
        assert t["cong_cam"] is True
        assert (t["recall"], t["chinh_xac"], t["recall_gop"], t["chinh_xac_gop"]) == (None,) * 4

    def test_cong_chay_binh_thuong_thi_khong_bi_ghi_de_recall(self):
        from scripts.do_hieu_qua_cong_mat import _ap_cong_cam

        t = _tong_hop([_b(co_mat=True, phu_mat=0.9, bam_mat=True, mat_moi=True)])
        _ap_cong_cam(t, co_cong=True, hieu_luc=True)
        assert t["cong_cam"] is False and t["recall"] == 1.0


class TestKiemSeq:
    """Cột `buoc_seq` (30-11): dòng CSV thuộc BƯỚC nào — ticket `lech-buoc-smooth-display`."""

    def _b(self, i, seq):
        return {"buoc": i, "buoc_seq": seq}

    def test_tang_dung_1_thi_khong_lech(self):
        from scripts.do_hieu_qua_cong_mat import _kiem_seq

        t = _kiem_seq([self._b(0, 1), self._b(1, 2), self._b(2, 3)])
        assert t == {"buoc_seq_co_cot": True, "buoc_seq_n": 3, "buoc_seq_lech": 0,
                     "buoc_seq_chua_ket_luan": False}

    def test_nhay_cach_hoac_lap_deu_la_lech(self):
        from scripts.do_hieu_qua_cong_mat import _kiem_seq

        # nhảy cách (bước 2 bị bỏ) và lặp (cùng bước 2 lần) — hai kiểu lệch khác nhau.
        assert _kiem_seq([self._b(0, 1), self._b(1, 3)])["buoc_seq_lech"] == 1
        assert _kiem_seq([self._b(0, 1), self._b(1, 1)])["buoc_seq_lech"] == 1

    def test_vong_hien_thi_bo_lan_publish_thi_lech_that(self):
        """P1 review vòng 4: `buoc_seq = stamped.seq` ⇒ cổng này đo "BỎ lần publish", không phải race.

        Vòng hiển thị chậm (250 ms/bước) vẫn nhảy `seq` 44588 → 83185 → … ⇒ `lech = n-1`. Đó là chuyện
        bình thường; đừng đọc `lech > 0` thành "race quay lại", và đừng đọc `lech = 0` thành "cả dòng
        khớp bước" (9 cột re-ID mới được chốt vào `StampedResult` từ 30-11).
        """
        from scripts.do_hieu_qua_cong_mat import _kiem_seq

        t = _kiem_seq([self._b(0, 44588), self._b(1, 83185), self._b(2, 124524)])
        assert t["buoc_seq_lech"] == 2 and t["buoc_seq_chua_ket_luan"] is False

    def test_mot_mau_thi_chua_ket_luan(self):
        from scripts.do_hieu_qua_cong_mat import _kiem_seq

        t = _kiem_seq([self._b(0, 7)])
        assert t["buoc_seq_chua_ket_luan"] is True
        assert t["buoc_seq_lech"] == 0, "n = 1 ⇒ 0 lệch KHÔNG phải bằng chứng 'đã kiểm, khớp'"

    def test_khong_co_cot_thi_la_chua_khai(self):
        from scripts.do_hieu_qua_cong_mat import _kiem_seq

        t = _kiem_seq([{"buoc": 0}, {"buoc": 1}])
        assert t == {"buoc_seq_co_cot": False, "buoc_seq_n": 0, "buoc_seq_lech": 0,
                     "buoc_seq_chua_ket_luan": True}, \
            "CSV trước 30-11 không có cột ⇒ 'chưa khai', không phải 'đã khai và không lệch'"

    def test_buoc_chi_tiet_mang_seq(self):
        from scripts.do_hieu_qua_cong_mat import _buoc_chi_tiet

        class R:
            frame_idx = 7
            bam_mat = None
            mask_area = 100
            nghi_doi_tuong = False
            latency_ms = 110.0
            mat_phu = 0.4
            mat_moi = False
            buoc_seq = 12

        b = _buoc_chi_tiet(3, R(), (0, 0, 10, 10), 0.5, True)
        assert b["buoc_seq"] == 12, "khoá phải khớp `_kiem_seq`/`_tong_hop` (bài học P0 30-11)"
        assert "mat_moi" in b and "mat_phu_csv" in b

    def test_bang_in_duoc_dong_buoc_seq(self):
        """`_bang` phải in được dòng `buoc_seq` (và không nổ khi payload cũ thiếu khoá)."""
        from scripts.do_hieu_qua_cong_mat import _bang, _kiem_seq, _tong_hop

        t = _tong_hop([])
        t["nguyen_lieu_co"] = 0
        t["nguyen_lieu_tong"] = 0
        p = {"clip": "x", "cong_mat": True, "frames": 1, "anh_xa": 1.0, "ti_le_bu": 1.0, "tong": t}
        s = _bang(p)
        assert "buoc_seq" in s, "số ra artifact mà không in/nghĩa thì người đọc không biết dùng"
        # Payload cũ (trước 30-11) không có khoá ⇒ in 0 dòng + "CHƯA KẾT LUẬN", không KeyError.
        assert "CHƯA KẾT LUẬN" in s
        # Chiều ngược lại: payload CÓ số phải in ra đúng số (nếu không, dòng in ra vô nghĩa).
        t2 = dict(t)
        t2.update(_kiem_seq([{"buoc_seq": 1}, {"buoc_seq": 3}]))
        s2 = _bang({**p, "tong": t2})
        assert "2 dòng có cột" in s2, f"phải in số dòng có cột, không phải 0: {s2!r}"
        assert "lệch liền kề=1" in s2
        assert "CHƯA KẾT LUẬN" not in s2
