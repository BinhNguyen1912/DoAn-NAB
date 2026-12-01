# Ngày 03-12-2026 — Ngân sách bán kính tìm trong lúc nghỉ dò lại (đóng câu "chưa có số")

## 🎯 Mục tiêu

Đóng dứt điểm câu còn treo trong `AGENTS.md` §6: *"Cổng nghỉ KHÔNG hoàn toàn 'không đổi gì khác' — nó
tiêu ngân sách bán kính tìm … **chưa chọn vì chưa có số**"*. Nghĩa là: hoặc **đo** hệ quả của bước nghỉ
`nghi_goi_lai` lên `_lost_age`/`_filter_by_radius` rồi quyết định, hoặc sửa. Hai mục tiêu phụ phát sinh
khi đọc code: hai comment trong `src/reid.py` đang nói **sai công thức** bán kính.

## 📥 Input

- `src/reid.py`: nhánh nghỉ (`_nghi_goi_lai`), `_lost_age` (3 chỗ tăng/reset), `_filter_by_radius`.
- `DEFAULT_SEARCH_GROW_FRAMES = 12`, `DEFAULT_SEARCH_GROW_STEP = 0.25` (`src/reid.py:66,76`).
- Số đo cũ: 3 lần bám nhầm đều nhảy **216–295 px** chỉ sau 2–3 frame mất dấu (đo 29-10, trong docstring).
- `AGENTS.md` §6 bullet "Cổng nghỉ KHÔNG hoàn toàn…"; log đơn vị 02-12 (`nghi-do-lai-sau-khi-bi-loai.md`).

## 🔨 Công việc đã thực hiện

1. **Đọc đường đi thật của bước nghỉ** (`_xu_ly_buoc`): `self._lost_age += 1` nằm **trước** cổng nghỉ ⇒
   bước nghỉ **vẫn** cộng `_lost_age`, mà `_filter_by_radius` dùng chính nó để nở bán kính (và mở toàn
   khung khi `> 12`). Xác nhận bằng đọc code, không suy diễn.
2. **Tính bảng số của cơ chế** (ô 100 px, `step 0,25`), với tiền đề arm sớm nhất `age 2`: bước nghỉ ăn
   6 frame ⇒ lần dò ĐẦU rơi vào `_lost_age = 9`, bán kính **275 px (2,75×)**; nếu không nghỉ thì lần dò
   đầu ở `age 3`, bán kính **125 px (1,25×)**. Số **lần ARM** còn trong dải hẹp (`age ≤ 12`): **2** thay
   vì **6**. (Bản đầu tôi lấy mốc `age 1` ⇒ ra 250 px / "5-vs-11": **sai tiền đề**, review vòng 7 bắt;
   bản hai tôi đếm "số frame chấm ứng viên" ⇒ ra 4-vs-10: **hai thước đo**, review vòng 8 bắt.)
3. **Viết 4 test khoá cơ chế** — `tests/test_reid.py::TestNganSachBanKinhTrongLucNghi`:
   - `test_ban_kinh_theo_lost_age`: khoá công thức `base × (0,75 + 0,25 × (age − 1))` ở 9 mốc
     (age 1/2/7/12/13, mỗi mốc 1 ca trong + 1 ca ngoài) **+ ca clamp đường chéo** (bỏ clamp ⇒ đỏ).
   - `test_tien_de_arm_som_nhat_la_age_2`: `reacquire_confirm = 2` ⇒ `_confirm` sai ở lần 1, đúng ở
     lần 2 ⇒ arm sớm nhất là age 2 (hạ hằng số xuống 1 ⇒ đỏ).
   - `test_nghi_6_buoc_thi_van_tieu_ngan_sach`: arm ở `age 2` rồi 6 bước nghỉ ⇒ `ly_do = nghi_goi_lai`
     × 6, **0 lần dò**, `_lost_age = 8`; bước thứ 7 dò ở `age 9` và **khoá bán kính 275 px** (276 px bị
     loại) — trước bản sửa, con số 275 px chỉ nằm trong docstring nên đổi hằng số là bảng sai mà test vẫn
     xanh (review vòng 8 bắt).
   - `test_doi_chung_khong_nghi_thi_do_som_hon`: cùng mốc arm, `goi_lai_nghi_buoc = 0` ⇒ 6 bước đó dò
     thật ở `age 3,4,5,6,7,8`.
