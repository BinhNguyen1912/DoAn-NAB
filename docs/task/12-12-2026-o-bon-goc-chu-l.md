# Ngày 12-12-2026 — Ô bám đổi sang 4 GÓC chữ L (bỏ viền kín "dày quá")

## 🎯 Mục tiêu
Người dùng, sau khi tự chạy `./run demoip`, yêu cầu nguyên văn:

> *"đường box xanh dày quá, làm 4 góc kiểu 2 cạnh chụm vào nhau"*

Đổi kiểu ô của **cả hai đường** (CLI `./run demoip` + web/worker) từ viền kín 2 lớp sang 4 góc chữ L,
chọn tham số bằng số đo chứ không bằng cảm tính, và **không** để lại thứ gì "nói dối" trên ảnh
(chấm nhịp bám chạy trên chu vi, ô chạm mép, ô nhỏ).

## 📥 Input
- HUD hiện tại: `ve_o_vien_tron` (viền kín 2 lớp: lớp tối 5 px + lớp màu 3 px).
- Frame sạch để đo: `.scratch/bs_raw.jpg` (640×480, không HUD/không mask) — ô thử `10,215,385,472`.
- Clip có GT để chạy thật: `data/clip_be2.mp4`, ô `197,136,134,254`.
- Yêu cầu mới 11-12 tối: chỉ còn **box + mask** (đã bỏ thanh thông số + chip tên) ⇒ ô là thứ duy nhất
  phải "đứng vững" một mình.

## 🔨 Công việc đã thực hiện

### 1. Chọn kiểu ô bằng SỐ (5 ứng viên, đo trên frame sạch)

| kiểu | tương phản **GÓC** | px mực |
|---|---|---|
| viền kín 2 lớp (đang ship) | 25,3 | 10 240 |
| 4 góc 2 px | 23,1 | 1 065 |
| 4 góc 2 px + đệm | 19,8 | 1 309 |
| **4 góc 3 px + đệm cùng tông** | **44,8** | **2 023** ← chọn |
| 4 góc 3 px + đệm tối | 45,5 | 2 023 |

Hai điều đọc được từ bảng:
- **2 px trần không đủ**: còn *thấp hơn* viền kín ⇒ "làm mảnh đi" thôi thì khó đọc hơn.
- **Đệm (backdrop) mới là thứ tăng tương phản**, không phải bề dày nét: 3 px + đệm cho **44,8** — gần
  gấp đôi viền kín — trong khi mực chỉ **2 023 px (giảm 5×)**. Đó chính là "nhẹ mắt mà vẫn rõ".
- Đệm **tối (đen)** bị người dùng từ chối: *"không thích border đen"* ⇒ đệm dùng
  `mau_dam(mau, 0.55)` = **cùng tông đậm hơn**, không đưa màu lạ vào khung.

Lần đo đầu tiên của tôi **sai chỗ**: dựng mặt nạ cả chu vi để chấm tương phản, trong khi ảnh chỉ vẽ 4
góc ⇒ ra 5,7 (vô nghĩa). Sửa: chấm trên đúng **4 đoạn góc** + vành nền 4–9 px phía ngoài.

### 2. `hud_style.ve_o_bon_goc()` + hai hàm dùng chung
- `ve_o_bon_goc(img, ...)`: 4 góc chữ L, nét `_DO_DAY_NET` (3) + đệm `mau_dam(mau)` dày hơn 2 px.
- `dai_goc_hop_le()`: `d = clamp(6, 30, 0,4 × cạnh ngắn)`; **trả 0 khi cạnh ngắn < 14 px**.
- `hop_o_thuc()`: cắt theo khung + **thụt mép** — dùng chung cho ô và chấm nhịp.
- `mau_dam(mau, 0.55)`.

### 3. Nối vào cả 2 đường
- `src/visualizer.py` (CLI): nhánh "bám bình thường" → `ve_o_bon_goc`.
- `src/live_tracking.py` (web/worker): cùng đổi ⇒ hai đường demo nhìn như một hệ.

