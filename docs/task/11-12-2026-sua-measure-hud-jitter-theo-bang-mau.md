# Ngày 11-12-2026 — Sửa `measure_hud_jitter.py` theo bảng màu mới (nợ do chính đợt đổi màu HUD)

## 🎯 Mục tiêu
Đợt HUD 11-12 đổi bảng màu (ô bình thường **XANH**, cảnh báo **ĐỎ**, chưa xác minh **HỔ PHÁCH**).
`scripts/measure_hud_jitter.py` dò màu bằng hằng số **chép tay** `(r>170, g<90, b<90)` = đỏ cũ ⇒
mọi số của nó trên video mới sẽ sai **âm thầm**. Review độc lập xếp P3 (chưa chặn merge), nhưng đây
là nợ **mới do đợt này tạo ra** nên phải đóng trước khi ai trích số.

## 📥 Input
- `scripts/measure_hud_jitter.py` (bản 25-11), `tests/test_measure_hud_jitter.py` (9 test).
- Video mới: `data/demoip_1211-150723_web.mp4` (201 frame, phiên KHÔNG có cảnh báo).
- Video cũ để đối chứng: `data/demoip_1125-100334_web.mp4` (1 296 frame; artifact cũ ghi
  `pct_o_do = 71,37`, `pct_net_dut = 17,98`).
- `src/hud_style.py` — nguồn duy nhất của bảng màu.

## 🔨 Công việc đã thực hiện

### 1. Ngưỡng màu lấy từ `hud_style`, không chép tay
`_mat_mau(frame, mau)` so **khoảng cách Manhattan** (tổng 3 kênh ≤ `3 × _DUNG_SAI_MAU`) thay vì
ngưỡng từng kênh — nén H.264 và `cv2.LINE_AA` làm cả ba kênh trôi cùng lúc.

### 2. Ba màu trạng thái thay cho một cột "đỏ"
`hop_tu_frame` dò **ô bình thường**; payload thêm `pct_o_binh_thuong` / `pct_o_canh_bao` /
`pct_o_ho_phach` + `*_n` tương ứng. `pct_o_do` được **giữ tên** để artifact cũ so được.

### 3. Bảng màu nhận theo TỪNG VIDEO, không theo code đang chạy
Code hiện tại vẽ xanh nhưng video 20-11 vẽ đỏ. Đo bằng một bảng màu sai cho ra "ô bình thường
**0 %**" — trông như "phiên không có ô" chứ không như lỗi (đúng triệu chứng đã gặp:
`demoip_1120-224057_web.mp4` ra 0/0/0). Nay `_nhan_bang_mau()` đếm pixel 12 frame rồi chọn bảng
khớp hơn; payload ghi `bang_mau` theo **video**.

### 4. Nhãn in khớp giá trị
Bản cũ in `"ô ĐỎ (bình thường)"` trong khi `pct_o_do` đếm frame **cảnh báo** — nhãn nói ngược.

## 📤 Output / Kết quả

### Dung sai chọn bằng ĐO, không bằng cảm tính
Trên frame 100 của `demoip_1211-150723` (phiên không có cảnh báo nào):

| `_DUNG_SAI_MAU` | pixel xanh | pixel đỏ (cảnh báo) |
|---|---|---|
| 10 | 5 954 | 0 |
| **30** | **9 176** | **0** ← chọn |
| 60 (bản nháp đầu) | 183 492 | **21 291** ⇒ "cảnh báo 100 %" |

Pixel da/vải gần `MAU_CANH_BAO` nhất trên frame đó cách **125** (tổng 3 kênh) ⇒ dung sai phải hẹp
hơn nhiều so với 125.

### Đo lại hai video
| Video | Trước (hằng số chép tay) | Sau |
|---|---|---|
| `demoip_1211-150723` (mới) | xanh **0 %** (dò màu sai) — đo được `hop_tu_frame = None` toàn bộ | xanh **59,2 %** · đỏ 59,2 % · hổ phách 0 % |
| `demoip_1125-100334` (cũ) | 71,37 % (ngưỡng-từng-kênh) | **82,02 %** (Manhattan ≤ 90) |

**Chênh của video cũ KHÔNG phải hồi quy** — đó là đổi định nghĩa phép dò; payload tự khai
`dinh_nghia.phuong_phap` + `so_sanh_voi_artifact_truoc_11_12: "KHÔNG so trực tiếp"`.

