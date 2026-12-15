"""Khuôn mặt ở hai thời điểm: lúc CHỌN Ô (cảnh báo) và lúc ĐANG BÁM (cổng ẩn mask, 28-11).

Vì sao có file này (đo 21-11-2026, hai phiên demo webcam liên tiếp): người dùng chọn một ô mà
**chính nó là khuôn mặt** rồi thắc mắc "hệ bám nhầm chỗ khác". Kiểm bằng YuNet trên frame đầu của
`data/demoip_1121-075227_web.mp4`:

    mặt YuNet  = (256, 208, 197, 228)   (x, y, w, h)
    ô đã chọn  = (258, 241, 212, 201)
    IoU        = 0,768   ⇒ CÙNG một vùng ⇒ hệ đang bám ĐÚNG thứ được chọn, chỉ là thứ đó là mặt.

Hệ quả kéo theo (phiên trước, `data/demoip_1120-224057`): đặc trưng của "vật" chọn cạnh mặt có tông
da ⇒ khi vật rời khung, re-ID khớp **khuôn mặt** với cosine 0,974 / ncc 0,545 và "nhận lại" sai.
Không cổng nào chữa được chuyện đó; chữa ở chỗ **chọn ô**.

Nguyên tắc: chỉ CẢNH BÁO, KHÔNG tự sửa ô của người dùng (bám mặt là hợp lệ nếu ai đó muốn bám mặt).
Chi phí: YuNet 28,9 ms một lần cho mỗi lần chọn (đo trên CPU máy này, 640×480) — không nằm trong vòng
lặp suy luận.

Phần thứ hai của file (28-11-2026): `CongMat` — cổng chạy TRONG vòng lặp suy luận, cho ca ngược
lại: chọn VẬT nhưng hệ bám sang MẶT khi vật rời khung. Nó nằm trong vòng lặp nên chi phí có trần:
YuNet 28,9 ms/lần trên bước VOS 117 ms ⇒ cổng chỉ dò mỗi 2 bước (`CongMat.moi_buoc`).
"""
from __future__ import annotations

import os
from typing import Sequence

# Ngưỡng "ô chọn phủ mặt": IoU với một khuôn mặt. Đo ca thật 0,768 (ô chọn lệch lên trên so với mặt).
# Đặt 0,35 để bắt cả ca ô chọn **to hơn mặt** (ô bao quanh cả người: IoU thấp nhưng mặt nằm trọn bên
# trong ⇒ vẫn nên cảnh báo). 0,35 cũng không bắt oan ô chọn một bàn tay/đồ vật đặt cạnh mặt.
NGUONG_IOU = 0.35


def iou_xywh(a: Sequence[float], b: Sequence[float]) -> float:
    """IoU hai ô `(x, y, w, h)`. Trả 0,0 khi một ô suy biến (rộng/cao ≤ 0)."""
    ax, ay, aw, ah = (float(v) for v in a[:4])
    bx, by, bw, bh = (float(v) for v in b[:4])
    if aw <= 0 or ah <= 0 or bw <= 0 or bh <= 0:
        return 0.0
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    return inter / (aw * ah + bw * bh - inter)


def mat_bi_phu(bbox_xywh: Sequence[float], faces: Sequence[Sequence[float]],
               nguong: float = NGUONG_IOU) -> tuple[tuple, float] | None:
    """Mặt nào (nếu có) bị ô chọn phủ. Hàm THUẦN — `faces` là `(x, y, w, h)`.

    Trả `(mặt, iou)` của mặt có IoU cao nhất vượt `nguong`, hoặc `None`.
    """
    tot_nhat: tuple[tuple, float] | None = None
    for face in faces or ():
        iou = iou_xywh(bbox_xywh, face)
        if iou >= nguong and (tot_nhat is None or iou > tot_nhat[1]):
            tot_nhat = (tuple(float(v) for v in face[:4]), iou)
    return tot_nhat


