# Ngày 11-12-2026 — Review độc lập HUD mới: 4 lỗi thật, sửa + khoá bằng test

## 🎯 Mục tiêu
Buổi sáng đã làm lại HUD (`src/hud_style.py` + layout thanh/chip) nhưng **chưa commit và chưa
review độc lập** ⇒ theo AGENTS §9.1 không được merge. Phiên này: (1) chạy review độc lập, (2) xác
minh TỪNG phát hiện bằng máy (reviewer không có shell nên không tự chạy được gì), (3) sửa + khoá
bằng test, (4) chạy thật để soi HUD trên video.

## 📥 Input
- Working tree nhánh `feat/cot-ts-ms`, HEAD `52710c2` (`--hud-scale`/`--window-scale`).
- 8 file HUD chưa commit: `src/hud_style.py` (mới), `visualizer.py`, `live_tracking.py`,
  `live_pipeline.py`, `smooth_display.py`, 4 file test.
- Trạng thái cổng đầu phiên: `./run lint` **ĐỎ 532 lỗi** (toàn bộ trong `.scratch/`),
  `./run test` xanh 2797.
- Relay webcam Windows `http://172.19.176.1:8090/snapshot.jpg` (16 fps) — có thật trong phiên.

## 🔨 Công việc đã thực hiện

### 1. Review độc lập (tool `task`, agent `reviewer`)
Giao đúng 8 file + `parent_context` (hai đường vẽ, các trạng thái phải phân biệt, quỹ đạo đã bỏ,
luật "0/None ≠ đã đo", lịch sử "cờ chết") + `proposed_changes` (5 hạng mục + tiêu chí nghiệm thu),
kèm yêu cầu **nói rõ đã kiểm gì và KHÔNG phải lỗi**.

**Kết quả: `KHÔNG MERGE ĐƯỢC`** — 2 P1 + 4 P2 + 3 P3. Reviewer **không có shell** nên không chạy
được pytest/ruff và không diễn tập đột biến; mọi kết luận của nó là đọc mã.

**Giới hạn phải ghi:** review này KHÔNG thoả đủ §9.1 ở phần "kèm số test thật". Tôi tự chạy lại
toàn bộ phép kiểm; các phát hiện dưới đây đều đã xác minh bằng máy trước khi sửa.

### 2. Xác minh bằng máy (4 phát hiện, 4 lần đều ĐÚNG)

| # | Phát hiện | Cách xác minh | Kết quả |
|---|---|---|---|
| P1-1 | `switch_warning` + `consecutive_lost ≥ 2` ⇒ HUD **im lặng hoàn toàn** | gọi `render(lost, switch_warning=True)` và spy `_chu` | `lost≥2` cho `[]` chữ trạng thái; `lost<2` có ô nét đứt |
| P2-2 | Ô `VOS`/`LK` của CLI là **cờ chết** | `grep -rn '\.vos_fps\s*='` | chỉ có `live_tracking._stats.vos_fps` (đường WEB); CLI không gán |
| P2-3 | Thanh/chip đường web **tràn khung** | đo `cv2.getTextSize` + vẽ thật ở 640/320/160/120 | thanh cần **367 px**, chip **374 px**; tràn 55 px (320) / 215 px (160) |
| P2-4 | Viền mask "chưa xác minh" **ĐỎ**, ô cùng trạng thái **HỔ PHÁCH** | đọc `_ve_vien_mask` | `_COLOR_NGHI` = `MAU_CANH_BAO` |

Ngoài ra tôi tự phát hiện thêm (reviewer không nêu): **ô `VOS` không hiện trên bản ghi thật**
(14:48) vì `--hud-scale 1.5` + 4 ô cần **601 px** > ngân sách **596 px** của khung 640 ⇒ luật "bỏ
ô không vừa" ăn đúng ô mới thêm.

### 3. Sửa

1. **`live_tracking._ve_thanh_stats`**: huỷ việc tính `tong` rồi vẽ không clamp; nay lọc ô vừa
   (`rong_toi_da`) như `Visualizer._ve_thanh_tren` đã làm cho CLI.
2. **`live_tracking._chip_trang_thai`**: THU cỡ chữ trước (giữ nguyên câu ở 320 px), cắt theo TỪ
   khi vẫn không vừa; khung < 24 px nội dung thì **bỏ chip** (trước là vẽ tràn, OpenCV cắt im lặng).
