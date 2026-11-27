# Ngày 27-11-2026 — Bỏ chữ `NGHI` khỏi HUD đường CLI (`./run demoip`)

## 🎯 Mục tiêu

Theo yêu cầu của người demo: **bỏ hẳn chữ "NGHI"** trên HUD đường CLI (nhãn dán trên ô + banner
`NGHI DOI TUONG — r: chon lai | c: van dung, tiep tuc`). Giữ nguyên **hành vi**: ô NÉT ĐỨT vàng vẫn
vẽ, phím `c`/`r` vẫn chạy, `nghi_doi_tuong` vẫn ghi vào CSV như cũ — chỉ bỏ **chữ**.

## 📥 Input

- Yêu cầu trực tiếp sau khi phân tích phiên `data/demoip_1127-180352` (490 bước VOS / 55 s).
- `src/visualizer.py` (HUD đường CLI), `tests/test_visualizer.py` (2 test đang khoá câu chữ).
- Bằng chứng dẫn tới quyết định: chạy lại bộ dò mặt YuNet (`src/face_guard.py`) trên từng bước VOS
  của phiên đó ⇒ **34 bước ô trùng khuôn mặt** (IoU tới 0,81, t≈9,6–16 s), trong khi cổng nghi
  **không bật lần nào** (`nghi_doi_tuong = 0` suốt 490 bước). Tức chữ "NGHI" chưa từng giúp được gì
  trong phiên thật, còn ô/mask thì vẫn bám sai vào đầu người.

## 🔨 Công việc đã thực hiện

1. `src/visualizer.py` — bỏ 2 chỗ vẽ chữ, **không** đổi luồng quyết định:
   - nhánh `dang_nghi`: xoá `self._put_text(img, "NGHI", (x1, y1 - 6))`, vẫn `ve_o_net_dut(...)`.
   - banner: xoá nhánh `if switch_warning: ... "NGHI DOI TUONG — r: chon lai | c: van dung, tiep tuc"`;
     banner `CHUA XAC MINH` (trạng thái thứ ba, khác hẳn) **giữ nguyên**.
   - cập nhật 2 comment nói "vẽ ô nét đứt + nhãn NGHI" cho khớp hành vi mới (kèm lý do + ngày).
2. `tests/test_visualizer.py` — 3 thay đổi, không nới lỏng chỗ khác:
   - `TestCanhBaoDoiDoiTuong::test_co_canh_bao_thi_khong_ve_chu` (đổi chiều từ `..._ve_chu`): dải
     `96:112` (chỗ banner cũ) phải **trùng nền** khi `switch_warning=True`.
   - `test_o_sat_dai_hud_thi_khong_dan_nhan_de_len_mask`: chuyển sang `chua_xac_minh=True` — luật
     "đỉnh ô nằm trong dải HUD thì bỏ nhãn ngắn" vẫn còn giá trị cho trạng thái `CHUA XAC MINH`.
   - **test mới** `test_khong_con_chu_NGHI_tren_hud`: spy `_put_text`, kiểm cả 2 khung (đỉnh ô trong
     và ngoài dải HUD) ⇒ không còn chuỗi nào chứa `NGHI`, **và** ô nét đứt vẫn được vẽ (bỏ chữ không
     được bỏ luôn thông tin).
3. `docs/demo-ngay-mai.md` — cập nhật kịch bản cảnh 3 (HUD chỉ còn ô nét đứt, không còn nhãn/banner)
   và thêm đính chính cho câu "0 pixel mask ở mọi frame mất dấu" (xem mục Vấn đề 2).
4. `scripts/ab_o_hien_thi_vs_gt.py` — comment mô tả `dump-shown-csv` bỏ chữ "nhãn NGHI" (hành vi
   "vẫn vẽ ô nét đứt" không đổi nên số của script không đổi).

## 📤 Output / Kết quả

- HUD đường CLI khi nghi: **ô NÉT ĐỨT vàng, không tô mask, không chữ**. `c` (vẫn đúng) / `r` (chọn
  lại) vẫn hoạt động; `nghi_doi_tuong` vẫn vào CSV.
- Kiểm tra: `pytest tests/test_visualizer.py tests/test_identity_guard.py tests/test_interactive_loop.py
  tests/test_live_tracking.py` = **303 passed** (24,4 s); `ruff check` trên 3 file đã sửa = **All checks
  passed!**
