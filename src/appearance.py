"""
Đặc trưng vật thể dùng cho tái nhận diện khi đối tượng KHÔNG có khuôn mặt (ticket 10).

Chức năng: biến vùng mask của đối tượng (từ SAM 2) thành một vector "dấu vân tay" để so
    khớp cosine giữa các frame, và sinh danh sách ô ứng viên để tìm lại khi mất dấu.
    Vector gồm 2 khối bù trừ nhau (đo tại `docs/research/06` §4.2):
      - covariance 5x5 trên [x, y, B, G, R] — bắt cấu trúc/hoa văn (tách "cùng màu khác
        hoa văn" rất mạnh: cosine 0.061);
      - histogram HSV trong mask — bắt màu (tách "khác màu": 0.382, chỗ covariance yếu).
Input : frame BGR uint8 (H, W, 3) + mask bool/uint8 cùng kích thước frame.
Output: `object_signature` → vector float32 chuẩn hoá L2 (None nếu mask rỗng);
        `candidate_boxes` → list ô (x1, y1, x2, y2) để quét khi mất dấu;
        `mask_to_bbox` → ô bao của mask; `signature_quality_ok` → cổng chất lượng mẫu.
Lưu ý : hàm THUẦN, không dùng model/checkpoint → test chạy ở làn nhanh. KHÔNG import
        `src.reid` (chiều phụ thuộc là reid → appearance) để tránh import vòng.
"""
from typing import Optional, Sequence, Tuple

import cv2
import numpy as np

# Số bin histogram HSV (H x S) — 8x8 đủ mịn cho vùng nhỏ mà vẫn nhẹ (đo ~1 ms/vùng).
DEFAULT_HIST_BINS = 8
# Cổng chất lượng mẫu: cạnh nhỏ nhất + DIỆN TÍCH.
# Trước đây đòi cả 2 cạnh ≥ 24 px → vật DÀI/MẢNH (cây bút 120×14, cái thìa, dây) KHÔNG BAO GIỜ
# lưu được mẫu → re-ID chết ngay từ đầu (đo thật 29-10). Nay dùng diện tích làm chuẩn chính;
# cạnh ngắn chỉ để loại ô rác (click nhầm).
DEFAULT_MIN_SIDE = 8          # cạnh ngắn tối thiểu (px) — đủ để biết không phải ô rác
DEFAULT_MIN_AREA = 600       # diện tích mask tối thiểu (px²) — dưới mức này đặc trưng quá nhiễu
DEFAULT_MIN_FILL = 0.5
# Dải sát mép khung (px) bị coi là "vùng rác": khi vật đi ra mép, SAM 2 vẽ mask thành dải
# mỏng bám viền khung (đo 04-11: 71×10 px trong khi vật thật 220×204).
EDGE_MARGIN = 4
# Quét lưới khi mất dấu: bước = 0.5 cạnh vật, 3 tỉ lệ quanh kích thước đã biết.
DEFAULT_STRIDE_FRAC = 0.5
DEFAULT_SCALES: Tuple[float, ...] = (0.75, 1.0, 1.5)
# Trọng số 2 khối trong vector ghép (bằng nhau: chưa có số đo biện minh cho lệch).
DEFAULT_WEIGHT_COV = 0.5
DEFAULT_WEIGHT_HIST = 0.5
# Tầng 1 của cascade tìm lại: NCC trên frame thu nhỏ, chỉ giữ top-K cho tầng đắt.
# Chấm descriptor cho cả 348 ô đo được 323 ms → lọc trước để chỉ còn ~20 ô (mục tiêu < 50 ms).
DEFAULT_PREFILTER_TOP_K = 20
DEFAULT_PREFILTER_DOWNSCALE = 4
DEFAULT_PREFILTER_MIN_SCORE = 0.05