4. **Quyết định: GIỮ hành vi** (đếm theo FRAME). Lý do + điều kiện lật lại: ticket
   `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md`.
5. **Sửa ba comment sai**: (a) docstring `_filter_by_radius` ghi *"nở 0,5×/frame"* ⇒ hằng số là
   **0,25** (age 12 ⇒ 3,5×, không phải 6,25×); (b) comment *"12 frame đầu bán kính chỉ ~0,75–1,75 lần"*
   ⇒ đúng cho **age 1–5**, không phải 12; (c) `src/reid.py:76` + `src/config.py:74` (bản xuất ra
   `configs/`) ghi công thức **thiếu `− 1`** ⇒ theo comment age 12 là 3,75×, thực tế 3,5×. Kèm:
   `0,75 ×` là **BÁN KÍNH**, hộp tìm rộng gấp đôi — gọi nó là "vùng tìm rộng 0,75×" là sai 2 lần.
6. **Cập nhật `AGENTS.md` §6**: thay "chưa chọn vì chưa có số" bằng số + quyết định + đường dẫn test và
   ticket.

## 📤 Output / Kết quả

Số của **cơ chế** (ô 100 px, `search_grow_step` 0,25). Tiền đề bắt buộc phải nêu: **arm sớm nhất là
`age 2`**, không phải age 1 — `reacquire_confirm = 2` nên bước đầu chỉ là `cho_xac_nhan` (review vòng 7
bắt đúng; đã có test khoá).

| | nghỉ 6 bước | không nghỉ |
|---|---|---|
| lần dò ĐẦU khi arm ở `age 2` | age **9** → **275 px** (2,75×) | age **3** → 125 px (1,25×) |
| số **lần ARM** còn trong dải hẹp (`age ≤ 12`) | **2** (age 2, 10) | **6** (age 2, 4, …, 12) |
| arm bị loại ở `age 12` (**mốc ĐO ĐƯỢC** trên CSV) | lần dò kế age 19 ⇒ **bỏ lọc** | age 13 ⇒ **bỏ lọc** |

Đếm **lần ARM** chứ không đếm "số frame chấm ứng viên": cách sau phụ thuộc mốc bắt đầu nên hai cột dễ
thành hai thước đo (bản trước ghi "4 thay vì 10" — review vòng 8 bắt đúng). Vòng arm cách nhau 8 bước
(1 `mask_thap` + 6 nghỉ + 1 xác nhận) ⇒ nghỉ 6: arm ở `2, 10, 18, …`; không nghỉ: `2, 4, …, 12`.

⇒ 275 px nuốt trọn cú nhảy **216 px** và **93 %** cú **295 px** mà dải hẹp sinh ra để chặn ⇒ khẳng định
cũ *"đừng nói chỉ đổi chi phí"* là **đúng**, và nay có số. (Số **216–295 px** là đo 29-10, chỉ nằm trong
comment/test — **không có artifact trong `data/`**, đừng trích như số tái lập được.)

### A/B thật trên `clip_be2` (2 lần, `git_rev ed920c7`, `git_dirty_code=false`)

`tools/run_live.py --source data/clip_be2.mp4 --bbox 197,136,134,254 --max-frames 441 --image-size 192
--mask-threshold -1.0 --reid --reid-cue object --reid-obj-ncc-min 0.40 --reid-obj-threshold 0.75
--reid-goi-lai-nghi-buoc {6,0}` ⇒ `data/ab_nghi_ban_kinh_2026-12-03_lan{6,0}_metrics.csv`.

