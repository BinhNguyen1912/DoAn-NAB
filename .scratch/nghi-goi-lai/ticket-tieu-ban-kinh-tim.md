# Bước nghỉ dò lại vẫn tiêu ngân sách bán kính tìm

- Nhãn: `ready-for-human` (cần quay clip mới mới quyết được)
- Nguồn: tự phát hiện khi làm đơn vị "nghỉ dò lại" 02-12; đo + khoá 03-12

## Triệu chứng (đã có số, không phải cảm tính)

`_nghi_goi_lai` chặn dò lại 6 bước sau khi cổng NHẬN loại một ứng viên, **nhưng** `_lost_age` vẫn `+1`
ở mọi bước nghỉ (`src/reid.py:815`), mà `_filter_by_radius` dùng chính `_lost_age` để nở bán kính tìm
và mở toàn khung khi `_lost_age > search_grow_frames` (12). Với ô 100 px (`base = max(w, h)`) và
`search_grow_step = 0,25`:

| | nghỉ 6 bước | không nghỉ |
|---|---|---|
| lần dò ĐẦU khi arm ở `age 2` (sớm nhất có thể) | age **9** → **275 px** (2,75×) | age **3** → 125 px (1,25×) |
| số **lần ARM** còn trong dải hẹp (age ≤ 12) | **2** (age 2, 10) | **6** (age 2, 4, …, 12) |
| arm bị loại ở `age 12` = mốc ĐO ĐƯỢC | lần dò kế age 19 ⇒ bỏ lọc | age 13 ⇒ bỏ lọc |

275 px **nuốt trọn** cú nhảy 216 px và **93 %** cú 295 px mà dải hẹp sinh ra để chặn (đo 29-10 — số này
chỉ có trong comment/test, **không có artifact trong `data/`**) ⇒ đây **không** phải "chỉ đổi chi phí":
cổng nghỉ làm yếu đúng lớp bảo vệ chống "nhận lại vùng sai ở góc phòng". Tiền đề `age 2` là bắt buộc:
`reacquire_confirm = 2` nên `age 1` không thể arm (xem `test_tien_de_arm_som_nhat_la_age_2`).

## Vì sao CHƯA sửa (quyết định 03-12)

1. `_lost_age` = "đã mất dấu bao nhiêu **frame**" — đúng tên và đúng docstring hiện hành; bước nghỉ vẫn
   là frame trôi qua, nên cộng vào là nhất quán. Sửa thành "bao nhiêu **lần dò**" là đổi ngữ nghĩa.
2. Đổi ngữ nghĩa đó **đổi chất lượng bám**, mà repo chưa có ca **phân biệt được**: A/B thật
   (`nghi_buoc 6` vs `0` trên `clip_be2`, `git_rev ed920c7`, `git_dirty_code = false`, CSV
   `data/ab_nghi_ban_kinh_2026-12-03_lan{6,0}_metrics.csv`) cho tuổi ARM **12, 20, …, 76** (nghỉ 6) và
   **12, 15, …, 83** (nghỉ 0) — đây là các arm **bị `mask_thap`**; với chúng, lần dò kế tiếp ở tuổi
   **13** / **19**, cả hai **> 12** ⇒ `_filter_by_radius` trả nguyên `pairs` ở **cả hai** nhánh (không
   phụ thuộc `base`) ⇒ `reacquired` **y nguyên [338, 344]**, `diem_thap 10 = 10`, `nhan 2 = 2`; số lần arm
   **9 vs 36** và `cho_xac_nhan` **12 vs 38**; tổng thời gian clip **39,4 → 47,5 s (+21 %)**, cửa sổ LOST
   253–344 **3,2×**. (Tuổi phải tính `i − j`, không phải `i − j + 1` — bản đầu của tôi sai 1.)
   **Không được phổ quát hoá:** f344 là arm **THÀNH CÔNG ở tuổi 2** (trong dải hẹp) mà hai nhánh vẫn
   trùng — vì arm thành công f338 reset `_nghi_goi_lai = 0`, không có bước nghỉ nào bị tiêu. Đó là ca
   gần-phân-biệt duy nhất; muốn có ca phân biệt thật thì cần **mất dấu ngắn + arm bị loại trong dải hẹp**
   (vật nhỏ ⇒ `base` nhỏ ⇒ bán kính chưa chạm đường chéo).
3. Hành vi hiện tại đã được khoá bằng `tests/test_reid.py::TestNganSachBanKinhTrongLucNghi` ⇒ không ai
   lật được nó một cách vô tình.

## Việc cần làm để lật quyết định

1. **Quay clip**: vật rời khung/vuột mất **2–5 frame** rồi vào lại, VÀ trong khung có **vật mồi cùng
   tông** cách vị trí cũ 200–300 px (đúng ca 29-10 và ca 21-11 "bám sang cửa/tường be").
2. Chạy 3 lần mỗi nhánh trên **cùng clip**, headless, `git_dirty_code = false`:
   - A (hiện tại): `goi_lai_nghi_buoc = 6`
   - B (đề xuất): thêm 1 dòng vào nhánh nghỉ — `self._lost_age = max(0, self._lost_age - 1)` — hoặc đặt
     `goi_lai_nghi_buoc = 0` để lấy mốc "không nghỉ".
3. Chấm **cả hai**: `scripts/cham_o_tren_chai.py` / `./run miou score` (nếu có GT) **và**
   `reacquired`, `ban_kinh` (cột `ly_do`), `cho_xac_nhan` — vì cái giá của B là nhận lại **trễ hơn ~6
   bước** khi vật thật sự đã đi xa.
4. Nghiệm thu B: `mIoU` không thấp hơn A quá ngưỡng nhiễu của chính clip (`scripts/gt_noise.py`), và số
   bước "ô phủ vùng sai" giảm. Nếu không đạt ⇒ giữ A và đóng ticket `wontfix` **kèm số**.

## Ghi chú kỹ thuật

- Đừng "sửa" bằng cách nới `search_grow_frames` lên 18: nó làm dải hẹp dài ra cho **mọi** lần mất dấu,
  kể cả ca không hề có cổng nghỉ ⇒ đổi hành vi ở chỗ không có vấn đề.
- Cảnh báo cho HUD: nếu chọn B, bán kính lần dò đầu sau nghỉ quay về `0,75–1,25×`, tức hệ sẽ tìm **rất
  hẹp** trên một vùng có thể vật đã rời — phải đọc `ly_do = ban_kinh` để biết có phải vì thế không.
