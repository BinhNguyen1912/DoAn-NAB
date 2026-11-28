"""
Phát hiện "đổi danh tính" (identity switch) — chọn mặt A, A bị che rồi nó nhảy sang mặt B.

Chức năng: hàm thuần so sánh **ô bao của lần suy luận trước** với **lần hiện tại**; nếu tâm nhảy
quá xa trong một bước (không thể là chuyển động thật) thì trả True để hệ thống **cảnh báo** người
dùng bấm `r` chọn lại.

Input  : prev_bbox, cur_bbox (x1,y1,x2,y2) theo toạ độ frame gốc; frame_shape (H, W);
         max_jump_ratio = ngưỡng nhảy tối đa, tính theo đường chéo khung (mặc định 0.25 = 25%).
Output : bool — True nếu nghi ngờ đã bám sang đối tượng khác.
Lưu ý  : đây là **cảnh báo**, không phải sửa lỗi. Re-identification (nhận lại đúng người sau khi
         bị che) cần mô hình nhận dạng riêng — spec xếp ngoài phạm vi. Ô bao rỗng (mất dấu)
         không bị coi là "đổi danh tính".
"""
import math

DEFAULT_MAX_JUMP_RATIO = 0.25

# BƯỚC VOS DÀI BẤT THƯỜNG ⇒ ngưỡng px/BƯỚC mất nghĩa (đo 25-11, phiên `demoip_1125-084425`).
# Người dùng báo *"sao nó lag dữ vậy"*: máy bị chiếm lúc 8h45 ⇒ **2004 ms/bước** (bình thường 137 ms).
# Cùng lúc cổng báo oan ở f3: tâm nhảy **239 px** > trần **200 px** — nhưng 239 px trong **851 ms** chỉ là
# **281 px/s**, tay cầm vật đi bình thường. Ngưỡng hiện tại tính **px/bước**, nên máy càng chậm thì cùng
# một tốc độ tay càng dễ vượt ngưỡng. Đây KHÔNG phải nới trần (đã đo 24-11: nới vô điều kiện 0,25→0,30
# làm MẤT ca báo đúng) mà là **chỉ nới khi bước dài bất thường**:
#   `radius = max(base, TỐC_ĐỘ_TỐI_ĐA × step)` và trần `0,35 × đường chéo`, chỉ khi `step > 0,5 s`.
# Đo trên 10 phiên đóng băng + phiên 25-11 (cùng `IdentityWatch`): bỏ **đúng 1** lần báo (f3 của phiên
# 25-11) và **giữ 7/7** ca báo đúng (bước của chúng 131–352 ms, dưới ngưỡng 0,5 s ⇒ luật KHÔNG kích hoạt).
# Artifact: `data/eval_gate_rules_2026-11-25_metrics.json` (luật `cham_noi_theo_dt`).
DT_CHAM_BI_THUONG_S = 0.5
TOC_DO_TOI_DA_PX_S = 1500.0      # tay lia vật ngang khung 640 px trong ~0,4 s
TRAN_CHAM_RATIO = 0.35           # trần nới cho bước dài (0,25 → 0,35)


def _center(bbox):
    x1, y1, x2, y2 = bbox
    return (x1 + x2) / 2.0, (y1 + y2) / 2.0


