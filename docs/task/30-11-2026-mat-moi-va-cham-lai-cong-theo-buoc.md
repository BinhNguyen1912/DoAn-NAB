# Ngày 30-11-2026 — `mat_phu` trong CSV là số DÁN LẠI: thêm cột `mat_moi`, chấm lại cổng MẶT theo từng bước

## 🎯 Mục tiêu

1. Đóng ticket `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md` (`ready-for-agent`): cột
   `mat_phu/mat_chua/mat_tam` hiện **không phải** phép đo của frame ghi nó, vì `CongMat(moi_buoc=2)`
   chỉ dò YuNet mỗi 2 bước rồi **dán lại** danh sách mặt của bước trước. Phải cho CSV **tự khai**
   bước nào là số dán lại, và bước dán lại không được dùng chấm recall.
2. Trả lời câu hỏi của plan 29-11 (Việc 2): chấm lại **toàn bộ** các lượt đã có theo **từng bước**,
   bằng **tiêu chí của chính cổng**, kèm **đường cong ngưỡng** và cột **đuôi** — để biết con số
   "bỏ sót 25/32" là lỗi LUẬT, lỗi TIÊU CHÍ, hay artefact dán lại.

## 📥 Input

- `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md` (ticket, nhãn `ready-for-agent`) — ca `binh2`: cùng một
  record ghi `mat_phu = 0,626` mà đo lại trên chính frame đó ra `phu_mat = 0,0`.
- `docs/plan/29-11-2026-chua-bam-sang-mat.md` — Việc 2 (chấm theo từng bước, `--max-mau 0`, đường cong
  ngưỡng, `pct_gate` + `sai_so_mau` + cột đuôi) và mục "Đính chính" số 3 (chưa có artifact cho `mat_*`).
- `docs/task/29-11-2026-do-o-bam-phu-mat.md` — số đã công bố: cổng bắt 7, ẩn oan 0, **bỏ sót 25/32**.
- CSV đã commit: `data/testbinh_1129_lan{1..10}_*_metrics.csv`; clip cắt `data/tmp_testbinh/chai_vaolai.mp4`
  (frame 200..1399 của `data/test-binh.mp4`, lệnh cắt ở log 29-11; clip **không** nằm trong git).
- Môi trường: WSL Ubuntu, conda `samurai`, `./run lint` + `./run test`; **không nạp SAM 2** cho phép đo này
  (replay `CongMat` chỉ cần `cv2` + YuNet).

## 🔨 Công việc đã thực hiện

1. **`src/face_guard.py`** — `_detect()` đặt `self._moi` (lần gọi này có DÒ THẬT không, `moi_buoc=1` ⇒ luôn
   `True`); `_gan_day` thêm khoá `moi`; `_gan_day_rong()` trả `moi = None` (= **không chấm**, khác `False`);
   `reset()` xoá `_moi`. Docstring `do_gan_day()` ghi rõ: `moi = False` ⇒ `phu/chua/tam` là phép so với
   danh sách mặt của **bước trước**.
2. **`src/metrics_logger.py`** — cột `mat_moi` ở **cuối** `CSV_HEADER` (sau `mat_n`), `FrameRecord.mat_moi`,
   ghi `1/0/TRỐNG`. Ba cột cũ **giữ nguyên nghĩa** ⇒ artifact trước 30-11 vẫn đọc được.
3. **`src/live_pipeline.py` + `src/smooth_display.py`** — `_record_from(..., mat_moi=...)`; đường
   `--smooth` truyền `mat_moi=_gd.get("moi")` **cùng chỗ** với `bam_mat` (một lần `worker.do_gan_day()`/bước).
4. **`scripts/do_hieu_qua_cong_mat.py`** — `_tong_hop` thêm `tuoi = mat_moi is not False`:
   bước dán lại **không** vào mẫu số `recall`, **không** đếm `cong_bo_sot`/`cong_bat_oan`; đếm riêng
   `cong_bo_sot_dan_lai`/`cong_bat_oan_dan_lai`/`buoc_phu_mat_dan_lai`/`buoc_mat_moi`/`buoc_mat_dan_lai`;
   thêm `recall_gop`/`chinh_xac_gop` (mẫu số gộp cả hai loại = đại lượng đã in trước 30-11) và
   `mat_moi_co_cot` (CSV cũ không có cột ⇒ rơi đúng về hành vi cũ). `chi_tiet` có thêm `mat_moi_csv`.
