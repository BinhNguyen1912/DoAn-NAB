# Ngày 10-12-2026 — Chạy `./run demoip` có raw và kiểm mask bằng PIXEL (lần đầu)

## 🎯 Mục tiêu
1. Chạy `./run demoip` để nó **tự lưu video** (HUD + nguồn sạch `_raw`), rồi phân tích.
2. Trả lời bằng **pixel** câu trước đây chỉ suy được từ CSV: *mask có bị tô trong lúc `nghi` không?*
3. Đánh giá chất lượng bám của phiên mới.

## 📥 Input
- Relay webcam Windows: `http://172.19.176.1:8090/snapshot.jpg` (640×480, 16 fps, `/info` OK).
- Lệnh: `./run demoip --bbox 150,250,180,150 --max-frames 350 --record data/demoip_1210-1500.mp4`.
- Máy: WSL2, `loadavg 1,97`, không GPU. GUI OpenCV mở được (`cv2 5.0.0`, Qt thiếu font nhưng vẫn vẽ).
- Quy ước: `AGENTS.md` §6 (`mask_area` ≠ pixel đã vẽ), ADR-0002.

## 🔨 Công việc đã thực hiện

### 1. Chạy được nhưng phát hiện bug: `./run demoip ghi` CHẾT
Lần chạy đầu theo đúng ý người dùng (`./run demoip ghi`) chết ngay:

```
run_live.py: error: unrecognized arguments: ghi
```

Nguyên nhân trong `run`: vòng lặp chỉ **dựng** `_ghi_arg` từ cờ `ghi` rồi vẫn truyền `"$@"` (vẫn còn
`ghi`) xuống dòng `exec`. `ghi` là cờ của `./run`, `run_live.py` không biết nó.

**Đã sửa:** tách `ghi`/`--ghi` sang `_ghi_arg` **và** gom phần còn lại vào mảng `_con_lai`, exec bằng
`${_con_lai[@]+"${_con_lai[@]}"}` (giữ quy ước "cờ người dùng đứng sau và đè được").

**Test cũ không bắt được** (`test_co_co_ghi_de_bat_lai` chỉ kiểm `'"ghi"' in noi_dung` và có
`${_ghi_arg[@]}` — cả hai đúng trên bản lỗi). Đã thêm
`test_co_ghi_khong_duoc_lot_vao_argv_cua_run_live`, khoá điều kiện thứ ba: **dòng `exec` không được
còn `"$@"` trần**. Diễn tập ĐỎ: phục hồi bản lỗi ⇒ test **đỏ**; khôi phục bản sửa ⇒ **xanh**.

### 2. Lần chạy lấy số (sau khi sửa)
`--record data/demoip_1210-1500.mp4` ⇒ tự sinh 3 file video + CSV + run_info + summary.

### 3. Kiểm mask bằng pixel (HUD ↔ `_raw`)
Mask được tô bằng `cv2.addWeighted(img, 0.65, tint, 0.35)` với `_COLOR_MASK = (0,140,255)` BGR ⇒ dựng
ảnh dự đoán `0.65·raw + 0.35·tint`, đếm pixel có sai số ≤12. Ghép bước CSV ↔ frame video theo tỉ lệ
`1096/350 = 3,13`.

## 📤 Output / Kết quả

**Phiên:** `git_rev bdeaf15`, `image_size 192`, re-ID **TẮT**, `min_obj_score_draw 0`,
`mask_threshold −1,0`, `cong_mat` bật, `tu_do 17`, `loadavg 1,97`.
350 bước · 1096 frame · 36,5 s · `latency mean 95,9 ms` · `p95 105,4 ms` · 10,4 FPS hiển thị.
Cả 3 video (`_web`, HUD, `_raw`) **đọc được**, đúng 640×480 @30 fps, `record_raw_path` có giá trị.

### (a) Mask có bị tô khi `nghi`? — **KHÔNG đo được trên bản ghi live**; CODE thì không tô

> ⚠️ **ĐÍNH CHÍNH 10-12 (cuối ngày).** Bảng dưới là kết quả của ánh xạ **tỉ lệ** `frame = k·N/M`.
> Kiểm chéo bằng **DTW** và bằng **phân loại nét ô trên HUD** cho kết quả **ngược lại** (16 bị tô /
> 12 "nghi vấn"). Nguyên nhân: video ghi theo **nhịp thực**, số frame/bước dao động **2,5–11,3** và
> không đều trong một phiên ⇒ **không có ánh xạ nào đáng tin**. Con số "16 bước, 0 px tô" **KHÔNG được trích**
> làm bằng chứng; đừng dùng nó để nói cổng đúng hay sai.
>
> **Đo được chắc chắn:** tại `200646`, đúng `buoc 271` (nghi, `mask_area` 20 934 px) mask **tắt hẳn**
> rồi bật lại (`[7666, 7260, 7259, 7262, 0, 0, …]`) ⇒ **cổng CÓ chặn tại điểm chuyển**. Nhưng 9 bước
> nghi của phiên đó chỉ có 5 đoạn tắt ngắn ⇒ **một phần vẫn lọt**, chưa đủ kết luận.
>
> **`mask_area` ≠ pixel được vẽ** (AGENTS §6): đó là mask **model trả về**. Muốn biết pixel phải chấm
> trên cặp `_raw` + HUD; muốn chấm **theo bước** thì cần cột `ts_ms` trong CSV (nợ, xem Next steps).