### 4. Ba lỗi phát sinh — đều bắt bằng ẢNH, đều đã sửa + khoá test
1. **Chấm "nhịp bám" bay lơ lửng.** Chấm vẫn đi theo **chu vi đầy đủ** trong khi chu vi giờ chỉ có
   nét ở 4 góc ⇒ **3/8 pha (0,25 / 0,50 / 0,75)** chấm nằm giữa khoảng trống, không dính nét nào.
   Sửa: `ve_nhip_bam(..., bon_goc=True)` — chấm chạy trong 4 đoạn góc, nhảy qua khoảng trống. Đo lại:
   **0/40 pha ngoài nét** (trước: 15/40 pha có điểm ngoài nét).
2. **Ô ≤ 13 px: 4 góc chồng nhau** thành viền kín nham nháp (`max(6, …)` cho `2×6 = 12 ≥ cạnh ngắn`;
   đo: ô 4×4 / 6×6 / 10×10 đều "ĐẦY", từ 16×16 mới có khe). Sửa: `d = 0` dưới ngưỡng ⇒ **rơi về
   `ve_o_vien_tron`** (vẽ một lần, không vẽ chồng 2 lớp).
3. **Ô chạm mép: nét thụt 12 px nhưng chấm nhịp không thụt** ⇒ lệch đúng ở ca thường gặp nhất (vật đi
   ra rìa khung). Đo bằng đối chứng dương (dùng lại công thức chấm cũ): **24/24 pha ngoài nét** trên ô
   `x1 = 0`; sau khi cho cả hai dùng `hop_o_thuc`: **0/24**. Cũng vì thế mà bỏ `if d <= 0` thừa:
   hai guard (`d <= 0` và `tong <= 0`) **che lẫn nhau** nên đột biến bỏ một cái vẫn xanh (diễn tập
   Đ12/Đ13 đều xanh) — nay chỉ còn **một** guard.

## 📤 Output / Kết quả

**Chạy thật** (không chỉ ảnh dựng):
- `tools/run_live.py --source data/clip_be2.mp4 --bbox 197,136,134,254 --image-size 192 --no-reid
  --max-frames 60 --record .scratch/goc_final.mp4` → `mean=114 ms, p95=142 ms, 8,76 FPS`
  (`loadavg` thấp, máy rảnh). Ảnh soi: `.scratch/goc_final_pair.jpg`, `.scratch/goc_that_strip.jpg`.
- `scripts/measure_hud_jitter.py .scratch/goc_final_web.mp4`: **ô XANH 100 % frame** (dò được ô 4 góc),
  bước nhảy tâm med **5,91 px** / p95 **25,04** — không hồi quy so với ô viền kín.

**Chi phí (đo, không suy):**

| phép đo | 4 góc | viền kín | kết luận |
|---|---|---|---|
| micro-benchmark `ve_o_*` (ô 156×275) | **0,078 ms** | 0,270 ms | **rẻ hơn 3,4×** |
| `Visualizer.render()` đầy đủ, chèn kẽ 6 vòng | 4,442 ± **1,805** ms | 3,760 ± **0,994** ms | chênh 0,682 < ±1,805 ⇒ **KHÔNG phân biệt được** |

⇒ Nói đúng: **lượng mực giảm 5×** và **tương phản góc tăng 1,8×**; còn *thời gian render thì không
chứng minh được là nhanh hơn* (nhiễu máy ±1,8 ms lấn át chênh 0,68 ms). Đừng trích "nhanh hơn" cho
`render()`.

**Gate:** `./run lint` sạch · `./run test` **2856 passed**, 7 deselected (464 s).
**Diễn tập ĐỎ:** 6/6 đột biến làm test đỏ (bỏ nhánh 4 góc của chấm / bỏ ngưỡng ô nhỏ / bỏ fallback
viền kín / chấm không thụt mép / bỏ lớp đệm / bỏ guard `d <= 0`) — checksum khôi phục trùng.