# ── CỔNG "VÙNG ĐANG BÁM LÀ KHUÔN MẶT" (28-11-2026) ───────────────────────────────────────────
# Vì sao có: người dùng focus VẬT, vật rời khung, ĐẦU/MẶT vào đúng chỗ vật cũ ⇒ SAM 2 gán mask
# cho đầu và bám luôn vào đó. Ca thật `demoip_1127-220109`: bám mặt từ bước 219 tới hết phiên
# (302 bước, đo 28-11: 42/302 bước có ô phủ mặt); `demoip_1127-220002`: bám mặt bước 136–172
# trong khi vật đang cầm là chiếc điện thoại. Cổng NHẢY (`src/identity_guard.py`) im lặng vì
# camera lia mượt (`0` lần bật trong `220109`), `score` **TĂNG** khi bám đầu, và `track_cos`
# KHÔNG tách được vùng sai cùng tông (AGENTS §6) ⇒ tín hiệu duy nhất còn lại là thứ CÓ CẤU TRÚC:
# một khuôn mặt. Vật được chọn KHÔNG phải mặt (kiểm lúc chọn, `face_guard.kiem_o_chon`) mà vùng
# đang bám LẠI là mặt ⇒ chắc chắn không còn là vật.
#
# Ba đại lượng (đo 28-11 trên 7 phiên có video, bảng trong `docs/task/28-11-2026-cong-mat.md`):
#   `phu`  = phần diện tích Ô bị mặt phủ            (luật thô: `phu ≥ 0,5`)
#   `chua` = phần diện tích MẶT nằm trong ô         (mặt nằm TRỌN trong ô)
#   `tam`  = tâm ô có nằm trong ô mặt
# Chỉ `phu` là KHÔNG đủ: phiên `demoip_1128-074451` bám chai dầu (f460/f716) chỉ CHẠM cằm ⇒ phu
# 0,5–0,6 mà ô vẫn là vật. Thêm `tam` + `chua`: báo đúng giữ nguyên trên 2 phiên bám mặt
# (13,9 % → 13,9 % ở `220109`; 21,0 % → 21,0 % ở `220002`) và báo oan giảm 3,6 % → 0,5 %
# (`223612`), 3,3 % → 0,7 % (`074451`), 7,2 % → 3,1 % (`225312`).
NGUONG_PHU_O = 0.5        # phần diện tích Ô bị mặt phủ
NGUONG_PHU_MAT = 0.6      # phần diện tích MẶT nằm trong ô
# Hai bước LIÊN TIẾP mới ẩn: chớp 1 bước (mặt thoáng qua trong ô) không đủ để nói "đang bám mặt".
# Đo: thêm ràng buộc này giữ 40/42 bước đúng ở `220109` và 40/41 ở `220002`, đồng thời đưa
# `223612` 0,5 % → 0,0 % và `074451` 0,7 % → 0,4 %.
SO_BUOC_XAC_NHAN = 2


def phan_bi_phu(bbox_xywh: Sequence[float], faces: Sequence[Sequence[float]]
                ) -> tuple[float, float, bool]:
    """`(phu, chua, tam)` của khuôn mặt **che nhiều nhất** ô `bbox_xywh`; không có mặt ⇒ `(0, 0, False)`.

    Hàm THUẦN (không model) để đo lại được bằng CSV + video, không cần chạy SAM 2.
    """
    ax, ay, aw, ah = (float(v) for v in bbox_xywh[:4])
    if aw <= 0 or ah <= 0:
        return 0.0, 0.0, False
    a_o = aw * ah
    cx, cy = ax + aw / 2.0, ay + ah / 2.0
    tot_nhat = (0.0, 0.0, False)
    for face in faces or ():
        fx, fy, fw, fh = (float(v) for v in face[:4])
        if fw <= 0 or fh <= 0:
            continue
        x1, y1 = max(ax, fx), max(ay, fy)
        x2, y2 = min(ax + aw, fx + fw), min(ay + ah, fy + fh)
        if x2 <= x1 or y2 <= y1:
            continue
        inter = (x2 - x1) * (y2 - y1)
        phu = inter / a_o
        if phu > tot_nhat[0]:
            tot_nhat = (phu, inter / (fw * fh), fx <= cx <= fx + fw and fy <= cy <= fy + fh)
    return tot_nhat