Bảng dưới là số của ánh xạ tỉ lệ — **giữ để truy vết, KHÔNG dùng làm kết luận**:

| Nhóm | Số bước | Kết quả (ánh xạ tỉ lệ) |
|---|---|---|
| Bước `nghi = 1` **có** `mask_area > 0` | 16 | ánh xạ tỉ lệ cho 0 px — **phép đo không đủ phân giải** |
| Đối chứng: bước thường có `mask_area > 15 000` | 108 | 100/108 có tô thật |

### (b) Chất lượng bám — 2 đoạn, chỉ 1 đoạn dùng được

| Đoạn | Bước | Nội dung | Đánh giá |
|---|---|---|---|
| 0 | 146 | bbox tôi đưa trên **cánh tay** | **SAI VẬT ngay từ đầu** — 58 % mask rỗng, `score` med −0,42. Không dùng để đánh giá |
| 1 | 204 | ai đó bấm `r` chọn lại quanh **remote** | **BÁM ĐÚNG** — `fill` = mask/diện tích ô: med **0,83** (p05 0,71 · p95 0,90); 0 lần `nghi`, 0 lần `bam_mat` |

Ảnh kiểm: `docs/media/demoip-1210/bam-dung-remote.jpg`, `.../trinh-tu-buoc-196-260.jpg`.

### (c) Mất dấu 60 bước cuối = **ô trôi ra mép khung**, HUD báo đúng

Ô co dần qua 9 bước (`39×271 → 36×271 → … → 14×213` px) rồi `score` sập **+2,82 → −0,42** và mask = 0
suốt 60 bước còn lại. **28/204** bước của đoạn 1 có ô chạm mép khung.
Ảnh `docs/media/demoip-1210/mat-dau-khi-vat-con-trong-khung.jpg`: remote **vẫn thấy** ở góc dưới trái
nhưng ô đã trôi khỏi nó ⇒ "MẤT DẤU" là **trung thực**, `--min-obj-score-draw 0` vứt mask đúng thiết kế.
Đây đúng là ca "vật còn trong khung mà hệ không bám lại" — **chưa có cơ chế tự tìm lại** khi re-ID tắt.

### (d) Số tổng
`mask_area = 0`: **156/350 = 45 %**; `score ≤ 0`: đúng 156 bước (khớp 1:1); `lost_ratio` 0,446;
`chua_xac_minh_n` 15.

## 🐞 Vấn đề gặp phải & cách xử lý
- **`./run demoip ghi` chết** — đã sửa + thêm test ĐỎ→XANH (mục 1).
- Camera lúc đầu chỉ có đầu/trần, **không có vật** ⇒ tôi đưa `--bbox` trên cánh tay để chạy được; đoạn 0
  vì thế **không dùng được để đánh giá**. Muốn có số chất lượng phải do **người** chọn ô quanh vật.
- **Không tự bấm `q` được** (không có bàn phím trên cửa sổ) ⇒ dùng `--max-frames 350` để nó tự dừng và
  vẫn đóng file sạch (`_web.mp4` sinh ra đủ ⇒ moov box đã ghi).
- Video HUD 1096 frame cho 350 bước (3,13 frame/bước) — **không** phải 30 FPS thật: `effective_fps` 10,4.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] Quay lại **một lần nữa do người dùng tự kéo ô** quanh vật, diễn kịch bản **có chủ đích** (vật ra/vào
      khung, đi nhanh, bị che) — đoạn 0 của phiên này là ô sai nên bỏ.
- [ ] Ticket riêng: "ô trôi ra mép khung ⇒ mất dấu vĩnh viễn khi re-ID tắt" (đo được 28/204 bước chạm mép,
      60 bước mất dấu cuối phiên). Đây là ca *vật còn trong khung* ⇒ đáng có cơ chế re-anchor **có xác minh**.
- [ ] Mở PR cho 2 nhánh: `fix/nghi-khong-to-mask` (test mask) và bản sửa `run` + test `ghi`.
- [ ] Ticket: **cột `ts_ms` (monotonic) trong CSV per-step** — thiếu nó thì mọi phép chấm pixel theo bước
      đều phải ĐOÁN ánh xạ (đo được: ba phương pháp cho ba kết quả 0 / 16 / 12). Có `ts_ms` thì ánh xạ
      thành 1:1 và câu "mask có tô khi nghi" tự trả lời.

## 📚 Tài liệu tham khảo
- `AGENTS.md` §6 (`mask_area` ≠ pixel; "mất dấu" ≠ "vật đã rời khung"), §9.1.
- `docs/task/10-12-2026-kiem-chung-mask-ve-khi-nghi-va-dem-cu-nhay.md` — phần CSV + test mask (việc trước).
- `.scratch/demoip-1210/issues/01` và `/02`.
- Ảnh: `docs/media/demoip-1210/`.
