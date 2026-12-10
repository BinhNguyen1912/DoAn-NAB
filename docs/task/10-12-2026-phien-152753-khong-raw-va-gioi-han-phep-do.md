# Ngày 10-12-2026 — Phiên `152753` không có raw; đo lại 3 việc và phát hiện giới hạn phép đo

## 🎯 Mục tiêu
Làm đúng 3 việc người dùng yêu cầu, theo thứ tự: (1) sửa lỗi 9 frame mask vẽ khi `nghi=1`;
(2) đo 200–400 px bị lọt, xác định "vật đi nhanh" hay "bám sai"; (3) quay lại có `_raw`.

## 📥 Input
- Phiên **mới của người dùng**: `data/demoip_1210-152753_*` (377 frame, mean 94 ms, p95 106 ms,
  mất dấu 134/377 = 36 %, score tb 2,67, CPU 427 %).
- Các phiên **có đủ HUD + `_raw`** để chấm pixel: `1204-190814`, `1204-200646`, `1204-213742`,
  `1205-074846`, `1205-075016`, `1210-151244`, `1210-1500` (7 cặp).
- Yêu cầu gốc + quy ước `AGENTS.md` §6.

## 🔨 Công việc đã thực hiện

### Việc 3 — Quay lại có `_raw`: **CHƯA ĐẠT**
Phiên `152753` do người dùng chạy **không có video nguồn**:

```
"record_raw_path": null, "record_fps": null, "frames_written": 0
```

⇒ Không thể chấm pixel của phiên này, mãi mãi. Nguyên nhân: lệnh chạy thiếu `--record`
(`./run demoip` **mặc định KHÔNG ghi video** từ 05-12; phải thêm cờ `ghi`).
**Chính cờ `ghi` đó đang bị bug** (xem dưới) — nên đây là vòng luẩn quẩn: muốn có raw phải dùng `ghi`,
mà `ghi` lại chết. Bug đã sửa hôm nay; nay `./run demoip ghi` chạy được và ghi đủ 3 file.

### Việc 1 — "9 frame mask vẽ trong lúc nghi=1"

> **`mask_area` ≠ pixel được vẽ** (AGENTS §6): `mask_area` là số pixel **model trả về**, không phải số
> pixel đã lên HUD. Mọi kết luận "có tô / không tô" phải chấm trên cặp `_raw` + HUD, không đọc cột CSV.

**Không đo được trên bản ghi live; code nói KHÔNG tô.** — và đây là phần quan trọng nhất của log này.

Đã thử **4 phương pháp độc lập**, chúng **mâu thuẫn nhau**:

| Phương pháp | `1210-1500` (16 bước nghi có mask) | `190814` (2 bước) | `213742` (2 bước) |
|---|---|---|---|
| Ánh xạ **tỉ lệ** `frame = k·N/M` | **0** bị tô | 2 bị tô | 0 bị tô |
| **DTW** khớp đường `mask_area` ↔ `tint` | 16 bị tô | 2 bị tô | 2 bị tô |
| **Tương quan chéo** chọn tỉ lệ tốt nhất | 0 bị tô (corr 0,90) | — | 0 bị tô (corr 0,90) |
| **Phân loại nét ô trên HUD** (không cần ánh xạ) | 12 "nghi vấn" — nhưng **đều là ô dính mép khung**, không phải bug | 3 "nghi vấn" — cùng lý do | 0 |

**Vì sao mâu thuẫn:** video ghi theo **nhịp thực** (pacing) chứ không 1 frame / 1 bước. Tỉ lệ
frame/bước dao động **2,5 – 11,3** giữa các phiên và **không đều trong một phiên** (máy bận/bận rộn).
Đo độ phân giải: hai giả thuyết "cổng đúng" vs "cổng hỏng" chỉ cách nhau **7,1 frame** ở `190814`
(±1 bước = 3,5 frame) ⇒ **nằm trong sai số**, không phân biệt được. Ở `1210-1500` khoảng cách là
**53 frame** (16 bước) và tỉ lệ đều hơn ⇒ kết quả "0 bị tô" **đáng tin hơn cả**.