def mask_to_bbox(mask: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    """Ô bao (x1, y1, x2, y2) của mask; None nếu mask rỗng.

    Dùng `nonzero` thay `cv2.boundingRect` để không phụ thuộc kiểu dữ liệu mask
    (bool từ SAM 2 hay uint8 0/255) và để test thuần numpy.
    """
    ys, xs = np.nonzero(np.asarray(mask).astype(bool))
    if xs.size == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def clip_mask_border(mask: np.ndarray, frame_w: int, frame_h: int,
                    margin: int = EDGE_MARGIN):
    """Cắt bỏ dải sát mép khung khỏi mask → (mask sạch, bbox) hoặc (None, None).

    Vì sao cần (05-11-2026): vật nằm sát/ra mép khung là case bắt buộc phải bám được, nhưng
    cổng `cham_mep` cũ bỏ TOÀN BỘ mẫu có mask chạm mép ⇒ `_obj_refs` rỗng vĩnh viễn ⇒ re-ID
    không bao giờ nhận lại (bug thật `demoip_1105-131222`: mất dấu 85%).
    Cách đúng: bỏ đúng **dải mép** (nơi sinh mask rác) rồi đánh giá chất lượng trên phần
    còn thấy — vật bị cắt một nửa vẫn đủ đặc trưng, còn dải rác 3–4 px thì không còn gì.
    """
    m = np.asarray(mask).astype(bool).copy()
    if m.ndim != 2 or m.size == 0:
        return None, None
    mg = max(0, int(margin))
    if mg:
        m[:mg, :] = False
        m[max(0, m.shape[0] - mg):, :] = False
        m[:, :mg] = False
        m[:, max(0, m.shape[1] - mg):] = False
    box = mask_to_bbox(m)
    if box is None:
        return None, None
    # Kẹp ô bao vào trong khung (mask có thể do nguồn khác kích thước khung khai báo)
    x1, y1, x2, y2 = box
    x2, y2 = min(x2, int(frame_w)), min(y2, int(frame_h))
    x1, y1 = max(0, min(x1, x2 - 1)), max(0, min(y1, y2 - 1))
    # Trả mask ở TOẠ ĐỘ KHUNG (không crop) — `object_signature(frame, mask)` và
    # `signature_quality_ok` đều index frame bằng mask full-frame.
    if not m[y1:y2, x1:x2].any():
        return None, None
    return m, (x1, y1, x2, y2)


def signature_quality_ok(bbox, mask, min_side: int = DEFAULT_MIN_SIDE,
                         min_fill: float = DEFAULT_MIN_FILL,
                         min_area: int = DEFAULT_MIN_AREA) -> bool:
    """Cổng chất lượng mẫu/ứng viên: đủ DIỆN TÍCH, mask chiếm đủ tỉ lệ trong ô, và không phải ô rác.

    Dùng diện tích (không phải "cả 2 cạnh ≥ 24 px") để vật dài/mảnh như CÂY BÚT vẫn lưu được mẫu.
    `min_fill` chặn trường hợp vật bị che phần lớn: đặc trưng tính trên phần còn thấy sẽ mô tả
    "vật cản" chứ không phải vật (bài học từ ngưỡng mặt ở ADR-0003).
    """
    if bbox is None:
        return False
    x1, y1, x2, y2 = [int(v) for v in bbox]
    if x2 - x1 < min_side or y2 - y1 < min_side:
        return False
    m = np.asarray(mask).astype(bool)
    h, w = m.shape[:2]
    x1c, y1c = max(0, x1), max(0, y1)
    x2c, y2c = min(w, x2), min(h, y2)
    if x2c <= x1c or y2c <= y1c:
        return False
    sub = m[y1c:y2c, x1c:x2c]
    if int(sub.sum()) < int(min_area):
        return False
    return bool(sub.mean() >= float(min_fill))


def object_signature(frame: np.ndarray, mask: np.ndarray,
                     hist_bins: int = DEFAULT_HIST_BINS,
                     weight_cov: float = DEFAULT_WEIGHT_COV,
                     weight_hist: float = DEFAULT_WEIGHT_HIST) -> Optional[np.ndarray]:
    """Vector đặc trưng (float32, chuẩn hoá L2) của vùng mask trong frame; None nếu rỗng.

    Toạ độ x/y được chuẩn hoá theo ô bao (chia cạnh) nên đặc trưng BẤT BIẾN với vị trí
    và tỉ lệ: cùng vật ở xa camera hay chỗ khác trong khung vẫn cho vector gần nhau.
    """
    bbox = mask_to_bbox(mask)
    if bbox is None:
        return None
    m_full = np.asarray(mask).astype(bool)
    x1, y1, x2, y2 = bbox
    m = m_full[y1:y2, x1:x2]
    if not m.any():
        return None
    roi = frame[y1:y2, x1:x2]

    # --- Khối 1: covariance 5x5 của [x_norm, y_norm, B, G, R] trên các pixel thuộc mask ---
    ys, xs = np.nonzero(m)
    h, w = roi.shape[:2]
    feats = np.stack([
        xs / max(w - 1, 1),
        ys / max(h - 1, 1),
        roi[..., 0][m] / 255.0,
        roi[..., 1][m] / 255.0,
        roi[..., 2][m] / 255.0,
    ]).astype(np.float32)
    cov = np.cov(feats).ravel()
    cov = _l2(cov)

    # --- Khối 2: histogram HSV trong mask ---
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], (m.astype(np.uint8) * 255),
                        [hist_bins, hist_bins], [0, 180, 0, 256]).ravel().astype(np.float32)
    hist = _l2(hist)

    sig = np.concatenate([cov * float(weight_cov), hist * float(weight_hist)])
    return _l2(sig).astype(np.float32)