class CongMat:
    """Cổng: vùng đang bám có phải KHUÔN MẶT (khi vật được chọn KHÔNG phải mặt) hay không.

    Dùng (đường `--no-reid`, xem `src/smooth_display.py`):
        cong = CongMat()
        cong.chon(frame, bbox)      # lúc chọn vật: ô chọn có phủ mặt thì cổng TỰ TẮT
        cong.kiem(frame, bbox)      # mỗi bước: True = vùng bám là MẶT ⇒ không được chiếu lên ảnh

    Nguyên tắc giống `IdentityWatch`: cổng KHÔNG tự sửa ô, KHÔNG reset model — nó chỉ nói "vùng
    này không phải vật" để tầng hiển thị NGỪNG VẼ. Người chọn MẶT làm đối tượng vẫn bám mặt bình
    thường (`chon()` ghi nhớ điều đó), vì bám mặt là hợp lệ nếu ai đó muốn thế (`face_guard`).

    Chi phí: YuNet đo 28,9 ms/lần trên CPU máy này (640×480, input 320×320) nên cổng chỉ DÒ mỗi
    `moi_buoc` lần gọi và dùng lại danh sách mặt của lần trước — mặt không đổi chỗ trong 1 bước
    (một bước VOS ~117 ms). Fail-open: thiếu model/`detect` ném ⇒ `detect()` của `BoDoMat` đã
    nuốt lỗi và trả `[]` ⇒ cổng im lặng, phiên không chết.
    """

    def __init__(self, bo_do: "BoDoMat | None" = None, moi_buoc: int = 2,
                 nguong_phu: float = NGUONG_PHU_O, nguong_phu_mat: float = NGUONG_PHU_MAT,
                 so_buoc: int = SO_BUOC_XAC_NHAN, nguong_chon: float = NGUONG_IOU):
        self._bo_do = bo_do or BoDoMat()
        self.moi_buoc = max(1, int(moi_buoc))
        self.nguong_phu = float(nguong_phu)
        self.nguong_phu_mat = float(nguong_phu_mat)
        self.so_buoc = max(1, int(so_buoc))
        self.nguong_chon = float(nguong_chon)
        self.cho_phep_bam_mat = False
        self._lan_goi = 0
        self._faces: list = []
        # Lần gọi `_detect()` gần nhất có DÒ THẬT không (`False` = dùng lại danh sách của lần trước).
        # Đi vào `do_gan_day()` để CSV phân biệt "đo bước này" với "số dán lại" — xem `do_gan_day`.
        self._moi = False
        self._dem = 0
        self._dang_an = False
        # Nguyên liệu của lần chấm GẦN NHẤT (`kiem()`): `phu`/`chua`/`tam` là đúng bộ ba mà cổng dùng
        # để quyết định, `n_mat` = số mặt YuNet thấy trên frame đó. Ghi ra CSV từng bước (29-11) để
        # ngưỡng cổng chấm lại được OFFLINE trên artifact đã commit — hiện **0/93** CSV có `bam_mat`
        # nghĩa là chưa ai kiểm được "cổng bắt đúng bao nhiêu %". `None` = chưa chấm bước nào.
        self._gan_day: dict = self._gan_day_rong()

    @staticmethod
    def _gan_day_rong() -> dict:
        return {"phu": None, "chua": None, "tam": None, "n_mat": 0, "moi": None}

    def do_gan_day(self) -> dict:
        """Bản sao nguyên liệu lần chấm gần nhất: `{"phu", "chua", "tam", "n_mat", "moi"}`.

        Trả `phu/chua/tam = None` khi bước đó cổng **không chấm** (cổng bị tắt do ô CHỌN phủ mặt,
        không có ô, hoặc `bo_qua()` vì mask rỗng) — để CSV phân biệt được "chấm và không đạt" với
        "không chấm" (bẫy `0/None ≠ đã đo`).

        `moi = False` nghĩa là bước đó **không dò mặt lại** (`moi_buoc = 2`) ⇒ `phu/chua/tam` là phép
        so với **danh sách mặt của lần dò TRƯỚC** (cách 1…`moi_buoc-1` bước), không phải phép đo của
        frame này. Thiếu cờ này thì người chấm offline không có cách nào phân biệt hai chuyện đó và
        đọc một cột "từng bước" thành số liệu của từng bước (ticket
        `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md`, ca `binh2`: `mat_phu = 0,626` mà dò lại trên
        chính frame đó ra `phu_mat = 0,0`).

        `moi = None` khi cổng **câm** (thiếu model YuNet ⇒ `BoDoMat.detect` trả `[]`): lúc đó "dò thật
        mà thấy 0 mặt" và "không dò được" là hai chuyện khác nhau — ghi `True` sẽ thành "frame không
        có mặt" (review độc lập 30-11, P3).
        """
        return dict(self._gan_day)

    @property
    def hieu_luc(self) -> bool | None:
        """Model mặt có dùng được không (`None` = chưa dò lần nào) — xem `BoDoMat.hieu_luc`."""
        return getattr(self._bo_do, "hieu_luc", None)

    def chon(self, frame, bbox_xyxy) -> bool:
        """Ghi nhớ lúc CHỌN: ô chọn có phủ khuôn mặt không. Trả `True` = được phép bám mặt.

        `bbox_xyxy` = `(x1, y1, x2, y2)` (cùng hệ với `result.bbox` cả repo).
        """
        self._dem = 0
        self._dang_an = False
        self._gan_day = self._gan_day_rong()
        if bbox_xyxy is None:
            self.cho_phep_bam_mat = False
            return False
        # Dò NGAY cho lần chọn (không dùng danh sách mặt còn nhớ từ vật trước) — test
        # `test_reset_xoa_trang_thai` bắt đúng lỗi này ở bản đầu: `reset()` xoá danh sách mặt
        # nhưng để nguyên bộ đếm nhịp ⇒ bước kế tiếp dùng danh sách RỖNG mà không dò.
        self._lan_goi = 0
        x1, y1, x2, y2 = (float(v) for v in bbox_xyxy[:4])
        mat = mat_bi_phu((x1, y1, max(1.0, x2 - x1), max(1.0, y2 - y1)), self._detect(frame),
                         nguong=self.nguong_chon)
        self.cho_phep_bam_mat = mat is not None
        return self.cho_phep_bam_mat

    def kiem(self, frame, bbox_xyxy) -> bool:
        """Bước này có phải "vùng bám là MẶT" (và giữ được `so_buoc` bước) ⇒ ẩn mask/ô.

        Vào sau `so_buoc` bước LIÊN TIẾP thoả, ra ngay khi hết thoả (không latch): vật quay lại
        thì ô hiện lại trong đúng 1 bước, không cần bấm phím — cùng tinh thần "tự nhận lại" 28-11.
        """
        if self.cho_phep_bam_mat or bbox_xyxy is None:
            self._dem = 0
            self._dang_an = False
            self._gan_day = self._gan_day_rong()
            return False
        x1, y1, x2, y2 = (float(v) for v in bbox_xyxy[:4])
        if x2 <= x1 or y2 <= y1:
            self._dem = 0
            self._dang_an = False
            self._gan_day = self._gan_day_rong()
            return False
        faces = self._detect(frame)
        phu, chua, tam = phan_bi_phu((x1, y1, x2 - x1, y2 - y1), faces)
        if self.hieu_luc is False:
            # Cổng CÂM: "0 mặt" ở đây là "KHÔNG dò được", không phải "frame không có mặt" ⇒ không
            # ghi nguyên liệu nào (bẫy `0/None ≠ đã đo`); `mat_phu = 0.0000` sẽ bị đọc thành "đã chấm".
            self._gan_day = self._gan_day_rong()
            return False
        # Ghi nguyên liệu NGAY tại đây (không phải nơi khác) ⇒ CSV luôn khớp đúng bộ ba đã dùng để ra
        # quyết định, và chấm lại offline bằng ngưỡng nào cũng được.
        self._gan_day = {"phu": phu, "chua": chua, "tam": bool(tam), "n_mat": len(faces or ()),
                         "moi": bool(self._moi)}
        dat = bool(tam) and phu >= self.nguong_phu and chua >= self.nguong_phu_mat
        if dat:
            self._dem += 1
        else:
            self._dem = 0
            self._dang_an = False
        if self._dem >= self.so_buoc:
            self._dang_an = True
        return self._dang_an

    def face_snapshot(self):
        """Sao chép vị trí mặt của bước vừa chấm, không chạy lại bộ dò."""
        return tuple(tuple(map(float, face[:4])) for face in self._faces)

    def _detect(self, frame) -> list:
        """Danh sách mặt của frame GẦN NHẤT — chỉ dò mỗi `moi_buoc` lần gọi (YuNet 28,9 ms).

        Đặt `self._moi` = lần gọi này có **dò thật** không; `moi_buoc = 1` (dò mỗi bước) ⇒ luôn `True`.
        """
        self._lan_goi += 1
        self._moi = (self._lan_goi - 1) % self.moi_buoc == 0
        if self._moi:
            self._faces = list(self._bo_do.detect(frame) or ())
        return self._faces

    def reset(self) -> None:
        """Quên trạng thái (chọn lại vật / dừng bám)."""
        self.cho_phep_bam_mat = False
        self._dem = 0
        self._dang_an = False
        self._faces = []
        self._moi = False
        self._lan_goi = 0      # để lần `kiem()`/`chon()` kế tiếp DÒ lại, không dùng danh sách rỗng
        self._gan_day = self._gan_day_rong()

    def bo_qua(self) -> None:
        """Bước này KHÔNG có mask ⇒ xoá bộ đếm nhịp nhưng **GIỮ** `cho_phep_bam_mat`.

        Vì sao cần: `kiem()` chỉ được gọi khi mask có (không có mask thì không có gì để ẩn), nên để
        nguyên `_dem` thì "`so_buoc` bước LIÊN TIẾP" vẫn thoả **qua** một bước rỗng ⇒ cổng ẩn mask
        vì một khuôn mặt thoáng qua cách đó một bước — đúng luật AGENTS §6 "cấm đếm bước ổn định khi
        mask rỗng" (review độc lập 28-11, P2).

        KHÔNG dùng `reset()`: nó xoá cả `cho_phep_bam_mat` ⇒ người dùng đã cố ý chọn ô phủ mặt sẽ
        bị cổng bật lại sau mỗi bước mask rỗng.
        """
        self._dem = 0
        self._dang_an = False
        # Bước này KHÔNG chấm ⇒ xoá nguyên liệu, nếu không CSV sẽ ghi nguyên liệu CŨ của bước trước và
        # người chấm offline tưởng bước rỗng cũng đã được chấm.
        self._gan_day = self._gan_day_rong()