5. **`scripts/cham_cong_mat.py`** — ghi `moi` từng bước; cờ `--moi-buoc` (mặc định 2 = runtime, `1` = dò
   mọi bước để chấm LUẬT); `duong_cong()` (đạt thô theo từng ngưỡng `chua`), `bam_mat_pct`,
   `bam_mat_doan_dai` (cột **đuôi**), `so_buoc_mat_moi`/`so_buoc_mat_dan_lai`.
6. **Test** — `tests/test_face_guard.py::TestCoMoiDanLai` (5), `tests/test_metrics_logger.py`
   (`test_cot_mat_moi_ba_trang_thai` + sửa 2 test header), `tests/test_hieu_qua_cong_mat.py::TestBuocMatDanLai`
   (4), `tests/test_cham_cong_mat.py` (4, hàm thuần, **không** đọc `data/*.mp4` — bài học CI 25-11).
7. **Diễn tập test ĐỎ** (bắt buộc để test có giá trị): cho `_detect` luôn đặt `self._moi = True` ⇒ **4 test
   đỏ**; cho `tuoi = True` (bỏ lọc bước dán lại) ⇒ **3 test đỏ**. Đã khôi phục, chạy lại xanh.
8. **Đo lại 12 lượt** bằng replay `CongMat` trên CSV + clip, `--moi-buoc 1` (dò mọi bước) và `2` (runtime):

   | lượt | moi_buoc | đã chấm | mặt tươi | dán lại | đạt thô | **ẨN** | đoạn ẩn |
   |---|---|---|---|---|---|---|---|
   | demoip-khong-reid | 2 | 236 | 118 | 118 | 10 (6 tươi) | **7** (2,19 %) | `[7]` (154–160) |
   | demoip-khong-reid | 1 | 236 | 236 | 0 | 10 | **7** (2,19 %) | `[7]` (154–160) |
   | demoip-co-reid | 2 | 141 | 70 | 71 | 0 | 0 | — |
   | demoip-co-reid | 1 | 141 | 141 | 0 | 0 | 0 | — |
   | lan1/lan3/lan4 khong-reid | 1 | 236 | 236 | 0 | 5 | **2** (0,62 %) | `[2]` (155–156) |
   | lan7 khong-reid (700 bước) | 1 | 451 | 451 | 0 | 5 | **2** (0,29 %) | `[2]` (155–156) |
   | lan2/lan5/lan6/lan8 reid-object | 1 | 141–329 | = đã chấm | 0 | 0 | 0 | — |

   Đường cong ngưỡng của **chính luật cổng** (demoip-khong-reid, mặt tươi): `chua ≥ 0,5` → **14** bước;
   `≥ 0,6` → **10**; `≥ 0,7` → **1**; `≥ 0,8` → **1**; `≥ 0,9` → **1**.
9. **Đối chiếu 32 bước "ô phủ mặt" với luật của cổng** (cùng CSV `lan9`, mặt dò tươi): chỉ **10/32** bước
   đạt `tam ∧ phu ≥ 0,5 ∧ chua ≥ 0,6`; **22 bước bị TIÊU CHÍ chặn** (`chua` 0,26–0,55 — mặt TO HƠN ô).
   Trong 10 bước đạt luật: cổng ẩn **7** (154–160); 3 bước không ẩn là **140, 268** (lẻ từng bước ⇒
   không đủ `so_buoc = 2`) và **153** (bước chờ xác nhận ngay trước đoạn ẩn).

## 📤 Output / Kết quả

**Kết luận 1 — cột `mat_*` trước 30-11 là số dán lại ở NỬA số bước.** Demoip-khong-reid: 118/236 bước
`moi = 0`; demoip-co-reid: 71/141. Nay CSV tự khai (`mat_moi`), và người chấm offline lọc được.