**File thay đổi:**
- `src/hud_style.py` — thêm `ve_o_bon_goc`, `dai_goc_hop_le`, `hop_o_thuc`, `mau_dam`; `ve_nhip_bam`
  thêm `bon_goc` và dùng `hop_o_thuc`.
- `src/visualizer.py` — nhánh bám bình thường dùng 4 góc.
- `src/live_tracking.py` — đường web dùng cùng kiểu.
- `tests/test_hud_style.py` — `TestOBonGoc` + 4 test chấm nhịp (tổng **+8 test**).

## 🐞 Vấn đề gặp phải & cách xử lý
1. **Đo tương phản sai chỗ** (cả chu vi thay vì 4 góc) ⇒ số 5,7 vô nghĩa. Bài học: phép đo phải chạy
   trên đúng hình **được vẽ**.
2. **Đo hiệu năng 2 lần ra 2 kết luận ngược nhau** (−4 % rồi +18 %) ⇒ chạy **chèn kẽ** và so với
   `±` của chính phiên: kết luận là **không phân biệt được**. n=1 ở đây lừa người đọc.
3. **Test xanh giả 2 lần**: (a) test chấm nhịp đầu tiên dùng ô cạnh ngắn 159 px nên `d` bị chặn trên
   đúng bằng `_DAI_GOC` ⇒ đột biến "hard-code 30" vẫn xanh; sửa bằng ô **nhỏ** để `d` bị chặn thật.
   (b) hai guard che lẫn nhau ⇒ cả hai đột biến đều xanh; sửa bằng cách gộp còn một guard.
4. **`0/24` chưa chắc là "đúng"**: ở ô ≤ 13 px phép giãn 3 px gom hết ⇒ phép đo không còn tác dụng.
   Đã kiểm bằng đối chứng dương (công thức cũ cho 24/24), và quyết định **không vẽ chấm** ở cỡ đó
   (chấm ~9 px đường kính ≈ cả ô) thay vì vẽ chồng.

## 📌 Việc cần làm tiếp (Next steps)
- [ ] **Chưa đo lại FPS hiển thị của phiên web thật** trước/sau (cần ≥3 lần + `±`).
- [ ] Ô nét đứt (`ve_o_net_dut_tron`, "nghi đổi đối tượng" / "chưa xác minh") vẫn là **viền kín** ⇒
      trên màn hình, ô đỏ đứt trông **nặng hơn** ô xanh 4 góc. Cân nhắc đổi cùng kiểu (cần quyết của
      người dùng: nét đứt ở 4 góc có thể khó nhận ra là "cảnh báo").
- [ ] `ve_o_vien_tron` giờ chỉ còn dùng cho ô nét đứt + fallback ô nhỏ. Nếu đổi nốt ô nét đứt thì
      hàm này chỉ còn là fallback — cân nhắc gộp.
- [ ] Đo `pct_net_dut` của `measure_hud_jitter.py` trên video mới vẫn là **0** (nó dò màu vàng cũ);
      muốn đo cảnh báo phải đổi sang "mật độ pixel đỏ".

## 📚 Tài liệu tham khảo
- `docs/task/11-12-2026-bo-thanh-va-chip-chi-con-box.md` — đợt bỏ thanh + chip (ô thành thứ duy nhất).
- `docs/task/12-12-2026-cau-hinh-ngay-mai-va-nhip-bam.md` — chấm "nhịp bám" (thứ bị ảnh hưởng bởi đổi này).
- `AGENTS.md` §6: "n < 2 không kết luận", "0/None ≠ đã đo", "diễn tập đột biến phải checksum".

---

## 🔍 Tự kiểm trước khi merge (thay cho review độc lập — CHƯA HOÀN TẤT)