- File thay đổi:
  - `src/visualizer.py` — bỏ nhãn `NGHI` + banner `NGHI DOI TUONG`, sửa comment.
  - `tests/test_visualizer.py` — 1 test đổi chiều, 1 test đổi trạng thái, 1 test mới.
  - `docs/demo-ngay-mai.md` — kịch bản cảnh 3 + đính chính câu "không tô bừa".
  - `scripts/ab_o_hien_thi_vs_gt.py` — comment.
  - `docs/task/27-11-2026-bo-chu-nghi-khoi-hud.md` — log này.

## 🐞 Vấn đề gặp phải & cách xử lý

1. **Hai test khoá câu chữ, không chỉ một.** Ngoài `test_o_sat_dai_hud_...`, còn
   `TestCanhBaoDoiDoiTuong::test_co_canh_bao_thi_ve_chu` kiểm bằng **điểm ảnh** ở dải `96:112` — chạy
   lần đầu đỏ ngay sau khi bỏ banner. Đã đổi chiều cả hai thay vì xoá, để hành vi mới vẫn có test giữ.
2. **Phát hiện kèm theo (không sửa trong phiên này):** câu trong `docs/demo-ngay-mai.md` *"0 pixel mask
   ở mọi frame mất dấu"* là **vòng tròn** — `lost` được định nghĩa **bằng** mask rỗng
   (`src/live_pipeline.py:158`), và `lost_score_threshold` (score ≤ 0 ⇒ bỏ mask) chỉ chạy trong
   `ReIdSession` (`src/reid.py:546`), mà `demoip` chạy `--no-reid`. Đo trên phiên `demoip_1127-180352`:
   **34 bước mask vẫn VẼ trên đầu người** dù `score` âm (−0,56…−1,73). Đã ghi cảnh báo vào kịch bản
   demo để không ai nói "hệ không tô bừa" trước lớp.
3. **Đường web (`src/live_tracking.py:2192,2200`) vẫn còn nhãn `NGHI` + banner.** Chưa sửa vì
   (a) người demo dùng `./run demoip` (CLI), (b) sửa đường web kéo theo `tests/test_live_tracking.py`
   và `web/src/*` + phải build lại `web/dist` — rủi ro ngay trước buổi demo. Ghi thành việc tiếp theo
   để hai đường không nói hai chuyện.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Bỏ chữ `NGHI` ở **đường web** (`src/live_tracking._annotate`) cho khớp CLI + cập nhật
      `tests/test_live_tracking.py`, `web/src/live.test.ts`, `scripts/e2e_web.js`.
- [ ] Ticket: cảnh báo **lúc đang chạy** khi ô/mask trùm khuôn mặt (dùng `src.face_guard.BoDoMat`,
      chạy mỗi N bước) — phiên `demoip_1127-180352` cho thấy `kiem_o_chon` chỉ chạy lúc chọn ô nên
      không bắt được ca bám sai giữa phiên.
- [ ] Ticket: áp `lost_score_threshold` cho đường CLI không re-ID (hoặc ghi rõ trong
      `configs/default.yaml` + docs là ngưỡng này chỉ có tác dụng khi bật re-ID).
- [ ] Ticket: không miễn chấm "phiên bám mới" (`identity_guard._grace`) khi chuỗi mask rỗng ngay
      trước đó dài ≥ 5 bước — đó đúng là lúc model hay bắt lại sai.

## 📚 Tài liệu tham khảo

- `docs/task/21-11-2026-demo-webcam-lan-2-o-chon-chinh-la-khuon-mat.md` — vì sao ô chọn/mask hay
  dính khuôn mặt (da cùng tông, cosine 0,974).
- `docs/task/24-11-2026-vat-roi-khung-khong-bi-nghi.md` — luật `lost_reset_streak`/`_grace` (cố ý tha
  ca "vật rời khung rồi vào lại").
- `docs/task/23-11-2026-quyet-dinh-lon-tat-reid-va-3-ticket-ui.md` — ticket #45 (ô nét đứt thay vì ẩn).
- `data/demoip_1127-180352_{summary.json,metrics.csv,run_info.json,_web.mp4}` — phiên dẫn tới quyết định.