def search_window_radius(bbox, frame_shape, lk_velocity=None,
                         motion_scale=1.5, min_ratio=0.10,
                         max_jump_ratio=DEFAULT_MAX_JUMP_RATIO,
                         step_seconds=None) -> float:
    """Tính bán kính dịch chuyển tối đa hợp lý cho đối tượng.

    Dựa trên kích thước đối tượng (size = max(w, h)) và vận tốc Lucas-Kanade.
    Tránh trường hợp vật thể nhỏ bị nhảy 100-150 px sang tường mà ngưỡng 25% đường chéo
    khung (200 px) vẫn bỏ lọt (ca remote máy lạnh trắng 21-11).
    """
    if not bbox or tuple(bbox) == (0, 0, 0, 0):
        return 0.0
    h, w = frame_shape[0], frame_shape[1]
    diagonal = math.hypot(w, h)
    w_obj = abs(bbox[2] - bbox[0])
    h_obj = abs(bbox[3] - bbox[1])
    size_obj = max(w_obj, h_obj)

    ratio_factor = max_jump_ratio / DEFAULT_MAX_JUMP_RATIO
    effective_min_ratio = min(min_ratio, max_jump_ratio)
    radius = max(effective_min_ratio * diagonal, motion_scale * size_obj * ratio_factor)
    if lk_velocity is not None:
        vx, vy = float(lk_velocity[0]), float(lk_velocity[1])
        radius += math.hypot(vx, vy)

    cap = max_jump_ratio * diagonal
    # Bước VOS dài BẤT THƯỜNG (máy bị chiếm, bước ~1-3 s): nới theo THỜI GIAN, xem hằng số ở đầu tệp.
    # Chỉ áp dụng khi người dùng KHÔNG tự siết `max_jump_ratio` (cờ chẩn đoán của demo).
    if (step_seconds is not None and float(step_seconds) > DT_CHAM_BI_THUONG_S
            and max_jump_ratio >= DEFAULT_MAX_JUMP_RATIO):
        radius = max(radius, TOC_DO_TOI_DA_PX_S * float(step_seconds))
        cap = max(cap, TRAN_CHAM_RATIO * diagonal)

    return min(radius, cap)


def is_suspect_switch(prev_bbox, cur_bbox, frame_shape,
                      max_jump_ratio=DEFAULT_MAX_JUMP_RATIO,
                      lk_velocity=None,
                      use_search_window=True,
                      step_seconds=None):
    """True nếu tâm ô bao nhảy ra ngoài bán kính chuyển động hợp lý (search window)."""
    if not prev_bbox or not cur_bbox:
        return False
    if tuple(prev_bbox) == (0, 0, 0, 0) or tuple(cur_bbox) == (0, 0, 0, 0):
        return False
    (px, py), (cx, cy) = _center(prev_bbox), _center(cur_bbox)
    expected_x, expected_y = px, py
    if lk_velocity is not None:
        expected_x += float(lk_velocity[0])
        expected_y += float(lk_velocity[1])

    jump = math.hypot(cx - expected_x, cy - expected_y)

    if use_search_window:
        radius = search_window_radius(prev_bbox, frame_shape, lk_velocity=lk_velocity,
                                      max_jump_ratio=max_jump_ratio,
                                      step_seconds=step_seconds)
        return jump > radius

    h, w = frame_shape[0], frame_shape[1]
    diagonal = math.hypot(w, h)
    return jump > max_jump_ratio * diagonal


DEFAULT_CLEAR_KEY = "c"

# Ba trạng thái của cổng nghi (24-11). Vì sao phải có trạng thái THỨ BA:
#   `ok`            — bám bình thường, vẽ mask đầy đủ (tin cậy).
#   `nghi`          — vừa có cú nhảy vô lý: KHÔNG vẽ mask, chỉ vẽ ô nét đứt (luật 21-11).
#   `chua_xac_minh` — sau `settle_steps` bước bám ổn định (không nhảy, mask còn) mà KHÔNG ai xác
#                     nhận: VẪN vẽ nhưng ở kiểu "chưa xác minh" (viền mask nét đứt, không tô,
#                     không quỹ đạo) — không phải kiểu tin cậy.
# Đo 24-11 (phiên `demoip_1124-125109`, 246 frame): cổng báo ĐÚNG ở f137 (ô nhảy sang tóc) rồi
# **tự bám lại đúng cái thìa ở t≈40 s**, nhưng latch không có đường xoá nào (chỉ `r`/`c`/reacquire —
# re-ID đang TẮT) ⇒ **109/246 = 44,3 % phiên** chỉ có ô nét đứt, người dùng nói "nó chỉ nghi thôi".
TRANG_THAI_OK = "ok"
TRANG_THAI_NGHI = "nghi"
TRANG_THAI_CHUA_XAC_MINH = "chua_xac_minh"