**Kết luận 2 — nhưng artefact dán lại KHÔNG đổi phán quyết của cổng trên clip này.** `moi_buoc = 2` và
`= 1` cho **cùng 7 bước ẩn (154–160)** và cùng `đạt thô 10`. Số "7/32" đã công bố vì thế **không** phải
lỗi dán lại — nhưng nó vẫn là con số của **một tiêu chí khác** (xem kết luận 3).

**Kết luận 3 — "bỏ sót 25/32" là so hai TIÊU CHÍ, không phải 25 lần bỏ sót.** 32 là số bước có
`∩/diện tích MẶT ≥ 0,5` (`cham_o_tren_chai.py`); luật của cổng đòi thêm `chua ≥ 0,6` (phần MẶT nằm trong ô)
nên chỉ **10/32** đạt, và vì mặt to hơn ô (`chua` 0,26–0,55) **22 bước** bị chặn ngay từ tiêu chí. Trong 10
bước đạt luật, cổng ẩn 7 và 3 bước còn lại giải thích được bằng thiết kế (2 bước lẻ + 1 bước chờ xác nhận)
⇒ **cấm** đọc "25/32" thành *recall của cổng*; đại lượng đúng là **7/10 bước đạt luật**, và đại lượng
triệu chứng vẫn là **32/215 bước ô phủ mặt mà cổng không ẩn**.

**Kết luận 4 — hạ `chua` xuống 0,5 KHÔNG chữa được triệu chứng.** Đường cong: `chua ≥ 0,5` chỉ được
**14/32** bước; muốn bắt phần lớn 32 bước thì `chua` phải xuống dưới 0,55 — đúng ca ngược mà lần hiệu chuẩn
28-11 dùng `chua` để loại (ô to hơn vật, chỉ chạm cằm). ⇒ giữ nguyên ngưỡng, **cấm** hạ theo một clip.

**Kết luận 5 — đường `--reid` không có gì để bắt:** 3 lượt `reid-object` (141–329 bước chấm) cho **0** bước
đạt luật và 0 bước ẩn; `demoip-co-reid` cũng 0. Củng cố kết luận 29-11: kịch bản "vật rời khung rồi vào lại"
phải dùng `--reid`, cổng MẶT không thay được.

**Cột "đuôi":** đoạn ẩn duy nhất trên clip là **7 bước liền** (không phải nhấp nháy 1–2 bước) ⇒ khi cổng
nhả, HUD vẽ lại mask sai trên vùng mặt ngay bước kế.

- Artifact mới (mọi file có `git_rev`, `git_dirty_code`, `lenh`, `do_luc`; cây sạch `5931645`,
  `git_dirty_code = false` → `git_dirty = true` chỉ vì chính artifact chưa commit):
  - `data/cong_mat_theo_buoc_2026-11-30_metrics.json` — gộp 12 lượt + bảng đối chiếu 32 bước.
  - `data/cong_mat_moi_2026-11-30_demoip-khong-reid_moi{1,2}_metrics.json`,
    `data/cong_mat_moi_2026-11-30_demoip-co-reid_moi{1,2}_metrics.json` — chi tiết từng bước (có `moi`).
- File code thay đổi:
  - `src/face_guard.py` — cờ `moi` (dò thật / dán lại) trong `_detect`/`_gan_day`/`do_gan_day`.
  - `src/metrics_logger.py` — cột `mat_moi` (cuối) + `FrameRecord.mat_moi`.
  - `src/live_pipeline.py`, `src/smooth_display.py` — truyền `mat_moi` xuống CSV.
  - `scripts/do_hieu_qua_cong_mat.py` — chấm recall trên bước dò tươi + số GỘP để so số cũ.
  - `scripts/cham_cong_mat.py` — `--moi-buoc`, `duong_cong()`, `bam_mat_pct`, `bam_mat_doan_dai`.
  - `tests/test_face_guard.py`, `tests/test_metrics_logger.py`, `tests/test_hieu_qua_cong_mat.py`,
    `tests/test_cham_cong_mat.py` (mới).
- Commit: `91a425c` (cờ `moi` + cột `mat_moi` + chấm lại theo bước + 11 test), `5931645` (đường cong ngưỡng
  + cột đuôi + 4 test hàm thuần).

## 🐞 Vấn đề gặp phải & cách xử lý

