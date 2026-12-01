"""
Tái nhận diện đối tượng — khuôn mặt (ADR-0003, ticket 09) VÀ đặc trưng vật thể (ticket 10).

Chức năng: giải quyết đúng lỗi demo 2 người — chọn mặt A, A rời khung thì hệ thống báo MẤT DẤU
và **đóng băng** (không để bộ nhớ SAM 2 bám sang mặt B), rồi khi A quay lại thì **tự bám lại đúng A**
nhờ so khớp embedding khuôn mặt.

Ba phần:
1. **Hàm thuần** (`cosine`, `best_match`, `face_quality_ok`, `pick_face_near`) — test không cần model.
2. **`FaceEmbedder`** — bọc YuNet (phát hiện mặt) + SFace (embedding 128-D) của OpenCV;
   model ONNX nằm trong `models/face/` (gitignored), **không thêm dependency Python**.
3. **`ReIdSession`** — máy trạng thái `tracking → lost → reacquiring → tracking`, bọc engine
   (duck-type `start/process`) + embedder (duck-type `detect`).

Input  : frame BGR uint8, bbox đối tượng; engine SAMURAI; embedder khuôn mặt.
Output : `Step(result, state, reid_score, reacquired)` mỗi frame.
Lưu ý  : lúc `lost` **không gọi `engine.process`** — đó chính là cơ chế chặn \"bám sang B\".
         Chỉ nhận lại khi cosine ≥ ngưỡng (ngưỡng phải hiệu chỉnh trên video thật — xem ADR-0003).
"""
from collections import deque
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import cv2
import math
import time

import numpy as np

from src.track_identity import NeoDanhTinh, cos_voi_neo
from src.geometry_guard import GeometricProfile, generate_contrast_points
from src.appearance import (candidate_boxes, clip_mask_border, mask_to_bbox, object_signature,
                            prefilter_candidates, signature_quality_ok, spread_select)

DEFAULT_DETECTOR_PATH = "models/face/face_detection_yunet_2023mar.onnx"
DEFAULT_RECOGNIZER_PATH = "models/face/face_recognition_sface_2021dec.onnx"
# Ngưỡng khởi điểm theo tài liệu OpenCV cho FR_COSINE; PHẢI hiệu chỉnh trên video thật.
DEFAULT_REID_THRESHOLD = 0.363
DEFAULT_MIN_FACE_PX = 40          # cạnh nhỏ nhất của ô mặt để tin là đủ nét
DEFAULT_MIN_DETECT_SCORE = 0.8    # điểm phát hiện mặt tối thiểu
DEFAULT_REF_MAX = 8               # số mẫu tham chiếu giữ lại (deque)
DEFAULT_LOST_AFTER_FRAMES = 2     # mask rỗng liên tiếp bao nhiêu frame thì coi là mất dấu

# Cue tái nhận diện: khuôn mặt / vật thể / cả hai (ticket 10)
CUE_FACE = "face"
CUE_OBJECT = "object"
CUE_BOTH = "both"
DEFAULT_OBJ_THRESHOLD = 0.60      # cổng CHÍNH: cosine đặc trưng vật thể (hiệu chỉnh trên clip thật)
DEFAULT_OBJ_REF_MAX = 8           # số mẫu đặc trưng vật thể giữ lại
DEFAULT_OBJ_MIN_SIDE = 8          # cạnh ngắn tối thiểu (px) — để vật MẢNH (bút, thìa) vẫn lưu được mẫu.
# Lưu ý: trước đây để 24 và nó ĐÈ mất hằng số trong appearance.py → bản sửa "vật mảnh" không có tác dụng.
DEFAULT_OBJ_MIN_FILL = 0.5        # tỉ lệ mask/ô tối thiểu (chặn vật bị che phần lớn)
# Tỉ lệ diện tích TỐI THIỂU của phần mask còn thấy (sau khi cắt dải mép) so với diện tích
# kích thước THẬT (EMA), để vẫn học mẫu khi vật bị khung cắt. Đo: ca rác 71×10 px chỉ còn
# 1,3% diện tích vật thật (220×204) — bị chặn; vật bị cắt nửa còn ~50% — được học.
EDGE_MIN_AREA_FRAC = 0.35
DEFAULT_OBJ_TOP_K = 20            # số ứng viên được chấm descriptor đắt mỗi frame lost
# Cổng NCC cho vật ÍT TEXTURE-MÀU (chai đen...): đo thật 27-10, hai vật đen KHÁC nhau cho
# cosine 1,000 (mù) nhưng NCC 0,897, còn cùng vật thì NCC 1,000. Đặt 0.0 = TẮT cổng (mặc định),
# chỉ bật sau khi hiệu chuẩn trên clip thật.
DEFAULT_OBJ_NCC_MIN = 0.0         # cổng PHỤ (mẫu ảnh) — TẮT mặc định: đo thật cho thấy NCC của ca
# đúng có lúc chỉ 0,55 (176 frame không nhận lại được) và ca sai có lúc 0,74 → không dùng làm cổng.
#   ca ĐÚNG (binh1, vật quay lại đúng) ncc = 0,858; fixture đúng = 1,00
#   4 lần "nhận lại" SAI của người dùng (bám vào bóng đèn thay vì cái ly) ncc = 0,48–0,62
#   → cosine một mình không đủ (li 0,78–0,99 mà vẫn sai), phải có cổng NCC.
DEFAULT_SEARCH_GROW_FRAMES = 12    # số frame lost tìm trong vùng hẹp quanh vị trí cũ trước khi mở rộng
# Nạp template NCC ĐỊNH KỲ: mỗi N frame khi đang bám. Không nạp mỗi frame (bug 29-10: tay/che
# khuất lọt vào mẫu → trôi), nhưng cũng KHÔNG chỉ lần đầu (bug 04-11: vật đổi tư thế/góc →
# NCC của template cũ rơi bằng NCC của vật khác → cascade chọn sai). Đo: MULTi-template +
# multi-signature cho choice 0,94–0,86 trên đúng vật, trong khi 1-template chỉ 0,70 (nền ngưỡng 0,6).
DEFAULT_TEMPLATE_EVERY = 10
DEFAULT_OBJ_TEMPLATES_MAX = 4
# Lưu ý: mẫu tham chiếu (`_obj_refs`) và template NCC (`_obj_templates`) đều phải qua cổng
# "không chạm mép" — mask rác của SAM 2 (đo 04-11: 71×10 / 117×46) làm cos sai lệch
# không lọc được ở tầng chấm điểm (cos(bbox-rác vs vùng-nền) = 0,798!)
DEFAULT_SEARCH_GROW_STEP = 0.25    # bán kính tìm = max(w,h) × (0,75 + 0,25 × (số frame lost − 1))
# TỰ PHỤC HỒI (không cần người dùng bấm r): nếu ô bao NHẢY BẤT THƯỜNG giữa 2 frame (dấu hiệu bám
# sang vật khác), hệ thống tự reset engine + về trạng thái tìm lại, GIỮ ký ức vật (mẫu tham chiếu)
# để tự nhận diện lại. Ngưỡng = bội số của đường chéo ô bao trước đó.
DEFAULT_JUMP_RATIO = 1.5
DEFAULT_RECOVER_COOLDOWN = 3       # số frame tối thiểu giữa 2 lần tự phục hồi (chống rung)
DEFAULT_LOST_SCORE_THRESHOLD = 0.0   # score ≤ 0 → coi như KHÔNG thấy vật (mask hay bị "tưởng tượng")
DEFAULT_REACQUIRE_CONFIRM = 2         # số frame liên tiếp phải khớp cùng một chỗ mới nhận lại
DEFAULT_VERIFY_FRAMES = 2             # số frame kiểm chứng sau khi bám lại (chống bám nhầm nền)
# Cổng NHẬN chấm thêm descriptor của **MASK** ngay frame `engine.start()` (02-12-2026). Lý do đo được
# trên `data/clip_be2.mp4`: 24 lần liền `nhan → xac_minh_truot` cách nhau **đúng 1 bước**, vì cổng
# nhận chấm **ô chữ nhật đặc** (0,752–0,784 > ngưỡng 0,75) còn cổng xác minh chấm **mask SAM**
# (0,630–0,737 < ngưỡng) trên CÙNG bộ nhớ; ca ĐÚNG cho 0,908–0,939 ⇒ biên tách của mask (0,17) rộng
# gấp ~4 lần biên của `box_cos` (0,044). Tắt (`False`) = hành vi trước 02-12 (tái lập số cũ).
DEFAULT_ACCEPT_MASK_CHECK = True
# Sau một lần bị cổng NHẬN loại (`mask_thap`): NGHỈ N bước rồi mới dò lại. Lý do đo được 02-12:
# cổng đó chặn được mask sai (24 → 0 frame) NHƯNG vòng dò lại chỉ dài **2 bước** (`_confirm` cần 2
# frame cùng chỗ, mà `_abandon_reacquire` reset bộ đếm) ⇒ 36 lần `engine.start()` bị VỨT LIỀN trong
# cửa sổ vật vắng 85 bước (~75-97 ms @192, đo lại 02-12). Nghỉ N bước cắt số lần dò mà KHÔNG đổi tiêu chí nhận.
# CÁI GIÁ phải nói kèm: vật thật quay lại ĐÚNG ngay sau một lần bị loại thì nhận lại chậm ≤ N + 2
# bước (đo trên `clip_be2`: ca đúng f338/f344 vẫn nhận — xem artifact 02-12). `0` = hành vi trước
# 02-12 (tái lập số cũ: dò lại ngay bước kế).
# Vì sao ĐÚNG 6: cửa sổ nghỉ thật = N + `reacquire_confirm` (2) = 8 bước; ca ĐÚNG đo được trên
# `clip_be2` (bị loại cuối f329 → nhận f338) là **9 bước** ⇒ N = 6 là N LỚN NHẤT còn giữ được biên
# ≥ 1 bước trên ca đó (N = 7 ⇒ 9 = cửa sổ, biên 0). Đổi `reacquire_confirm` thì phải tính lại N.
DEFAULT_GOI_LAI_NGHI_BUOC = 6

# Cảnh báo khi KHÔNG lưu được mẫu đặc trưng nào cho vật. Trước 05-11 hệ thống im lặng nên người
# dùng tưởng "re-ID dở" trong khi thật ra chưa hề có mẫu nào để so. Ca thật `demoip_1105-131222`:
# ô chọn y2 = 479/480 suốt 48 frame, mask sụp thành dải mỏng sát đáy → `reid_score = -1` ở cả
# 325 frame, mất dấu 85%, "dơ lại vật mà không dính lại".
# Vật nằm sát mép KHÔNG còn bị chặn tuyệt đối (xem `_collect_reference` + `clip_mask_border`).
HINT_CHAM_MEP = (
    "[re-ID] CẢNH BÁO: KHÔNG lưu được mẫu đặc trưng nào cho vật (mask bị khung cắt quá nhiều "
    "hoặc quá nhỏ) ⇒ mất dấu sẽ KHÔNG tự nhận lại được.\n"
    "        → bấm r rồi kéo ô bao TRỌN vật, chừa mép khung (đừng để cạnh ô dính sát biên ảnh)."
)

# --- VETO "nhận lại vào KHUÔN MẶT / ĐẦU" (đo 20–21/11, 3 phiên demo webcam) ---
# Ba phiên liền re-ID nhận lại SAI vào người: vào MẶT (cosine 0,974 / ncc 0,545), vào TRÁN
# (0,734 / 0,423), vào ĐẦU (0,663 / 0,356). Ngưỡng điểm KHÔNG cứu được: ca mặt có ncc 0,545 nằm
# GIỮA dải ca đúng (0,415–0,741). Nhưng có một thông tin MIỄN PHÍ mà hệ chưa dùng: ô chọn ban đầu
# của người dùng KHÔNG phủ mặt (cảnh báo `src/face_guard.py` đã nói đúng) ⇒ "vật" cần tìm không
# phải mặt người ⇒ ứng viên trùm mặt là SAI theo định nghĩa.
# `NGUONG_PHU_MAT`: phần diện tích ô ứng viên bị một mặt phủ. Đặt 0,30 — thấp hơn `face_guard.NGUONG_IOU`
# (0,35) vì ở đây không cần IoU mà chỉ cần "ô này là mặt/đầu". CHƯA hiệu chuẩn trên clip có nhãn
# (CSV cũ không ghi w/h của ô ứng viên) — nếu thấy chặn oan thì tắt bằng `--no-reid-face-veto`.
NGUONG_PHU_MAT = 0.30
# ĐIỀU KIỆN 0 (23-11-2026): ứng viên chỉ bị coi là "mặt" nếu HÌNH HỌC của nó giống hình học mặt.
# Đo phiên `demoip_1123-095901`: remote 103×267 (tỉ lệ w/h **0,39**) giữ cạnh mặt (~0,76) bị veto
# **322 ứng viên** ⇒ hệ "TỰ TÌM LẠI" 160 bước dù vật ở giữa khung. Vật cao 2,5× rộng không thể là
# mặt ⇒ các ngưỡng này chỉ cần đủ rộng để không chặn oan mặt/đầu thật (đầu có tóc: tỉ lệ ~0,8–1,0).
NGUONG_TI_LE_MAT = (0.60, 1.70)        # tỉ lệ (w/h ứng viên) / (w/h mặt)
NGUONG_DIEN_TICH_MAT = (0.40, 6.00)    # diện tích ứng viên / diện tích mặt
# (rộng: ô "cả đầu + mặt" có thể tới ~2× mặt, ô to hơn nữa là thân/người — dây phân biệt thật nằm ở
#  TỈ LỆ KHUNG, không phải diện tích: vật cao 2,5× rộng có tỉ lệ 0,39 so với mặt 0,78 ⇒ bị loại)
HINT_VETO_MAT = (
    "[re-ID] BỎ ứng viên nhận lại vì TRÙNG KHUÔN MẶT/ĐẦU — ô chọn ban đầu không phải mặt người "
    "nên đây là bám nhầm (đo 20–21/11: 3/3 lần nhận lại sai đều vào mặt/trán/đầu).\n"
    "        → nếu bạn ĐANG muốn bám mặt: chọn ô chỉ quanh mặt rồi chạy lại (veto tự tắt khi ô chọn phủ mặt)."
)

STATE_TRACKING = "tracking"
STATE_LOST = "lost"
STATE_REACQUIRING = "reacquiring"


@dataclass
class FaceHit:
    """Một khuôn mặt phát hiện được: bbox (x1,y1,x2,y2), điểm phát hiện, embedding."""

    bbox: Tuple[int, int, int, int]
    score: float
    embedding: np.ndarray