# 8 bước VOS ≈ 1,3 s (4,5 bước/s) … 1,8 s (6,3 bước/s). Đủ để KHÔNG hạ ngay ở cú nhảy thứ hai
# (nhấp nháy) và đủ ngắn để phiên demo không chết. Số này KHÔNG phải ngưỡng an toàn: nó chỉ đổi
# kiểu vẽ (ấn/hiện), không biến vùng đáng ngờ thành "đã kiểm" — muốn tin cậy thì phải `c`/`r`.
DEFAULT_SETTLE_STEPS = 8

# "VẬT RỜI KHUNG RỒI VÀO LẠI" KHÔNG PHẢI "ĐỔI ĐỐI TƯỢNG" (đo 24-11, phiên `demoip_1124-193026`).
# Người dùng báo: *"ra khung khoảng 10 s, đưa vào lại thì bị nghi, từ đó không nhận diện lại nữa"*.
# Đọc CSV phiên đó: `mask_area = 0` **15 frame liền** (f248–262) ⇒ f263 model trả lại mask đầu tiên
# nhưng chỉ **559 px** (0,346× `bbox_area_ref` — một mẩu rác, không phải vật) ⇒ f264 trả mask thật
# 24 100 px ở chỗ khác ⇒ cổng chấm "nhảy" giữa MẨU RÁC và VẬT, báo nghi, rồi latch giữ tới hết phiên:
# **140/404 = 34,7 %** phiên KHÔNG TIN CẬY, trong đó **132 frame = 32,7 %** là `chua_xac_minh` (ô nét
# đứt, không tô) và 8 frame đầu là `nghi` ⇒ người dùng thấy "không nhận diện lại nữa". Trước đó cùng
# phiên còn 5 đoạn mất dấu dài 8–22 frame.
# Vì sao 3 (và BIÊN MỎNG tới đâu): 1–2 frame rỗng là **nhấp nháy**. Ca báo ĐÚNG đã biết sát ngưỡng là
# `125109#137` (vắng **1** frame, có mặt trong nhóm nhãn ⇒ đo được: ngưỡng 2 vẫn giữ, vì f136 có mask
# nên mốc được đặt lại). Phiên `121732` **cũng** có 2 frame rỗng liền (f176–177, đọc từ CSV) — nhưng ca
# đó **KHÔNG tái lập được** bằng replay hiện tại (CSV không có cột `nghi_doi_tuong`, f178 là
# `reacquired=1` của re-ID nên đường CLI đi nhánh `watch.reset()`, `fire: 0` với mọi luật trong
# `data/eval_gate_rules_*`) ⇒ chỉ dùng làm **ví dụ biên**, KHÔNG được trích như "ngưỡng 2 mất ca
# đúng". Đây KHÔNG phải "ngưỡng an toàn", chỉ là ranh giới giữa "nhấp nháy" và "vắng"; muốn nói
# "3 là đúng" phải có thêm ca nhãn (nợ V0 của plan 24-11).
DEFAULT_LOST_RESET_STREAK = 3

# Số bước ĐẦU của phiên bám mới mà cổng KHÔNG chấm nhảy. Vì sao > 1: bước đầu sau khi vắng (**f263**)
# đã tự khỏi bị chấm (mốc = ô rỗng), nhưng bước THỨ HAI (**f264**) lại lấy mẩu rác f263 làm mốc ⇒ cần
# 2 bước. Sau đó mốc là một ô thật (mask 24k px) nên chấm lại là đúng.
DEFAULT_REACQ_GRACE_STEPS = 2