| | nghỉ 6 | nghỉ 0 |
|---|---|---|
| tuổi `_lost_age` tại mỗi lần ARM **bị `mask_thap`** | 12, 20, 28, …, 76 | 12, 15, 17, …, 83 |
| `reacquired` | **[338, 344]** | **[338, 344]** |
| `mask_thap` / `cho_xac_nhan` | **9 / 12** | **36 / 38** |
| `diem_thap` / `nhan` | 10 / 2 | 10 / 2 |

⇒ Với các arm **bị loại** đó (tuổi ≥ 12), lần dò kế tiếp ở tuổi **13** (nghỉ 0) hoặc **19** (nghỉ 6), cả
hai **> `search_grow_frames` (12)** ⇒ `_filter_by_radius` trả nguyên `pairs` ở **cả hai nhánh** (không phụ
thuộc `base`) ⇒ chất lượng (`reacquired`, `diem_thap`, `nhan`) **y nguyên**.

**Cái giá thật (không được nói "chỉ 4×"):** số lần arm **9 vs 36 (4×)**, nhưng tổng thời gian clip chỉ
**39 360 → 47 450 ms (+21 %)**, và riêng cửa sổ LOST 253–344 là **3,2×** (2 820 → 8 911 ms).

**Chỗ KHÔNG được phổ quát hoá (review vòng 8 bắt):** `clip_be2` có **f344 = arm THÀNH CÔNG ở `age 2`**,
tức nằm trong dải hẹp, mà hai nhánh vẫn trùng nhau — vì arm thành công ở **f338** đã reset
`_nghi_goi_lai = 0` ⇒ **không bước nghỉ nào bị tiêu**, chứ không phải vì ngân sách bán kính. Đây là ca
**gần phân biệt** duy nhất trong dữ liệu hiện có.

Đây là lý do trung thực để **giữ nguyên**: trên dữ liệu hiện có câu hỏi ngân sách **không phân biệt
được**, chứ không phải "đã đo và thấy không sao".

> **Off-by-one đã tự bắt khi kiểm lại:** bản đầu tôi tính tuổi `i − j + 1` (ra 13, 21, …, 77) — SAI,
> vì dòng `state = lost` ĐẦU TIÊN là bước **TRACKING** vừa phát hiện mất dấu, `_lost_age` chưa tăng ở
> đó. Tuổi đúng là `i − j`. Con số sai 1 này suýt nữa thành "mọi lần arm đều > 12".

**Quyết định (03-12): giữ nguyên.** `_lost_age` = "đã mất dấu bao nhiêu **frame**" (đúng tên + đúng
docstring); lật sang đếm **số lần dò** là đổi chất lượng bám mà repo **chưa có ca phân biệt được**:
`grep -l nghi_goi_lai data/*_metrics.csv` = **3/107 file đã track** (2 phiên, 2 rev `ff3657c` + `ed920c7`),
các lần arm **bị `mask_thap`** ở tuổi 12, 20, …, 76 / 12, 15, …, 83. (`clip_be2` **có** 23/24 đoạn LOST
≤ 5 frame nhờ 24 lần `reacquired` rác reset `_lost_age` — câu "mọi clip đều mất dấu dài" là SAI, đã bị
review vòng 7 bác; nhưng những đoạn ngắn đó **arm thành công** ở tuổi 2 với `_nghi_goi_lai = 0`, nên
cũng không phân biệt được — review vòng 8 bổ sung.)

File thay đổi:

- `src/reid.py` — 3 comment (docstring `_filter_by_radius`, comment tốc độ nở, comment hằng số `:76`),
  không đổi hành vi
- `src/config.py` — cùng comment off-by-one ở bản xuất ra `configs/`
- `tests/test_reid.py` — class `TestNganSachBanKinhTrongLucNghi` (**4 test**)
- `AGENTS.md` — §6 bullet: bảng số + A/B + quyết định + đường dẫn test/ticket
- `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md` — ticket (cần clip mới + cách chấm)
- `data/ab_nghi_ban_kinh_2026-12-03_lan{6,0}_metrics.csv` + `_run_info.json` — bằng chứng A/B