Đối chứng bằng ẢNH (không chỉ số): frame 190 của phiên mới có **ô nét đứt ĐỎ** quanh mặt/cổ — đúng
cảnh báo "nghi đổi đối tượng" thật, không phải dò sai (`.scratch/hud_real/j190.jpg`).

### Test
`tests/test_measure_hud_jitter.py`: 9 → **20 test**. Mỗi test nói RÕ nó kiểm bảng màu nào (không dựa
vào mặc định); thêm `TestDungSaiMau` (3 test) khoá đúng con số 30 + ca "màu cách 120 (như da) không
được tính".

**Diễn tập đột biến:**
| Đột biến | Kết quả |
|---|---|
| N1 hard-code đỏ (bỏ bảng màu) | **ĐỎ** (2 test) |
| N2 `_DUNG_SAI_MAU` 30 → 60 | **sống sót** ở bản đầu → **ĐỎ** sau khi thêm `TestDungSaiMau` |
| N3 `_nhan_bang_mau` luôn trả "mới" | **ĐỎ** (1 test) |

N2 là bài học lặp lại của M6 (đợt trước): test dùng **ảnh tổng hợp toàn pixel màu tuyệt đối** không
thể bắt lỗi về **dung sai trên ảnh nén** — phải khoá bằng số đo từ video thật.

### Gate
`./run lint` sạch · `./run test` **2829 passed**, 7 deselected (521 s).
Artifact: `data/hud_jitter_2026-12-11_metrics.json` (tự khai `bang_mau` + `dinh_nghia`).

## 🐞 Vấn đề gặp phải & cách xử lý
1. **Dung sai 60 (bản nháp) gom cả da vào "cảnh báo"** ⇒ `pct_o_canh_bao = 100 %` trên phiên không
   có cảnh báo nào. Phát hiện vì con số **trùng khít** `pct_o_binh_thuong` (59,2 %) — hai đại lượng
   độc lập mà bằng nhau là dấu hiệu dò sai. Sửa bằng cách đo phân bố pixel theo dung sai.
2. **Video cũ ra 0 % hết** vì dò màu của code (xanh) trên video vẽ đỏ. Bài học: **màu của code không
   nói gì về video đã quay** ⇒ phải tự nhận theo từng video.
3. **`bang_mau_video` dùng trước khi gán** (tôi đặt khối gán ở cuối hàm) ⇒ `UnboundLocalError` khi
   chạy; Bun chỉ bắt được vì có chạy thật, test đơn vị không chạm đường này.
4. **Test cũ vẽ ô ĐỎ** rồi gọi `hop_tu_frame()` mặc định ⇒ đỏ oan sau khi đổi mặc định. Sửa bằng
   cách **nói rõ bảng màu** trong từng test, và thêm test "ô ĐỎ không được đọc thành ô bình thường
   ở bảng màu mới".

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chưa có ngưỡng nhiễu cho `pct_*`/`giu_frame_med`**: muốn A/B "trước/sau khi làm mượt ô" thì
      cần `scripts/repeatability.py` chạy ≥3 lần. Hiện chỉ có 1 phiên mỗi loại.
- [ ] Đoạn `demoip_1211-150723` có **59,2 % frame ĐỎ** = cảnh báo nghi đổi đối tượng — đáng xem lại
      như một ca chất lượng (sáng bám tóc/trán rồi trượt xuống mặt/cổ). **Chưa** kết luận cổng đúng
      hay sai: cần gắn nhãn người theo `docs/cach-gan-nhan.md`.
- [ ] `hop_tu_frame` với video mới không cần phép loại "khối đặc dẹt" nữa (banner là ĐỎ, ô là XANH)
      nhưng vẫn giữ cho video cũ — nếu bỏ hỗ trợ video cũ thì xoá được nhánh đó.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (0/None ≠ đã đo, "số trích phải kèm `n`", nợ mới vs nợ cũ).
- `docs/task/25-11-2026-measure-hud-jitter-va-o-do.md` — script gốc + ngưỡng-từng-kênh.
- `docs/task/11-12-2026-review-doc-lap-hud-va-4-loi.md` — P3-1 (nguồn của việc này).
- `src/hud_style.py` — bảng màu duy nhất.