def candidate_boxes(frame_shape, size: Sequence[int],
                    stride_frac: float = DEFAULT_STRIDE_FRAC,
                    scales: Sequence[float] = DEFAULT_SCALES
                    ) -> list:
    """Danh sách ô ứng viên (x1, y1, x2, y2) phủ khắp frame để tìm lại đối tượng.

    `size` = (rộng, cao) của vật ở lần thấy cuối; quét nhiều tỉ lệ quanh kích thước đó vì
    khi quay lại vật có thể gần/xa camera hơn. Ô luôn nằm trọn trong frame.
    """
    height, width = int(frame_shape[0]), int(frame_shape[1])
    w0, h0 = max(1, int(size[0])), max(1, int(size[1]))
    boxes = []
    for scale in scales:
        w = min(width, max(1, int(round(w0 * float(scale)))))
        h = min(height, max(1, int(round(h0 * float(scale)))))
        step_x = min(w, max(1, int(round(w * float(stride_frac)))))
        step_y = min(h, max(1, int(round(h * float(stride_frac)))))
        xs = list(range(0, max(width - w, 0) + 1, step_x))
        ys = list(range(0, max(height - h, 0) + 1, step_y))
        if xs[-1] != width - w:      # thêm ô sát mép phải để không bỏ sót vật ở biên
            xs.append(max(width - w, 0))
        if ys[-1] != height - h:     # tương tự cho mép dưới
            ys.append(max(height - h, 0))
        boxes.extend((x, y, x + w, y + h) for y in ys for x in xs)
    return boxes