3. **`visualizer.render`**: thêm nhánh `elif switch_warning and consecutive_lost >= 2` → chip
   `"NGHI ĐỔI ĐỐI TƯỢNG · c: vẫn đúng r: chọn lại"`. **Không** nới sang ca `lost < 2` (quyết định
   27-11 "nghi mà mask còn thì chỉ ô nét đứt" có test khoá `test_khong_con_chu_NGHI_tren_hud`).
4. **`visualizer.render`**: ô VOS lấy `1000/result.elapsed_ms` (`TrackingResult` **không có**
   trường `vos_ms` — đọc tên đó luôn ra 0). Không có số ⇒ **bỏ ô**, không in `0.0`.
5. **`visualizer._ve_vien_mask`**: viền mask "chưa xác minh" dùng `_COLOR_XAC_NHAN` (hổ phách).
6. **`visualizer._ve_thanh_tren`**: thu cỡ chữ (tối đa 3 bậc 0,9×) TRƯỚC khi bỏ ô; chỉ bỏ ô CUỐI.
7. **`ruff.toml`**: `extend-exclude` thêm `.scratch/`.

### 4. Test mới (19)
- `TestTrangThaiNghiKhongBaoGioImLang` (6): `lost ∈ {2,5,40}` + switch ⇒ phải có chip và phải nêu
  CẢ `c:`/`r:`; `lost ∈ {0,1}` ⇒ **không** thêm chữ (giữ luật 27-11); không chồng banner "MẤT DẤU".
- `TestOVosLayTuKetQua` (3): `elapsed_ms=125` ⇒ ô `VOS` + `8.0 /s`; `elapsed_ms=0` ⇒ bỏ ô; `thanh_tren`
  in `"—"` cho FPS/độ trễ chưa đo.
- `TestVienMaskCungMauVoiOChuaXacMinh` (1).
- `TestHudWebKhongTranKhung` (9): 4 cỡ khung không chạm mép phải; khung hẹp bỏ ô chứ không bóp panel;
  chip 320 px **nguyên câu** (khoá "thu cỡ chữ"), 200 px mới cắt thành `...`; quét 40..640.

## 📤 Output / Kết quả

### Diễn tập đột biến — 6/6 ĐỎ
Sao lưu `.scratch/review_hud/*.goc.py`, mỗi vòng `cp` lại từ bản gốc, cuối cùng `md5sum` **trùng**:

| Đột biến | Test đỏ |
|---|---|
| M1 bỏ nhánh NGHI+lost≥2 | 3 test `TestTrangThaiNghiKhongBaoGioImLang` |
| M2 in `0.0` thay `"—"` | `test_thanh_tren_khong_in_so_0_gia_cho_o_phu` |
| M3 viền mask về ĐỎ | `test_vien_mask_ho_phach_khong_phai_do` |
| M4 VOS lại `getattr` | `test_o_vos_hien_khi_ket_qua_co_vos_ms` |
| M5 thanh web không cắt ô | 3 test `TestHudWebKhongTranKhung` |
| M6 chip web không thu cỡ chữ | `test_chip_thu_co_chu_truoc_khi_cat_tu` — **chỉ ĐỎ sau khi SỬA TEST** |

**M6 là bài học thật:** bản đầu test đo *bề rộng pixel* của chip nên vẫn XANH dù bỏ hẳn vòng thu
cỡ chữ (cắt-theo-từ cũng làm chip vừa khung) — đúng lớp "test xanh giả" repo đã ghi. Phải kiểm
**nội dung đã vẽ** (spy `cv2.putText`): 320 px phải còn NGUYÊN câu, 200 px mới có `...`.

### Chạy thật (relay webcam, `./run demoip ghi --max-frames 20 --bbox 265,255,364,442`)
- Trước khi sửa (`demoip_1211-144800`): thanh chỉ có **3 ô** (FPS/Độ trễ/Điểm mô hình) — mất VOS.
- Sau khi sửa (`demoip_1211-144908`): **5 ô** — `FPS 14.4 · Độ trễ 126 ms · Điểm mô hình 1.09 ·
  VOS 8.1 /s · Mask 1 ms`, panel tới cột 604/639. Ảnh soi: `.scratch/hud_real/final.jpg`.