@dataclass
class LostResult:
    """Kết quả giả khi đang mất dấu — duck-type `TrackingResult` để HUD/metrics dùng được."""

    frame_idx: int = 0
    mask: np.ndarray = field(default_factory=lambda: np.zeros((0, 0), dtype=bool))
    bbox: Tuple[int, int, int, int] = (0, 0, 0, 0)
    score: float = 0.0
    elapsed_ms: float = 0.0


def touches_frame_edge(bbox, frame_w, frame_h, margin=2) -> bool:
    """Ô bao có chạm mép khung không (cùng ngưỡng với cổng `cham_mep` khi lưu mẫu).

    Tách thành hàm thuần để test + để cảnh báo sớm lúc NGƯỜI DÙNG CHỌN, thay vì để họ
    mất dấu rồi mới biết hệ thống không thể học đặc trưng của vật.
    """
    if bbox is None:
        return False
    x1, y1, x2, y2 = [int(v) for v in bbox]
    return (x1 <= 1 or y1 <= 1
            or x2 >= int(frame_w) - margin or y2 >= int(frame_h) - margin)


@dataclass
class Step:
    """Kết quả 1 frame của máy trạng thái."""

    result: object
    state: str
    reid_score: float = -1.0     # cosine tốt nhất frame này (-1 = không có ứng viên nào)
    reacquired: bool = False     # True ở đúng frame vừa nhận lại đối tượng
    ncc: float = -1.0            # điểm NCC của ô được chọn (-1 = không dùng NCC / chưa có)
    vetoed: bool = False         # frame này ứng viên bị BỎ vì trùng khuôn mặt/đầu (HUD phải nói rõ)
    # `cos` giữa MASK đang bám và NEO danh tính (`src/track_identity.py`); `None` = chưa đo được
    # (chưa đủ neo / mask rỗng) — KHÔNG phải 0. Plan 21-11-2026: chỉ GHI, chưa hành động.
    track_cos: Optional[float] = None
    # `cos` của MASK so với **bộ nhớ cuộn `_obj_refs`** — CÙNG đại lượng, khác THỜI ĐIỂM (02-12):
    #   • `ly_do=mask_thap` ⇒ chấm ngay frame `engine.start()` của cổng NHẬN (`_mask_cos`);
    #   • `ly_do=xac_minh_truot` ⇒ chấm ở frame KIỂM CHỨNG sau khi nhận lại (`_verify_ok`).
    # Đừng cộng gộp hai nhóm rồi gọi là "cos của cổng xác minh"; `None` = không chấm được / không
    # thuộc hai nhóm trên. 23-11-2026: phải GHI được con số này, vì câu "cổng xác minh có
    # tách được vùng sai không" trước đây chỉ suy luận được (phiên `demoip_1123-101110` nhận lại
    # vào TƯỜNG rồi tracking tới hết phiên ⇒ `_verify_ok` pass 2/2 nhưng không có số nào để soi).
    verify_cos: Optional[float] = None
    # Cosine CAO NHẤT trong số ứng viên của frame này, chấm **TRƯỚC** mọi cổng (veto/NCC/hình học/
    # ngưỡng). 23-11-2026: `reid_score` chỉ là điểm của ứng viên ĐÃ QUA cổng, nên artifact cũ không
    # phân biệt được "bộ sinh không đưa vật vào danh sách" với "cổng chặn" — đúng thứ phải tách
    # trước khi quyết có nên xác minh ứng viên bằng mask hay không.
    cos_truoc_cong: Optional[float] = None
    # Số ứng viên ĐÃ CHẤM `object_signature` ở frame này (sau prefilter NCC). `0` có thể là bộ sinh
    # rỗng, cũng có thể là "mọi ứng viên bị bán kính/NCC loại" ⇒ **phải đọc kèm 2 bộ đếm dưới**
    # (P1 review độc lập 23-11: bản đầu ghi "`0` = bộ sinh rỗng" là SAI).
    cand_n: Optional[int] = None
    # Số ô mà BỘ SINH đưa ra ở frame này (trước `_filter_by_radius` và trước cổng NCC).
    cand_sinh_n: Optional[int] = None
    # Số ứng viên bị CỔNG NCC (`obj_ncc_min`) loại — tách "không có ứng viên" khỏi "cổng chặn".
    cand_ncc_loai: Optional[int] = None
    # 02-12-2026: LÝ DO của quyết định ở frame này. Từ vựng của 4 cổng dùng CHUNG với
    # `quyet_dinh_nhan_lai` (`trung_mat`/`diem_thap`/`hinh_hoc`/`ncc`), cộng 2 nhánh riêng của vòng
    # tìm lại (`bo_sinh_rong`/`ban_kinh`), trạng thái chờ của `_confirm` (`cho_xac_nhan`) và kết cục
    # (`nhan`/`xac_minh_truot`), cộng cổng NHẬN chấm mask ngay frame `start()` (`mask_thap`), và
    # `nghi_goi_lai` = frame LOST **cố ý CHƯA THỬ** (vừa bị cổng nhận loại, đang nghỉ
    # `goi_lai_nghi_buoc`) ⇒ đừng đếm nó vào mẫu số recall.
    # Vì sao phải có: các cột ĐẾM hiện tại chỉ nói "bao nhiêu ứng viên bị
    # loại", **không** nói cổng NÀO giết ứng viên cuối cùng ⇒ câu "FP/FN sinh ở cosine, NCC, hình
    # học hay xác nhận" không trả lời được bằng artifact (đúng P1 của review ngoài 30-11), và không
    # chấm lại được ca "vật ở trong khung mà hệ không nhận lại".
    # TRỐNG có NĂM nghĩa — lọc `ly_do == ""` rồi coi là "frame không tìm lại" là SAI (review 02-12):
    #   (a) frame TRACKING hoặc re-ID tắt;
    #   (b) cue MẶT (`object_on=False`) ⇒ không có vòng chấm descriptor nào;
    #   (c) detector (YOLO-World) thấy vật nhưng `_confirm` chưa đạt ⇒ `ly_do=""` dù đang tìm lại;
    #   (d) có ô mà **không cổng nào đếm được** (`object_signature(...) is None` ⇒ `continue` không
    #       tăng bộ đếm) — đúng loại FN mà cột này sinh ra để phơi; lọc bỏ nó là bỏ sót;
    #   (e) frame ĐẦU của mỗi chuỗi LOST (frame chuyển tracking→lost: mask vừa rỗng, nhánh tracking
    #       `return` trước khi vào vòng tìm lại) — đo 02-12 trên `clip_be2`: 2 frame như vậy
    #       (`frame_idx` 253 và 342) nằm trong nhóm `""`. Đếm `ly_do==""` để suy "số frame đã đi qua
    #       vòng tìm lại" thì hụt đúng số chuỗi LOST. Muốn hết lẫn phải đổi NGỮ NGHĨA cột (chưa làm:
    #       artifact 02-12 sẽ hết so được) — xem ticket trong log.
    ly_do: Optional[str] = None


# ---------- hàm thuần (test không cần model) ----------

