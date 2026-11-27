# Ngày 27-11-2026 — Tải máy có làm mask SAI hơn không? (A/B đo thật) + ngưỡng cho buổi demo

## 🎯 Mục tiêu

Trả lời bằng số, không bằng cảm giác: **tắt bớt ứng dụng (giảm tải CPU) thì hệ có nhận diện ĐÚNG hơn
không?** — và từ đó chốt **ngưỡng tải** cho buổi demo.

Giả thuyết đặt TRƯỚC khi đo (điều kiện đăng ký trước, để không tự lừa mình sau khi thấy số):
- H1: tải máy **không** đổi mask trên cùng một frame ⇒ `|ΔmIoU| ≤ 0,02` giữa máy rảnh và máy tải.
- H2: tải máy chỉ đổi **thời gian**: `vos_ms`, `mask_age_p95`, nhịp VOS.

## 📥 Input

- `data/binh1.mp4` (333 frame), ô prompt `300,275,150,410` (ô chai, chốt trong
  `docs/demo-clip-va-o-chon.md`).
- GT: `docs/gt/b1` — 12 frame gán tay (0,30,60,91,121,151,181,211,241,272,302,332), trong đó **5
  frame GT rỗng** (vật đã cất đi) ⇒ chỉ chấm được **7 frame**.
- `tools/live_worker.py` headless, `--image-size 192`, `--vos-every 1` (bắt buộc để `--dump-mask-frames`
  khớp số frame), `--stop-after-frames 333`.
- Chấm mIoU: `scripts/score_miou.py score`.

## 🔨 Công việc đã thực hiện

1. **Lần A — máy rảnh:** worker chạy, dump 12 mask ra `/tmp/ab_idle/masks`; `loadavg` ghi trước khi chạy
   **0,00** (sau khi chạy 1,84 — chính worker tạo tải).
2. **Lần B — máy tải:** bật **8 × `yes > /dev/null`** (8 lõi) + chờ 45 s cho `loadavg` 1 phút leo, rồi
   chạy đúng lệnh của lần A, dump ra `/tmp/ab_tai/masks`. `loadavg` lúc chạy **4,80 → 12,04**.
3. Chấm mIoU hai bộ mask với cùng GT ⇒ `data/ab_tai_ranh_metrics.json`,
   `data/ab_tai_nang_metrics.json`.

## 📤 Output / Kết quả

| Đại lượng | A — máy rảnh | B — máy tải (8 lõi bận) | Tỉ lệ |
|---|---|---|---|
| `vos_ms` | **94,7 ms** | **536,5 ms** | **5,7× chậm** |
| nhịp VOS = nhịp phát | 8,3 FPS | **1,7 FPS** | 4,9× |
| `mask_age_p95` | 148,5 ms | **2 091 ms** | 14× |
| **mIoU** (7 frame chấm được) | **0,7786** | **0,7786** | **Δ = 0** |
| mask NGOÀI GT (trung bình / tệ nhất) | 0,59 % / 1,94 % | 0,59 % / 1,94 % | y hệt |
| phủ thiếu (`phu_thieu_mean`) | 0,2174 | 0,2174 | y hệt |
| frame GT rỗng mà VẪN có mask (bịa) | 0/5 | 0/5 | y hệt |
| `empty_runs` (số lần mask rỗng) | 113 | 113 | y hệt |

⇒ **H1 đúng (ΔmIoU = 0, sai số bằng 0 trên 4 chữ số)**, **H2 đúng** (chậm 5,7×, tuổi mask 14×).

**Ngưỡng chốt cho buổi demo** (đo TRƯỚC khi bắt đầu phiên, vì trong phiên thì chính worker tạo tải):

| # | Ngưỡng | Căn cứ |
|---|---|---|
| 1 | `loadavg_1m` ≤ **1,5** trước khi bắt đầu | máy rảnh 0,00–0,70; lúc chạy bình thường 1,84 |
| 2 | `live_workers_khac = 0` | worker cũ làm chênh nhịp |
| 3 | `vos_ms` ≤ **150** (p95 ≤ 200) @ `image_size 192` | A = 94,7; phiên thật 25-11 = 137/188 |
| 4 | HUD ≥ **18 FPS**, mask ≥ **6 lần/s** | phiên `demoip_1127-180352`: 22,7 / 9,3 |
| 5 | Không có app khác giữ webcam | relay báo `{"w":0,"h":0}` khi app khác giữ camera |

## 🐞 Vấn đề gặp phải & cách xử lý

1. **`loadavg` đo trong lúc chạy là vô nghĩa:** chính worker đẩy 1 phút lên 1,84 khi chạy bình thường.
   Vì vậy ngưỡng số 1 phải đo **trước** khi bấm chạy, còn chỉ số vận hành thật là `vos_ms`.
2. **Giới hạn của phép đo này (phải nói kèm):** nguồn là **FILE** ⇒ hai lần chạy thấy **đúng cùng chuỗi
   frame**, nên kết luận chỉ là *"mask của cùng một frame không phụ thuộc tải"*. Trên **camera thật**,
   nhịp VOS 1,7 thay vì 8,3 nghĩa là vật dịch nhiều hơn giữa hai bước — đó là đường mà tải **có thể**
   làm bám kém đi. Muốn biết phải đo lại trên nguồn relay (cần GT cho camera thật, hiện chưa có).
3. **`scripts/measure_live_relay.py --help` NÉM LỖI** (`ValueError: badly formed help string`): chuỗi help
   có `~36%` mà argparse dùng `%` để format. Không ảnh hưởng buổi demo (script chạy bình thường khi không
   có `--help`), nhưng là lỗi thật — đáng một ticket P3.
4. **`git_dirty_code = true`** trong cả hai artifact ⇒ theo AGENTS §6 số này **chưa tái lập được** (cây bẩn
   vì `.scratch/*` và các sửa chưa commit). Kết luận định tính (Δ = 0) vẫn vững vì hai lần chạy cùng một
   cây, cùng rev `2c2b590`; nhưng phải commit rồi chạy lại nếu muốn trích vào báo cáo.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Commit các sửa của ngày (bỏ chữ NGHI, web kéo-xong-là-bám) + dọn `.scratch/` rồi **chạy lại A/B** để
      có artifact `git_dirty_code = false`.
- [ ] Đo A/B tải trên **nguồn relay thật** (cần GT camera thật; nếu không có thì chỉ báo latency, **không**
      được nói "bám kém hơn").
- [ ] Ticket P3: sửa `%` trong help của `scripts/measure_live_relay.py`.

## 📚 Tài liệu tham khảo

- `docs/thuoc-do-bam-dung.md` — vì sao mIoU là thước đo duy nhất của "bám đúng".
- `docs/demo-clip-va-o-chon.md` — ô prompt chốt `300,275,150,410` cho `binh1`.
- `docs/task/25-11-2026-do-lai-lam-muot-o-tren-phien-that.md` — cùng code, `loadavg` 5,98 vs 0,70 cho
  321/634 ms vs 137/188 ms (2,3×).
- `data/ab_tai_ranh_metrics.json`, `data/ab_tai_nang_metrics.json` — artifact của phép đo này.