`task` với `agent_type: reviewer` **timeout 2 lần**, `general` (prompt "chỉ đọc") **timeout lần 3** —
lỗi backend (`SDK subagent timed out`), không phải lỗi code. Theo AGENTS §9.1/§9.3 bước review
**chưa đạt**, nhưng đã tự kiểm từng câu hỏi bằng máy:

| câu hỏi (nội dung review) | cách kiểm | kết quả |
|---|---|---|
| Ca biên nào làm `ve_o_bon_goc` NÉM? (âm, `x2<x1`, 1 px, > khung, `dai`=0/âm, ảnh 1 kênh) | chạy thật 6 ca | **0 ném**; không ca nào vẽ ra ngoài khung |
| `hop_o_thuc` có trả hộp ĐẢO? | 3 000 ca ngẫu nhiên | **0/3000** |
| Fallback `ve_o_bon_goc → ve_o_vien_tron` có đệ quy vô hạn? | `inspect.getsource` | **không** (chiều gọi một phía) |
| `pha` âm / > 1 / rất lớn có nhảy góc sai? | so vị trí chấm `pha` vs `pha-1` vs `pha+3` | **4/4 ca trùng vị trí (≤ 6 px)** ⇒ tuần hoàn đúng |
| Ngưỡng ô nhỏ 14 có thật sự chừa khe? | tính `2d` vs `ngan` cho 13…30 | `ngan ≥ 14` ⇒ `d ≥ 6`, `2d = 12 < 14` ⇒ **luôn còn khe ≥ 2 px** |
| `pha = NaN/inf` có ném? | chạy + so bản `HEAD` | **ném**, nhưng **bản HEAD (trước thay đổi) cũng ném y hệt** ⇒ **không phải hồi quy của lần này** |
| `web/src` có phụ thuộc hình dạng ô? | `grep` | không — ô vàng trong `SelectionCanvas.tsx` là **ô chọn của người dùng**, khác thứ |
| `measure_hud_jitter` còn dò được ô 4 góc? | chạy thật trên video mới | **ô XANH 100 % frame**, `n=53` |

**Còn nợ:** review độc lập thật (một agent khác đọc lại diff) **chưa chạy được**. Trước khi mở PR
cần chạy lại `task agent_type=reviewer`; nếu vẫn timeout thì nhờ người review trực tiếp file
`git diff --cached src/hud_style.py`.

---

## ✅ Bổ sung (sau review độc lập vòng 1 — `7d144f7`)

Reviewer trả về **3 P2 + 6 P3**. Đã sửa hết phần thật sự sai; một P3 của reviewer **sai**, ghi lại
lý do bên dưới.

### P2 đã sửa (cả 3)

| # | Vấn đề | Sửa |
|---|---|---|
| P2-1 | `pha = NaN/inf` ⇒ `int(nan // d)` **ném** `ValueError`, phá hợp đồng "primitive không được ném" của module. Nặng hơn: `visualizer._pha_nhip` cộng dồn nên MỘT lần `elapsed = inf` làm pha thành NaN **VĨNH VIỄN** (`nan % 1` vẫn nan) ⇒ mọi frame sau ném, phiên chết giữa demo. `elapsed > 0` chặn NaN nhưng **không** chặn `inf` | Guard **hai tầng**: `visualizer` `if elapsed > 0 and math.isfinite(elapsed)`; `ve_nhip_bam` `if not math.isfinite(pha): pha = 0.0`. Test: `TestPhaNhipKhongHuuHan` + `test_pha_khong_huu_han_KHONG_nem` |
| P2-2 | `test_cham_khop_o_vien_kin` chỉ kiểm HÀNG ⇒ đột biến "luôn dùng công thức 4 góc" **XANH** | Đổi sang kiểm ngữ nghĩa: có pha nào đặt chấm ở **giữa cạnh trên** không (viền kín: CÓ; 4 góc: KHÔNG). Đối chứng cả hai chiều |
| P2-3 | `test_GIUA_CANH_khong_co_net` assert `net[my-6:my+7, mx-6:mx+7]` = một **hình vuông ở TÂM** (cả hai kiểu đều trống ⇒ vô nghĩa); cạnh TRÁI/PHẢI **không** được kiểm ⇒ đột biến "vẽ kín 2 cạnh dọc" XANH | Dải **ngang** `net[my-6:my+7, 40:360]` kiểm trái/phải; giữ dải dọc cho trên/dưới |