# ── ROUND-TRIP: "cú nhảy" RỒI "quay về chỗ cũ" ⇒ chưa hề MẤT vật, chỉ là rung -------------------
# Vấn đề (đo 25-11, phiên `demoip_1125-100334`): cổng báo ở f114 vì tâm nhảy **229 px** sang vùng
# phantom, rồi **f115 quay lại** cách chỗ cũ **47 px** — vật CHƯA BAO GIỜ đổi. Nhưng latch không có
# đường tự xoá (đường `--no-reid` không có re-ID reacquire) ⇒ **33 frame (20,6 %) chỉ vẽ viền nét đứt**,
# người dùng thấy "nghi cũng đúng vật mà không về box đỏ". Đo thêm: ô nét đứt 18 / 34 / 60 % ở 3 phiên.
#
# Luật: khi đang `nghi`, nếu trong `k` bước đầu và tâm ô về trong **θ×kích thước vật** của ô TIN CẬY
# (ô ngay trước cú nhảy) ⇒ `reset()` về `ok`. Đây KHÔNG phải "tự tuyên bố đã xác minh danh tính" —
# nó nói một điều hẹp hơn: *"ta chưa từng mất vật, chỉ đường bám rung một bước"*.
#
# SỐ ĐO (replay trên chính code này, `scripts/replay_latch_settle.py`):
#   • 10 phiên đóng băng có nhãn (1 509 frame): **không đổi một frame nào** (56 ẩn / 64 chưa-xác-minh);
#   • 7/7 ca báo ĐÚNG đã dán nhãn: **giữ nguyên**;
#   • ca báo OAN đã xác nhận `085815#47`: **KHÔNG xoá** (`d/size = 1,16 > 0,3`) — luật này không "sửa"
#     báo oan, đừng bán nó như vậy;
#   • phiên bị phàn nán `100334`: ẩn **9 → 1**, chưa-xác-minh **33 → 0**.
# `k=8` thì bắt đầu xoá cả ca thật ở `144057` (37/48 → 28/18) ⇒ **k=2** là mức đã đo là an toàn.
DEFAULT_ROUND_TRIP_STEPS = 2
DEFAULT_ROUND_TRIP_THETA = 0.3          # × max(w,h) của ô tin cậy

# 28-11 ĐÍNH CHÍNH: khối trên vẫn cấm "N bước ổn định rồi tự tin lại" (24-11 D1) — nhưng `--tu-do`
# NAY ĐÃ SHIP theo yêu cầu người dùng 28-11 ("tự hết, không bấm phím"). Câu "CẤM" chỉ còn đúng cho
# mặc định của class (`0` = tắt, artifact cũ tái lập từng frame); đường CLI demo truyền 17.
# Giá trị dưới đây là của `./run demoip` (`run:351`) — KHÔNG phải mặc định của class. Hai đường ship
# KHÁC nhau: CLI demo **17**, đường web (`live_tracking.py:857`) không truyền cờ ⇒ **0**.
# Vì sao cần một hằng số dùng chung: đúng lớp lỗi plan 28-11 bắt được — replay dựng `IdentityWatch`
# thiếu hai núm (round_trip 0 vs 2, tu_do 0 vs 17) nên mọi số công bố là của cấu hình không ai chạy.
# `tests/test_identity_guard.py` canh hằng số này khớp dòng `--tu-do` trong `run`.
DEMOIP_TU_VE_DO_STEPS = 17

# Hai ĐƯỜNG runtime ship cấu hình cổng KHÁC nhau ⇒ đừng gộp thành một nhãn "đang ship" duy nhất.
# (Tên riêng của từng cặp núm, dùng để dán nhãn số đo — review độc lập 28-11, P2.)
# `khong-tu-do` KHÔNG chỉ là đường web: `tools/run_live.py --display` (không `--smooth`) cũng dựng
# `IdentityWatch` mà không truyền `tu_ve_do_steps` ⇒ cùng cặp (2, 0). Đừng đặt tên nhãn là "web".
DUONG_CUA_CONG = {
    (DEFAULT_ROUND_TRIP_STEPS, DEMOIP_TU_VE_DO_STEPS): "cli-demoip",
    (DEFAULT_ROUND_TRIP_STEPS, 0): "khong-tu-do",
}