- Cùng máy, `mean 118 ms · p95 126 ms · mất dấu 0/20`. Đây là **1 lần chạy**, dùng để soi giao diện,
  **không** phải số hiệu năng để trích (AGENTS §6: cần ≥3 lần + `±`).

### Gate
| Lệnh | Kết quả |
|---|---|
| `./run lint` | **All checks passed** (trước phiên: 532 lỗi, toàn `.scratch/`) |
| `./run test` | **2816 passed**, 7 deselected (408 s) — trước phiên 2797 |
| `./run e2e` | **PASS** (Chrome thật) — xem mục dưới |

### Commit
`f2c83cf` — 10 file, +1670/−189. `tests/test_identity_guard.py` (việc 05-12, không thuộc HUD) để
riêng.

## 🐞 Vấn đề gặp phải & cách xử lý

1. **Reviewer không có shell** ⇒ kết quả review không kèm số test. Không được coi là "đã review
   xong" theo §9.1 nếu không tự chạy lại — tôi chạy lại toàn bộ và xác minh từng phát hiện.
2. **Sửa P1-2 lần đầu quá rộng**: tôi đổi `elif consecutive_lost > 0 and not switch_warning` thành
   `elif consecutive_lost > 0` ⇒ làm đỏ `test_khong_con_chu_NGHI_tren_hud` (quyết định 27-11).
   Thu hẹp đúng ca `lost >= 2` (ca duy nhất im lặng). **Bài học:** một "khoảng trống" phải sửa bằng
   nhánh hẹp nhất, không bằng cách nới luật bên cạnh.
3. **`TrackingResult` không có `vos_ms`** — tôi viết `getattr(result, "vos_ms", 0)` trước, nghĩa
   là ô VOS vẫn chết (chỉ khác kiểu chết). Phát hiện nhờ chạy thật: ảnh vẫn 3 ô.
4. **`./run e2e` báo `ERR_CONNECTION_REFUSED`**: server WSL trả `/health` 200 nhưng Chrome trên
   Windows không vào `localhost:8013` (không có `~/.wslconfig` mirror networking). Kiểm: từ Windows
   `localhost` = `000`, `http://172.19.177.162` = `200`. Chạy e2e qua IP WSL ⇒ **PASS**. Đây là
   **lỗi môi trường**, không phải code — nhưng `./run e2e` cần biết fallback này.
5. **Test cũ `test_annotate_khong_ve_o_khi_no_evidence` dùng "đếm tổng pixel mực"** làm proxy cho
   "ô bị ẩn". Khi chip tự cắt cho vừa khung 64 px, ảnh `no_evidence` lại nhiều mực hơn ảnh tracking
   (2742 vs 2434) ⇒ đỏ OAN. Đổi sang kiểm **đúng bất biến**: không còn pixel `MAU_BOX`; và dùng
   khung 320×240 thay 64×48 (khung 64 px giờ bỏ thanh vì không đọc được).

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **`scripts/measure_hud_jitter.py` giờ đo SAI thêm một bậc** (P3-1 reviewer, tôi chưa sửa):
      `_DO` = (r>170,g<90,b<90) khớp `MAU_CANH_BAO` nhưng **không** khớp `MAU_BOX=(78,195,70)` ⇒
      `hop_tu_frame` trả `None` cho mọi frame BÌNH THƯỜNG; `pct_o_do` đếm frame cảnh báo nhưng nhãn
      in là *"ô ĐỎ (bình thường)"* — nhãn nói ngược giá trị. Cần: lấy ngưỡng từ `hud_style`, thêm
      `pct_o_xanh`, ghi `bang_mau` vào payload. Sửa docstring `:11-15` ngay cả khi chưa làm hết.
- [ ] `_put_text` chỉ đi qua `_chu` khi CÓ font TTF ⇒ nhánh không-font vẫn gọi `cv2.putText` trực
      tiếp (spy `_chu` hụt 2 dòng `_draw_face_warning`). Và `_draw_face_warning` vẽ ở `max(20, y-12)`
      rơi vào dải thanh trên.
- [ ] Đường web vẫn **thiếu** chip tên đối tượng trên ô và 4 góc ngắm (CLI có) — hai đường "cùng
      một giao diện" chưa đúng hoàn toàn.