## 🐞 Vấn đề gặp phải & cách xử lý

- **Test đầu tiên "xanh mà không chấm"**: `_filter_by_radius` trả **thẳng** `pairs` khi
  `_last_obj_size` là `None` — phiên test chỉ set `_size_ema` nên hàm bỏ qua mọi phép lọc. Phát hiện vì
  ca "phải bị loại" (age 1, cách 80 px) lại **được giữ** ⇒ đỏ ngay, không lọt. Đã set `_last_obj_size` +
  ghi lý do trong test (đúng bài học "xanh vì không chấm" của §6).
- **Đột biến "sửa theo hướng ngược lại" phải đỏ**: chèn `self._lost_age = max(0, self._lost_age - 1)`
  vào nhánh nghỉ (chính là phương án bị bác) ⇒ `test_nghi_6_buoc_thi_van_tieu_ngan_sach` **ĐỎ**. Nhờ
  vậy quyết định "giữ" không thể bị lật một cách vô tình.
- **`git_dirty_code = true` hai lần liền dù đã commit**: `_write_run_info` đọc `git status` ở **CUỐI**
  lượt chạy, mà tôi vừa commit vừa sửa `AGENTS.md` trong lúc A/B đang chạy ⇒ lượt 1 và 2 bị dán nhãn
  "không tái lập được" (sai). Lượt thứ ba chạy trên cây **yên** ra `false` và **số trùng khít** ⇒ đây là
  lỗi thao tác, không phải số sai. `.scratch/` + `data/` đã được `src/provenance.BO_QUA` bỏ qua nên
  ticket/CSV đang ghi không làm bẩn. Đã ghi vào AGENTS §6 bullet provenance.
- **Hai lần dính bẫy heredoc của bash**: `python - <<PY` (delimiter KHÔNG quote) vẫn chạy command
  substitution trong backtick ⇒ `` `git_rev 87d698d` `` bị thay bằng rỗng (`git_rev: command not found`)
  và làm hỏng một dòng ticket; lần trước `\w` trong regex thành `w`. Cách đúng: viết script ra file
  (`.scratch/so_ab_p7.py`) rồi chạy, hoặc quote delimiter (`<<'PY'`).

## 📌 Việc cần làm tiếp (Next steps)

- [x] A/B `--reid-goi-lai-nghi-buoc 6` vs `0` trên `clip_be2` (2 lần, cây sạch, CSV đã commit) ⇒ chất
      lượng **y nguyên**, chi phí +21 %; **không** phân biệt được ngân sách bán kính (lý do trong ticket).
- [ ] Ticket `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md`: quay clip **mất dấu NGẮN (2–5 frame)**
      + **vật mồi cùng tông cách 200–300 px**, và **arm bị loại nằm trong dải hẹp** (vật nhỏ ⇒ `base` nhỏ),
      chạy 3 lần/nhánh, chấm `mIoU`/`cham_o_tren_chai` + `reacquired` trước khi quyết định lật.
- [ ] Ba nợ P3 đã ghi ở log `02-12-2026-nghi-do-lai-sau-khi-bi-loai.md` (HUD không có mốc thời gian;
      chưa có test độ phủ REGISTRY; `scripts/build_verifier_dataset.py` ghi `"giay"` bằng `time.time()`).
- [ ] Nhánh `feat/nghi-tu-ve-do` **chưa push, chưa mở PR** — cần người phụ trách quyết.

## 📚 Tài liệu tham khảo

- `src/reid.py` — `_filter_by_radius`, nhánh `_nghi_goi_lai`, hằng số `DEFAULT_SEARCH_GROW_*`
- `AGENTS.md` §6 (bullet cổng nghỉ + bullet "0 / None ≠ đã đo")
- `docs/task/02-12-2026-nghi-do-lai-sau-khi-bi-loai.md` — đơn vị sinh ra cổng nghỉ
- `docs/task/29-11-2026-do-o-bam-phu-mat.md` — ca bám sai mà dải hẹp sinh ra để chặn