### P3 đã sửa
- `test_cham_di_theo_pha` pass **vacuously** (`if not khac.any(): continue`) ⇒ thêm `kiem` và
  `assert kiem >= 36`.
- `dai <= 0` bị nuốt (`max(6, min(0, …)) = 6`) ⇒ thêm `if int(dai) <= 0: return 0` (khớp hợp đồng
  `ve_o_net_dut_tron`). Test `test_dai_am_or_0_thi_khong_ve_goc_nao`.
- Thiếu test "nét 4 góc không bị cắt ở mép" ⇒ thêm `test_net_4_goc_KHONG_bi_cat_o_mep_khung`
  (kiểm cột/hàng min ≥ 1 và ≤ `w-2`).
- Comment `visualizer.py:438` ghi "giữ `ve_o_vien_tron` cho ô nét đứt / **đường web**" — **sai**:
  đường web (`live_tracking:2366`) đã dùng `ve_o_bon_goc`. Đã sửa.
- Docstring `ve_o_bon_goc` nay ghi rõ **đánh đổi** của nhánh fallback: `ve_o_vien_tron` vẽ lớp gờ
  **ĐEN** (`MAU_VIEN_NGOAI`), đúng thứ người dùng nói "không thích border đen" — ca chạm được là vật
  rất nhỏ (bút bi ~4×18 px ở `image_size 192`).