**Những gì CHẮC CHẮN đo được (không cần ánh xạ):**
- Trong `200646`, ngay tại `buoc 271` (nghi, `mask_area` = 20 934 px) mask **tắt hẳn** rồi bật lại —
  chuỗi `mask_px` 30 frame quanh đó: `[7666, 7260, 7259, 7262, 0, 0, 0, …, 0]`. Đây là **điểm chuyển**,
  không phải suy từ ánh xạ ⇒ **cổng CÓ chặn**.
- Nhưng cùng phiên đó có **5 đoạn tắt ngắn** (14, 3, 14, 4, 4 frame) trong khi có **9 bước nghi** với
  mask 20 934–30 755 px ⇒ **không đủ chỗ** cho tất cả ⇒ **một phần mask nghi vẫn lọt**.
- `bam_mat` (cổng MẶT) bắn **24 bước** ở `200646`, trong đó `buoc 210` có `mat_phu 0,58` /
  `mat_chua 0,73`; ảnh f830 cho thấy **mask tô lên mặt** trong lúc banner "KHÔNG PHẢI VẬT" vẫn hiện.

⇒ **Kết luận trung thực:** KHÔNG có bằng chứng đủ mạnh để nói "cổng luôn đúng" **cũng không** đủ để
nói "có bug 9 frame". Cần **test có kiểm soát** (engine giả, 1 frame/1 bước) — đã có
(`test_mask_model_khong_duoc_to_trong_luc_nghi_khong_can_sam`, xanh, khoá hành vi) — cộng một
**phiên quay có `--record-fps` cố định và `--max-frames` nhỏ** để ánh xạ 1:1.

### Việc 2 — 200–400 px bị lọt: đếm lại toàn repo (**109 cặp / 83 bắt / 26 lọt**)
- Phiên mới `152753`: **0 cặp** trong dải 200–400 px. `d` med 10,4 · p95 59,3 · **max 178,2**.
- Phiên `145503`: **0 cặp**. `d` max 143,3.
- Quét **91 CSV** có schema `mask_area`: **99 cặp** trong dải, **82 bị bắt** (83 %).
  Không file nào có đúng 16 cặp.
- Quét **lại toàn repo** (127 file có schema `mask_area`, 2 dòng liền nhau đều có mask):
  **109 cặp** trong dải 200–400 px · **83 bị bắt** · **26 lọt** (bắt 76,1 %).
  Chỉ tính file **đã commit**: **40 cặp / 26 bắt / 14 lọt**.
- `102725` (phiên bị phàn nàn): **5 cặp liên tiếp, 5/5 tình huống** — 4 bị bắt, 1 được luật round-trip xoá
  đúng thiết kế (f460→461). Nếu nối **qua cả đoạn mất mask** thì có thêm 6 cặp *bắc qua khoảng trống*
  (khác loại: hai đầu không phải hai bước liền nhau).

## 📤 Output / Kết quả
- **Bug thật, đã sửa:** `./run demoip ghi` chết vì `ghi` lọt vào `run_live.py`
  (`unrecognized arguments: ghi`). Sửa bằng mảng `_con_lai`; thêm test
  `test_co_ghi_khong_duoc_lot_vao_argv_cua_run_live`, **diễn tập ĐỎ** (bản lỗi → đỏ, bản sửa → xanh).
- **Số của phiên mới:** `mask_area = 0` **134/377 (36 %)**, và `score ≤ 0` khớp **1:1** với mask rỗng
  (**0** bước `score ≤ 0` mà có mask) ⇒ `--min-obj-score-draw 0` đang hoạt động đúng.