def duong_dung_cua_cong(round_trip_steps, tu_ve_do_steps) -> str:
    """Tên đường runtime dùng đúng cặp núm này, hay `"khac"` — để DÁN NHÃN số đo cho đúng.

    Vì sao phải có (review 28-11, P2): một boolean `khop_cau_hinh_ship` trả lời cho HAI đường sẽ in
    "KHÔNG phải cấu hình đang ship" khi chạy `--tu-do 0` — mà `(2, 0)` **chính là** cấu hình đường web
    (`live_tracking.py:857`) và của `--display` không `--smooth` ⇒ nhãn sai làm người đọc vứt một số
    hợp lệ, hoặc tệ hơn là trích số CLI mà tưởng là số web.
    """
    return DUONG_CUA_CONG.get((max(0, int(round_trip_steps)), max(0, int(tu_ve_do_steps))), "khac")


def _kich_thuoc(bbox) -> float:
    return max(abs(bbox[2] - bbox[0]), abs(bbox[3] - bbox[1]))


class IdentityWatch:
    """Cổng "nghi đổi đối tượng" **CÓ NHỚ** (latch) — báo một lần thì giữ trạng thái nghi.

    Vì sao phải nhớ (đo 21-11 trên phiên `demoip_1121-121732`): cổng nhảy báo ĐÚNG ở f178 khi hệ bám
    sang cửa/tường be cùng tông, nhưng sau cú nhảy đó chuyển động lại **mượt** ⇒ `is_suspect_switch`
    KHÔNG báo lại lần nào nữa, và hệ vẫn vẽ mask SAI thêm **65 frame**. Cảnh báo một lần mà không nhớ
    là cảnh báo vô dụng: người dùng đang nhìn màn hình, không đọc console.

    Đo chi phí báo (replay 18 phiên, 2 973 frame, `data/jump_gate_replay_2026-11-21_metrics.json`):
    cổng chỉ báo **21 lần = 0,71 %** số frame ⇒ ẩn ô khi nghi là rẻ.

    Đây KHÔNG phải "tự sửa": hệ không bao giờ tự tuyên bố vùng đáng ngờ là "đã kiểm". Đã đo:
    `track_cos` KHÔNG phân biệt được vùng sai cùng tông (dải 0,752–0,989 nằm trong dải ca đúng) nên
    không thể tự phán quyết; thứ duy nhất tự làm được là **hạ mức hiển thị** từ "ẩn sạch" xuống
    "vẽ kiểu chưa xác minh" khi đường bám đã ổn định lại (xem `TRANG_THAI_CHUA_XAC_MINH`).
    """

    def __init__(self, max_jump_ratio=DEFAULT_MAX_JUMP_RATIO,
                 settle_steps=DEFAULT_SETTLE_STEPS,
                 lost_reset_streak=DEFAULT_LOST_RESET_STREAK,
                 reacq_grace_steps=DEFAULT_REACQ_GRACE_STEPS,
                 round_trip_steps=0,
                 round_trip_theta=DEFAULT_ROUND_TRIP_THETA,
                 tu_ve_do_steps=0):
        """`settle_steps`: số bước ổn định để hạ `nghi` → `chua_xac_minh`. 0 = TẮT (hành vi cũ:
        ẩn tới hết phiên, chỉ `r`/`c` mới xoá) — dùng để tái lập số của các phiên trước 24-11.

        `lost_reset_streak`: số bước LIÊN TIẾP không có mask để coi là **vật đã rời khung** ⇒ lần có
        mask kế tiếp là **phiên bám mới** (xoá nghi + không chấm nhảy `reacq_grace_steps` bước đầu).
        0 = TẮT (hành vi trước 24-11 tối: mẩu rác sau khi vắng bị dùng làm mốc).
        """
        self.max_jump_ratio = float(max_jump_ratio)
        self.settle_steps = max(0, int(settle_steps))
        self.lost_reset_streak = max(0, int(lost_reset_streak))
        self.reacq_grace_steps = max(0, int(reacq_grace_steps))
        # `round_trip_steps = 0` = TẮT: tái lập hành vi trước 25-11 (replay cũ vẫn khớp từng frame).
        self.round_trip_steps = max(0, int(round_trip_steps))
        self.round_trip_theta = max(0.0, float(round_trip_theta))
        self._moc_nhay = None    # ô TIN CẬY ngay trước cú nhảy (mốc của luật round-trip)
        self._sau_nhay = 0       # đã qua bao nhiêu bước kể từ cú nhảy
        self.so_lan_round_trip = 0   # chẩn đoán: luật này đã xoá nghi bao nhiêu lần
        self._trang_thai = TRANG_THAI_OK
        self._settle = 0
        self._lost = 0          # số bước liên tiếp KHÔNG có mask
        self._grace = 0         # số bước đầu phiên bám mới còn miễn chấm nhảy
        self._vua_bao = False   # cờ của lần gọi `update` gần nhất (đọc được cả trước lần gọi đầu)
        # 28-11: TỰ VỀ `ok` (vẽ lại bình thường) sau `tu_ve_do_steps` bước KHÔNG CÓ CÚ NHẢY mới.
        # 0 = TẮT. Vì sao KHÔNG kèm điều kiện cỡ ô: đã đo 2 bản (28-11) — thêm band 0,7-1,6x thì
        # bộ đếm bị reset liên tục và KHÔNG BAO GIỜ tự về (17 buoc: 0 lần trên `1128-074451`).
        # Đánh đổi đã biết: ca bám mặt `1127-220109` ô trượt ÊM nên sẽ tự về đỏ sau 2 s dù đang
        # bám sai. Chấp nhận vì yêu cầu 28-11: tự hết, không bấm phím.
        self.tu_ve_do_steps = max(0, int(tu_ve_do_steps))
        self.so_lan_tu_ve_do = 0
        self._on_dinh = 0

    @property
    def tai_bam(self) -> bool:
        """Đang trong `reacq_grace_steps` bước đầu của phiên bám mới (cổng MIỄN chấm nhảy)."""
        return self._grace > 0

    @property
    def trang_thai(self) -> str:
        return self._trang_thai

    @property
    def nghi(self) -> bool:
        """Đang CHẶN vẽ mask (chỉ ở trạng thái `nghi`; `chua_xac_minh` thì vẫn vẽ, kiểu khác)."""
        return self._trang_thai == TRANG_THAI_NGHI

    @property
    def chua_xac_minh(self) -> bool:
        """Đã bám ổn định lại nhưng CHƯA ai xác nhận ⇒ vẽ kiểu "chưa xác minh"."""
        return self._trang_thai == TRANG_THAI_CHUA_XAC_MINH

    @property
    def vua_bao(self) -> bool:
        """Bước vừa rồi cổng **thật sự** kết luận "đổi đối tượng" (không bị miễn chấm).

        Đường in cảnh báo/banner phải đọc cờ này thay vì tự gọi `is_suspect_switch` lần nữa:
        nếu không, sửa state machine mà người dùng vẫn thấy WARN + banner (đo 24-11, phiên
        `demoip_1124-193026`: cổng miễn chấm nhưng `_switch_warning` tự chấm lại ⇒ vẫn báo).
        """
        return self._vua_bao

    def update(self, prev_bbox, cur_bbox, frame_shape, lk_velocity=None,
               co_mask=True, nhay=None, buoc_moi=True,
               step_seconds=None) -> bool:
        """Cập nhật bằng một bước VOS; trả True nếu ĐANG CHẶN vẽ mask (trạng thái `nghi`).

        `co_mask` = bước này model THẬT SỰ trả mask (không rỗng). Chỉ đếm bước ổn định khi có mask:
        mask rỗng nghĩa là hệ không có gì để tin, hạ mức lúc đó là vẽ một vùng không tồn tại.

        `nhay` = quyết định "bước này có phải cú nhảy" do BÊN NGOÀI tính (mặc định `None` = dùng
        `is_suspect_switch`). Có mặt để `scripts/eval_gate_rules.py` chấm các LUẬT khác nhau trên CÙNG
        máy trạng thái — nếu script tự chép lại state machine thì hai bản sẽ trôi khỏi nhau (bài học
        "test chép lại logic" trong repo).

        `buoc_moi` = **đây là một BƯỚC VOS mới**, không phải một frame hiển thị lặp lại cùng kết quả.
        Bắt buộc phải phân biệt (review độc lập 24-11, P1): đường web (`live_tracking`) gọi hàm này
        MỖI frame phát, mà `vos_every=3` ⇒ cùng một kết quả VOS được lặp ~3,5 lần (29,8 FPS hiển thị /
        8,5 VOS mỗi giây). Khi đó `lost_reset_streak=3` co lại còn ~1 bước VOS (một VOS rỗng là reset ⇒
        mất ca "nhấp nháy" `125109#137`) và `reacq_grace_steps=2` hết hạn TRƯỚC bước VOS kế (⇒ đúng cú
        "mẩu rác 559 px → vật 24 100 px" vẫn bị chấm và vẫn báo). `buoc_moi=False` ⇒ hàm KHÔNG đổi
        trạng thái gì: cùng một kết quả VOS không mang thêm thông tin về danh tính.
        Hợp đồng: `buoc_moi=False` KHÔNG đổi `_lost`/`_grace`/`_settle`/`_trang_thai`; `vua_bao` là
        cờ **của LẦN GỌI NÀY** nên nó về `False` (đừng đọc `vua_bao` để biết "bước trước có báo không"
        — đọc `nghi`).
        """
        self._vua_bao = False          # cờ của BƯỚC NÀY (reset đầu mỗi `update`)
        if not buoc_moi:
            return self.nghi
        # --- "Vật rời khung rồi vào lại" ≠ "đổi đối tượng" (24-11) ---------------------------
        # Đếm bước vắng; khi mask trở lại sau `lost_reset_streak` bước vắng thì đó là PHIÊN BÁM MỚI:
        # xoá nghi (đường lui duy nhất khi re-ID tắt) và miễn chấm nhảy vài bước đầu, vì mốc so sánh
        # lúc đó là **mẩu rác của lần dò lại** chứ không phải vật (đo: f263 = 559 px = 0,346× tham chiếu).
        if not co_mask:
            self._lost += 1
        else:
            if self.lost_reset_streak > 0 and self._lost >= self.lost_reset_streak:
                self.reset()                       # về `ok` + xoá `_lost`/`_grace`
                self._grace = self.reacq_grace_steps
            self._lost = 0

        if nhay is None:
            nhay = is_suspect_switch(prev_bbox, cur_bbox, frame_shape,
                                    max_jump_ratio=self.max_jump_ratio,
                                    lk_velocity=lk_velocity,
                                    step_seconds=step_seconds)
        if self._grace > 0:
            # Mốc chưa đáng tin ⇒ KHÔNG chấm (và KHÔNG in cảnh báo — xem `vua_bao`).
            self._grace -= 1
            return self.nghi
        da_nghi = self._trang_thai == TRANG_THAI_NGHI
        # --- ROUND-TRIP (25-11): nhảy rồi QUAY VỀ chỗ cũ ⇒ chưa hề mất vật --------------------
        # Chấm TRƯỚC nhánh `nhay` vì **cú quay về cũng là một cú nhảy** (đo `100334` f114→f115:
        # 229 px rồi 217 px ngược lại). Chỉ chấm trong `round_trip_steps` bước ĐẦU của đợt nghi:
        # về muộn hơn thì không còn là "rung một bước" (đo: k=8 bắt đầu xoá cả ca thật `144057`).
        if (da_nghi and self._moc_nhay is not None and self.round_trip_steps > 0 and co_mask):
            self._sau_nhay += 1
            kich_thuoc = _kich_thuoc(self._moc_nhay)
            cx, cy = (cur_bbox[0] + cur_bbox[2]) / 2.0, (cur_bbox[1] + cur_bbox[3]) / 2.0
            mx, my = ((self._moc_nhay[0] + self._moc_nhay[2]) / 2.0,
                      (self._moc_nhay[1] + self._moc_nhay[3]) / 2.0)
            if (self._sau_nhay <= self.round_trip_steps and kich_thuoc > 0
                    and math.hypot(cx - mx, cy - my) <= self.round_trip_theta * kich_thuoc):
                self.so_lan_round_trip += 1
                self.reset()
                return self.nghi
            if self._sau_nhay > self.round_trip_steps:
                self._moc_nhay = None      # hết cửa sổ ⇒ thôi chấm
        if nhay:
            # Cú nhảy MỚI luôn đưa về `nghi` (kể cả đang `chua_xac_minh`) và đếm lại từ 0.
            self._trang_thai = TRANG_THAI_NGHI
            self._settle = 0
            # `_on_dinh` PHẢI đếm lại từ 0: nhánh này `return` TRƯỚC khối `tu_ve_do` (nơi có phép
            # `else 0`), nên nếu không xoá ở đây thì bộ đếm giữ nguyên giá trị của đoạn bám êm TRƯỚC
            # cú nhảy. Đo thật (máy trạng thái, 28-11): phiên ổn định 20 bước rồi nhảy 400 px ⇒
            # `--tu-do 17` cho `nghi` đúng **1 bước** rồi về `ok` (bỏ qua hẳn `chua_xac_minh`), tức
            # cờ "tự về sau 17 bước" thoái hoá thành "tự về sau 1 bước" đúng ở ca nó sinh ra để chữa
            # (bám êm rồi trôi sang vùng khác). Có test khoá: `test_nhay_sau_khi_da_on_dinh_...`.
            self._on_dinh = 0
            self._vua_bao = True
            # Mốc round-trip = ô **tin cậy ngay trước** cú nhảy ĐẦU TIÊN của đợt nghi này.
            # Nếu mỗi cú nhảy lại lấy mốc mới thì mốc thành **vùng phantom** và luật không bao giờ
            # khớp (test khoá ca `100334`: ẩn 9 → 1).
            if not da_nghi:
                self._moc_nhay = (tuple(prev_bbox)
                                 if prev_bbox and tuple(prev_bbox) != (0, 0, 0, 0) else None)
                self._sau_nhay = 0
            return self.nghi
        if self._trang_thai == TRANG_THAI_NGHI:
            if not co_mask:
                self._settle = 0          # mất dấu: chưa có gì ổn định để nói
            elif self.settle_steps > 0:
                self._settle += 1
                if self._settle >= self.settle_steps:
                    self._trang_thai = TRANG_THAI_CHUA_XAC_MINH
                    self._settle = 0
        if self.tu_ve_do_steps > 0:
            self._on_dinh = self._on_dinh + 1 if (co_mask and not nhay) else 0
            if self._on_dinh >= self.tu_ve_do_steps and self._trang_thai != TRANG_THAI_OK:
                self.so_lan_tu_ve_do += 1
                self.reset()
        return self.nghi

    def reset(self) -> None:
        """Xoá trạng thái nghi (về `ok`) — người dùng chọn lại (`r`) / xác nhận (`c`) / reacquire."""
        self._trang_thai = TRANG_THAI_OK
        self._settle = 0
        self._on_dinh = 0
        self._lost = 0
        self._grace = 0
        self._vua_bao = False
        self._moc_nhay = None
        self._sau_nhay = 0