### Một P3 của reviewer **SAI** — không sửa code
Reviewer nói trần thụt **12 px không đạt được** vì `thua ≤ can = _DO_DAY_NEN + 1 = 6`. Đo lại:
`x1 = 0` → **6 px**, `x1 = -5` → **11 px**, `x1 = -50` → **12 px**. Câu "`thua ≤ 6`" chỉ đúng khi
toạ độ **đã được clamp**; toạ độ **âm** (nguồn live có thật: VOS co giãn theo mask) đạt trần 12.
Nên code giữ nguyên, chỉ sửa câu docstring cho chính xác ("tới 12 px khi toạ độ âm, 6 px khi đã
trong khung").

### Diễn tập ĐỎ vòng 2 — 6/6
| đột biến | kết quả |
|---|---|
| bỏ guard `pha` ở `hud_style` | **ĐỎ** |
| bỏ guard `isfinite(elapsed)` ở `visualizer` | **ĐỎ** |
| bỏ nhánh `dai <= 0` | **ĐỎ** |
| vẽ kín 2 cạnh dọc (P2-3) | **ĐỎ** |
| luôn dùng công thức 4 góc (P2-2) | **ĐỎ** |
| chấm không vẽ gì (test vacuum) | **ĐỎ** |

Checksum khôi phục trùng (`hs=ab764c9a…`, `vz=e77a5a46…`).

**Gate:** `./run lint` sạch · `./run test` **2860 passed**, 7 deselected (395 s) ·
chạy thật `clip_be2` 40 frame: mean **106 ms**, p95 **114 ms**, 9,41 FPS.

---

## ✅ Bổ sung vòng 3 — audit thứ 3 bắt 2 lỗi mà 2 vòng trước bỏ lọt

Audit độc lập (`general`, prompt chỉ đọc) tìm ra **2 lỗi thật**, cả hai đều **đo được trên ảnh**:

### Lỗi 1 — "khe" giữa 4 góc chỉ là số học, trên ảnh RÁP KÍN từ 14 → ~37 px
Tôi (và reviewer vòng 1) đều lý luận `2d = 12 < 14` ⇒ có khe. **Sai**, vì quên **LINE_AA loe nét**:

```
cv2.line((50,50) -> (80,50), thickness=5, LINE_AA)  ⇒  cột có mực 47..84   (loe 3,5 px MỖI MÚT)
```

Nên `khe_thật = cạnh − 2d − 7`, và đo trên ảnh: ô 20/25/30/31 px → khe **0 px** (viền kín nham
nháp, đúng thứ người dùng vừa kêu); khe chỉ hiện từ ô **~37 px**.

**Sửa:** co `d` để chừa khe thật thay vì loại ô —
`khe_mt = max(4, 15 % cạnh)`, `d ≤ (cạnh − khe_mt − 2×_LOE_AA) / 2`, dưới 6 px thì rơi về viền kín.
Kết quả đo lại: ô **25 px** đã có khe **5 px (21 %)**, ô 300 px có 232 px (78 %).

Vì sao **co `d`** chứ không loại ô: bút bi của bạn ở 640×480 là ~15×60 px — loại thì nó quay về
giao diện "dày" mà bạn vừa kêu.

### Lỗi 2 — ô nhỏ CHẠM MÉP vẽ ra **0 pixel**
`_inset_khi_cham_mep` trả **6** cho ô 10×10 ở góc `(0,0)` ⇒ thụt 6 mỗi bên ⇒ hộp **âm** ⇒
`_hop_le` trả `None` ⇒ **không vẽ gì**. Nghĩa là mất dấu hiệu "đang bám" **đúng lúc vật đi vào góc
khung** — ca mà đề cương quan tâm nhất ("vật rời khung rồi vào lại").

Kiểm lại: **không phải hồi quy** của đợt này (bản `HEAD~2` = trước mọi thay đổi cũng ra 0 px, ở cả
`ve_o_vien_tron`), nhưng vô lý nên sửa: chặn thụt ở **1/4 cạnh ngắn**.

Đo sau sửa: `(0,0,5,5)` → **46 px**, `(0,0,10,10)` → **88 px**, `(318,238,320,240)` → **28 px** —
không còn ca nào 0 px.

### Điều tôi KHÔNG sửa (đo lại thấy audit nói quá)
Audit nói mực chấm nhịp "tràn ra ngoài nét 2 px". Đo: **0 %** pixel chấm nằm ngoài nét với dung sai
2 px; chấm là đĩa bán kính 4 trong khi nửa bề dày nét là 2,5 px ⇒ nó **phủ lên** nét, đúng ý đồ
(chấm phải nổi hơn nét, không chìm vào). Không sửa.

### Một guard thừa đã gỡ
Tôi thêm clamp `thut ≤ 1/4` ở **cả** `_inset_khi_cham_mep` **và** `ve_o_bon_goc` ⇒ đột biến bỏ một
trong hai vẫn XANH. Gỡ bản trong `ve_o_bon_goc`, chỉ giữ một nguồn sự thật. Đúng bẫy `d<=0` /
`tong<=0` của vòng trước.

### Diễn tập ĐỎ vòng 3 — 3/3
| đột biến | kết quả |
|---|---|
| bỏ trừ độ loe AA (tái lập ngưỡng 14) | **ĐỎ** |
| bỏ trừ `_LOE_AA` (chỉ còn 15 %) | **ĐỎ** |
| bỏ chặn inset 1/4 (ô nhỏ → 0 px) | **ĐỎ** |

Checksum khôi phục trùng (`e276f72c…`).

**Test khoá BẤT BIẾN, không khoá con số**: ngưỡng đã sai 2 lần (14 → 24), nên test nay khẳng định
"hễ có vẽ góc thì trên **ảnh** phải có khe ≥ 4 px giữa 2 góc trên cùng một cạnh" cho 9 cỡ ô.

**Gate:** `./run lint` sạch · `./run test` **2860 passed**, 7 deselected (387 s) ·
chạy thật `clip_be2` 40 frame: mean **101 ms**, p95 **111 ms**, 9,89 FPS.