- 4 mẫu mất dấu: `167–252` (86 bước), `300–320` (21), `346–352` (7), `357–376` (20).
- **Mẫu hình chung của "mất dấu" (đo trên 2 phiên, ảnh kiểm):** ô **trôi dần ra mép khung** rồi chết.
  `145503`: tâm x `77→60→52→26→20→15→11`, ô `39×271 → 14×213`, `score` `+2,82 → −0,42`.
  `152753`: x `77→60→52→26→20→15→11` (cùng dạng). **28/204** bước chạm mép.
  Ảnh: `docs/media/demoip-1210/o-troi-ra-mep-roi-chet.jpg`.
- File thay đổi: `run` (sửa cờ `ghi`), `tests/test_identity_guard.py` (+1 test), log này, ảnh trong
  `docs/media/demoip-1210/`.

## 🐞 Vấn đề gặp phải & cách xử lý
- **Sai lầm phương pháp của tôi (ghi để lần sau không lặp):** lần đầu tôi báo "ánh xạ tỉ lệ ⇒ 0 bị tô"
  (bản đầu tôi viết "toàn bộ 16 bước đều 0 px" — **kết luận đó đã bị bỏ**)
  bằng ánh xạ **tỉ lệ**. Khi kiểm chéo bằng DTW và bằng phân loại nét ô, kết quả **ngược lại**. Nguyên
  nhân: video ghi theo nhịp thực, số frame/bước **không hằng số**. ⇒ **Không được chấm "từng bước" trên
  bản ghi live bằng ánh xạ tỉ lệ**; chỉ được chấm **điểm chuyển** (đoạn mask tắt/bật) hoặc dùng test có
  kiểm soát. Kết luận đúng là: **không đo được trên bản ghi live**; code (test + đọc `render`) nói KHÔNG tô.
- Classifier "nét đứt" của tôi **sai** ở ô dính mép khung (cạnh bị cắt thành đoạn ngắn) ⇒ 12 "ứng viên
  bug" ở `1210-1500` đều là **false positive**; ảnh f905 xác nhận ô **nét liền** dính mép trái.
- `./run demoip` **mặc định không ghi video** (từ 05-12) và cờ `ghi` lại đang hỏng ⇒ người dùng chạy
  đúng lệnh vẫn **không có raw**. Đây là lý do việc 3 lặp lại 2 lần.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chạy lại có `ghi`** (nay đã sửa) — bắt buộc để có `_raw`; nếu vẫn thiếu, kiểm `run_info.record_raw_path`
      **ngay sau khi dừng**, đừng đợi phân tích.
- [ ] Để chấm "mask khi nghi" dứt điểm: quay **1 phiên ngắn** (`--max-frames 60`) với `--record-fps` cố định
      và vật đi chậm, để ánh xạ bước↔frame gần 1:1; hoặc thêm cột `render_seq`/`ts_ms` vào CSV để **không
      phải suy ánh xạ nữa** (đây là nợ thật, đáng làm ticket).
- [ ] Ticket: cột thời gian từng bước trong CSV (`t_mono_ms`) — thiếu nó thì mọi phép chấm pixel theo bước
      đều phải đoán.
- [ ] Ticket: "ô trôi ra mép khung ⇒ mất dấu vĩnh viễn" (28/204 bước chạm mép, 2 phiên cùng dạng).
- [ ] `bam_mat` + mask cùng hiện (f830, `200646`): cần kiểm riêng — có thể là `mat_moi=0` (dán lại) chứ
      không phải bug.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (`mask_area` ≠ pixel; "mất dấu" ≠ vật rời khung), §9.1.
- `docs/task/10-12-2026-kiem-chung-mask-ve-khi-nghi-va-dem-cu-nhay.md` (phần CSV + test).
- `docs/task/10-12-2026-chay-demoip-co-raw-va-kiem-mask-bang-pixel.md` (phiên `145503`).
- Ảnh: `docs/media/demoip-1210/`.