def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity giữa 2 vector; vector 0 → 0.0 (không chia cho 0)."""
    a = np.asarray(a, dtype=np.float32).ravel()
    b = np.asarray(b, dtype=np.float32).ravel()
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def best_match(refs: Sequence[np.ndarray], emb: np.ndarray) -> float:
    """Cosine lớn nhất giữa `emb` và tập tham chiếu; -1.0 nếu tập rỗng.

    Lấy max trên toàn tập là bắt buộc: đo thật cùng 1 người, mặt nhỏ 42x62px, cosine so
    một mốc chỉ 0.20-0.72 — so với 1 mẫu duy nhất sẽ trượt (xem ADR-0003).
    """
    if not refs:
        return -1.0
    return max(cosine(r, emb) for r in refs)


# -- Phase 4 (30-11): quyết định nhận lại phải TƯỜNG MINH, một thứ tự kiểm duy nhất --
# Trạng thái thứ ba (CONTINUE: "có ứng viên nhưng chưa đủ ⇒ giữ LOST") do `_confirm` thể hiện —
# nó có BỘ ĐẾM frame nên không nằm trong hàm thuần này.
NHAN_LAI = "nhan"        # đủ bằng chứng ⇒ được phép `engine.start()` trên ứng viên này
LOAI_BO = "loai"         # có bằng chứng CHỐNG LẠI ⇒ bỏ ứng viên, không được `engine.start()`


def ncc_dat_cong(ncc, ncc_min: float = 0.0) -> bool:
    """Cổng PHỤ NCC cho MỘT ứng viên — nguồn sự thật duy nhất của luật này.

    `ncc < 0` (và `None`/NaN) là quy ước "bộ sinh KHÔNG có điểm NCC": nhánh lưới
    `candidate_boxes()` dựng ô hình học nên gán `-1.0` cho mọi ô, và `prefilter_candidates()` không
    bao giờ trả điểm < 0 (`min_score = 0,05`) ⇒ giá trị âm không thể là phép đo thật. Vì vậy cổng
    NCC **không áp** cho chúng; `-1.0 >= ncc_min` luôn sai nên nếu áp thì cả nhánh dự phòng là code
    chết (đo 02-12: `cand_sinh_n = 20`, `cand_n = 0` dù ô đúng nằm trong danh sách, descriptor khớp
    1,0).

    Tách hàm riêng (review 30-11, P3) vì luật này từng bị CHÉP HAI LẦN (`quyet_dinh_nhan_lai` và
    cổng đếm `_cand_ncc_loai` trong `_match_object`); chép hai lần là hai lần trôi.
    """
    if ncc_min is None or float(ncc_min) <= 0.0:
        return True                      # cổng TẮT
    if ncc is None:
        return True                      # chưa có điểm
    try:
        gia_tri = float(ncc)
    except (TypeError, ValueError):
        return True
    if not np.isfinite(gia_tri) or gia_tri < 0.0:
        return True                      # sentinel / rác ⇒ không áp cổng
    return gia_tri >= float(ncc_min)


def quyet_dinh_nhan_lai(cos: float, ncc: float, *, cos_min: float, ncc_min: float = 0.0,
                        hinh_hoc_ok: bool = True, trung_mat: bool = False) -> tuple:
    """Trả `(quyết định, lý do)` cho MỘT ứng viên nhận lại.

    Vì sao phải gom về một chỗ (Phase 4): bản cũ rải quyết định ở 4 nơi — `_match_object` trả
    `bbox`, `step` kiểm lại `score`/`ncc`, `_trung_mat` chốt chặn, `_confirm` đếm frame — và
    **hai cổng trong số đó đã lệch nhau**: `_match_object` xử lý sentinel `ncc = -1.0` (không
    áp cổng), còn `step` thì áp `-1.0 >= ncc_min` ⇒ nhánh lưới bị loại ở cổng sau dù cổng đầu
    đã cho qua. Một hàm, một thứ tự, và `ly_do` trả ra để test từng điều kiện độc lập.

    Thứ tự kiểm là thứ tự ĐÃ ĐO (đổi thứ tự là đổi kết quả trên ca biên):
      1. `trung_mat` — ô trùng mặt/đầu của CHÍNH frame này (veto, đo 23-11);
      2. `cos < cos_min` — cổng CHÍNH (cosine đặc trưng), xem `accept_candidate`;
      3. `hinh_hoc_ok` — tỉ lệ w/h + diện tích so với `geo_profile`;
      4. cổng PHỤ NCC, mặc định TẮT, và **không áp cho `ncc < 0`** (sentinel "bộ sinh không
         có điểm" của nhánh lưới `candidate_boxes()`).
    Xác nhận theo THỜI GIAN (`_confirm`, 2 frame cùng chỗ) áp SAU khi hàm này trả `NHAN_LAI` —
    cố ý không gộp vào đây vì nó có trạng thái (bộ đếm frame), còn hàm này phải thuần.
    """
    if trung_mat:
        return LOAI_BO, "trung_mat"
    if cos < float(cos_min):
        return LOAI_BO, "diem_thap"
    if not hinh_hoc_ok:
        return LOAI_BO, "hinh_hoc"
    if not ncc_dat_cong(ncc, ncc_min):
        return LOAI_BO, "ncc"
    return NHAN_LAI, "du_bang_chung"


# ---------- lý do KHÔNG nhận được ứng viên nào (một frame tìm lại) ----------
# Giá trị của `Step.ly_do` (và cột CSV cùng tên); 4 đầu TRÙNG TÊN với lý do của
# `quyet_dinh_nhan_lai` để một cột đọc được cả hai đường ("ứng viên tốt nhất bị cổng nào loại" và
# "cả frame không còn ứng viên").
LY_DO_NHAN = "nhan"                      # đã `engine.start()` trên ứng viên này
LY_DO_CHO_XAC_NHAN = "cho_xac_nhan"      # qua MỌI cổng nhưng `_confirm` chưa đủ frame (trạng thái 3)
LY_DO_XAC_MINH_TRUOT = "xac_minh_truot"  # `_verify_ok` loại chính lần nhận lại vừa rồi
#   ⚠ "cổng xác minh loại" KHÔNG hứa có `verify_cos`: `_verify_ok` trả False mà không chấm được gì
#   khi `object_signature(...) is None` ⇒ dòng CSV có `ly_do = xac_minh_truot` + `verify_cos` TRỐNG.
#   TRỐNG ở đây là "chưa đo", KHÔNG phải "cos ≈ 0" (AGENTS §6: `0/None ≠ đã đo`).
LY_DO_BO_SINH_RONG = "bo_sinh_rong"      # bộ sinh trả 0 ô (không template + không có cỡ vật)
# 02-12-2026: ô ứng viên QUA cổng cosine (chấm trên ô chữ nhật) nhưng mask do `engine.start()` trả về
# không giống vật ⇒ loại NGAY ở frame nhận, không vẽ mask của vùng sai. Đây là giá trị giải thích 24
# lần `nhan → xac_minh_truot` của `clip_be2` (xem `DEFAULT_ACCEPT_MASK_CHECK`).
LY_DO_MASK_THAP = "mask_thap"
# Frame LOST **cố ý** không dò lại vì vừa bị loại ở cổng nhận (`DEFAULT_GOI_LAI_NGHI_BUOC`) — đường
# về `LOST` vẫn chạy, chỉ bỏ phần tìm ứng viên. Đọc đúng: dòng này nghĩa "CHƯA THỬ", KHÔNG phải "đã
# thử mà không thấy vật" ⇒ đừng đếm nó vào mẫu số recall (`ly_do_khong_nhan`).
LY_DO_NGHI_GOI_LAI = "nghi_goi_lai"
LY_DO_BAN_KINH = "ban_kinh"              # có ô, nhưng `_filter_by_radius` bỏ HẾT (vùng tìm còn hẹp)
LY_DO_NCC = "ncc"
LY_DO_TRUNG_MAT = "trung_mat"
LY_DO_DIEM_THAP = "diem_thap"
LY_DO_HINH_HOC = "hinh_hoc"


def ly_do_khong_nhan(*, cand_sinh_n: int, sau_ban_kinh: int, ncc_loai: int = 0,
                     trung_mat: int = 0, diem_thap: int = 0, hinh_hoc: int = 0,
                     qua_cong: int = 0) -> Optional[str]:
    """Lý do frame tìm lại KHÔNG nhận được ứng viên nào — hàm THUẦN, test không cần model.

    Quy ước: trả **cổng SÂU NHẤT mà vẫn còn ứng viên sống rồi bị loại** (không phải cổng loại nhiều
    nhất, cũng không phải cổng đầu tiên). Đây là cái cần đọc khi chẩn "vật ở trong khung mà không
    nhận lại": cổng sâu nhất là bằng chứng CUỐI CÙNG đã chặn vật.

    Thứ tự xét = thứ tự cổng trong `_match_object` đảo ngược (hình học → cosine → veto mặt → NCC),
    cộng hai ca không tới được vòng chấm điểm: bộ sinh rỗng, và bán kính bỏ hết.

    `qua_cong > 0` ⇒ có ứng viên qua MỌI cổng nhưng chưa đủ `reacquire_confirm` frame ⇒
    `cho_xac_nhan`, **không** phải "bị loại" (đọc thành "loại" là biến FN của xác nhận thành phán
    quyết sai của cổng).
    """
    if qua_cong:
        return LY_DO_CHO_XAC_NHAN
    if hinh_hoc:
        return LY_DO_HINH_HOC
    if diem_thap:
        return LY_DO_DIEM_THAP
    if trung_mat:
        return LY_DO_TRUNG_MAT
    if ncc_loai:
        return LY_DO_NCC
    if cand_sinh_n <= 0:
        return LY_DO_BO_SINH_RONG
    if sau_ban_kinh <= 0:
        return LY_DO_BAN_KINH
    return None          # có ô mà không cổng nào đếm được ⇒ CHƯA GIẢI THÍCH ĐƯỢC, không bịa lý do


def accept_candidate(cos: float, ncc: float, cos_min: float, ncc_min: float = 0.0) -> bool:
    """Quyết định NHẬN LẠI một ứng viên — hàm thuần, test không cần model.

    Vì sao cosine là cổng CHÍNH (đo thật 29-10, nhiều lần chạy trên cảnh người dùng):
      - NCC của **ca đúng** dao động rất mạnh: 0,59 / 0,78 / 0,91 / 0,92 (tuỳ góc & nền)
        và lần gần nhất (fast_1029-212010) **suốt 176 frame mất dấu NCC chỉ đạt 0,55** →
        nếu đặt cổng NCC 0,70 thì hệ thống KHÔNG BAO GIỜ nhận lại (đúng như người dùng gặp).
      - NCC của **ca sai** lại có lúc 0,71–0,74 → không thể làm cổng chính.
    Vì vậy: cổng chính = cosine đặc trưng (`cos_min`, mặc định 0,60) + **cổng phụ NCC tuỳ chọn**
    (`ncc_min`, mặc định 0,0 = TẮT). Chống bám nhầm dựa vào: vùng tìm nở dần + xác nhận 2 frame
    + kiểm chứng 2 frame (xem `_filter_by_radius`, `_confirm`, `_verify_ok`).
    """
    # `ncc = -1.0` là QUY ƯỚC "bộ sinh không có điểm NCC" (nhánh lưới `candidate_boxes()` dựng ô
    # hình học, không chấm mẫu ảnh) ⇒ KHÔNG áp cổng NCC: `-1.0 >= ncc_min` luôn sai, làm mọi ứng
    # viên của nhánh dự phòng bị loại, tức nhánh đó là code chết (đo 02-12: `cand_sinh_n = 20`,
    # `cand_n = 0` dù ô đúng nằm trong danh sách và descriptor khớp 1,0). Cổng NCC chỉ có nghĩa
    # với ô CÓ điểm thật. Luật đó nằm ở `quyet_dinh_nhan_lai` để hai cổng không lệch nhau nữa.
    return quyet_dinh_nhan_lai(cos, ncc, cos_min=cos_min, ncc_min=ncc_min)[0] == NHAN_LAI


def _iou(a, b) -> float:
    """IoU 2 ô (x1, y1, x2, y2) — dùng để kiểm tra ứng viên có "cùng một chỗ" không."""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _ncc(template, crop, size: int = 32) -> float:
    """Tương quan mẫu (NCC) giữa 2 ảnh BGR bất kỳ kích thước — về cùng size rồi tính.

    Dùng trong bước KIỂM CHỨNG sau khi bám lại: cosine đặc trưng có thể "đúng giả" với vật
    ít texture (đo 29-10: bám vào bóng đèn vẫn 0,78–0,99) nên phải kiểm thêm mẫu ảnh.
    """
    if template is None or crop is None or getattr(template, "size", 0) == 0 or getattr(crop, "size", 0) == 0:
        return 0.0
    a = cv2.resize(template, (size, size))
    b = cv2.resize(crop, (size, size))
    if a.ndim == 3:
        a = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
    if b.ndim == 3:
        b = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)
    a = a.astype(np.float32) - float(np.mean(a))
    b = b.astype(np.float32) - float(np.mean(b))
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    return float((a * b).sum() / (na * nb)) if na > 0 and nb > 0 else 0.0


def face_quality_ok(bbox, score, min_face_px=DEFAULT_MIN_FACE_PX,
                    min_score=DEFAULT_MIN_DETECT_SCORE) -> bool:
    """Cổng chất lượng: mặt đủ lớn và đủ tin cậy mới dùng làm mẫu / ứng viên.

    Không có cổng này thì embedding của vùng mờ/nhỏ/nhiễu là vô nghĩa (ADR-0003).
    """
    x1, y1, x2, y2 = [float(v) for v in bbox]
    if min(x2 - x1, y2 - y1) < min_face_px:
        return False
    return float(score) >= float(min_score)


def pick_face_near(hits: Sequence[FaceHit], tracked_bbox) -> Optional[FaceHit]:
    """Chọn khuôn mặt có tâm nằm trong bbox đang bám (mẫu tham chiếu phải là của A, không phải B)."""
    if not hits or not tracked_bbox:
        return None
    x1, y1, x2, y2 = [float(v) for v in tracked_bbox]
    best, best_hit = -1.0, None
    for hit in hits:
        bx1, by1, bx2, by2 = [float(v) for v in hit.bbox]
        cx, cy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0
        if x1 <= cx <= x2 and y1 <= cy <= y2 and hit.score > best:
            best, best_hit = hit.score, hit
    return best_hit


# ---------- bọc OpenCV (YuNet + SFace) ----------

class FaceEmbedder:
    """Phát hiện khuôn mặt (YuNet) + trích embedding (SFace). Model tải sẵn trong models/face/."""

    def __init__(self, detector_path=DEFAULT_DETECTOR_PATH, recognizer_path=DEFAULT_RECOGNIZER_PATH,
                 min_face_px=DEFAULT_MIN_FACE_PX, min_score=DEFAULT_MIN_DETECT_SCORE):
        self._min_face_px = min_face_px
        self._min_score = min_score
        # OpenCV 5 in cảnh báo "Targets are not supported by the new graph engine" — vô hại.
        self._detector = cv2.FaceDetectorYN_create(
            detector_path, "", (320, 320), score_threshold=min_score,
            nms_threshold=0.3, top_k=5000,
        )
        self._recognizer = cv2.FaceRecognizerSF_create(recognizer_path, "")

    def detect(self, frame) -> List[FaceHit]:
        """Trả danh sách khuôn mặt đạt cổng chất lượng (sort giảm dần theo điểm)."""
        h, w = frame.shape[:2]
        self._detector.setInputSize((int(w), int(h)))
        _, faces = self._detector.detect(frame)
        if faces is None:
            return []
        hits: List[FaceHit] = []
        for face in faces:
            x, y, fw, fh = [float(v) for v in face[:4]]
            bbox = (int(x), int(y), int(x + fw), int(y + fh))
            score = float(face[-1])
            if not face_quality_ok(bbox, score, self._min_face_px, self._min_score):
                continue
            aligned = self._recognizer.alignCrop(frame, face)
            emb = self._recognizer.feature(aligned).flatten().astype(np.float32)
            hits.append(FaceHit(bbox=bbox, score=score, embedding=emb))
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits


# ---------- máy trạng thái ----------

class ReIdSession:
    """tracking → lost (đóng băng) → reacquiring → tracking. Bọc engine + embedder duck-type."""

    def __init__(self, engine, embedder, threshold=DEFAULT_REID_THRESHOLD,
                 lost_after_frames=DEFAULT_LOST_AFTER_FRAMES, ref_max=DEFAULT_REF_MAX,
                 min_face_px=DEFAULT_MIN_FACE_PX, min_score=DEFAULT_MIN_DETECT_SCORE,
                 enabled=True, cue=CUE_FACE, obj_threshold=DEFAULT_OBJ_THRESHOLD,
                 obj_ref_max=DEFAULT_OBJ_REF_MAX, obj_min_side=DEFAULT_OBJ_MIN_SIDE,
                 obj_min_fill=DEFAULT_OBJ_MIN_FILL, obj_top_k=DEFAULT_OBJ_TOP_K,
                 obj_scales=None, obj_ncc_min=DEFAULT_OBJ_NCC_MIN,
                 lost_score_threshold=DEFAULT_LOST_SCORE_THRESHOLD,
                 reacquire_confirm=DEFAULT_REACQUIRE_CONFIRM,
                 verify_frames=DEFAULT_VERIFY_FRAMES,
                 accept_mask_check=DEFAULT_ACCEPT_MASK_CHECK,
                 goi_lai_nghi_buoc=DEFAULT_GOI_LAI_NGHI_BUOC,
                 search_grow_frames=DEFAULT_SEARCH_GROW_FRAMES,
                 search_grow_step=DEFAULT_SEARCH_GROW_STEP,
                 jump_ratio=DEFAULT_JUMP_RATIO,
                 auto_recover=True, face_veto=None,
                 detector=None, detector_every=3):
        self.engine = engine
        self.embedder = embedder
        # Cue 0 (22-11): TÌM LẠI THEO MÔ TẢ VĂN BẢN (YOLO-World). Đây là cue DUY NHẤT không dựa
        # vào đặc trưng thị giác của vật — nên nó là thứ cứu ca "vật đơn sắc cùng tông nền" khi
        # `cos` bó tay (đo 21-11: mask-cos vùng SAI 0,752–0,989 nằm trong dải ca ĐÚNG).
        # `None` = TẮT (mặc định) ⇒ hành vi cũ giữ nguyên.
        self.detector = detector
        self.detector_every = max(1, int(detector_every))
        self.detector_hits = 0          # số lần detector đề xuất ứng viên được dùng
        self.detector_rejects = 0       # số lần bị cổng hình học loại
        self.threshold = float(threshold)
        self.lost_after_frames = int(lost_after_frames)
        self.min_face_px = min_face_px
        self.min_score = min_score
        self.cue = cue if cue in (CUE_FACE, CUE_OBJECT, CUE_BOTH) else CUE_FACE
        self.obj_threshold = float(obj_threshold)
        self.obj_min_side = int(obj_min_side)
        self.obj_min_fill = float(obj_min_fill)
        self.obj_top_k = int(obj_top_k)
        self.obj_ncc_min = float(obj_ncc_min)
        self.obj_scales = tuple(obj_scales) if obj_scales else None
        self.lost_score_threshold = float(lost_score_threshold)
        self.reacquire_confirm = max(1, int(reacquire_confirm))
        self.verify_frames = max(0, int(verify_frames))
        self.accept_mask_check = bool(accept_mask_check)
        # Số ÂM bị kẹp về 0 (= dò lại ngay) — im lặng, không ném: đây là núm ĐO, không phải núm sân
        # khấu (khác `--max-jump-ratio`, cờ đó chặn tường minh vì 0 sẽ làm MỌI bước bị nghi).
        self.goi_lai_nghi_buoc = max(0, int(goi_lai_nghi_buoc))
        # Đếm `ly_do` theo từng lý do (`{"": không có lý do, "mask_thap": …}`) — `run_info` đọc
        # để phiên tự khai CHI PHÍ tìm lại thay vì phải đọc CSV (P2 review 02-12). Khoá `""` = frame
        # **KHÔNG CÓ LÝ DO**, không phải "frame tracking": gồm cả frame ĐẦU của mỗi chuỗi LOST (xem
        # 5 nghĩa của `Step.ly_do`). KHÔNG reset trong `reset()`: đây là bộ đếm của cả phiên.
        self.ly_do_dem: dict = {}
        # Số bước còn phải NGHỈ trước khi dò lại (đặt khi bị cổng nhận loại, xem `_reacquire`);
        # 0 = được dò. KHÁC `_recover_cooldown` (miễn chấm cú nhảy sau tự phục hồi) — hai đại lượng
        # này đo hai chuyện khác nhau, đừng gộp.
        self._nghi_goi_lai = 0
        self.search_grow_frames = max(1, int(search_grow_frames))
        self.search_grow_step = float(search_grow_step)
        self.jump_ratio = float(jump_ratio)
        self.auto_recover = bool(auto_recover)
        # Duck-type `BoDoMat` (`src/face_guard.py`): có `.detect(frame) -> [(x,y,w,h), …]`.
        # `None` = tắt veto (hành vi cũ). Không bao giờ ném: cảnh báo phụ không được giết phiên.
        self.face_veto = face_veto
        self._ref_phu_mat = False      # ô chọn BAN ĐẦU có phủ mặt không (quyết định veto có hiệu lực)
        self._ref_bbox = None          # ô chọn ban đầu — để đánh giá lại "phủ mặt" về sau (sticky)
        self.veto_mat_n = 0            # số ứng viên bị bỏ vì trùng mặt (để đếm/hiệu chuẩn)
        self.frames_vetoed_since_print = 0   # chống spam HINT_VETO_MAT (in mỗi 20 frame bị veto)
        self._faces_frame = None       # cache khuôn mặt của frame gần nhất (tránh detect 2 lần)
        # NEO danh tính (plan 21-11-2026, `src/track_identity.py`): 3–5 mẫu ĐẦU của vật. Khác
        # `_obj_refs` (rolling, bị thay sạch sau 8 frame TRACKING ⇒ "ký ức" thành vật khác).
        self.neo = NeoDanhTinh()
        self.geo_profile = GeometricProfile()
        self._hint_veto_da_in = False  # đã in HINT_VETO_MAT chưa (reset ở `reset()` — P3 vòng 3)
        self._faces = ()
        self._recover_cooldown = 0
        self._last_bbox = None
        self._confirm_count = 0
        self._confirm_box = None
        self._verify_left = 0
        self._lost_age = 0          # đã mất dấu bao nhiêu frame (để mở rộng vùng tìm dần)
        self._last_center = None    # tâm vật ở lần thấy cuối (mốc để giới hạn vùng tìm)
        # Tâm TIN CẬY = lần thấy cuối mà DANH TÍNH đã được xác nhận (đặc trưng khớp neo). Tách
        # hẳn khỏi `_last_center` (cập nhật ở mọi frame tracking, kể cả frame đang trôi) — xem
        # `_tin_cay_duoc`. Không dùng nó làm mốc cho `_filter_by_radius`: bán kính nở dần quanh
        # "chỗ vừa thấy" là hành vi đã ĐO (29-10) để không nhảy sang vật khác ở góc phòng; đổi mốc
        # là đổi hành vi đó mà chưa có số. Nó phục vụ bằng chứng/kiểm hình học của bước nhận lại.
        self._trusted_center = None
        # KÍCH THƯỚC TRUNG BÌNH (EMA) của vật — mốc để tính bán kính vùng tìm.
        # Vì sao cần: `_last_obj_size` là bbox frame CUỐI trước khi mất dấu; khi vật RỜI KHUNG
        # SAM 2 co mask về mép (bằng chứng 04-11: 71×10 px mà size thật 220×204) → radius co
        # lại 53–89 px trong khi ô đúng cách chỗ cũ ~300 px ⇒ vật đưa vào lại KHÔNG BAO GIỜ
        # nằm trong vùng tìm ⇒ "mất dấu đưa vào lại không nhận được" (lỗi người dùng báo).
        # Đo thật trên `demoip_1104-212328.mp4`: EMA qua các frame "không chạm mép" giữ 250×233
        # (đúng size vật) trong khi snapshot cuối là 71×10 (rác).
        self._size_ema = None       # (w, h) trung bình trượt; None = chưa có
        # TẬP TEMPLATE NCC (nhiều tư thế) — bug 04-11: vật đổi góc/tư thế trong khi bám
        # thì template DUY NHẤT (lần đầu chọn) lệch dần → NCC của vùng đúng rơi cùng tầm
        # NCC của ô sai. Đo trên `demoip_1104-214048.mp4` (NCC với vùng ĐÚNG f52):
        #   tpl f0 (duy nhất) = 0,757 · tpl f10 = 0,857 · tpl f20 = 0,911 · tpl f30 = 0,918
        # → template gần nhất luôn mạnh nhất phải có trong tập. Deque tự rơi mẫu cũ khi đủ.
        self._obj_templates = deque(maxlen=DEFAULT_OBJ_TEMPLATES_MAX)
        self._last_template_frame = -1

        # Cue mặt cần embedder; cue vật thể thì không → có thể chạy không có model mặt.
        self.face_on = bool(enabled) and embedder is not None and self.cue in (CUE_FACE, CUE_BOTH)
        self.object_on = bool(enabled) and self.cue in (CUE_OBJECT, CUE_BOTH)
        self.enabled = self.face_on or self.object_on
        self._refs = deque(maxlen=int(ref_max))
        self._obj_refs = deque(maxlen=int(obj_ref_max))
        self._obj_template = None      # ảnh cắt của vật ở lần thấy cuối (cho prefilter NCC)
        self._last_obj_size = None     # (rộng, cao) của vật — dùng khi chưa có template
        self._state = STATE_TRACKING
        self._lost_streak = 0
        self._frame_idx = 0
        # Cổng "NGHI ĐỔI ĐỐI TƯỢNG" của tầng hiển thị (`src/identity_guard.IdentityWatch`) bật cờ ⇒
        # coi lần track hiện tại là KHÔNG TIN: bỏ ngay track + vào nhánh TÌM LẠI, và NGỪNG học mẫu.
        # Vì sao (đo 23-11-2026, phiên `demoip_1123-092343`, remote be trơn): cổng báo nghi ở f264 rồi
        # tầng hiển thị chỉ **ẩn** overlay, còn engine vẫn `tracking` **48 bước** trên ÁO NGƯỜI ⇒
        # không vào nhánh tìm lại ⇒ **Re-ID không được gọi lần nào** dù vật ở giữa khung (48 bước =
        # 15,4 % phiên, `mask_area` med 43 512 px).
        self._suspicious = False
        self._last_verify_cos = None    # cos của lần XÁC MINH gần nhất (`None` = chưa chấm)
        self._cos_truoc_cong = -1.0     # cosine CAO NHẤT của frame, chấm trước mọi cổng
        self._cand_n = 0                # số ứng viên đã chấm ở frame này
        self._cand_sinh_n = 0           # số ô bộ sinh đưa ra (trước bán kính + trước cổng NCC)
        self._cand_ncc_loai = 0         # số ứng viên bị cổng `obj_ncc_min` loại
        # 02-12: đếm theo CỔNG cho `ly_do_khong_nhan` — thiếu chúng thì cột `ly_do` chỉ có thể đoán.
        self._cand_sau_ban_kinh = 0     # số ô còn lại SAU `_filter_by_radius`
        self._cand_trung_mat = 0        # số ứng viên bị veto mặt/đầu
        self._cand_diem_thap = 0        # số ứng viên bị cổng cosine (`obj_threshold`)
        self._cand_hinh_hoc = 0         # số ứng viên bị cổng hình học (`geo_profile`)
        self._cand_qua_cong = 0         # số ứng viên qua MỌI cổng (chưa tính `_confirm`)
        self._da_cham_ung_vien = False  # frame này có chạy vòng chấm ứng viên chưa (`False` ⇒ `None`)

    # -- trạng thái --
    @property
    def state(self) -> str:
        return self._state

    @property
    def ref_count(self) -> int:
        return len(self._refs)

    @property
    def object_ref_count(self) -> int:
        """Số mẫu đặc trưng VẬT THỂ đang giữ (tách khỏi `ref_count` của khuôn mặt)."""
        return len(self._obj_refs)

    def set_suspicious(self, suspicious: bool) -> None:
        """Tầng hiển thị báo "đang bám vùng SAI" ⇒ lần `step()` kế tiếp BỎ track và TÌM LẠI.

        Khác `_auto_recover()` (tự phát hiện theo cú nhảy, `jump_ratio × đường chéo ô` = 1,5×): cổng
        hiển thị dùng bán kính hẹp hơn (trần 200 px) nên nó **bắt được ca mà cổng nội bộ bỏ lọt** —
        phiên 23-11: cổng hiển thị báo ở cú nhảy 204 px trong khi `_is_suspicious_jump` cần 1,5 × 297
        = 446 px. Hai cổng là hai thước đo khác nhau, KHÔNG thay thế nhau.

        Chỉ đặt cờ — mọi thao tác trên engine vẫn do luồng suy luận thực hiện.
        """
        self._suspicious = bool(suspicious)

    @property
    def suspicious(self) -> bool:
        """Đang bị tầng hiển thị đánh dấu nghi (cờ do bên ngoài đặt, tự xoá khi nhận lại được)."""
        return self._suspicious

    def reset(self) -> None:
        """Xoá mẫu + về trạng thái ban đầu. Bộ đếm `frame_idx` **KHÔNG** reset.

        Lý do (bug thật 27-10): người dùng bấm `r` để chọn lại giữa video, hoặc engine tự
        `start()` khi nhận lại → trước đây bộ đếm về 0 làm CSV `smooth_metrics.csv` lùi số
        (f11..72 xuất hiện sau f180..186), biểu đồ quỹ đạo sai trục thời gian.
        Số frame phải đơn điệu trong suốt một lần chạy video/phiên.
        """
        self._refs.clear()
        self._obj_refs.clear()
        self._obj_template = None
        self._obj_templates.clear()
        self._last_template_frame = -1
        self._last_obj_size = None
        self._size_ema = None
        self._state = STATE_TRACKING
        self._lost_streak = 0
        self._confirm_count = 0
        self._confirm_box = None
        self._verify_left = 0
        self._lost_age = 0
        self._last_center = None
        self._trusted_center = None       # neo vị trí chỉ chứa lần thấy ĐÃ xác nhận danh tính
        self._recover_cooldown = 0
        self._nghi_goi_lai = 0            # chọn lại đối tượng ⇒ xoá cả cooldown dò lại
        self._last_bbox = None
        # P2 review vòng 2 (21-11): docstring hứa "về trạng thái ban đầu" ⇒ phải xoá cả quyết định
        # veto. `veto_mat_n` là bộ đếm CẢ PHIÊN (đi vào `run_info`) nên KHÔNG xoá — ghi rõ ở đây.
        self._ref_phu_mat = False
        self._ref_bbox = None
        self.frames_vetoed_since_print = 0
        self._hint_veto_da_in = False
        self._faces_frame = None
        self._suspicious = False         # chọn lại đối tượng ⇒ phiên mới, không còn "nghi" cũ
        self.neo.xoa()                  # chọn lại đối tượng ⇒ neo cũ vô nghĩa
        self.geo_profile.reset()

    # -- vòng đời --
    def start(self, frame, bbox) -> object:
        """Bắt đầu bám đối tượng; lưu mẫu tham chiếu (mặt và/hoặc vật thể) ngay nếu có.

        Không zero bộ đếm `frame_idx` — xem `reset()` (bug lùi số frame trong CSV, 27-10).
        """
        result = self.engine.start(frame, bbox)
        # engine.start() đặt lại bộ đếm của engine về 0 → phải đóng dấu theo bộ đếm của session,
        # nếu không CSV sẽ có frame_idx = 0 giữa video (bug thật 27-10).
        self._stamp_frame_idx(result)
        self._state = STATE_TRACKING
        self._lost_streak = 0
        self._nghi_goi_lai = 0            # phiên bám MỚI ⇒ được dò lại ngay, không thừa hưởng cooldown
        # Ô chọn ban đầu phủ mặt? ⇒ người dùng MUỐN bám mặt ⇒ veto phải im lặng tuyệt đối.
        # P2 review 21-11: đây là quyết định MỘT frame — YuNet (min_score 0,6) trượt ở frame chọn
        # (mặt quay đi/mờ) là veto bật cho CẢ phiên, dù người dùng chọn đúng mặt. Vì vậy giữ ô chọn
        # và ĐÁNH GIÁ LẠI (sticky, chỉ bật thêm, không tắt) khi đang tìm lại.
        self._ref_bbox = tuple(float(v) for v in bbox[:4]) if bbox is not None else None
        self._suspicious = False          # phiên bám MỚI ⇒ không kế thừa cờ nghi của phiên trước
        self._ref_phu_mat = self._phu_mat(frame, bbox) >= NGUONG_PHU_MAT
        self._collect_reference(frame, getattr(result, "bbox", bbox), getattr(result, "mask", None))
        if self.object_on and not self._obj_refs and not self._obj_templates:
            print(HINT_CHAM_MEP)
        return result

    def step(self, frame) -> Step:
        """Xử lý 1 frame theo trạng thái hiện tại, ĐẾM `ly_do` cho `run_info`.

        Bọc mỏng quanh `_xu_ly_buoc` chỉ để đếm: có `reid_ly_do_dem` thì phiên tự khai được chi phí
        tìm lại (`mask_thap`/`nghi_goi_lai`/…), không phải đọc CSV mới biết (P2 review 02-12).
        Đếm Ở ĐÂY chứ không ở vòng hiển thị: mỗi lượt `step()` ứng với một dòng CSV nên hai số bám
        nhau; đếm ở vòng vẽ thì số phụ thuộc nhịp vẽ (bài học `cong_mat_cham_n`, 30-11).
        **Hai chỗ lệch đã đo (02-12, `clip_be2`, lần đo công bố là đường HEADLESS):**
        (a) `-1` so với CSV vì dòng ĐẦU là frame CHỌN Ô (`engine.start()`) — có dòng CSV nhưng KHÔNG
        đi qua `step()` (đường `--smooth` thì dòng đó cũng đi qua `step()` *trước* khi publish ⇒ offset
        là **−1 + số lần vòng vẽ bỏ publish**, có thể bằng 0 hoặc dương; đừng coi "−1" là bất biến);
        (b) `+N` nếu vòng vẽ bỏ publish (vẽ chậm hơn suy luận — cùng cảnh báo `cong_mat_cham_n`).
        ⇒ CSV mới là nguồn sự thật cho lý do TỪNG frame; bộ đếm này để `run_info` khỏi phải đọc CSV,
        và **không** được làm mẫu số recall.
        """
        step = self._xu_ly_buoc(frame)
        khoa = step.ly_do if step.ly_do is not None else ""
        self.ly_do_dem[khoa] = self.ly_do_dem.get(khoa, 0) + 1
        return step

    def _xu_ly_buoc(self, frame) -> Step:
        """Thân của một bước: TRACKING thì lan truyền, LOST thì tìm lại (xem `step`)."""
        # Mốc của CẢ BƯỚC — để mọi dòng LOST cùng một thang `latency_ms`: bước bị bỏ có thể đã chạy
        # cue MẶT (YuNet ~29 ms) + `_match_object` TRƯỚC khi tới `engine.start()`, nên đo riêng
        # `engine.start()` sẽ hụt 31–45 % (review vòng 5: 9 dòng `mask_thap` 78–97 ms so với 22 dòng
        # `reacquiring` khác 38–44 ms — hai thang trong cùng một cột).
        self._t0_buoc = time.perf_counter()
        self._frame_idx += 1
        # 02-12 (P3 review): frame KHÔNG chạy vòng chấm ứng viên (TRACKING, cue MẶT, `_obj_refs`
        # trống) không được báo `cand_n = 0` — `0` là "đã chấm 0 ứng viên", còn sự thật là "CHƯA
        # chấm" ⇒ `None` (AGENTS §6: `0/None ≠ đã đo`). Cờ này cũng chặn số của frame TRƯỚC rò ra.
        self._da_cham_ung_vien = False

        if self._state == STATE_TRACKING:
            # Cổng hiển thị đã kết luận "vùng này KHÔNG phải vật" ⇒ bỏ track NGAY (không chờ
            # `lost_after_frames`), và KHÔNG gọi `engine.process()` cho frame này (P3 review 23-11:
            # gọi rồi vứt là phí ~90–160 ms CPU). Đồng thời KHÔNG nạp mẫu của vùng sai vào
            # `_obj_refs`/neo — nhiễm bộ nhớ là đường dẫn tới "nhận lại" đúng vùng sai (đo 23-11: ô
            # tường be được nhận lại với cosine 0,92). `_auto_recover()` giữ mẫu tham chiếu.
            if self._suspicious:
                return self._auto_recover()
            result = self.engine.process(frame)
            self._stamp_frame_idx(result)
            # "Còn thấy vật" = mask không rỗng **VÀ** score > ngưỡng. SAM 2 hay "tưởng tượng" ra
            # mask khi vật đã rời khung (đo thật 27-10: mask 782 px nhưng score = -4,98) — nếu chỉ
            # dựa vào mask rỗng thì hệ thống không bao giờ vào LOST và sẽ bám rác mãi mãi.
            # --- TỰ PHỤC HỒI: ô bao nhảy bất thường = dấu hiệu bám sang vật khác ---
            if self.auto_recover and self._is_suspicious_jump(result):
                return self._auto_recover()
            if result.mask is not None and result.mask.any():
                self._last_bbox = tuple(result.bbox)
            verify_cos = None      # chỉ khác None ở frame thuộc giai đoạn KIỂM CHỨNG sau nhận lại
            seen = (result.mask is not None and result.mask.any()
                    and float(result.score) > self.lost_score_threshold)
            if not seen:
                self._lost_streak += 1
                if self._lost_streak >= self.lost_after_frames:
                    self._state = STATE_LOST
                    self._verify_left = 0
                    self._confirm_count = 0
            else:
                self._lost_streak = 0
                if self._verify_left > 0:
                    # Đang kiểm chứng một lần "nhận lại" → nếu không giống vật thì bỏ ngay,
                    # nếu không sẽ kẹt vĩnh viễn trên vùng bám nhầm (bug thật 27-10).
                    self._last_verify_cos = None
                    if self._verify_ok(frame, result):
                        self._verify_left -= 1
                        verify_cos = self._last_verify_cos
                    else:
                        # Vứt kết quả của `engine.process()` vừa chạy ⇒ chi phí đó phải vào
                        # `elapsed_ms` (đo từ mốc đầu bước trong `_abandon_reacquire`), nếu không
                        # dòng CSV ghi 0 ms cho một bước đã chạy model.
                        return self._abandon_reacquire()
                if self.enabled and self._verify_left == 0:
                    self._collect_reference(frame, result.bbox, getattr(result, "mask", None))
            track_cos = None
            if self.enabled:
                mask = getattr(result, "mask", None)
                # CHẤM TRƯỚC, nạp neo SAU (P2 review 21-11): nếu nạp trước thì mẫu `cos` của chính
                # frame đó = 1,0 **cấu trúc** (so frame với chính nó) ⇒ 4/108 mẫu mỗi lần chạy bị
                # thổi lên 1,0 và phân bố bị lệch về phía "đúng".
                track_cos = cos_voi_neo(self.neo, frame, mask)
                # Neo 3–5 mẫu là BẤT BIẾN của phiên ⇒ chỉ nạp khi frame đã đủ tin. Bản cũ nạp ở
                # MỌI frame TRACKING, gồm cả frame trong cửa sổ kiểm chứng sau nhận lại và frame
                # đang bị nghi ⇒ vùng SAI trở thành neo và không có đường sửa về sau.
                if self._duoc_ghi_bo_nho():
                    self.neo.thu(frame, mask, getattr(result, "bbox", None))
            return Step(result=result, state=self._state, track_cos=track_cos,
                        verify_cos=verify_cos)

        # LOST → chuyển sang tìm kiếm trong chính frame này
        self._recover_cooldown = max(0, self._recover_cooldown - 1)
        self._state = STATE_REACQUIRING
        self._lost_age += 1

        # Cue 0 (22-11): YOLO-World theo mô tả văn bản — chạy THROTTLE vì 38–52 ms/lần trên CPU.
        # Đặt TRƯỚC `if not self.enabled`: cue này KHÔNG dùng mẫu đặc trưng nào, nên nó phải chạy
        # được kể cả khi re-ID ngoại hình bị tắt (`--reid` không bật) — đó chính là ca "thiết bị
        # camera không có ai chọn ô": bật `--auto-detect` là đã có re-ID theo ngữ nghĩa.
        # Vẫn phải qua `_confirm` (2 frame cùng chỗ) + cổng hình học: detector một mình KHÔNG đủ
        # tin (đo 22-11 trên `binh1`: nó từng trả box conf 0,29–0,30 ở vùng nền).
        if self.detector is not None and self._lost_age % self.detector_every == 0:
            hit = self.detector.best(frame)
            if hit is not None:
                if self.geo_profile.is_compatible(hit.bbox):
                    self.detector_hits += 1
                    if self._confirm(hit.bbox):
                        # Detector (YOLO-World) tìm đúng VẬT theo mô tả ⇒ chấm mask cùng thang với
                        # cue vật thể (khác cue MẶT ở dưới, phải `kiem_mask=False`). Phiên `--auto-detect`
                        # không có ô chọn thì `_obj_refs` rỗng ⇒ cổng tự tắt.
                        return self._reacquire(frame, hit.bbox, float(hit.conf), nguon="detector")
                else:
                    self.detector_rejects += 1

        if not self.enabled:
            return Step(result=self._lost_result(), state=self._state)

        best_score, best_bbox = -1.0, None
        best_ncc = -1.0
        vetoed = False                 # frame này có ứng viên bị bỏ vì trùng mặt? (HUD cần biết)
        ly_do_frame = None             # vì sao frame này KHÔNG nhận lại được (xem `ly_do_khong_nhan`)
        # P2 review 21-11: frame LOST/tìm-lại từng ghi `elapsed_ms = 0.0` ⇒ chi phí tìm (cascade NCC
        # ~28 ms + YuNet ~29 ms khi veto) KHÔNG hiện ở artifact nào ⇒ "veto có làm chậm không" là
        # câu không kiểm được. Từ 02-12 mốc là `self._t0_buoc` (đầu BƯỚC) để nhánh bỏ-lần-nhận
        # (`mask_thap`/`xac_minh_truot`) và nhánh hết-ứng-viên dùng CÙNG một thang (review vòng 5).

        # Cue 1: khuôn mặt (YuNet + SFace) — cần embedder
        if self.face_on:
            for hit in self.embedder.detect(frame):
                score = best_match(self._refs, hit.embedding)
                if score > best_score:
                    best_score, best_bbox = score, hit.bbox
            if best_bbox is not None and best_score >= self.threshold:
                if self._confirm(best_bbox):
                    # Ứng viên của cue MẶT: `kiem_mask=False` — mask của nó không được chấm bằng
                    # descriptor VẬT THỂ (đo 02-12: `cue="both"` + đã có mẫu vật ⇒ ứng viên mặt bị
                    # loại nhầm với `mask_thap`; cổng mới chỉ dành cho cue vật thể).
                    return self._reacquire(frame, best_bbox, best_score, kiem_mask=False)

        # Vừa bị cổng NHẬN loại ⇒ NGHỈ dò lại (`DEFAULT_GOI_LAI_NGHI_BUOC`): mỗi vòng dò lại tốn
        # TRỌN một `engine.start()` (~75-97 ms @192) trên ĐÚNG vùng vừa được chứng minh không phải vật.
        # Đặt SAU cue MẶT + detector (hai nguồn bằng chứng KHÁC, không phải vùng vừa bị loại) nhưng
        # TRƯỚC cue vật thể. `ly_do = nghi_goi_lai` nghĩa "CHƯA THỬ" — đừng đếm vào mẫu số recall.
        if self._nghi_goi_lai > 0:
            self._nghi_goi_lai -= 1
            return Step(result=self._lost_result(), state=self._state,
                        ly_do=LY_DO_NGHI_GOI_LAI)

        # Cue 2: đặc trưng vật thể — cascade: prefilter NCC rẻ → chấm điểm đắt cho top-K
        if self.object_on and self._obj_refs:
            # Veto mặt/đầu đã lọc TRONG `_match_object` (ứng viên bị bỏ, ứng viên kế tiếp được xét)
            # ⇒ ở đây chỉ còn câu hỏi "frame này có bị veto không" để HUD nói ĐÚNG lý do.
            so_veto_truoc = self.veto_mat_n
            self._da_cham_ung_vien = True
            self._cos_truoc_cong = -1.0        # mỗi frame một giá trị (không rò sang frame sau)
            self._cand_n = 0
            self._cand_sinh_n = 0
            self._cand_ncc_loai = 0
            self._cand_sau_ban_kinh = 0
            self._cand_trung_mat = 0
            self._cand_diem_thap = 0
            self._cand_hinh_hoc = 0
            self._cand_qua_cong = 0
            score, bbox, ncc = self._match_object(frame)
            # 02-12: lý do của frame, tính từ bộ đếm theo CỔNG (6 cột đếm riêng lẻ không nói được
            # "cổng nào giết ứng viên cuối cùng"). Đặt NGAY sau `_match_object` (mọi bộ đếm đã chốt)
            # để nhánh backstop veto mặt bên dưới ghi đè được bằng lý do THẬT của nó.
            ly_do_frame = ly_do_khong_nhan(cand_sinh_n=self._cand_sinh_n,
                                           sau_ban_kinh=self._cand_sau_ban_kinh,
                                           ncc_loai=self._cand_ncc_loai,
                                           trung_mat=self._cand_trung_mat,
                                           diem_thap=self._cand_diem_thap,
                                           hinh_hoc=self._cand_hinh_hoc,
                                           qua_cong=self._cand_qua_cong)
            vetoed = self.veto_mat_n > so_veto_truoc
            if vetoed and self.frames_vetoed_since_print >= 20:
                self.frames_vetoed_since_print = 0
                print(HINT_VETO_MAT)
            if vetoed:
                self.frames_vetoed_since_print += 1
                if not self._hint_veto_da_in:   # P3 vòng 3: cờ riêng, không dựa bộ đếm cả phiên
                    self._hint_veto_da_in = True
                    print(HINT_VETO_MAT)
            if bbox is not None and self._trung_mat(frame, bbox):
                # CHỐT CHẶN 2 (backstop): `_match_object` đã lọc bằng CÙNG danh sách mặt của frame
                # này, nên với code hiện tại nhánh này **không chạm tới được** (review vòng 3 chỉ ra;
                # test `fm.calls == 1` cũ không khoá được cache vì thế). Giữ lại làm hàng rào nếu
                # sau này ai đổi `_match_object` (vd thêm nguồn ứng viên khác); cache `_faces_frame`
                # bảo đảm nó KHÔNG tốn thêm lần detect nào.
                self.veto_mat_n += 1
                vetoed = True
                if not self._hint_veto_da_in:
                    self._hint_veto_da_in = True
                    print(HINT_VETO_MAT)
                bbox = None
                # 02-12 (P2 review): nhánh này ghi lý do TƯỜNG MINH. Nếu để `ly_do_khong_nhan` suy
                # từ bộ đếm thì `_cand_qua_cong ≥ 1` (ứng viên đã qua cổng trong `_match_object`) ⇒
                # ra `cho_xac_nhan`, tức báo "chờ xác nhận" cho frame mà lý do THẬT là bị veto mặt.
                ly_do_frame = LY_DO_TRUNG_MAT
            if bbox is not None:
                # Quyết định đi qua `quyet_dinh_nhan_lai` (Phase 4) — CÙNG một thứ tự kiểm với
                # `accept_candidate` ở `_match_object`, để hai cổng không lệch nhau nữa (bản cũ:
                # cổng đầu bỏ qua sentinel `ncc = -1.0`, cổng này lại áp ⇒ nhánh lưới bị loại).
                # Cổng NCC (mặc định tắt): với vật đen/ít texture, cosine không phân biệt
                # được (đo: 1,000 giữa hai vật đen khác nhau) nên phải có thêm điều kiện hình dạng.
                quyet_dinh, ly_do_qd = quyet_dinh_nhan_lai(score, ncc, cos_min=self.obj_threshold,
                                                           ncc_min=self.obj_ncc_min)
                if quyet_dinh == NHAN_LAI:
                    if self._confirm(bbox):
                        step = self._reacquire(frame, bbox, score)
                        step.ncc = ncc
                        # Bộ đếm ứng viên: Step của `_abandon_reacquire` là Step MỚI nên rỗng; frame
                        # `mask_thap` vừa chấm 11–12 ứng viên mà CSV trống ⇒ câu "cổng NHẬN loại ứng
                        # viên nào" không đọc lại được (P3 review vòng 3). CHỈ cho frame BỊ LOẠI:
                        # frame `nhan` là TRACKING nên phải giữ bất biến "TRACKING ⇒ chưa đo"
                        # (`tests/test_reid_ly_do.py::TestKhongRoSoBoDem`).
                        if not step.reacquired and self._da_cham_ung_vien:
                            step.cand_n = self._cand_n
                            step.cand_sinh_n = self._cand_sinh_n
                            step.cand_ncc_loai = self._cand_ncc_loai
                        # Frame này ĐÃ chấm ứng viên (`_da_cham_ung_vien = True`) ⇒ cột
                        # `cos_truoc_cong` phải có số, kể cả khi cổng NHẬN loại ngay (`mask_thap`):
                        # không có nó thì chính luận điểm "box_cos 0,78 vs mask-cos 0,66" không đọc
                        # lại được từ artifact (P1 review 02-12).
                        step.cos_truoc_cong = (self._cos_truoc_cong
                                               if self._cos_truoc_cong >= 0.0 else None)
                        # Bug thật đo 21-11 trên phiên `demoip_1121-103221`: frame đó BỎ 1 ứng viên
                        # trùng mặt (`run_info.reid_veto_mat_n = 1`) rồi NHẬN một ứng viên khác ⇒
                        # `_reacquire` trả Step mặc định `vetoed=False` ⇒ CSV ghi `vetoed=0` và
                        # không dòng nào giải thích được "veto đã xảy ra ở đâu".
                        step.vetoed = vetoed
                        return step
                    # Qua MỌI cổng mà chưa đủ `reacquire_confirm` frame cùng chỗ ⇒ đây là trạng thái
                    # THỨ BA (không phải "bị loại"): đọc `ly_do=cho_xac_nhan` thành "cổng chặn" là
                    # biến một FN của xác nhận thành phán quyết sai của cổng (02-12).
                    ly_do_frame = LY_DO_CHO_XAC_NHAN
                else:
                    # Backstop này lặp lại cổng ⇒ chỉ chạm tới khi `_match_object` đổi hành vi;
                    # ghi lý do THẬT của nó, đừng ghi đè bằng lý do đếm được.
                    ly_do_frame = ly_do_qd
            best_score = max(best_score, score)
            best_ncc = max(best_ncc, ncc)   # ghi cả khi BỊ LOẠI — để hiệu chuẩn ngưỡng

        lost = self._lost_result()
        lost.elapsed_ms = ((time.perf_counter() - self._t0_buoc) * 1000.0
                           if getattr(self, "_t0_buoc", None) else 0.0)  # chi phí TÌM LẠI
        # Bộ đếm chỉ được công bố khi frame này THẬT SỰ chấm ứng viên — nếu không, `0` (= "chấm 0
        # ứng viên") sẽ đội lốt "chưa đo", và số của frame trước rò sang (P3 review 02-12).
        cham = self._da_cham_ung_vien
        return Step(result=lost, state=self._state,
                    reid_score=best_score, ncc=best_ncc, vetoed=vetoed,
                    cos_truoc_cong=(self._cos_truoc_cong
                                    if (cham and self._cos_truoc_cong >= 0.0) else None),
                    cand_n=self._cand_n if cham else None,
                    cand_sinh_n=self._cand_sinh_n if cham else None,
                    cand_ncc_loai=self._cand_ncc_loai if cham else None,
                    ly_do=ly_do_frame)

    # -- veto "nhận lại vào mặt/đầu" --
    def _mat_trong(self, frame) -> tuple:
        """Danh sách mặt `[(x, y, w, h), …]` của frame này (rỗng khi tắt veto/lỗi).

        Gọi YuNet **một lần** cho mỗi lần kiểm — `detect()` là mô hình thật (~29 ms ở 640×480,
        đo trong `scripts/ab_lk_max_mad.py`), gọi hai lần cho một câu hỏi là tự nhân đôi chi phí
        trên đúng đường đang cố tìm lại vật. Fail-open y như `src/face_guard.py`.
        """
        if self.face_veto is None or frame is None:
            return ()
        # P2 vòng 2: `step()` (backstop) và `_match_object` hỏi cùng một frame ⇒ cache theo ĐỐI TƯỢNG
        # frame (so sánh `is`, không phải id()) để không chạy YuNet (~29 ms) hai lần.
        if frame is self._faces_frame:
            return self._faces
        try:
            faces = tuple(self.face_veto.detect(frame) or ())
        except Exception:
            faces = ()
        self._faces_frame, self._faces = frame, faces
        return faces

    def _phu_mat(self, frame, bbox, faces=None) -> float:
        """Phần diện tích LỚN NHẤT của ô `bbox` (hệ `(x1,y1,x2,y2)`) bị MỘT mặt phủ, 0..1.

        Hàm THUẦN trên kết quả của `face_veto`. Trả 0.0 khi tắt veto/không có mặt/ô suy biến —
        fail-open, cùng triết lý `src/face_guard.py` (cảnh báo phụ không được giết phiên).
        """
        if self.face_veto is None or bbox is None:
            return 0.0
        try:
            x1, y1, x2, y2 = [float(v) for v in bbox[:4]]
        except (TypeError, ValueError):
            return 0.0
        if x2 <= x1 or y2 <= y1:
            return 0.0
        if faces is None:
            faces = self._mat_trong(frame)
        if not faces:
            return 0.0
        area = (x2 - x1) * (y2 - y1)
        tot = 0.0
        for fx, fy, fw, fh in faces:
            ix1, iy1 = max(x1, fx), max(y1, fy)
            ix2, iy2 = min(x2, fx + fw), min(y2, fy + fh)
            if ix2 > ix1 and iy2 > iy1:
                tot = max(tot, (ix2 - ix1) * (iy2 - iy1) / area)
        return float(tot)

    def _trung_mat(self, frame, bbox, faces=None) -> bool:
        """Ứng viên nhận lại có phải MẶT/ĐẦU không (chỉ khi ô chọn ban đầu KHÔNG phủ mặt).

        Ba điều kiện: (0) ứng viên phải **GIỐNG HÌNH MẶT** so với chính mặt đó (diện tích
        0,5–2,0× và tỉ lệ w/h trong 0,6–1,7×), rồi mới xét (a) TÂM ô nằm trong mặt, (b) ≥
        `NGUONG_PHU_MAT` diện tích ô bị mặt phủ (bắt ca ô to trùm cả đầu + mặt).

        Vì sao phải có (0): đo 23-11-2026, phiên `demoip_1123-095901` — remote giữ **ngay cạnh mặt**
        (ô 103×267, tỉ lệ w/h **0,39**) bị veto **322 ứng viên** chỉ vì chồng lên ô mặt, hệ ngồi
        "TỰ TÌM LẠI" 160 bước dù vật ở giữa khung. Veto sinh ra để chặn "nhận lại vào MẶT/TRÁN/ĐẦU"
        (đo 20–21/11) — các ca đó đều có hình học của mặt/đầu.
        """
        if self.face_veto is None or self._ref_phu_mat or bbox is None:
            return False
        try:
            x1, y1, x2, y2 = [float(v) for v in bbox[:4]]
        except (TypeError, ValueError):
            return False
        cw, ch = abs(x2 - x1), abs(y2 - y1)
        if cw <= 0 or ch <= 0:
            return False
        if faces is None:
            faces = self._mat_trong(frame)      # MỘT lần detect cho cả hai điều kiện
        if not faces:
            return False
        giong_mat = []
        for fx, fy, fw, fh in faces:
            if fw <= 0 or fh <= 0:
                continue
            ti_le_dien_tich = (cw * ch) / (fw * fh)
            ti_le_khung = (cw / ch) / (fw / fh)
            if (NGUONG_DIEN_TICH_MAT[0] <= ti_le_dien_tich <= NGUONG_DIEN_TICH_MAT[1]
                    and NGUONG_TI_LE_MAT[0] <= ti_le_khung <= NGUONG_TI_LE_MAT[1]):
                giong_mat.append((fx, fy, fw, fh))
        if not giong_mat:
            return False
        if self._phu_mat(frame, bbox, faces=giong_mat) >= NGUONG_PHU_MAT:
            return True
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        for fx, fy, fw, fh in giong_mat:
            if fx <= cx <= fx + fw and fy <= cy <= fy + fh:
                return True
        return False

    def _is_suspicious_jump(self, result) -> bool:
        """Ô bao nhảy xa bất thường so với frame trước → nghi bám sang vật khác.

        Dùng để TỰ phục hồi (người dùng không phải bấm r): đo thật 29-10 — khi dấu vật, hệ thống
        nhảy 216–295 px (gấp 1–2 lần kích thước vật) sang bóng đèn/tay.
        """
        if self._recover_cooldown > 0 or self._last_bbox is None:
            return False
        if result.mask is None or not result.mask.any():
            return False
        px1, py1, px2, py2 = [float(v) for v in self._last_bbox]
        x1, y1, x2, y2 = [float(v) for v in result.bbox]
        diag = ((px2 - px1) ** 2 + (py2 - py1) ** 2) ** 0.5
        if diag <= 1.0:
            return False
        dcx = ((x1 + x2) - (px1 + px2)) / 2.0
        dcy = ((y1 + y2) - (py1 + py2)) / 2.0
        return (dcx ** 2 + dcy ** 2) ** 0.5 > self.jump_ratio * diag

    def _auto_recover(self) -> Step:
        """Tự bỏ track hiện tại (nghi sai) + về trạng thái TÌM LẠI, GIỮ mẫu tham chiếu.

        Không xoá `_obj_refs`/`_obj_template` — đó là ký ức để tự nhận diện lại.

        ⚠ MỐC TÌM (`_last_center`) **KHÔNG** phải "ô tốt gần nhất": `_collect_reference()` cập nhật
        nó ở MỌI frame tracking (kể cả những frame đang trôi), nên khi cổng báo nghi thì mốc đã là
        vùng đang bị nghi. Vùng tìm vì thế bắt đầu quanh chỗ sai rồi **nở dần** (`search_grow_step`,
        mặc định 12 frame mới mở toàn khung) — đó là giá phải trả để không nhảy sang vật khác ngay
        frame đầu; đừng đọc dòng này thành "mốc tìm luôn đúng chỗ vật".
        """
        try:
            self.engine.reset()
        except Exception:
            pass
        self._state = STATE_LOST
        self._lost_streak = max(self._lost_streak, self.lost_after_frames)
        self._lost_age = 0
        self._verify_left = 0
        self._confirm_count = 0
        self._confirm_box = None
        self._recover_cooldown = int(DEFAULT_RECOVER_COOLDOWN)
        self._nghi_goi_lai = 0        # về LOST do NGHI ⇒ được dò lại ngay (đối xứng `reset()`)
        self._last_bbox = None
        return Step(result=self._lost_result(), state=self._state, reid_score=-1.0)

    def _reacquire(self, frame, bbox, score: float, *, kiem_mask: bool = True,
                   nguon: str = "object") -> Step:
        """Nhận lại đối tượng: khởi động bám lại từ ô vừa khớp (dùng chung cho mọi cue).

        `kiem_mask=False` cho ứng viên đến từ cue **MẶT**: mask của nó phải chấm bằng embedder mặt
        (`self._refs`), không phải descriptor vật thể — chấm chéo hai loại là bịa ra một cổng mới
        (đo được trong review 02-12: `cue="both"` ⇒ ứng viên MẶT bị loại ở đây với `mask_thap`).
        """
        pts, lbls = generate_contrast_points(bbox, frame.shape[:2])
        # Chi phí của bước `mask_thap` KHÔNG đo ở đây: `_abandon_reacquire` đo từ mốc đầu BƯỚC
        # (`self._t0_buoc`) để mọi dòng LOST cùng thang; nhánh nhận thành công thì `elapsed_ms` vẫn
        # là số của engine. `_xu_ly_buoc` luôn đặt mốc đó trước khi tới đây; mốc dự phòng cho đường
        # gọi TRỰC TIẾP `_reacquire` (test) — thiếu nó thì chi phí lại thành 0.0 đúng ở đường đó.
        if not getattr(self, "_t0_buoc", None):
            self._t0_buoc = time.perf_counter()
        try:
            result = self.engine.start(frame, bbox, points=pts, labels=lbls)
        except TypeError:
            result = self.engine.start(frame, bbox)
        # engine.start reset bộ đếm frame của nó → giữ frame_idx liên tục cho CSV/biểu đồ
        self._stamp_frame_idx(result)
        if self.accept_mask_check and kiem_mask:
            # Cổng NHẬN trước đây chỉ chấm descriptor của **ô chữ nhật đặc** (`_match_object`), còn
            # cổng XÁC MINH chấm descriptor của **mask SAM** — hai đại lượng khác thang dùng chung
            # một ngưỡng. Đo 02-12 trên `clip_be2` (vật vắng 253–337): 24 lần liền
            # `nhan → xac_minh_truot` cách nhau ĐÚNG 1 bước, vì `box_cos` của vùng nền là
            # 0,752–0,784 (> 0,75) trong khi cos của MASK trên chính vùng đó là 0,630–0,737
            # (< 0,75); ca ĐÚNG cho 0,908–0,939. Chấm mask NGAY frame `start()` ⇒ frame vẽ mask
            # trên vùng sai không còn tồn tại (đo được: 24 → 0 frame), mà không phải chỉnh ngưỡng
            # nào (biên tách của mask 0,17 ≫ biên 0,044 của `box_cos`).
            # ⚠ Đại lượng ở đây là cos với **bộ nhớ cuộn `_obj_refs`** trên mask của frame `start()`.
            # KHÁC `track_cos` (cos với NEO): vùng sai cho `track_cos` 0,752–0,989 (AGENTS §6) nên
            # "biến thể dùng neo" đã bị bác 02-12 — đừng đọc "biên 0,17" thành tính chất của neo.
            # `None` = chưa chấm được (mask rỗng / sig None / NaN) ⇒ KHÔNG dùng để loại
            # (AGENTS §6: `0/None ≠ đã đo`).
            cos_mask = self._mask_cos(frame, result)
            if cos_mask is not None and cos_mask < self.obj_threshold:
                self._last_verify_cos = cos_mask
                # Vừa loại ⇒ NGHỈ dò lại N bước. Không có dòng này thì vòng dò lại chỉ dài 2 bước
                # (`_abandon_reacquire` reset `_confirm_*`) ⇒ 36 lần `engine.start()` bị vứt trên
                # 85 bước của cửa sổ vật vắng (đo 02-12, `clip_be2`).
                # CHỈ arm khi lỗi đến từ cue VẬT THỂ. Detector (`detector_every` bước) hay cue MẶT mà
                # lỗi cũng arm thì detector tự tái-arm mãi mãi: N = 6 > `detector_every` = 3 nên bộ
                # đếm không bao giờ về 0 đúng frame cue vật thể được chạy ⇒ cue vật thể bị BỎ ĐÓI
                # (đo 02-12: `_match_object` 59 lần → 2 lần / 60 bước) — P1 review vòng 3.
                if nguon == "object":
                    self._nghi_goi_lai = self.goi_lai_nghi_buoc
                # KHÔNG truyền `elapsed_ms`: `_abandon_reacquire` đo từ mốc đầu BƯỚC
                # (`self._t0_buoc`) để dòng này cùng thang với mọi dòng LOST khác.
                return self._abandon_reacquire(LY_DO_MASK_THAP, reid_score=score)
        self._state = STATE_TRACKING
        self._lost_streak = 0
        self._nghi_goi_lai = 0            # nhận được rồi ⇒ hết nghỉ (không rò sang lần mất dấu sau)
        # Nhận lại THÀNH CÔNG ⇒ hết nghi (nếu giữ cờ, bước tracking kế tiếp sẽ bỏ track ngay và
        # hệ quay vòng vô hạn: nhận lại → bỏ → nhận lại). Tầng hiển thị cũng `watch.reset()` cùng lúc.
        self._suspicious = False
        self._confirm_count = 0
        self._confirm_box = None
        self._verify_left = self.verify_frames      # chưa tin ngay: kiểm chứng mấy frame đầu
        self._lost_age = 0
        # P0 (plan 21-11): cổng chống-nhảy so với `_last_bbox` — mà `_reacquire` KHÔNG cập nhật nó, nên
        # nó vẫn là mốc của lần thấy TRƯỚC KHI MẤT DẤU. Vật vào lại ở chỗ khác (> 1,5× đường chéo ô)
        # ⇒ tick sau `_is_suspicious_jump` kích hoạt `_auto_recover()` ⇒ huỷ ngay lần nhận lại vừa xong:
        # 2× `engine.start` (~210–280 ms) + 1 frame không có ô + bỏ qua `verify_frames`.
        # Bằng chứng thật: phiên `--reid` trên binh2 có 3 lần "reacquired" liên tiếp f172/176/180 cho
        # MỘT lần vật vào lại. Mốc phải là ô VỪA NHẬN LẠI.
        self._last_bbox = tuple(getattr(result, "bbox", bbox))
        self._last_center = ((self._last_bbox[0] + self._last_bbox[2]) / 2.0,
                             (self._last_bbox[1] + self._last_bbox[3]) / 2.0)
        if self._verify_left == 0:
            self._collect_reference(frame, getattr(result, "bbox", bbox), getattr(result, "mask", None))
        return Step(result=result, state=self._state, reid_score=score, reacquired=True,
                    ly_do=LY_DO_NHAN)

    def _confirm(self, bbox) -> bool:
        """Chỉ nhận lại khi ứng viên khớp Ở CÙNG MỘT CHỖ `reacquire_confirm` frame liên tiếp.

        Chống "khớp may rủi" một frame (đo thật 27-10: ứng viên nền khớp 0,50 → bám nhầm).
        """
        if self.reacquire_confirm <= 1:
            return True
        if self._confirm_box is not None and _iou(self._confirm_box, bbox) >= 0.3:
            self._confirm_count += 1
        else:
            self._confirm_count = 1
        self._confirm_box = tuple(bbox)
        return self._confirm_count >= self.reacquire_confirm

    def _filter_by_radius(self, pairs, frame_shape):
        """Chỉ giữ ứng viên trong bán kính nở dần quanh vị trí vật ở lần thấy cuối.

        Lý do (bug thật 29-10): ngay frame đầu mất dấu mà quét toàn khung thì ứng viên khớp mờ
        ở bất kỳ đâu (bóng đèn, tay nắm cửa...) sẽ được chọn. **BÁN KÍNH** tìm (không phải độ rộng
        vùng: hộp tìm rộng gấp đôi bán kính) bắt đầu ở `0,75 ×` cạnh vật rồi nở `search_grow_step`
        (**mặc định 0,25×**, không phải 0,5× như comment cũ ghi) mỗi frame, quá
        `search_grow_frames` (12) thì mở toàn khung ⇒ bán kính đi từ `0,75×` (age 1) tới `3,5×`
        (age 12). Công thức + hệ quả của bước NGHỈ dò lại được khoá bằng
        `TestNganSachBanKinhTrongLucNghi` (xem `_nghi_goi_lai`).
        """
        if self._last_center is None or not self._last_obj_size:
            return pairs
        if self._lost_age > self.search_grow_frames:
            return pairs                      # đã tìm đủ lâu → cho phép quét toàn khung
        # Bán kính theo MAX của EMA kích thước (!, không phải snapshot frame cuối): nếu vật rời
        # khung thì bbox cuối là rác (mép khung), EMA vẫn giữ size thật (đo 04-11: 250×233
        # vs 71×10). Chỉ dùng `_last_obj_size` khi chưa thu được lần EMA nào (chọn 1 frame rồi mất).
        if self._size_ema is not None:
            base = max(int(self._size_ema[0]), int(self._size_ema[1]), 1)
        else:
            base = max(int(self._last_obj_size[0]), int(self._last_obj_size[1]), 1)
        # Nở CHẬM: đo thật 29-10 — cả 3 lần bám nhầm đều nhảy 216–295 px chỉ sau 2–3 frame mất dấu.
        # 5 frame đầu bán kính chỉ 0,75–1,75 lần cạnh vật (age 1→5) → chặn kiểu "nhảy sang vật ở góc
        # phòng". Bước NGHỈ dò lại vẫn cộng `_lost_age` (xem `TestNganSachBanKinhTrongLucNghi`).
        radius = base * (0.75 + self.search_grow_step * (self._lost_age - 1))
        cx0, cy0 = self._last_center
        height, width = frame_shape[0], frame_shape[1]
        radius = min(radius, float((height ** 2 + width ** 2) ** 0.5))
        keep = []
        for box, ncc in pairs:
            cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
            if ((cx - cx0) ** 2 + (cy - cy0) ** 2) ** 0.5 <= radius:
                keep.append((box, ncc))
        return keep

    def _mask_cos(self, frame, result) -> Optional[float]:
        """`cos` giữa MASK của `result` và **bộ nhớ cuộn** `_obj_refs`; `None` = KHÔNG chấm được.

        Dùng cho HAI chỗ với cùng một định nghĩa: cổng NHẬN (`_reacquire`, ngay frame `start()`) và
        cổng XÁC MINH (`_verify_ok`, các frame sau). Trước 02-12 chỉ cổng xác minh chấm mask, còn
        cổng nhận chấm **ô chữ nhật đặc** (`_match_object`) ⇒ hai đại lượng khác thang mà dùng chung
        một ngưỡng, sinh đúng chuỗi `nhan → xac_minh_truot` lặp 24 lần trên `clip_be2`.

        `None` KHÔNG phải 0 (AGENTS §6): mask rỗng hoặc không ra vector đặc trưng = **chưa đo được**.
        `NaN` cũng là `None`: mask 1 px làm `np.cov` ddof=0 trả NaN ⇒ `best_match` NaN, và `nan <
        ngưỡng` = False nên cổng sẽ **nhận bừa** nếu không chặn ở đây (review 02-12).
        """
        if not self.object_on or not self._obj_refs:
            return None
        mask = getattr(result, "mask", None)
        if mask is None or not mask.any():
            return None
        sig = object_signature(frame, mask)
        if sig is None:
            return None
        cos = float(best_match(self._obj_refs, sig))
        return cos if math.isfinite(cos) else None

    def _verify_ok(self, frame, result) -> bool:
        """Kiểm chứng sau khi bám lại: mask mới phải còn giống vật (cue vật thể).

        Từ 02-12 đây là **tuyến 2**: cổng NHẬN (`_reacquire`) đã chấm `_mask_cos` ngay frame
        `engine.start()`. Đừng bỏ tuyến này vì `xac_minh_truot = 0` trên một clip — nó bắt **drift**
        (mask trôi sang vùng khác sau vài frame), thứ cổng nhận không thấy.

        ⚠ CÒN NỢ (review 02-12, P3): `cue="both"` + đã có `_obj_refs` thì mask của ứng viên **MẶT**
        vẫn bị chấm bằng descriptor VẬT THỂ ở đây (cổng NHẬN đã miễn cho cue mặt bằng `kiem_mask`).
        Đó đúng là hành vi trước 02-12, không tệ hơn; sửa thì phải truyền nguồn cue xuống frame
        kiểm chứng (chưa làm).
        """
        if not self.object_on or not self._obj_refs:
            return True
        if result.mask is None or not result.mask.any():
            return False
        cos = self._mask_cos(frame, result)
        if cos is None:
            return False
        # GHI LẠI để CSV/HUD có số thật của cổng xác minh (xem `Step.verify_cos`).
        self._last_verify_cos = cos
        return cos >= self.obj_threshold

    def _abandon_reacquire(self, ly_do: str = LY_DO_XAC_MINH_TRUOT,
                           reid_score: float = -1.0,
                           elapsed_ms: float | None = None) -> Step:
        """Bỏ lần nhận lại sai: reset engine + về LOST để tìm tiếp (không kẹt trên vùng nhầm).

        `reid_score` = `box_cos` của ứng viên VỪA BỊ BỎ (mặc định -1.0 = không có ứng viên). Phải
        truyền vào cho nhánh loại-ở-frame-`start()`: bản đầu trả cứng -1.0, làm chính luận điểm
        "hai thang" (box_cos 0,78 vs mask-cos 0,66) không đọc lại được từ artifact — review 02-12.

        `elapsed_ms` = chi phí THẬT của công việc vừa bị VỨT. Mặc định `None` = đo từ **mốc đầu
        BƯỚC** (`self._t0_buoc`), để mọi dòng LOST dùng chung MỘT thang: bước bị loại có thể đã chạy
        cue MẶT + `_match_object` trước `engine.start()` (review vòng 5 đo được hụt 31–45 % nếu chỉ
        đo `engine.start()`). Bản đầu để 0.0, mà `metrics_logger.summary` chỉ đưa frame frozen vào
        `search_mean_ms` khi `latency_ms > 0` ⇒ **đúng những frame đắt nhất bị loại khỏi thống kê**
        và comment ở đó ("vì KHÔNG gọi model") thành sai: hai nhánh này CÓ gọi model rồi vứt.
        """
        try:
            self.engine.reset()
        except Exception:      # engine giả/duck-type có thể không có reset → vẫn phải thoát
            pass
        self._state = STATE_LOST
        self._lost_streak = max(self._lost_streak, self.lost_after_frames)
        self._verify_left = 0
        self._confirm_count = 0
        self._confirm_box = None
        # P1 vòng 2 review: ca ĐÁNG QUAN TÂM NHẤT là verify **THẤT BẠI**, mà bản đầu trả Step
        # không mang cos ⇒ CSV trống đúng ở ca cần soi ("cổng xác minh có chặn được vùng sai không").
        cos = self._last_verify_cos
        self._last_verify_cos = None
        lost = self._lost_result()
        # Chi phí của việc vừa bị vứt — vào `latency_ms` của dòng CSV để `search_mean_ms` đếm được
        # (xem docstring). `LostResult.elapsed_ms` mặc định 0.0 = "không gọi model", KHÔNG đúng ở đây.
        if elapsed_ms is None:
            t0 = getattr(self, "_t0_buoc", None)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0 if t0 else 0.0
        lost.elapsed_ms = max(0.0, float(elapsed_ms))
        return Step(result=lost, state=self._state, reid_score=reid_score,
                    verify_cos=cos, ly_do=ly_do)

    def _match_object(self, frame):
        """Tìm lại vật: lọc rẻ bằng NCC (top-K) rồi chấm `object_signature` cho từng ô.

        Trả về (cosine tốt nhất, ô, ncc của ô được chọn). Ô = None khi không có ứng viên.
        Chi phí mỗi frame LOST: NCC ~vài ms + top-K × ~1,4 ms (đo) thay vì 348 ô = 323 ms.
        """
        scales = self.obj_scales or tuple()
        kwargs = {"top_k": self.obj_top_k, "with_scores": True}
        if scales:
            kwargs["scales"] = scales
        pairs = []
        if self._obj_templates:
            # Chạy prefilter trên TẤT CẢ template rồi GỐP: mỗi template một tư thế, vật quay đi
            # thì tư thế khác khớp (đo 04-11: f42 có tpl1 = 0,932 · tpl0 chỉ 0,891 — template cũ
            # TỰ NHIÊN mạnh hơn trên tư thế ngược). Gộp rồi `_filter_by_radius` lọc một lần.
            merged = {}
            for tpl in self._obj_templates:
                for box, ncc in prefilter_candidates(frame, tpl, **kwargs):
                    if box not in merged or ncc > merged[box]:
                        merged[box] = ncc
            pairs = sorted(merged.items(), key=lambda kv: -kv[1])
        if not pairs and (self._size_ema or self._last_obj_size):
            # Không có template (hoặc NCC thất bại) → quét lưới quanh kích thước vật.
            # Dùng EMA kích thước (không phải bbox frame cuối): khi vật đã chui khỏi khung,
            # bbox cuối là rác đè mép (đo 04-11: 71×10 so với size thật 220×204) — dựng lưới
            # theo nó thì lưới toàn ô 8×40 px, chấm descriptor vào ô rác thì cosine vô nghĩa.
            size_grid = self._size_ema or self._last_obj_size
            grid_kwargs = {"stride_frac": 0.5}
            if scales:
                grid_kwargs["scales"] = scales
            boxes = candidate_boxes(frame.shape[:2], size_grid, **grid_kwargs)
            pairs = [(b, -1.0) for b in boxes]
        # Cắt top-K phải RẢI ĐỀU khắp khung và đủ MỌI tỉ lệ. Bản cũ cắt đầu danh sách
        # (`boxes[:top_k]` / `sorted(...)[:top_k]`) mà bộ sinh xếp hàng-trước và tỉ-lệ-trước ⇒
        # chỉ dải trên của tỉ lệ nhỏ nhất được chấm descriptor, nửa dưới/góc phải-dưới không bao
        # giờ có ứng viên (chi tiết + số đo ở `appearance.spread_select`). Đây là nguyên nhân
        # "vật vào lại ở chỗ khác thì không nhận ra" khi không còn template NCC nào.
        pairs = spread_select(pairs, self.obj_top_k, frame.shape[:2])

        # ĐẾM BỘ SINH ở đây (trước lọc bán kính + trước cổng NCC) — P1 review 23-11: đếm sau 2 cổng
        # đó thì `cand_n = 0` lẫn ba ca khác nhau và artifact không trả lời được "bộ sinh có đưa vật
        # vào danh sách hay không".
        self._cand_sinh_n = len(pairs)
        # Vùng tìm nở DẦN: mấy frame đầu chỉ tìm quanh chỗ cũ → không nhảy sang vật khác
        # ở góc phòng (bug thật 29-10: dấu cái ly lại bám vào bóng đèn).
        pairs = self._filter_by_radius(pairs, frame.shape[:2])
        # ĐẾM SAU bán kính (02-12): thiếu số này thì `cand_sinh_n > 0` + `cand_n = 0` vẫn không tách
        # được "bán kính bỏ hết" (vùng tìm còn hẹp — đúng ca 23-11 f113/f114) khỏi "cổng NCC bỏ hết".
        self._cand_sau_ban_kinh = len(pairs)

        # Chọn ứng viên chủ yếu theo NCC (khớp mẫu ảnh), KHÔNG theo cosine: đo thật 29-10 trên
        # video người dùng — cosine ly/tay = 0,77 (không tách được, vì khối covariance của ứng viên
        # là hình chữ nhật đặc nên vô nghĩa: 0,929), còn NCC thì tách được: ly 0,78 vs tay 0,39.
        #   choice = cosine × size_prior   (cosine là chính; prior phá thế hoà khi nhiều ô cùng điểm)
        #   cos vẫn tính để báo cáo + làm cổng lỏng (chặn trường hợp kỳ dị)
        best_ncc = -1.0
        best_raw = -1.0
        best_box = None
        best_choice = -1.0
        veto_raw, veto_ncc = -1.0, -1.0      # điểm của ứng viên bị BỎ vì trùng mặt (để hiệu chuẩn)
        height, width = frame.shape[:2]
        # Diện tích chống sai lệch — dùng EMA (size thật) không phải bbox frame cuối (rác mép).
        size_ref = self._size_ema or self._last_obj_size
        target_area = (size_ref[0] * size_ref[1]) if size_ref else None
        # VETO mặt/đầu — lọc TRONG vòng lặp, không phải sau khi đã chọn xong.
        # P1 review 21-11: bản đầu veto ô tốt nhất rồi bỏ CẢ frame ⇒ nếu MẶT xếp hạng trên vật
        # thật (đo: mặt cosine 0,9739 > ca đúng thấp nhất 0,770) thì vật nằm trong top-K nhưng
        # không bao giờ được xét ⇒ phiên kẹt `reacquiring` vô hạn dù vật đang trong khung.
        # Detect MỘT lần cho cả vòng lặp (YuNet ~29 ms), chỉ khi veto đang có hiệu lực.
        if self.face_veto is not None and not self._ref_phu_mat:
            faces = self._mat_trong(frame)
            # sticky: mặt phủ ô chọn BAN ĐẦU ⇒ người dùng vốn muốn bám mặt ⇒ tắt veto từ đây
            if faces and self._ref_bbox is not None:
                if self._phu_mat(frame, self._ref_bbox, faces=faces) >= NGUONG_PHU_MAT:
                    self._ref_phu_mat = True
                    faces = ()
        else:
            faces = ()
        for (x1, y1, x2, y2), ncc in pairs:
            # Lưu ý khi đọc `veto_mat_n` (P3 review vòng 3): cổng NCC đứng TRƯỚC kiểm veto nên bộ đếm
            # chỉ tính ứng viên **đã qua cổng** ⇒ nó là CẬN DƯỚI của "số ứng viên trùng mặt bị chặn"
            # (ca "vào ĐẦU" ncc 0,356 bị cổng 0,40 loại trước, không được đếm là veto).
            if self.obj_ncc_min > 0.0 and not ncc_dat_cong(ncc, self.obj_ncc_min):
                self._cand_ncc_loai += 1
                if ncc > best_ncc:
                    best_ncc = ncc          # ghi lại điểm ứng viên tốt nhất bị loại (để hiệu chuẩn)
                continue
            mask = np.zeros((height, width), bool)
            mask[max(0, y1):min(y2, height), max(0, x1):min(x2, width)] = True
            sig = object_signature(frame, mask)
            if sig is None:
                continue
            raw = best_match(self._obj_refs, sig)
            self._cand_n += 1
            if raw > self._cos_truoc_cong:
                self._cos_truoc_cong = float(raw)   # TRƯỚC mọi cổng (để tách "bộ sinh" vs "cổng")
            if faces and self._trung_mat(frame, (x1, y1, x2, y2), faces=faces):
                # P1 review vòng 2: bản trước `continue` TRƯỚC khi chấm ⇒ `reid_score/ncc` = -1, trùng
                # giá trị "không có ứng viên" ⇒ artifact KHÔNG hiệu chuẩn được ngưỡng (đúng thứ ta cần
                # để chốt `NGUONG_PHU_MAT`). Chấm rồi mới bỏ; chi phí ~1,4 ms chỉ khi có veto.
                self.veto_mat_n += 1
                self._cand_trung_mat += 1
                if raw > veto_raw:
                    veto_raw, veto_ncc = raw, ncc
                continue
            if not accept_candidate(raw, float(ncc), self.obj_threshold, self.obj_ncc_min):
                # Cổng NCC đã chạy ở trên ⇒ nhánh này chỉ có thể là cos < `obj_threshold`.
                self._cand_diem_thap += 1
                continue            # cổng chính = cosine, cổng phụ = NCC (mặc định tắt)
            if not self.geo_profile.is_compatible((x1, y1, x2, y2)):
                self._cand_hinh_hoc += 1
                continue            # cổng hình học (ticket 03): chặn mảng tường/công tắc khác tỉ lệ diện tích & w/h
            self._cand_qua_cong += 1
            prior = 1.0
            if target_area:
                area = max(1, (x2 - x1) * (y2 - y1))
                prior = float(np.sqrt(min(area, target_area) / max(area, target_area)))
            choice = raw * prior
            if choice > best_choice:
                best_choice, best_raw, best_box, best_ncc = choice, raw, (x1, y1, x2, y2), ncc
        if best_box is None and veto_raw >= 0.0:
            # Không còn ứng viên nào khác ⇒ trả điểm của ô BỊ VETO để CSV/HUD có số thật
            # (Step.vetoed nói rõ nó đã bị bỏ, nên không ai hiểu nhầm là đã nhận).
            return veto_raw, None, veto_ncc
        return best_raw, best_box, best_ncc

    # -- nội bộ --
    def _stamp_frame_idx(self, result) -> None:
        """Gán frame_idx theo bộ đếm của session (engine.start reset bộ đếm của engine).

        Phải làm ở MỌI frame, không chỉ frame nhận lại — nếu không, sau khi nhận lại CSV
        sẽ lùi số (lỗi thật 22-10: ... 213 → 1) và biểu đồ quỹ đạo bị sai.
        """
        try:
            result.frame_idx = self._frame_idx
        except AttributeError:  # engine giả/duck-type không cho ghi → bỏ qua
            pass

    def _lost_result(self) -> LostResult:
        return LostResult(frame_idx=self._frame_idx)

    def _duoc_ghi_bo_nho(self) -> bool:
        """Trạng thái hiện tại có đủ tin để GHI vào bộ nhớ dài hạn (neo/danh tính) không.

        Hai ca bị chặn, đều là đường NHIỄM BỘ NHỚ đã gặp thật:

        - `_suspicious`: tầng hiển thị đã kết luận vùng này không phải vật ⇒ mask ở đây là vùng
          SAI (ca 21-11: bám sang cửa/tường be cùng tông với điện thoại be).
        - `_verify_left > 0`: vừa `engine.start()` trên một ứng viên CHƯA xác minh xong ⇒ 1–2
          frame đầu chưa được coi là "vật thật".
        """
        return not (self._suspicious or self._verify_left > 0)

    def _tin_cay_duoc(self, cos, sig) -> bool:
        """Frame này có đủ bằng chứng để trở thành VỊ TRÍ TIN CẬY không.

        `cos` = cosine với **neo của phiên** (`cos_voi_neo`, tính MỘT lần ở `_collect_reference`),
        `sig` = đặc trưng vùng mask của frame (dùng cho nhánh dự phòng).

        Điều kiện chặt hơn `_duoc_ghi_bo_nho`: đặc trưng phải khớp **neo của phiên** với ngưỡng
        cosine của chính phiên, chứ KHÔNG phải khớp bộ nhớ cuốn `_obj_refs`.

        Vì sao đổi sang neo (review độc lập 30-11, P1): `_obj_refs` là cửa sổ 8 frame (bị thay liên
        tục) nên "khớp bộ nhớ cuốn" chỉ là **liên tục giữa hai frame liền nhau** — mẫu cũ rời khỏi
        cửa sổ sau 8 bước, sau đó cửa sổ so với chính nó. `NeoDanhTinh` khác hẳn: `thu()` **ngừng
        nạp khi đủ `max_anchors`** (khoá bằng `test_neo_khong_bi_ghi_de`) nên neo là 3–5 mẫu ĐẦU
        của phiên ⇒ cos ở đây là khoảng cách tới **mốc gốc**, không trôi theo vật.
        (Review đo trên cảnh nền đổi: tịnh tiến 5/10/20/40 px cho cos **~0,95/~0,85/~0,67/~0,50**.
        Fixture tổng hợp của repo KHÔNG tái lập được dãy đó vì `object_signature` chuẩn hoá theo ô
        nên tịnh tiến cứng gần như không đổi — muốn tái lập phải có nền có texture.)

        **Giới hạn còn lại, phải nói kèm:** neo BẤT BIẾN ⇒ đổi sáng/đổi góc lớn làm cos tụt dưới
        ngưỡng và mốc tin cậy **đứng yên** (đúng ý "chỉ cập nhật sau khi xác nhận", nhưng nghĩa là
        phiên dài có thể giữ mốc cũ); với `--reid-obj-threshold 0,75` của bộ cờ demo, chỉ
        **25,1 %** frame tracking của `chai_vaolai` đạt ngưỡng (đo trên `track_cos` của
        `data/tmp_testbinh/lt_base_metrics.csv`: 230/915 dòng ≥ 0,75) ⇒ mốc nhích rất thưa — đúng
        thiết kế nhưng phải biết trước. Và nếu người dùng chọn ô lệch thì 3–5 mẫu neo là vùng nền —
        ca đó cần nhãn người, không phải ngưỡng.

        Frame ĐẦU (neo chưa đủ `MIN_ANCHORS`) dùng bộ nhớ cuốn — cửa sổ đó chỉ gồm những frame người
        dùng chọn ô, còn từ frame thứ 3–5 trở đi thì neo là bằng chứng.
        """
        if not self._duoc_ghi_bo_nho():
            return False
        if not self.neo.co_neo:
            # Chưa đủ neo (3 mẫu): cửa sổ này chỉ gồm những frame ĐẦU do người dùng chọn ô, nên
            # vẫn dùng bộ nhớ cuốn để không đóng băng mốc ngay từ frame 1.
            if not self._obj_refs:
                return True
            if sig is None:
                return False
            return best_match(self._obj_refs, sig) >= float(self.obj_threshold)
        if cos is None:
            return False                      # "chưa đo" ≠ "khớp"
        return cos >= float(self.obj_threshold)

    @property
    def trusted_center(self):
        """Tâm (x, y) của lần thấy cuối ĐÃ xác nhận danh tính; `None` = chưa có bằng chứng nào."""
        return self._trusted_center

    def _collect_reference(self, frame, bbox, mask=None) -> None:
        """Lưu mẫu tham chiếu: khuôn mặt nằm trong bbox (nếu bật cue mặt) VÀ/hoặc
        đặc trưng ngoại hình của vùng mask (nếu bật cue vật thể). Cả hai đều qua cổng chất lượng.
        """
        if self.face_on:
            hit = pick_face_near(self.embedder.detect(frame), bbox)
            if hit is not None and face_quality_ok(hit.bbox, hit.score,
                                                   self.min_face_px, self.min_score):
                self._refs.append(hit.embedding)
        if self.object_on and mask is not None:
            obj_box = mask_to_bbox(mask)
            if obj_box is not None:
                self.geo_profile.update(obj_box)
            if obj_box is None or not signature_quality_ok(obj_box, mask, self.obj_min_side,
                                                           self.obj_min_fill):
                return
            x1, y1, x2, y2 = obj_box
            h_frame, w_frame = frame.shape[:2]
            # MỐC TÌM CẬP NHẬT TRƯỚC (cả khi chạm mép): vật rời khung ở đâu thì vùng tìm neo ở đó.
            self._last_obj_size = (int(x2 - x1), int(y2 - y1))
            self._last_center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
            # Chạm mép = SAM 2 co mask rác (đo 04-11: 71×10 / 117×46 khi vật đã ra ngoài khung).
            # Sample này không phải "góc nhìn mới của vật" mà là NỀN + mép: nạp vào `_obj_refs`
            # sẽ cho cos ~0,80 với vùng nền/khuôn — "nhận lại" thành công TRÊN VÙNG SAI
            # (bug thật f102 trong `demoip_1104-214922.mp4`: reacquired=True trên vùng TAY).
            #
            # MỚI 05-11-2026: KHÔNG bỏ ngay toàn bộ. Vật nằm sát/ra mép khung là case BẮT BUỘC
            # phải bám được (bug thật `demoip_1105-131222`: ô chọn có y2=479/480 suốt 48 frame →
            # `_obj_refs` rỗng ⇒ `reid_score = -1` ở cả 325 frame, mất dấu 85%, không bao giờ
            # nhận lại). Cách đúng: bỏ đúng **dải mép** rồi đánh giá chất lượng trên phần CÒN THẤY:
            # vật bị cắt nửa vẫn đủ đặc trưng; dải rác 3-4 px thì không còn gì để học.
            clipped = False
            if touches_frame_edge(obj_box, w_frame, h_frame):
                mask_sach, box_sach = clip_mask_border(mask, w_frame, h_frame)
                if mask_sach is None or not signature_quality_ok(
                        box_sach, mask_sach, self.obj_min_side, self.obj_min_fill):
                    return
                if self._size_ema is not None:
                    # Phần thấy phải còn đủ lớn so với kích thước THẬT của vật (EMA) — chặn
                    # đúng ca mask sụp thành dải mỏng khi vật đã ra khỏi khung.
                    ema_area = max(1.0, float(self._size_ema[0]) * float(self._size_ema[1]))
                    if float(np.count_nonzero(mask_sach)) < EDGE_MIN_AREA_FRAC * ema_area:
                        return
                mask, obj_box = mask_sach, box_sach
                x1, y1, x2, y2 = obj_box
                clipped = True
            sig = object_signature(frame, mask)
            if sig is None:
                return
            # --- BỘ NHỚ TIN CẬY (Phase 3) ---
            # `_last_center` ở trên đã nhích theo MỌI frame tracking (kể cả frame đang trôi sang
            # vùng khác), nên nó không phải bằng chứng danh tính. Tâm TIN CẬY chỉ nhích khi frame
            # này khớp NEO của phiên — xem `_tin_cay_duoc`.
            # `cos` tính MỘT lần cho cả hai chỗ dùng (review 30-11, P2): gọi `cos_voi_neo` hai lần
            # cho cùng (frame, mask, neo) là ~2 ms/frame vô ích; và phải chấm TRƯỚC khi nạp mẫu
            # vào neo (bài học 21-11: cos trên chính mẫu vừa thêm ≈ 1,0 một cách cấu trúc).
            cos_neo = cos_voi_neo(self.neo, frame, mask) if self.neo.co_neo else None
            if self._tin_cay_duoc(cos_neo, sig):
                self._trusted_center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
                self.neo.cap_nhat_vi_tri(self._trusted_center, cos_neo,
                                         cos_min=self.obj_threshold)
            self._obj_refs.append(sig)
            # Nạp template NCC ĐỊNH KỲ (không mỗi frame — bug 29-10; không chỉ lần đầu — bug 04-11):
            # nạp khi (1) chưa có template nào, HOẶC (2) ≥ DEFAULT_TEMPLATE_EVERY frame kể từ lần
            # nạp trước. Bbox ở đây ĐÃ sạch mép (đã cắt dải mép ở trên) nên template không chứa
            # pixel viền khung.
            du_nap_lan_nay = (not self._obj_templates
                              or (self._frame_idx - self._last_template_frame) >= DEFAULT_TEMPLATE_EVERY)
            if du_nap_lan_nay:
                tpl = np.array(frame[y1:y2, x1:x2], copy=True)
                self._obj_templates.append(tpl)
                self._last_template_frame = self._frame_idx
            # Cập nhật EMA kích thước — CHỈ khi mask không bị khung cắt (kích thước bị cắt nhỏ hơn
            # thật, đưa vào EMA sẽ làm hẹp vùng tìm và hạ cổng diện tích của các frame sau).
            if not clipped:
                size = (float(x2 - x1), float(y2 - y1))
                if self._size_ema is None:
                    self._size_ema = size
                else:
                    a = 0.2
                    self._size_ema = (a * size[0] + (1 - a) * self._size_ema[0],
                                      a * size[1] + (1 - a) * self._size_ema[1])