1. **Test đỏ đầu tiên là do TÔI hiểu sai nhịp, không phải code sai.** `chon()` đặt `_lan_goi = 0` rồi gọi
   `_detect()` ⇒ bước **ngay sau** `chon()` là parity lẻ nên `moi = False` (dùng lại mặt của **lúc chọn**).
   Đã sửa test thành `test_sau_chon_buoc_ke_dung_lai_mat_cua_luc_chon` và ghi rõ hành vi thật thay vì ép
   code theo kỳ vọng sai.
2. **Artifact cũ thiếu khoá mới ⇒ `KeyError` khi gộp.** 4 file demoip sinh **trước** commit `5931645` nên
   chưa có `duong_cong_chua`/`bam_mat_doan_dai`; đã **chạy lại** cả 4 lượt trên code mới (không sửa tay file
   artifact — đúng luật provenance).
3. **Suýt so sai hai cấu hình.** Lần đầu tôi join 32 bước của dòng `demoip-khong-reid` với chi tiết chấm của
   CSV `lan1` (`khong-reid`, cờ khác) — may là script in ra `cau_hinh` nên bắt được. Đã lọc đúng
   `cau_hinh == "demoip-khong-reid"`. Bài học: **mọi phép join phải in khoá join ra màn hình**, không im lặng.
4. **Clip nguồn 17 MB không có trong git** ⇒ 6 lượt `lan1..lan8` chỉ giữ **tóm tắt** trong artifact gộp
   (kèm `lenh_rieng`); muốn tái lập từng bước phải cắt lại clip bằng lệnh ở log 29-11.
5. **YuNet ms/bước không phải hằng số**: 22,3 ms (moi_buoc 1), 7,0 ms (moi_buoc 2) trên cùng clip — chênh
   do máy bận, **cấm** trích làm chi phí cố định.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] **mIoU mask vs GT trên clip chai tím** — vẫn cần người tô ~11 frame; bộ frame + mask của cả hai cấu
      hình đã dump sẵn (lệnh ở log 29-11). Đây là thứ duy nhất nói được "mask có đúng" thay vì "ô có phủ mặt".
- [ ] **Luật cổng cho ca "ô nằm trên MỘT PHẦN của mặt to"**: 22/32 bước bị `chua ≥ 0,6` chặn. Muốn sửa thì
      phải đo lại **cả 7 phiên 28-11** với luật mới (đường cong đã có sẵn: `--moi-buoc 1` + `duong_cong()`);
      **cấm** hạ `nguong_phu_mat` theo một clip.
- [ ] **Đường web chưa có `mat_*` từng bước** (`tools/live_worker.py` chỉ có `bam_mat_n` tổng) ⇒ muốn chấm
      cổng trên web phải thêm cột ở worker, rồi đi đủ **6 tầng** nếu định đưa `mat_*` lên `status.json`.
- [ ] **`status.json` chưa có `mat_*`/`mat_moi`** — nếu đưa lên web thì theo bẫy 24-11 (`chua_xac_minh` chết
      ở `routes._live_status` mà e2e vẫn xanh).
- [ ] Phiên `./run demoip` THẬT đúng kịch bản 40 s (cần **người** ngồi trước camera) để có `bam_mat_n ≥ 1`
      trên đường web với cột `mat_moi` thật.

## 📚 Tài liệu tham khảo

- `.scratch/cong-mat/ticket-mat-phu-la-so-cu.md` — ticket gốc (4 việc, đã đóng).
- `docs/plan/29-11-2026-chua-bam-sang-mat.md` — Việc 2 + "Đính chính" (chưa có artifact cho `mat_*`).
- `docs/task/29-11-2026-do-o-bam-phu-mat.md` — số 7/32, 3,90 %, và lệnh cắt clip.
- `docs/task/28-11-2026-cong-mat.md` — hiệu chuẩn `chua` trên 7 phiên, `yunet_ms`, cổng CÂM trên clone sạch.
- `AGENTS.md` §6 — ngưỡng nhiễu, "0/None ≠ đã đo", ánh xạ bước→giây, SAM 2 không tất định.
- Mã: `src/face_guard.py` (`CongMat`), `scripts/cham_cong_mat.py`, `scripts/do_hieu_qua_cong_mat.py`.
