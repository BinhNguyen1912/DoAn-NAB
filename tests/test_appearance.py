"""Test module đặc trưng vật thể (ticket 10) — hàm thuần, KHÔNG cần model/checkpoint.

Seam test (giao diện công khai của `src/appearance.py`):
  - `object_signature(frame, mask)`  → vector đặc trưng (hoặc None khi mask rỗng)
  - `signature_quality_ok(bbox, mask)` → cổng chất lượng (to nhỏ + tỉ lệ mask)
  - `candidate_boxes(frame_shape, size)` → danh sách ô ứng viên khi mất dấu
  - `mask_to_bbox(mask)` → ô bao của mask

Nguồn số kỳ vọng (nguồn độc lập, KHÔNG tính lại bằng code đang test):
  - "Cùng vật ≥ 0,9" / "khác màu < 0,6" lấy từ đo thật trên fixture tổng hợp ở
    `docs/research/06` §4.2: covariance tách "khác màu" = 0,166; HSV hist "khác màu" = 0,382;
    cùng vật dịch vài pixel ≈ 1,0.
  - Hàm IoU dưới đây viết tay trong test, không import từ `src`.
"""
import numpy as np

from src.appearance import (
    candidate_boxes,
    mask_to_bbox,
    object_signature,
    prefilter_candidates,
    signature_quality_ok,
    spread_select,
)

ORANGE = (0, 140, 255)   # BGR — "vật" cam
BLUE = (200, 90, 20)     # BGR — vật khác màu
BG = (35, 37, 32)        # nền tối
SHAPE = (480, 640)


def _frame(box, color=ORANGE):
    """Frame nền tối + một ô màu đặc tại `box`."""
    f = np.full((SHAPE[0], SHAPE[1], 3), BG, np.uint8)
    x1, y1, x2, y2 = box
    f[y1:y2, x1:x2] = color
    return f


def _striped_frame(box, color=ORANGE):
    """Frame có ô kẻ sọc — dùng cho ca 'cùng màu nhưng khác hoa văn'."""
    f = _frame(box, color)
    x1, y1, x2, y2 = box
    for x in range(x1, x2, 12):
        f[y1:y2, x:x + 5] = (255, 255, 255)
    return f


def _mask(box):
    m = np.zeros(SHAPE, np.uint8)
    x1, y1, x2, y2 = box
    m[y1:y2, x1:x2] = 255
    return m


