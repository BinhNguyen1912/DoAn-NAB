# Ngày 12-12-2026 (tối) — Bỏ TEXT khỏi HUD: chỉ còn ô + mask, mất dấu là CHẤM ĐỎ góc trên-trái

## 🎯 Mục tiêu
Người dùng yêu cầu nguyên văn:

> *"bỏ dòng text phía trên TRACK gì đó, bỏ các banner như mất dấu, ... Khi mất dấu, có chấm đỏ phía
> trên bên trái thôi"*

Ba việc: (1) bỏ dòng gợi ý phím `[TRACK] r: chon lai | c: van dung | q/ESC: thoat`, (2) bỏ **mọi**
banner/chip chữ, (3) mất dấu báo bằng **một chấm đỏ ở góc trên-trái**. Áp cho **cả hai đường**
(CLI `./run demoip` và web/worker).

## 📥 Input
- HUD trước đó: ô 4 góc (12-12) + thanh thông số (**đã tắt** từ 11-12 tối) + **chip trạng thái ở
  đáy** (mất dấu / nghi / chưa xác minh / cổng MẶT / đang tìm lại) + **dòng `[TRACK]…`** ở góc trên
  + nhãn `CHUA XAC MINH` trên đỉnh ô + cảnh báo 2 dòng chữ "O BAN CHON PHU KHUON MAT".
- Test khoá các luật cũ: 17 test đỏ khi bỏ chữ (liệt kê ở mục "Vấn đề").

## 🔨 Công việc đã thực hiện

### 1. Bỏ dòng gợi ý phím (cả 2 đường)
- `src/live_pipeline.py`: xoá 2 khối `cv2.putText(_HINT_TRACK/_HINT_SELECT, ...)` + nhánh
  `_goi_y(...)`. Giữ hằng `_HINT_SELECT`/`_HINT_TRACK` **có ghi chú** "không còn được vẽ" (nội dung
  còn đúng nếu ai bật lại).
- `src/smooth_display.py`: xoá 2 nhánh tương ứng; `import cv2` thành **thừa** ⇒ gỡ luôn.

### 2. Bỏ MỌI chip/banner chữ — `src/visualizer.py`
Xoá hẳn nhánh `chip` trong `render()` (~3 660 ký tự → 1 444), gồm 6 nguồn chữ:
chip "vùng bám là KHUÔN MẶT", chip "NGHI ĐỔI ĐỐI TƯỢNG · c: … r: …", banner "MẤT DẤU — …",
chip "CHƯA XÁC MINH · c: … r: …", chip "ĐANG TÌM LẠI… (khớp X / cần Y)", nhãn trên đỉnh ô.
Bỏ luôn `_draw_face_warning` (viền đỏ + 2 dòng chữ quanh ô mặt) — tính năng cảnh báo "ô chọn phủ
mặt" mất phần **hiển thị**, cổng MẶT vẫn chạy (nó chặn **vẽ** mask/ô trên mặt, đó mới là việc của nó).

### 3. Chấm đỏ — `_ve_cham_mat_dau()` ở cả hai đường
Bán kính 9 px (6 px ở khung < 240), tâm `(19,19)`, **viền tối phía ngoài** (đỏ trần trên nền
gỗ/da đỏ gần như vô hình — cùng lý do ô 2 lớp).

Điều kiện vẽ — **chấm dành RIÊNG cho "mất dấu"**, không phải "mọi trạng thái không-bám":

| trạng thái | dấu hiệu | chấm? |
|---|---|---|
| đang bám | ô xanh 4 góc + mask tô | không |
| **mất dấu** | **chấm đỏ góc trên-trái** | **CÓ** |
| nghi đổi đối tượng (còn ô) | ô nét đứt ĐỎ | không |
| chưa xác minh | ô nét đứt HỔ PHÁCH | không |
| cổng MẶT ẩn | không gì (vùng đó là mặt người, không phải vật) | không |

Bản nháp đầu vẽ chấm cho **cả 4** trạng thái không-bám; đo bằng ảnh 4 trạng thái thấy chấm xuất
hiện ở cả "nghi" và "chưa xác minh" ⇒ **chấm mất nghĩa** (không còn phân biệt "không thấy vật" với
"thấy nhưng chưa chắc"). Đã siết lại, số đo: **bám 0 px · mất dấu 121 px · nghi 0 px · chưa xác
minh 0 px**.

Đường web (`live_tracking._annotate`) dùng cùng luật, và có một ca riêng phải xử:
**`bam = no_evidence` KHÔNG vẽ ô dù mask còn pixel** (ô là suy diễn của LK) ⇒ nó không được tính là
"đã có dấu hiệu" ⇒ **phải chấm**. Thiếu điều kiện này thì ảnh `no_evidence` trắng trơn (không ô,
không chữ, không chấm) = đúng loại "im lặng hoàn toàn" mà AGENTS §6 cấm.

## 📤 Output / Kết quả
- **Ảnh 4 trạng thái** (`.scratch/4_trang_thai_v2.jpg`): chỉ ô + mask, không chữ; chấm đỏ **chỉ** ở
  "mất dấu".
