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
2. **Tính bảng số của cơ chế** (ô 100 px, `step 0,25`): bước nghỉ ăn 6 frame ⇒ lần dò ĐẦU sau nghỉ rơi
   vào `_lost_age = 8`, bán kính **250 px (2,5×)**; nếu không nghỉ thì lần dò đầu ở `age 2`, bán kính
   **100 px (1,0×)**. Số lần dò còn trong dải hẹp (`age ≤ 12`): **5** thay vì **11**.
3. **Viết 3 test khoá cơ chế** — `tests/test_reid.py::TestNganSachBanKinhTrongLucNghi`:
   - `test_ban_kinh_theo_lost_age`: khoá công thức `base × (0,75 + 0,25 × (age − 1))` ở 9 mốc
     (age 1/2/7/12/13, mỗi mốc 1 ca trong + 1 ca ngoài).
   - `test_nghi_6_buoc_thi_van_tieu_ngan_sach`: 6 bước nghỉ ⇒ `ly_do = nghi_goi_lai` × 6, **0 lần dò**,
     `_lost_age = 7`; bước thứ 7 dò ở `age 8`.
   - `test_doi_chung_khong_nghi_thi_do_tu_age_2`: `goi_lai_nghi_buoc = 0` ⇒ 6 bước đó dò thật ở
     `age 2,3,4,5,6,7`.
4. **Quyết định: GIỮ hành vi** (đếm theo FRAME). Lý do + điều kiện lật lại: ticket
   `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md`.
5. **Sửa hai comment sai**: docstring `_filter_by_radius` ghi *"nở 0,5×/frame"* ⇒ thực tế hằng số là
   **0,25** (age 12 ⇒ 3,5×, không phải 6,25×); comment *"12 frame đầu bán kính chỉ ~0,75–1,75 lần"* ⇒
   đúng cho **age 1–5**, không phải 12.
6. **Cập nhật `AGENTS.md` §6**: thay "chưa chọn vì chưa có số" bằng số + quyết định + đường dẫn test và
   ticket.

## 📤 Output / Kết quả

| | nghỉ 6 bước | không nghỉ |
|---|---|---|
| `_lost_age` khi dò lần đầu | **8** | **2** |
| bán kính lần dò đầu (ô 100 px) | **250 px (2,5×)** | **100 px (1,0×)** |
| số lần dò trong dải hẹp (`age ≤ 12`) | **5** | **11** |

⇒ 250 px **đã vượt** cú nhảy 216–295 px mà dải hẹp sinh ra để chặn ⇒ khẳng định cũ *"đừng nói chỉ đổi
chi phí"* là **đúng**, và nay có số.

**Quyết định (03-12): giữ nguyên.** `_lost_age` = "đã mất dấu bao nhiêu **frame**" (đúng tên + đúng
docstring); lật sang đếm **số lần dò** là đổi chất lượng bám mà repo **chưa có ca đo được** — mọi clip
sẵn có đều mất dấu **DÀI** (`clip_be2` f253→338, `chai_vaolai` bước 115→292), lúc đó `_lost_age` đã
> 12 nên hai cách cho **cùng** kết quả, đo sẽ ra "không đổi gì" một cách vô nghĩa.

File thay đổi:

- `src/reid.py` — 2 comment (docstring `_filter_by_radius` + comment về tốc độ nở), không đổi hành vi
- `tests/test_reid.py` — class `TestNganSachBanKinhTrongLucNghi` (3 test)
- `AGENTS.md` — §6 bullet: số + quyết định + đường dẫn test/ticket
- `.scratch/nghi-goi-lai/ticket-tieu-ban-kinh-tim.md` — ticket (cần clip mới + cách chấm)

## 🐞 Vấn đề gặp phải & cách xử lý

- **Test đầu tiên "xanh mà không chấm"**: `_filter_by_radius` trả **thẳng** `pairs` khi
  `_last_obj_size` là `None` — phiên test chỉ set `_size_ema` nên hàm bỏ qua mọi phép lọc. Phát hiện vì
  ca "phải bị loại" (age 1, cách 80 px) lại **được giữ** ⇒ đỏ ngay, không lọt. Đã set `_last_obj_size` +
  ghi lý do trong test (đúng bài học "xanh vì không chấm" của §6).
- **Đột biến "sửa theo hướng ngược lại" phải đỏ**: chèn `self._lost_age = max(0, self._lost_age - 1)`
  vào nhánh nghỉ (chính là phương án bị bác) ⇒ `test_nghi_6_buoc_thi_van_tieu_ngan_sach` **ĐỎ**. Nhờ
  vậy quyết định "giữ" không thể bị lật một cách vô tình.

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