def _cos(a, b):
    a = np.asarray(a, np.float64).ravel()
    b = np.asarray(b, np.float64).ravel()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def _iou(a, b):
    """IoU viết tay trong test (nguồn độc lập với code đang test)."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union > 0 else 0.0


BOX = (60, 60, 160, 160)          # vật 100x100


class TestMaskToBbox:
    def test_bbox_dung_bien_mask(self):
        assert mask_to_bbox(_mask(BOX)) == BOX

    def test_mask_rong_tra_none(self):
        assert mask_to_bbox(np.zeros(SHAPE, np.uint8)) is None


class TestObjectSignature:
    def test_tat_dinh_voi_cung_dau_vao(self):
        sig1 = object_signature(_striped_frame(BOX), _mask(BOX))
        sig2 = object_signature(_striped_frame(BOX), _mask(BOX))
        assert np.array_equal(sig1, sig2)

    def test_vector_chuan_hoa_l2_bang_1(self):
        sig = object_signature(_striped_frame(BOX), _mask(BOX))
        assert abs(float(np.linalg.norm(sig)) - 1.0) < 1e-6

    def test_mask_rong_tra_none(self):
        assert object_signature(_frame(BOX), np.zeros(SHAPE, np.uint8)) is None

    def test_cung_vat_dich_nhe_cosine_cao(self):
        """Vật chỉ dịch 3 pixel → phải gần như trùng (ngưỡng 0,9 lấy từ đo thật §4.2)."""
        sig_a = object_signature(_striped_frame(BOX), _mask(BOX))
        moved = (63, 66, 163, 166)
        sig_b = object_signature(_striped_frame(moved), _mask(moved))
        assert _cos(sig_a, sig_b) >= 0.9

    def test_khac_mau_cosine_thap(self):
        """Cùng hình, khác màu → cosine phải dưới 0,6 (đo: 0,166–0,382 với từng khối riêng)."""
        sig_a = object_signature(_frame(BOX, ORANGE), _mask(BOX))
        sig_b = object_signature(_frame(BOX, BLUE), _mask(BOX))
        assert _cos(sig_a, sig_b) < 0.6

    def test_cung_mau_khac_hoa_van_thap_hon_truong_hop_giong_nhau(self):
        """Cùng màu nhưng 'trơn' vs 'có sọc' phải tách được — đây là ca HSV hist một mình bó tay."""
        base = object_signature(_striped_frame(BOX), _mask(BOX))
        plain = object_signature(_frame(BOX, ORANGE), _mask(BOX))
        assert _cos(base, plain) < 0.95


class TestSignatureQuality:
    def test_o_du_lon_va_mask_day_du_thi_dat(self):
        assert signature_quality_ok(BOX, _mask(BOX)) is True

    def test_o_qua_nho_bi_loai(self):
        small = (10, 10, 25, 25)
        assert signature_quality_ok(small, _mask(small)) is False

    def test_mask_bi_che_gan_het_bi_loai(self):
        """Che 90% diện tích ô → không đủ tin để làm mẫu tham chiếu."""
        m = np.zeros(SHAPE, np.uint8)
        m[60:160, 60:70] = 255          # chỉ 10/100 cột còn thấy
        assert signature_quality_ok(BOX, m) is False


class TestCandidateBoxes:
    def test_co_o_phu_dung_vat(self):
        """Quét lưới phải có ít nhất một ô chồng lên vị trí thật (IoU ≥ 0,5)."""
        boxes = candidate_boxes(SHAPE, (100, 100), stride_frac=0.5, scales=(1.0,))
        assert max(_iou(b, BOX) for b in boxes) >= 0.5

    def test_moi_o_nam_trong_khung(self):
        boxes = candidate_boxes(SHAPE, (100, 100), stride_frac=0.5, scales=(0.75, 1.0, 1.5))
        assert len(boxes) > 0
        for x1, y1, x2, y2 in boxes:
            assert 0 <= x1 < x2 <= SHAPE[1]
            assert 0 <= y1 < y2 <= SHAPE[0]

    def test_co_du_cac_ti_le_yeu_cau(self):
        boxes = candidate_boxes(SHAPE, (100, 100), stride_frac=0.5, scales=(0.75, 1.0, 1.5))
        widths = {x2 - x1 for x1, _, x2, _ in boxes}
        assert {75, 100, 150} <= widths


class TestPrefilterCandidates:
    """Tầng 1 của cascade: tìm ứng viên RẺ bằng NCC trên frame thu nhỏ (mượn SPLT/TLD/KeepTrack).

    Mục tiêu: thay vì chấm descriptor đắt cho 348 ô (đo 323 ms), chỉ chấm cho top-K.
    """

    def test_tim_dung_vat_bang_match_template(self):
        frame = _striped_frame(BOX)
        template = frame[BOX[1]:BOX[3], BOX[0]:BOX[2]].copy()
        boxes = prefilter_candidates(frame, template, top_k=5)
        assert boxes, "phải trả về ít nhất 1 ứng viên"
        assert max(_iou(b, BOX) for b in boxes) >= 0.5

    def test_gioi_han_so_o_tra_ve(self):
        frame = _striped_frame(BOX)
        template = frame[BOX[1]:BOX[3], BOX[0]:BOX[2]].copy()
        assert len(prefilter_candidates(frame, template, top_k=3)) <= 3

    def test_template_rong_tra_danh_sach_rong(self):
        assert prefilter_candidates(_frame(BOX), np.zeros((0, 0), np.uint8)) == []

    def test_template_lon_hon_frame_van_khong_no(self):
        frame = _frame(BOX)
        big = np.full((SHAPE[0] * 2, SHAPE[1] * 2, 3), 120, np.uint8)
        assert prefilter_candidates(frame, big, top_k=3) == []


class TestVatDaiManh:
    """Vật dài/mảnh (cây bút, cái thìa) — cổng cũ đòi CẢ 2 cạnh ≥ 24 px nên không bao giờ lưu mẫu.

    Đo trên pixel thật 29-10: người dùng lo "lấy cây bút thì chết dở" — đúng, bút 120×14 bị loại.
    Nay dùng DIỆN TÍCH làm chuẩn (≥ 600 px²) + cạnh ngắn ≥ 8 px.
    """

    def test_cay_but_manh_duoc_chap_nhan(self):
        pen = (100, 100, 220, 114)          # 120×14 = 1680 px²
        assert signature_quality_ok(pen, _mask(pen)) is True

    def test_o_rac_van_bi_loai(self):
        junk = (300, 300, 320, 320)         # 20×20 = 400 px² (< 600)
        assert signature_quality_ok(junk, _mask(junk)) is False

    def test_but_qua_nho_bi_loai(self):
        tiny = (100, 100, 160, 110)         # 60×10 = 600 px² nhưng... cạnh 10 ≥ 8 → đạt; dùng 60×6
        assert signature_quality_ok(tiny, _mask(tiny)) is True
        tiny2 = (100, 100, 140, 106)        # 40×6 → cạnh 6 < 8
        assert signature_quality_ok(tiny2, _mask(tiny2)) is False


class TestCatDaiMepKhung:
    """05-11-2026: vật bị khung cắt vẫn phải học được đặc trưng (case "vật ở mép biên").

    Bối cảnh: cổng `cham_mep` bỏ MỌI mẫu có mask chạm mép (đặt 04-11 để chặn mask rác 71×10 px),
    nhưng hệ quả là nếu người dùng chọn vật nằm sát/ra mép khung thì `_obj_refs` rỗng vĩnh viễn
    → re-ID không bao giờ nhận lại. Cách sửa: **cắt bỏ dải mép** (nơi SAM 2 vẽ mask rác) rồi
    đánh giá chất lượng trên phần còn thấy.
    """

    @staticmethod
    def _mask(shape, x1, y1, x2, y2):
        m = np.zeros(shape, dtype=bool)
        m[y1:y2, x1:x2] = True
        return m

    def test_cat_bo_dai_mep_va_tra_o_bao_phan_con_lai(self):
        from src.appearance import clip_mask_border

        m = self._mask((480, 640), 100, 300, 400, 480)      # chạm đáy khung
        clean, box = clip_mask_border(m, 640, 480, margin=4)
        assert clean is not None
        assert box == (100, 300, 400, 476)                  # mất đúng 4 px sát đáy
        assert not clean[476:, :].any()

    def test_mask_chi_la_dai_mep_tra_none(self):
        """Mask rác kiểu SAM 2 khi vật đã ra khỏi khung: chỉ còn dải sát mép → không có gì để học."""
        from src.appearance import clip_mask_border

        m = self._mask((480, 640), 434, 477, 505, 480)       # dải 3 px sát đáy
        clean, box = clip_mask_border(m, 640, 480, margin=4)
        assert clean is None and box is None

    def test_mask_rong_tra_none(self):
        from src.appearance import clip_mask_border

        clean, box = clip_mask_border(np.zeros((480, 640), bool), 640, 480)
        assert clean is None and box is None


class TestSpreadSelect:
    """Phase 2 (long-term re-ID): cắt top-K phải phủ KHẮP khung và đủ MỌI tỉ lệ.

    Bẫy thật: `candidate_boxes()` sinh ô theo thứ tự hàng-trước + tỉ-lệ-trước, nên bản cũ cắt
    `boxes[:top_k]` ⇒ chỉ lấy dải TRÊN của tỉ lệ nhỏ nhất. Vật vào lại ở góc phải-dưới không có
    ứng viên nào được chấm descriptor ⇒ "không bao giờ nhận lại" dù đặc trưng khớp hoàn hảo.
    """

    TARGETS = {
        "góc trên-trái": (12, 12, 112, 112),
        "góc trên-phải": (528, 12, 628, 112),
        "góc dưới-trái": (12, 368, 112, 468),
        "góc dưới-phải": (528, 368, 628, 468),
        "giữa khung": (270, 190, 370, 290),
    }

    def _luoi(self, scales=(1.0,)):
        """Dựng `pairs` như nhánh lưới của `reid._match_object` (không có điểm NCC ⇒ -1,0)."""
        boxes = candidate_boxes(SHAPE, (100, 100), stride_frac=0.5, scales=scales)
        return [(b, -1.0) for b in boxes]

    @staticmethod
    def _o(chon):
        """Chỉ lấy ô từ kết quả (ô, điểm)."""
        return [b for b, _ in chon]

    def test_cat_dau_danh_sach_bo_sot_nua_duoi_khung(self):
        """KHOÁ BẰNG CHỨNG CỦA BUG: `boxes[:20]` không có ô nào ở nửa dưới khung."""
        cat_dau = [b for b, _ in self._luoi()[:20]]
        assert cat_dau, "lưới rỗng thì test này vô nghĩa"
        assert not any((b[1] + b[3]) / 2 > SHAPE[0] / 2 for b in cat_dau), \
            "thứ tự sinh của `candidate_boxes` đã đổi — đọc lại `spread_select`"

    def test_bon_goc_va_giua_deu_co_ung_vien(self):
        """Yêu cầu của task: 4 góc + giữa khung đều phải có ứng viên được chấm."""
        chon = self._o(spread_select(self._luoi(), 20, SHAPE))
        for ten, o in self.TARGETS.items():
            assert any(_iou(b, o) >= 0.3 for b in chon), f"không có ứng viên nào chồng lên {ten}"

    def test_moi_ti_le_deu_co_mat(self):
        chon = self._o(spread_select(self._luoi(scales=(0.75, 1.0, 1.5)), 27, SHAPE))
        widths = {round(b[2] - b[0]) for b in chon}
        assert {75, 100, 150} <= widths

    def test_ngan_sach_san_xuat_k20_phu_du_9_o_luoi(self):
        """Ngân sách THẬT (`obj_top_k = 20`) phải phủ 9 ô lưới VÀ có cỡ ĐÚNG ở gần như mọi ô.

        Review 30-11 (P1/P2): bản chỉ luân phiên theo vùng cho **18/1/1** — cỡ đúng (1,0) chỉ có ở
        **1/9** ô lưới, và cùng vật ở 4 góc cho IoU 0,21–0,25 vì ô chấm lệch cỡ ⇒ descriptor gồm cả
        nền. Đếm theo (vùng, cỡ) cho **10/9/1**: cỡ 1,0 có ở **8/9** ô.
        """
        pairs = self._luoi(scales=(0.75, 1.0, 1.5))
        chon = self._o(spread_select(pairs, 20, SHAPE))
        o_luoi = {self._o_luoi(b) for b in chon}
        assert len(o_luoi) == 9, f"chỉ phủ {len(o_luoi)}/9 ô lưới"
        assert {75, 100, 150} <= {round(b[2] - b[0]) for b in chon}, "có cỡ ô bị cỡ khác nuốt mất"
        co_dung = {self._o_luoi(b) for b in chon if round(b[2] - b[0]) == 100}
        assert len(co_dung) >= 8, f"cỡ đúng chỉ có ở {len(co_dung)}/9 ô lưới"

    @staticmethod
    def _o_luoi(b):
        """Ô lưới 3x3 của tâm ô `b` (nguồn độc lập với code đang test)."""
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return (min(2, max(0, int(cx * 3 / SHAPE[1]))), min(2, max(0, int(cy * 3 / SHAPE[0]))))

    def test_khu_trung_o_truoc_khi_boc(self):
        """Một ô trùng không được chiếm 2 suất `k`, và phải giữ **điểm CAO NHẤT** của ô đó.

        Kiểm cả hai thứ tự: giữ "điểm của bản ghi CUỐI" cũng qua được ca đầu, nên phải có ca thứ
        hai mới khoá đúng luật (review 30-11 vòng 2: chính kiểu test nửa vời này làm "sửa mà không
        khoá").
        """
        o = (5, 5, 15, 15)
        khac = (100, 100, 120, 120)
        for pairs in ([(o, -1.0), (o, 0.9), (khac, 0.5)],
                      [(o, 0.9), (o, -1.0), (khac, 0.5)]):
            chon = spread_select(pairs, 5, SHAPE)
            assert self._o(chon) == [o, khac], "ô trùng vẫn chiếm 2 suất"
            assert chon[0][1] == 0.9, "ô trùng phải giữ điểm CAO NHẤT, không phải điểm bản ghi cuối"

    def test_vat_gan_bang_khung_khong_lam_hong_luot_phu(self):
        """Vật gần bằng khung (mọi ô rơi vào 1 ô lưới) ⇒ không ném, không lặp, không quá `k`."""
        pairs = [(b, -1.0) for b in candidate_boxes(SHAPE, (600, 400), stride_frac=0.5)]
        chon = spread_select(pairs, 20, SHAPE)
        assert 0 < len(chon) <= 20

    def test_khong_qua_k_va_khong_roi_rong(self):
        pairs = self._luoi(scales=(0.75, 1.0, 1.5))
        assert len(spread_select(pairs, 7, SHAPE)) <= 7
        assert spread_select([], 20, SHAPE) == []
        assert spread_select(pairs, 0, SHAPE) == []

    def test_khong_phu_thuoc_thu_tu_dau_vao(self):
        """Đảo `pairs` không được đổi tập ô được chọn (điểm hoà ⇒ xếp theo vị trí, không theo thứ tự)."""
        pairs = self._luoi(scales=(0.75, 1.0, 1.5))
        a = [tuple(int(v) for v in b) for b in self._o(spread_select(pairs, 15, SHAPE))]
        b = [tuple(int(v) for v in x) for x in self._o(spread_select(pairs[::-1], 15, SHAPE))]
        assert a == b

    def test_uu_tien_diem_cao_trong_tung_vung(self):
        """Trong CÙNG một ô lưới, ô có điểm NCC cao phải được chọn trước (xếp hạng theo điểm thật)."""
        tot = (200, 200, 300, 300)          # ô giữa khung, điểm cao
        kem = (210, 210, 310, 310)         # cùng ô lưới, lệch 10 px, điểm thấp
        chon = spread_select([(kem, 0.10), (tot, 0.90)], 1, SHAPE)
        assert self._o(chon) == [tot]

    def test_khung_nho_khong_no(self):
        """Frame nhỏ (fixture 96x96) vẫn chạy được và ô nằm trong khung."""
        pairs = [(b, -1.0) for b in candidate_boxes((96, 96), (20, 20), stride_frac=0.5)]
        chon = self._o(spread_select(pairs, 12, (96, 96)))
        assert chon
        for x1, y1, x2, y2 in chon:
            assert 0 <= x1 < x2 <= 96 and 0 <= y1 < y2 <= 96