- **Chạy thật** `tools/run_live.py --source data/clip_be2.mp4 ... --max-frames 30` → đo trên frame
  ghi ra: **0 pixel chữ trắng** ở dải trên (nơi từng có `[TRACK] …`).
- `./run lint` sạch · `./run test` **2861 passed**, 7 deselected (379 s).

**File thay đổi:**
- `src/visualizer.py` — bỏ nhánh chip/banner + `_draw_face_warning`; thêm `_ve_cham_mat_dau`,
  tham số `cham_mat_dau=True`.
- `src/live_tracking.py` — bỏ 5 chip ở `_annotate`; thêm `_ve_cham_mat_dau`.
- `src/live_pipeline.py`, `src/smooth_display.py` — bỏ dòng gợi ý phím; gỡ `import cv2` thừa.
- `tests/test_visualizer.py` (17 test), `tests/test_live_tracking.py` (2 test) — **đảo chiều**, không xoá.

## 🐞 Vấn đề gặp phải & cách xử lý

1. **17 test đỏ — và đó là điều ĐÚNG**: chúng khoá luật cũ (có banner). Nguyên tắc xử lý: **đảo
   nghĩa, không xoá** — nếu chỉ xoá thì không còn gì canh việc "đừng vẽ chữ trở lại". Ví dụ
   `test_ve_chip_mat_dau_khi_mask_rong` → `test_mat_dau_chi_co_CHAM_DO_goc_tren_trai_KHONG_chu`
   (kiểm cả 3: không chữ giữa khung, không chip đáy, **có** chấm đỏ).

2. **Bất biến cũ "nghi + mất mask ≥2 bước không được im lặng" phải GIỮ, chỉ đổi TÍN HIỆU.** Đây là
   khoảng trống thật đã đo 11-12 (`render(lost=3, switch_warning=True)` cho `[]` chữ) và được vá
   bằng chữ. Bỏ chữ ⇒ phải vá bằng **chấm**, nếu không là tái sinh đúng lỗi cũ. Test viết lại theo
   dạng: `co_o_net_dut or co_cham`, kèm assert riêng "nếu không có ô nét đứt thì PHẢI có chấm".

3. **`_annotate` TRẢ ảnh mới** (`img = frame.copy()`) — test đầu tiên của tôi bỏ giá trị trả về và
   kiểm ảnh gốc ⇒ đỏ oan ("không có chấm đỏ"). Sửa: dùng `ra = s._annotate(...)`.

4. **Fixture mask lệch cỡ** (`48×64` trong khi frame `240×320`) ⇒ `_annotate` bỏ mask (luật 24-11) ⇒
   nhánh `chua_xac_minh` không đạt ⇒ không chấm. Phải dùng mask đúng cỡ trong test.

5. **Tên hàm gây nhầm**: `_mask_rong_240x320()` thực ra **CÓ** mask (50:150) — nó là "mask cùng
   khung", không phải "rỗng". Suốt 1 vòng tôi debug sai hướng vì tin cái tên. Đã ghi lại.

6. **Bỏ chữ ≠ bỏ thông tin.** Mọi số (FPS, `vos_ms`, `reid_score`, lý do veto, `bam`, `chua_xac_minh`,
   `lost_streak`) vẫn đi vào CSV + `status.json` + `GET /api/live/status` ⇒ panel web vẫn đọc được.
   Chỉ **HUD trên ảnh** sạch chữ. Muốn xem số trên CLI: `Visualizer(show_thanh=True)`.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Panel web** vẫn hiện `bam`/lý do bằng chữ — người dùng mới nói về ảnh, **chưa** nói về panel.
      Nếu muốn panel cũng tối giản thì đó là việc riêng của `web/src/components/LivePanel.tsx`.
- [ ] `_draw_lost_banner` / `lost_banner_text` / `_ve_chip_trang_thai` / `_ve_chip_tren_o` /
      `_BAM_MAT*` / `ve_goi_y` giờ **không còn caller** trong `render()`. Giữ hay xoá cần quyết —
      xoá thì mất khả năng bật lại nhanh; giữ thì đó là code chết (AGENTS §6 ghi đúng bẫy này).
- [ ] `docs/demo-ngay-mai.md` và `docs/task/11-12-*.md` còn mô tả chip/banner — cần một lượt soát
      tài liệu để không ai đọc phải mô tả cũ.
- [ ] Chưa đo lại FPS hiển thị trước/sau (bỏ chữ **phải** rẻ hơn: mỗi chip gọi `_do_rong_chu` +
      `ve_panel_tron`; nhưng chưa có số ⇒ không hứa).

## 📚 Tài liệu tham khảo
- `docs/task/11-12-2026-bo-thanh-va-chip-chi-con-box.md` — đợt bỏ thanh thông số trước đó.
- `docs/task/12-12-2026-o-bon-goc-chu-l.md` — đổi ô sang 4 góc (cùng ngày).
- `AGENTS.md` §6: "im lặng hoàn toàn khi mất dấu" là lỗi đã đo (11-12 P1-2), "test xanh giả".
