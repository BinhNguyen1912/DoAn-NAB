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
| `_lost_age` khi dò lần đầu | **8** | **2** |
| bán kính lần dò đầu | **250 px (2,5×)** | **100 px (1,0×)** |
| số lần dò trong dải hẹp (age ≤ 12) | **5** | **11** |

250 px **đã vượt** cú nhảy 216–295 px mà dải hẹp sinh ra để chặn (đo 29-10, xem docstring
`_filter_by_radius`) ⇒ đây **không** phải "chỉ đổi chi phí": cổng nghỉ làm yếu đúng lớp bảo vệ chống
"nhận lại vùng sai ở góc phòng".

## Vì sao CHƯA sửa (quyết định 03-12)

1. `_lost_age` = "đã mất dấu bao nhiêu **frame**" — đúng tên và đúng docstring hiện hành; bước nghỉ vẫn
   là frame trôi qua, nên cộng vào là nhất quán. Sửa thành "bao nhiêu **lần dò**" là đổi ngữ nghĩa.
2. Đổi ngữ nghĩa đó **đổi chất lượng bám**, mà repo chưa có ca đo được: mọi clip sẵn có đều mất dấu
   **DÀI** (`clip_be2` f253→338, `chai_vaolai` bước 115→292) ⇒ lúc cổng nghỉ hoạt động thì `_lost_age`
   đã > 12, hai cách cho **cùng** kết quả. Đo trên chúng sẽ ra "không đổi gì" một cách vô nghĩa.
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