def spread_select(pairs, k: int, frame_shape, grid: int = 3) -> list:
    """Chọn tối đa `k` ô ứng viên có mặt ở MỌI vùng khung và MỌI cỡ ô.

    Vì sao cần: `candidate_boxes()` sinh ô theo thứ tự **tỉ lệ trước**, rồi **hàng trước**
    (`for y ... for x ...`), nên cắt đầu danh sách `boxes[:top_k]` chỉ lấy dải TRÊN của tỉ lệ ĐẦU
    TIÊN: các tỉ lệ sau và nửa dưới khung không bao giờ được chấm descriptor. Đo trên frame
    640x480, `stride_frac = 0,5`, `top_k = 20`:

    - vật `150x300` (78 ô, 3 tỉ lệ 44/24/10 ô): `boxes[:20]` = **20/20 ô** là tỉ lệ nhỏ nhất
      (112x225), `y2` tối đa **337** ⇒ chỉ phủ **6/9 ô lưới 3x3** (hai hàng trên), không có ô nào
      ở hàng dưới khung, và **không** có ô nào của tỉ lệ 1,0 hay 1,5;
    - vật `100x100` (348 ô): `boxes[:20]` = **20/20 ô** (75x75), `y2` tối đa **113** ⇒ chỉ phủ
      **3/9 ô lưới** (đúng hàng trên).

    ⇒ vật vào lại ở nửa dưới khung **không nằm trong** danh sách chấm điểm, nên không có cách nào
    được nhận lại dù đặc trưng khớp hoàn hảo.

    Cách làm — BA lượt bốc, mỗi lượt một thứ tự ưu tiên khác nhau:

    1. **Phủ Ô LƯỚI trước** (mỗi ô `grid x grid` một suất) ⇒ không vùng khung nào bị bỏ;
    2. **Phủ CỠ Ô** (mỗi tỉ lệ một suất) ⇒ tỉ lệ lớn không bị tỉ lệ nhỏ "nuốt" (cùng lý do đã tách
       `per_scale_k` trong `prefilter_candidates`);
    3. **Luân phiên theo VÙNG**, và trong mỗi vùng thì ưu tiên **CỠ ÍT ĐƯỢC DÙNG NHẤT** của chính
       vùng đó: mỗi vòng bốc một ô cho mỗi ô lưới, nên một vùng không "nuốt" hết suất của vùng khác
       và cỡ đúng không bị dồn về một chỗ;
    trong một nhóm (ô lưới, cỡ ô) luôn lấy điểm CAO NHẤT trước ⇒ xếp hạng vẫn theo điểm khớp thật,
    không phải theo thứ tự sinh (bộ sinh lưới không có điểm NCC: `score = -1.0` cho mọi ô).

    **Giới hạn phải nói kèm:** `k` nhỏ hơn số nhóm (3 tỉ lệ × 9 ô = 27 ở `grid = 3`) thì KHÔNG thể
    phủ hết. Đo với `k = obj_top_k = 20`, frame 640x480, vật `100x100`, 3 tỉ lệ: **20 ô, phủ 9/9 ô
    lưới, phân bố theo cỡ 10/9/1** — cỡ 1,0 (cỡ đúng) có ở **8/9** ô lưới. Hệ quả còn lại, đo cùng
    cấu hình: cùng vật ở 4 góc, ô chấm gần nhất chỉ đạt IoU **0,54 / 0,29 / 0,34 / 0,25** (góc
    trên-trái / trên-phải / dưới-trái / dưới-phải) — với **một** tỉ lệ thì 0,38 / 0,46 / 0,38 / 0,42.
    Nghĩa là: "đủ vùng + đủ cỡ" KHÔNG bảo đảm "có ô trùng khít vật ở mọi vị trí" — muốn thế phải
    tăng `obj_top_k` hoặc giảm `stride_frac`, cả hai đều đắt tuyến tính.

    `pairs`: dãy (ô, điểm), ô giữ nguyên kiểu gốc (tuple số nguyên) vì downstream cắt ảnh bằng
    `frame[y1:y2, x1:x2]`. Trả list **(ô, điểm)** — giữ điểm gốc để nơi gọi còn dùng (cổng NCC,
    `_filter_by_radius` đều cần cặp). Ô trùng được KHỬ trước khi bốc (giữ điểm cao nhất), nên mỗi ô
    xuất hiện tối đa một lần.
    """
    k = int(k)
    if k <= 0 or not pairs:
        return []
    height, width = int(frame_shape[0]), int(frame_shape[1])
    grid = max(1, int(grid))
    # Khử trùng Ô trước khi nhóm: `candidate_boxes()` không sinh ô trùng, nhưng nơi gọi KHÔNG được
    # giả định điều đó (nhánh template gộp từ nhiều nguồn) — một ô trùng chiếm 2 suất `k` là mất
    # một vùng khung khác.
    tot_nhat: dict = {}
    for box, score in pairs:
        khoa = (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
        if khoa not in tot_nhat or float(score) > tot_nhat[khoa][0]:
            tot_nhat[khoa] = (float(score), box)
    items = [(box, diem) for diem, box in tot_nhat.values()]
    groups: dict = {}
    for idx, (box, score) in enumerate(items):
        x1, y1, x2, y2 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        col = min(grid - 1, max(0, int(cx * grid / max(width, 1))))
        row = min(grid - 1, max(0, int(cy * grid / max(height, 1))))
        key = (round(x2 - x1), round(y2 - y1), row, col)
        groups.setdefault(key, []).append((float(score), idx))
    w_cell, h_cell = width / grid, height / grid
    for key in groups:
        # Điểm cao trước; hoà điểm (bộ sinh lưới: mọi ô đều -1,0) thì ô GẦN TÂM Ô LƯỚI nhất trước —
        # KHÔNG theo thứ tự sinh. Hai lý do: (a) kết quả không phụ thuộc việc `pairs` bị đảo/trộn;
        # (b) nếu bốc ô ở góc trên-trái của từng ô lưới thì ứng viên dồn về góc, và vật ở góc phải
        # của ô đó (cách 100 px) không có ô nào chồng lên — đo thật ở test `TestSpreadSelect`.
        groups[key].sort(key=lambda t: (
            -t[0],
            ((float(items[t[1]][0][0]) + float(items[t[1]][0][2])) / 2.0
             - (key[3] + 0.5) * w_cell) ** 2
            + ((float(items[t[1]][0][1]) + float(items[t[1]][0][3])) / 2.0
               - (key[2] + 0.5) * h_cell) ** 2,
            float(items[t[1]][0][1]), float(items[t[1]][0][0])))
    diem_tot_nhat = {key: groups[key][0][0] for key in groups}
    out: list = []
    da_lay: set = set()

    theo_cell: dict = {}
    for key in groups:
        theo_cell.setdefault((key[2], key[3]), []).append(key)
    cell_order = sorted(theo_cell, key=lambda c: (-max(diem_tot_nhat[q] for q in theo_cell[c]), c))
    theo_co: dict = {}
    for key in groups:
        theo_co.setdefault(key[:2], []).append(key)

    # Sổ đếm "đã bốc bao nhiêu ô của mỗi CỠ trong từng VÙNG" + tâm các ô đã bốc của vùng — phải mở
    # TRƯỚC lượt 1, nếu không lượt 3 tưởng vùng nào cũng chưa dùng cỡ nào và lại chọn cỡ nhỏ nhất
    # (đo 30-11: quên đếm ⇒ phân bố 18/1/1 y như bản hỏng, đúng bẫy "sửa mà không khoá bằng test").
    da_dung: dict = {cell: {} for cell in cell_order}
    da_chon: dict = {cell: [] for cell in cell_order}

    def _ghi(cell, key, idx) -> None:
        da_dung[cell][key[:2]] = da_dung[cell].get(key[:2], 0) + 1
        x1, y1, x2, y2 = (float(v) for v in items[idx][0])
        da_chon[cell].append(((x1 + x2) / 2.0, (y1 + y2) / 2.0))

    def _boc_dau(cell, key) -> bool:
        """Bốc ô TỐT NHẤT của nhóm `key` (điểm cao trước) trong vùng `cell`."""
        for _diem, idx in groups[key]:
            if idx in da_lay:
                continue
            da_lay.add(idx)
            out.append((items[idx][0], _diem))
            _ghi(cell, key, idx)
            return True
        return False

    # Lượt 1 — PHỦ Ô LƯỚI: mỗi ô `grid x grid` (kể cả 4 góc và giữa khung) một suất.
    for cell in cell_order:
        if len(out) >= k:
            break
        for key in sorted(theo_cell[cell], key=lambda q: (-diem_tot_nhat[q], q)):
            if _boc_dau(cell, key):
                break
    # Lượt 2 — PHỦ CỠ Ô: mỗi tỉ lệ một suất (tỉ lệ lớn không bị tỉ lệ nhỏ nuốt).
    for co in sorted(theo_co, key=lambda c: (-max(diem_tot_nhat[q] for q in theo_co[c]), c)):
        if len(out) >= k:
            break
        for key in sorted(theo_co[co], key=lambda q: (-diem_tot_nhat[q], q)):
            if _boc_dau((key[2], key[3]), key):
                break

    def _boc_can_bang(cell):
        """Chọn ô cho vùng `cell` theo CỠ ít dùng nhất của vùng đó (rồi điểm cao, rồi khoá nhóm).

        Điểm hoà hết (−1,0 ở nhánh lưới) thì vẫn tất định vì tiêu chí cuối là khoá nhóm.
        """
        nhom = theo_cell[cell]
        it_nhat = min(da_dung[cell].get(q[:2], 0) for q in nhom)
        for key in sorted((q for q in nhom if da_dung[cell].get(q[:2], 0) == it_nhat),
                          key=lambda q: (-diem_tot_nhat[q], q)):
            if _boc_dau(cell, key):
                return True
        return False

    # Lượt 3 — phần ngân sách còn lại: mỗi vòng một ô cho mỗi vùng (đừng để một vùng nuốt hết),
    # và trong một vùng thì ưu tiên cỡ chưa được dùng (xem `_boc_can_bang`).
    while len(out) < k:
        them = 0
        for cell in cell_order:
            if len(out) >= k:
                break
            if _boc_can_bang(cell):
                them += 1
        if them == 0:         # hết ô ở mọi nhóm
            break
    return out


def _l2(v: np.ndarray) -> np.ndarray:
    """Chuẩn hoá L2; vector toàn 0 giữ nguyên (tránh chia 0)."""
    v = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v if n == 0.0 else (v / n).astype(np.float32)


def _response_peaks(resp: np.ndarray, k: int, sep: int) -> list:
    """Lấy tối đa `k` đỉnh NCC cách nhau ít nhất `sep` pixel (NMS thủ công, không cần scipy)."""
    flat = resp.ravel()
    order = np.argsort(flat)[::-1]
    picked = []
    width = resp.shape[1]
    for idx in order[:max(k * 8, 32)]:
        y, x = divmod(int(idx), width)
        if all(abs(x - px) > sep or abs(y - py) > sep for _, px, py in picked):
            picked.append((float(flat[idx]), x, y))
        if len(picked) >= k:
            break
    return picked


def prefilter_candidates(frame: np.ndarray, template: np.ndarray,
                         top_k: int = DEFAULT_PREFILTER_TOP_K,
                         scales: Sequence[float] = DEFAULT_SCALES,
                         downscale: int = DEFAULT_PREFILTER_DOWNSCALE,
                         min_score: float = DEFAULT_PREFILTER_MIN_SCORE,
                         with_scores: bool = False
                         ) -> list:
    """Tầng 1 của cascade tìm lại: ô ứng viên RẺ bằng NCC trên frame thu nhỏ.

    Ý tưởng mượn từ SPLT (skim cascade), TLD (cascade lọc rẻ trước) và KeepTrack (lấy cực
    đại cục bộ của score map): chấm descriptor đắt cho toàn bộ lưới là quá phí (đo 323 ms
    cho 348 ô), nên lọc bằng tương quan mẫu (rất rẻ trên ảnh xám đã thu nhỏ) rồi chỉ giữ
    `top_k` ô cho tầng chấm điểm đắt (`object_signature`).

    Input : frame BGR/gray; template = ảnh cắt của vật ở lần thấy cuối (cùng số kênh frame).
    Output: list ô (x1, y1, x2, y2) sắp giảm dần theo điểm NCC; nếu `with_scores=True`
            trả list (ô, điểm NCC) — điểm này dùng được cho vật ít texture-màu (vật đen)
            vì nó dựa trên **hình dạng/hoa văn** chứ không dựa trên histogram màu.
            List rỗng nếu template rỗng hoặc lớn hơn frame ở mọi tỉ lệ.
    """
    if template is None or getattr(template, "size", 0) == 0:
        return []
    height, width = frame.shape[:2]
    step = max(1, int(downscale))
    # Frame nhỏ (vd fixture 96x96 trong test): thu nhỏ 4x thì còn <60 px → NCC vô nghĩa
    # (đo: ô đúng chỉ 0,63 thay vì ~1,0). Giảm mức thu nhỏ để giữ độ phân giải tương đối.
    if min(height, width) < 200:
        step = max(1, step // 2)
    gray = frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    tpl_gray = template if template.ndim == 2 else cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (max(1, width // step), max(1, height // step)),
                       interpolation=cv2.INTER_AREA)
    tpl_h, tpl_w = tpl_gray.shape[:2]
    scales = tuple(scales) or (1.0,)
    # Mỗi tỉ lệ một suất riêng: điểm NCC giữa các tỉ lệ KHÔNG so sánh được với nhau (template đã
    # bị resize), nên nếu gộp rồi NMS xuyên tỉ lệ thì ứng viên đúng cỡ có thể bị ứng viên tỉ lệ
    # khác chồng lên và bị loại oan (đã gặp thật: ô đúng 40x40 bị ô 30x30 loại, lệch 14 px).
    per_scale_k = max(1, int(np.ceil(int(top_k) / len(scales))))
    found = []          # (điểm NCC, ô ở toạ độ gốc)
    for scale in scales:
        bw = int(round(tpl_w * float(scale)))
        bh = int(round(tpl_h * float(scale)))
        sw, sh = max(1, bw // step), max(1, bh // step)
        if sw < 2 or sh < 2 or sw > small.shape[1] or sh > small.shape[0]:
            continue
        tmpl_small = cv2.resize(tpl_gray, (sw, sh), interpolation=cv2.INTER_AREA)
        resp = cv2.matchTemplate(small, tmpl_small, cv2.TM_CCOEFF_NORMED)
        for score, x, y in _response_peaks(resp, per_scale_k, max(2, sw // 2)):
            if score < float(min_score):
                continue
            found.append((score, (x * step, y * step, x * step + bw, y * step + bh)))
    found.sort(key=lambda t: -t[0])
    top = found[: int(top_k)]
    if with_scores:
        return [(box, score) for score, box in top]
    return [box for _score, box in top]