def _duong_detector() -> str:
    return os.path.join("models", "face", "face_detection_yunet_2023mar.onnx")


class BoDoMat:
    """Bọc YuNet để đếm mặt trong một frame. LƯỜI + KHÔNG BAO GIỜ NÉM.

    Vì sao không ném: đây là cảnh báo phụ trong đường demo — thiếu model/thiếu opencv phải làm cảnh
    báo im lặng, KHÔNG được làm chết phiên đang chạy (fail-open).
    """

    def __init__(self, model=None, min_score: float = 0.6):
        self._model = model or _duong_detector()
        self._min_score = float(min_score)
        self._det = None
        self._hong = False

    def detect(self, frame) -> list[tuple]:
        """`[(x, y, w, h), …]` trong hệ pixel của `frame`; rỗng khi không detect được."""
        if self._hong or frame is None:
            return []
        try:
            if self._det is None:
                import cv2

                if not os.path.isfile(self._model):
                    self._hong = True          # thiếu model ⇒ im lặng từ đây
                    return []
                self._det = cv2.FaceDetectorYN_create(self._model, "", (320, 320),
                                                      score_threshold=self._min_score,
                                                      nms_threshold=0.3, top_k=5000)
            h, w = frame.shape[:2]
            self._det.setInputSize((int(w), int(h)))
            _, faces = self._det.detect(frame)
            if faces is None:
                return []
            return [(float(f[0]), float(f[1]), float(f[2]), float(f[3])) for f in faces]
        except Exception:                      # fail-open: cảnh báo không được giết phiên
            self._hong = True
            return []

    @property
    def hieu_luc(self) -> bool | None:
        """`True` = đã nạp được model; `False` = thiếu/hỏng (mọi `detect` trả `[]`); `None` = chưa thử.

        Ba trạng thái này phải phân biệt được, cùng lý do `image_size_kiem_duoc` (AGENTS §6): trên
        clone sạch `models/face/*.onnx` bị `.gitignore` ⇒ cổng **CÂM**, và `bam_mat_n = 0` ở đó KHÔNG
        phải "chưa bắt được lần nào" (review độc lập 28-11, P1).
        """
        if self._det is not None:
            return True
        return False if self._hong else None