- [ ] `_HUD_DAY = 130` còn định nghĩa mà không ai đọc; `ve_o_net_dut` (góc vuông) sống song song
      `hud_style.ve_o_net_dut_tron`; `thanh_tren` trả 3-tuple nhưng phần tử thứ 3 luôn `None`.
- [ ] **Chưa đo độ giật HUD trước/sau** (vẫn treo từ phiên sáng) — số "ít phép vẽ hơn" chưa phải
      số đo.
- [ ] `./run e2e` nên tự fallback sang IP WSL khi `localhost` không forward (máy này luôn vậy).

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (cờ chết, 0/None ≠ đã đo, luật trạng thái nghi/chưa xác minh/mất dấu, quỹ đạo đã
  bỏ), §9.1 (review độc lập), §9.4 (checklist kết thúc phiên).
- `docs/task/11-12-2026-lam-lai-hud-theo-anh-mau.md` — bố cục HUD (phiên sáng).
- `docs/task/11-12-2026-hud-doc-duoc-tren-mot-man.md` — `--hud-scale`/`--window-scale`.
- `docs/task/25-11-2026-lag-2004ms-va-cong-bao-oan-khi-may-cham.md` — nguồn luật "không dán nhãn
  khi đỉnh ô nằm trong dải HUD" (đã áp cho CLI, **chưa** áp cho web: xem Next steps).

---

## 🔁 Bổ sung (sau khi reviewer giao kết quả đầy đủ)

Tin nhắn kết quả của reviewer tới muộn hơn tôi dự kiến và có thêm **P1-1** — mục này nằm trong
bảng nhưng tôi đã bỏ sót ở lượt sửa đầu. Đã đóng nốt:

### P1-1 — nhãn ô đè thanh thông số (đường web) — **đã xác minh bằng máy**
Thanh thông số web (thêm cùng đợt 11-12): panel `y ∈ [4, 32]`, chữ baseline **23**. Nhãn cũ
`(x1, max(18, y1-6))` ⇒ `y1 ∈ {18, 20, 24}` cho baseline **18** — giữa chữ thanh.
Đo trước khi sửa bằng spy `cv2.putText`; sau khi sửa: `y1 ≤ 35` **không** dán nhãn, `y1 = 90` dán.
Đáy thanh lấy từ `_cao_thanh_stats()` (một công thức cho cả vẽ và canh lề) + test so đáy panel
**thật** với hàm vẽ (`test_day_thanh_khop_voi_panel_thuc_ve`).

### P2-1 — `"—"` chưa được test khoá
`tests/test_hud_style.py::TestSoChuaDo` (4 test): FPS/độ trễ chưa đo ⇒ `—`; có số ⇒ đúng số;
`score = −0.54` (logits thô) ⇒ in `-0.54`; ô phụ chưa đo ⇒ bỏ ô.

### P3-2, P3-3 — sửa luôn (cùng file, rẻ)
- `_put_text` nhánh không-font gọi thẳng `cv2.putText` ⇒ spy `_chu` hụt 2 dòng
  `_draw_face_warning`. Nay cả hai nhánh đi qua `_chu`.
- Xoá `_HUD_DAY = 130` (không ai đọc); ghi rõ `ve_o_net_dut` là bản gốc, `render()` dùng
  `hud_style.ve_o_net_dut_tron`.

### Đột biến bổ sung
| Đột biến | Test đỏ |
|---|---|
| M7 bỏ `co_cho_nhan` ở web | `test_o_sat_thanh_thi_KHONG_dan_nhan` |
| M8 in `0.0` thay `—` | `test_fps_va_do_tre_chua_do_thi_la_gach` |
| M9 `_day_thanh_stats` lệch 1 px | `test_day_thanh_khop_voi_panel_thuc_ve` |

Tổng: **9/9 đột biến ĐỎ** (M1–M9). Gate sau bổ sung: `./run lint` sạch · `./run test`
**2824 passed**, 7 deselected (416 s). Commit `c033d59`.

### Còn nợ sau bổ sung (đã có ở Next steps, giữ nguyên)
`scripts/measure_hud_jitter.py` (P3-1 — nợ MỚI: bảng màu mới làm `hop_tu_frame` trả `None` cho
frame bình thường, `pct_o_do` đếm frame cảnh báo nhưng nhãn in "ô ĐỎ (bình thường)"), chip tên ô +
4 góc ngắm còn thiếu ở đường web, đo độ giật HUD.
