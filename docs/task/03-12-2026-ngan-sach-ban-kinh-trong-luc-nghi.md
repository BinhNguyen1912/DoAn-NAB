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
   đầu ở `age 3`, bán kính **125 px (1,25×)**. Số lần dò còn trong dải hẹp (`age ≤ 12`): **4** thay vì
   **10**. (Bản đầu tôi lấy mốc `age 1` ⇒ ra 250 px / 5-vs-11: **sai tiền đề**, review vòng 7 bắt.)
3. **Viết 4 test khoá cơ chế** — `tests/test_reid.py::TestNganSachBanKinhTrongLucNghi`:
   - `test_ban_kinh_theo_lost_age`: khoá công thức `base × (0,75 + 0,25 × (age − 1))` ở 9 mốc
     (age 1/2/7/12/13, mỗi mốc 1 ca trong + 1 ca ngoài) **+ ca clamp đường chéo** (bỏ clamp ⇒ đỏ).
   - `test_tien_de_arm_som_nhat_la_age_2`: `reacquire_confirm = 2` ⇒ `_confirm` sai ở lần 1, đúng ở
     lần 2 ⇒ arm sớm nhất là age 2 (hạ hằng số xuống 1 ⇒ đỏ).
   - `test_nghi_6_buoc_thi_van_tieu_ngan_sach`: 6 bước nghỉ ⇒ `ly_do = nghi_goi_lai` × 6, **0 lần dò**,
     `_lost_age = 7`; bước thứ 7 dò ở `age 8`.
   - `test_doi_chung_khong_nghi_thi_do_tu_age_2`: `goi_lai_nghi_buoc = 0` ⇒ 6 bước đó dò thật ở
     `age 2,3,4,5,6,7`.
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
| số lần dò trong dải hẹp (`age ≤ 12`) | **4** | **10** |
| arm ở `age 12` (**mốc ĐO ĐƯỢC** trên CSV) | lần dò đầu age 19 ⇒ toàn khung | age 13 ⇒ toàn khung |

⇒ 275 px nuốt trọn cú nhảy **216 px** và **93 %** cú **295 px** mà dải hẹp sinh ra để chặn ⇒ khẳng định
cũ *"đừng nói chỉ đổi chi phí"* là **đúng**, và nay có số.

### A/B thật trên `clip_be2` (2 lần, `git_rev ed920c7`, `git_dirty_code=false`)

`tools/run_live.py --source data/clip_be2.mp4 --bbox 197,136,134,254 --max-frames 441 --image-size 192
--mask-threshold -1.0 --reid --reid-cue object --reid-obj-ncc-min 0.40 --reid-obj-threshold 0.75
--reid-goi-lai-nghi-buoc {6,0}` ⇒ `data/ab_nghi_ban_kinh_2026-12-03_lan{6,0}_metrics.csv`.

| | nghỉ 6 | nghỉ 0 |
|---|---|---|
| tuổi `_lost_age` tại mỗi lần ARM | 12, 20, 28, …, 76 | 12, 15, 17, …, 83 |
| `reacquired` | **[338, 344]** | **[338, 344]** |
| `mask_thap` / `cho_xac_nhan` | **9 / 12** | **36 / 38** |
| `diem_thap` / `nhan` | 10 / 2 | 10 / 2 |

⇒ `base ≈ 352 px` (trung vị ô 156×352) ⇒ `radius(age 12) = 3,5 × 352 = 1232 px ≥ đường chéo 800` ⇒
**kẹp ⇒ quét toàn khung ngay ở lần arm ĐẦU** (từ age 13 thì nhánh `> search_grow_frames` bỏ lọc hẳn)
⇒ dải hẹp **không còn tác dụng ở cả hai nhánh**, nên chất lượng (`reacquired`, `diem_thap`, `nhan`)
**y nguyên**, chỉ chi phí khác 4×. Đây là lý do trung thực để **giữ nguyên**: trên dữ liệu hiện có câu
hỏi ngân sách **không phân biệt được**, chứ không phải "đã đo và thấy không sao".

> **Off-by-one đã tự bắt khi kiểm lại:** bản đầu tôi tính tuổi `i − j + 1` (ra 13, 21, …, 77) — SAI,
> vì dòng `state = lost` ĐẦU TIÊN là bước **TRACKING** vừa phát hiện mất dấu, `_lost_age` chưa tăng ở
> đó. Tuổi đúng là `i − j`. Con số sai 1 này suýt nữa thành "mọi lần arm đều > 12" — câu kết luận vẫn
> đúng nhưng vì **clamp**, không phải vì ngưỡng.

**Quyết định (03-12): giữ nguyên.** `_lost_age` = "đã mất dấu bao nhiêu **frame**" (đúng tên + đúng
docstring); lật sang đếm **số lần dò** là đổi chất lượng bám mà repo **chưa có ca phân biệt được**:
`grep -l nghi_goi_lai data/*_metrics.csv` = **2/125 file**, arm ở age 13…84. (`clip_be2` **có** 23/24
đoạn LOST ≤ 5 frame nhờ 24 lần `reacquired` rác reset `_lost_age` — nhưng các lần arm ở đó cũng ≥ 13,
nên "mọi clip đều mất dấu dài" là câu SAI và đã bị review vòng 7 bác.)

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

- [ ] Ticket `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md`: quay clip **mất dấu NGẮN (2–5 frame)**
      + **vật mồi cùng tông cách 200–300 px**, chạy 3 lần/nhánh, chấm `mIoU`/`cham_o_tren_chai` +
      `reacquired` trước khi quyết định lật.
- [ ] Ba nợ P3 đã ghi ở log `02-12-2026-nghi-do-lai-sau-khi-bi-loai.md` (HUD không có mốc thời gian;
      chưa có test độ phủ REGISTRY; `scripts/build_verifier_dataset.py` ghi `"giay"` bằng `time.time()`).
- [ ] Nhánh `feat/nghi-tu-ve-do` **chưa push, chưa mở PR** — cần người phụ trách quyết.

## 📚 Tài liệu tham khảo

- `src/reid.py` — `_filter_by_radius`, nhánh `_nghi_goi_lai`, hằng số `DEFAULT_SEARCH_GROW_*`
- `AGENTS.md` §6 (bullet cổng nghỉ + bullet "0 / None ≠ đã đo")
- `docs/task/02-12-2026-nghi-do-lai-sau-khi-bi-loai.md` — đơn vị sinh ra cổng nghỉ
- `docs/task/29-11-2026-do-o-bam-phu-mat.md` — ca bám sai mà dải hẹp sinh ra để chặn