def kiem_o_chon(frame, bbox_xywh, bo_do: "BoDoMat | None" = None) -> tuple[str | None, tuple | None]:
    """`(câu cảnh báo | None, ô mặt bị phủ | None)` — dùng khi cần VẼ ô mặt lên màn hình.

    Trả ô mặt (hệ `(x, y, w, h)`) để tầng hiển thị khoanh đỏ chỗ hệ thống cho là khuôn mặt: người dùng
    thấy ngay "à, ô mình chọn đang trùm lên mặt" thay vì chỉ đọc một dòng console (đo 21-11: cảnh báo
    console đã in đúng `IoU 0.76` mà người dùng vẫn chọn ô trùm mặt 3 lần liên tiếp).
    """
    if bbox_xywh is None:
        return None, None
    bo = bo_do or BoDoMat()
    mat = mat_bi_phu(bbox_xywh, bo.detect(frame))
    if mat is None:
        return None, None
    face, iou = mat
    cau = (f"[CANH BAO] o ban chon PHU KHUON MAT (IoU {iou:.2f} voi mat {tuple(int(v) for v in face)}).\n"
           "            Neu ban muon bam VAT: bam 'r' roi chon lai o CHI quanh vat (dung de mat trong o).\n"
           "            Ly do do duoc (21-11): vat cung tong mau da canh mat -> re-ID nhan lai vao MAT "
           "(cosine 0.974 / ncc 0.545) - khong nguong nao chan duoc.")
    return cau, face


def canh_bao_chon_o(frame, bbox_xywh, bo_do: "BoDoMat | None" = None) -> str | None:
    """Câu cảnh báo (ASCII, in ra console) nếu ô chọn phủ khuôn mặt; `None` nếu không.

    ASCII vì console Windows (cp1258/cp437) làm hỏng dấu tiếng Việt — cùng quy ước HUD của repo.
    """
    cau, _ = kiem_o_chon(frame, bbox_xywh, bo_do=bo_do)
    return cau
