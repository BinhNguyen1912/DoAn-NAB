# Ngày 03-12-2026 — Verifier: hai "cách chia" thật ra là CÙNG một partition

## 🎯 Mục tiêu

Chốt ticket `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md` (tạo cùng ngày): vì sao
`data/verifier_baseline_metrics.json` và `data/verifier_chiaphien_metrics.json` — hai `lenh` trỏ **hai dataset
khác nhau**, chạy cách nhau **5 h** — lại cho `val_auc` trùng khít `[0,789, 0,6987, 0,7912]`. Trước khi đăng ký
con số này vào `docs/so-lieu-bao-cao.md` thì phải biết nó nghĩa là gì.

## 📥 Input

- 6 artifact đã commit: `data/verifier{_metrics, _baseline_metrics, _phien_metrics, _chiaphien_metrics,
  _loao_ngay_metrics, _loao_phien_metrics}.json`
- `scripts/build_verifier_dataset.py:152-171` — `nhom_cua()` + `tach()` (hàm **thuần theo tên nhóm**)
- `data/verifier/manifest.jsonl` (3 230 dòng; `mtime` 26-11 **18:38**)
- `scripts/so_lieu_bao_cao.py` — `REGISTRY` (34 dòng) + `docs/so-lieu-bao-cao.md`

## 🔨 Công việc đã thực hiện

1. **Kiểm đĩa trước khi kiểm logic**: `data/verifier_phien/` (dataset mà `lenh` của artifact `chiaphien` trỏ
   vào) **không còn tồn tại**; `data/verifier/manifest.jsonl` có `mtime` **18:38** — 11 phút trước lượt build
   `chiaphien` (18:49) và **không artifact nào** ghi lại lần build 18:38 đó.
2. Repository: đọc đúng `nhom_cua()`/`tach()` thay vì suy diễn.
   - `nhom_cua(p, "ngay")` → tiền tố ngày trong tên phiên (`demoip_1124-141352` → `1124`).
   - `nhom_cua(p, "phien")` → tên phiên.
   - `tach(nhom, 0.25)` → `sha256(nhom)[:8]/0xFFFFFFFF < 0,25` ⇒ `val`. Tất định, **không** phụ thuộc dữ liệu.
3. Tính lại **cả hai** partition bằng chính hai hàm đó trên 31 phiên trong manifest (không giải mã video):
   - theo **PHIÊN**: val = 6 phiên (`demoip_1124-141352`, `demoip_1124-193026`, `fast_1029-210004`,
     `fast_1029-212632`, `fast_1101-153223`, `fast_1101-154036`) → **631 mẫu / 57 âm / 574 dương**;
   - theo **NGÀY**: val = 2 ngày (`1101`, `1121`) = 4 phiên → **124 mẫu / 0 âm / 124 dương**.
4. So với `so_mau` của hai artifact (`{train 2599, val 631, val_am 57, val_duong 574, val_phien 6}`) ⇒ **trùng
   khít ở cả 4 khoá** với partition-theo-**phiên**.
5. Đọc `git log -S"chia-theo"` của `build_verifier_dataset.py`: cờ `--chia-theo` (mặc định `ngay`) vào ở
   **`eae5def` (26-11 15:44)**, còn `verifier_baseline` chạy ở `fe68b0a` (26-11 **14:00**) — **trước** tính
   năng đó ⇒ mặc định cũ là chia theo **phiên**. (`1301a29`, 18:34, **không** phải commit thêm cờ này — nó chỉ
   sửa `train_verifier.py`; đây là chỗ tôi ghi sai và review vòng 12 bắt.)
6. Đăng ký 3 dòng `REGISTRY` (số + cột CẤM-trích) và sinh lại `docs/so-lieu-bao-cao.md` (34 → 37 **dòng bảng**).

## 📤 Output / Kết quả

**Kết luận: không phải bug, không phải artifact bị chép tay — hai file là CÙNG một partition, đo hai lần.**
`verifier_baseline` (14:03, `fe68b0a`) chạy khi mặc định chia theo **phiên**; `verifier_chiaphien` (18:52,
`1301a29`) truyền cờ tường minh `--chia-theo phien` cho **đúng cái mặc định cũ** ⇒ cùng dữ liệu, cùng
partition, cùng `val_auc` tới 4 chữ số.

**Bằng chứng TRỰC TIẾP (mạnh hơn phép tính lại — review vòng 12 chỉ ra):** artifact
`data/verifier_metrics.json` (build dataset **14:01**, `fe68b0a`) đã ghi
`theo_split = {train 2599, val 631}` và `theo_split_va_nhan = {val/0: 57, val/1: 574}` ⇒ dataset mà
`verifier_baseline` train 2 phút sau **đã** là chia-theo-**phiên**. Không cần suy luận từ tên nhóm.

**Phần nào là MỚI (và phần nào không):** ba con số dưới đây **đã có từ log 26-11**
(`docs/task/26-11-2026-verifier-dataset-va-baseline.md`, bảng "cách chia / AUC / nghĩa", kể cả câu "chỉ
**3/9 ngày** có mẫu âm ⇒ chia ngẫu nhiên theo ngày cho val **0 âm**, AUC = NaN"). Lượt 03-12 này **không**
phát minh lại số; nó thêm hai thứ: (a) **giải thích** vì sao `baseline` và `chiaphien` trùng khít (cờ
`--chia-theo` thêm ở `eae5def`, sau `fe68b0a`), (b) **đăng ký** số vào `REGISTRY` với cột CẤM-trích —
trước đó chúng chỉ nằm trong log.

| cách chia | val | chấm được AUC? |
|---|---|---|
| theo **PHIÊN** (`ti_le_val 0,25`) | 631 mẫu / 57 âm / 574 dương / 6 phiên | **0,7596 ± 0,0528** (3 seed 0,6987–0,7912) |
| theo **NGÀY** (`ti_le_val 0,25`) | **124 mẫu / 0 âm** / 2 ngày | **KHÔNG** — AUC vô nghĩa khi val không có mẫu âm |
| `--loao --nhom-theo ngay` | 3/9 ngày (`1123`, `1124`, `1125`) | **0,5846** (min 0,4198, max 0,7432; ngưỡng 0,5202) |
| `--loao --nhom-theo phien` | 10 phiên | **0,7391** (min 0,4198, max 0,8932) |

⇒ Số dùng cho báo cáo về "ngày/cảnh mới" là **0,5846**, và nó phải nói kèm: chỉ **3/9 ngày** chấm được
(6 ngày bị bỏ vì **0 mẫu âm**), 3 ngày đó **cùng một phòng** ⇒ vẫn là **cận trên**; nó chỉ nhích **6,4 điểm**
trên ngưỡng đặc trưng sẵn có (0,5202); và cả hai số LOAO là **trung bình CỘNG theo nhóm** — trọng số theo
mẫu sẽ là 0,6105 (ngày `1124` chiếm 1 134/2 406 mẫu). Số `0,7596` là **cận trên có lẫn cảnh** (6/6 phiên val
có phiên cùng ngày ở train) — không phải "hệ bám đúng 76 %".

File thay đổi:

- `scripts/so_lieu_bao_cao.py` — thêm 3 dòng `REGISTRY` (verifier: val/theo phiên, LOAO ngày, LOAO phiên).
- `docs/so-lieu-bao-cao.md` — sinh lại (37 dòng bảng).
- `AGENTS.md` — 1 bullet §6 về "AUC verifier phải đọc kèm CÁCH CHIA".
- `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md` — mục "GIẢI QUYẾT" + bằng chứng.
- `.scratch/verifier/ticket-provenance-dataset-verifier.md` — ticket MỚI (xem 🐞).

## 🐞 Vấn đề gặp phải & cách xử lý

- **`data/verifier_phien/manifest.jsonl` không còn** ⇒ không so trực tiếp hai manifest được (bước 1 của ticket
  bất khả thi). Xử lý: so **hai partition tính lại từ tên nhóm** thay vì so hai file — mạnh hơn, vì `tach()`
  là hàm thuần theo tên nên kết quả không phụ thuộc việc dataset còn trên đĩa hay không. **Bước 2 của ticket
  (chạy lại train trên cả hai dataset) đã BỎ**: dataset `chiaphien` bị xoá, nhưng tái lập được đúng vân tay
  (`dau_van_tay(0.15, 0.25, "phien")` = `6aee56341fea22ea`, khớp giá trị trong artifact) ⇒ không có rủi ro
  "số của dataset không còn tồn tại"; rủi ro còn lại nằm ở `baseline` (xem bullet provenance).
- **Cảnh báo "chưa đo" vs "không định nghĩa được"**: val theo ngày có **0 mẫu âm** ⇒ AUC **không định nghĩa
  được**, khác hẳn "chưa chạy". Đã ghi đúng vào cột CẤM-trích, không để người đọc suy thành "chưa ai chấm".
- **Provenance của dataset verifier HỎNG — ticket mới.** `data/verifier/manifest.jsonl` trên đĩa là bản chia
  **NGÀY** (val 124 / 0 âm) và có `mtime` 26-11 **18:38**, nhưng **không artifact nào** ghi lần build đó
  (`grep -l "2026-11-26T18:3" data/*.json` rỗng). Thêm nữa `data/verifier_metrics.json` khai vân tay
  `65fdc00d` trong khi file tại đúng đường dẫn đó nay là `f6a6839a17deb27f` ⇒ **artifact mô tả một dataset
  không còn tồn tại ở chỗ nó ghi**, và `lenh` trần của `verifier_baseline` (mặc định
  `data/verifier/manifest.jsonl`) nay **không tái lập được** (bị `kiem_tra_so` chặn vì val 0 mẫu âm). Còn
  `chiaphien` + hai `loao_*` thì **tái lập được** (vân tay khớp; `loao` bỏ qua cột `split` của manifest).
  Đã ghi `lenh`/vân tay vào ticket `.scratch/verifier/ticket-provenance-dataset-verifier.md`.
- **`so_lan_chay = 30` KHÔNG phải "lệch 1"** (review vòng 12 bắt; bản đầu tôi ghi "chưa truy nguyên"):
  `train_verifier.py:320` ghi `len(aucs)` ⇒ **30 = 10 nhóm × 3 seed** (và LOAO ngày: 3 ngày × 3 = **9**, đúng
  số trong artifact). Log 26-11 dòng 70 đã ghi sẵn "10 phiên, **30 lần chạy**" — tôi đi "truy nguyên" lại
  thứ repo đã trả lời.
- Ticket ban đầu **đoán sai hướng** ("bug ở `tach()` hoặc artifact bị chép tay"). Bài học: đọc `git log` của
  file sinh dataset **trước** khi nghi ngờ logic chia — tính năng đổi mặc định sau đó giải thích được toàn bộ
  hiện tượng mà không cần chạy lại train.
- **Tôi mở ticket mà chưa đọc log gốc của bộ verifier**: `docs/task/26-11-2026-verifier-dataset-va-baseline.md`
  đã ghi rõ "chỉ 3/9 ngày có mẫu âm ⇒ chia theo ngày cho val 0 âm, AUC = NaN" và đã có bảng 3 tầng số. Việc
  cần làm ngay từ đầu là **giải thích chỗ trùng** + **đăng ký số**, không phải điều tra lại dữ liệu. Quy tắc
  rút ra: khi một con số "đáng ngờ" nằm trong `data/`, tìm log ngày sinh artifact **trước** khi mở ticket.

- **Tôi suy commit từ `do_luc` của một artifact, không từ `git log -S`**: ghi "`--chia-theo` thêm ở
  `1301a29`" trong khi commit thật là **`eae5def` (15:44)** — `1301a29` (18:34) chỉ sửa `train_verifier.py`,
  còn "18:49" là `do_luc` của lượt build `verifier_phien`. Sai này đã đi vào **4 chỗ** (AGENTS, cột cảnh báo
  REGISTRY, log, ticket) và chỉ review độc lập mới bắt. Quy tắc: nói "tính năng X được thêm ở commit Y" thì
  phải chạy `git log -S"X" -- <file>`, không suy từ mốc thời gian của artifact.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Ticket `.scratch/verifier/ticket-provenance-dataset-verifier.md`: sinh lại artifact build dataset (để
      "124 mẫu / 0 âm" thành số có placeholder khoá được), và ghi `lenh` đầy đủ (`--manifest`/`--goc`) + vân
      tay dataset vào **mọi** artifact verifier.
- [ ] Muốn một số "cảnh mới" **thật** thì phải có thêm ngày quay có **mẫu âm** (hiện chỉ 3/9 ngày đủ âm) —
      hoặc hạ `min_am_nhom` và báo rõ là đánh đổi.
- [ ] Test khoá **độ phủ** `REGISTRY` ("artifact mới phải có dòng") — vẫn chưa có; repo đang **37 dòng** trỏ
      **24** artifact khác nhau cho 177 `data/*_metrics.json` (13,6 %).
- [ ] Nhãn "bám đúng/sai" của người dán vẫn là thứ duy nhất chấm được **hệ bám**; AUC verifier là của **bộ
      phân loại phụ**, đừng để hai thứ lẫn trong báo cáo.

## 📚 Tài liệu tham khảo

- `docs/so-lieu-bao-cao.md` — bảng số sinh tự động (cột "CẤM trích thành").
- `scripts/build_verifier_dataset.py:152-171` — `nhom_cua()` / `tach()`.
- `docs/task/26-11-2026-verifier-dataset-va-baseline.md` — log gốc của bộ verifier (bảng 3 tầng số + "3/9
  ngày có âm").
- `.scratch/verifier/ticket-auc-trung-khit-hai-cach-chia.md` — ticket + mục GIẢI QUYẾT.

---

## ➕ Bổ sung (cùng ngày, sau ticket provenance) — tái lập `0,7596` BẰNG MÁY

**Input:** ticket `.scratch/verifier/ticket-provenance-dataset-verifier.md` — artifact `baseline` có `lenh`
**trần**, còn `data/verifier/manifest.jsonl` trên đĩa đã bị ghi đè ⇒ "cùng lệnh, khác dữ liệu".

**Xử lý (3 việc):**

1. **Artifact verifier tự khai dữ liệu ĐÃ ĐỌC** (`scripts/train_verifier.py`): `dataset.manifest_sha256`,
   `dataset.so_dong_doc_duoc`, `dataset.split_nhom` (tên nhóm của từng split), `dataset.dau_van_tay_tren_dia`
   (chỉ là trạng thái trên đĩa, có thể KHÔNG mô tả manifest đang đọc), và `tham_so_hieu_luc` — tham số ĐÃ
   PHÂN GIẢI kể cả giá trị mặc định, đúng thứ `lenh` (= `sys.argv`) không có.
2. **`git_dirty_code` về MỘT định nghĩa** (`src/provenance.la_code_ban`, `BO_QUA = data/ + .scratch/`) ở cả
   `build_verifier_dataset.py` và `train_verifier.py`; `git status` gọi **đúng một lần** cho cả cặp. Đo
   trước khi sửa: cùng một cây, `measure_watchdog` ghi `false` còn script verifier ghi `true` (pathspec chỉ
   loại `data/`).
3. **Dựng lại hai dataset + train lại trên cây SẠCH** (`git_rev 8ae46da`, `git_dirty_code = false`):

| Việc | Lệnh | Kết quả |
|---|---|---|
| dataset chia **phiên** | `build_verifier_dataset.py --out data/verifier_phien_rebuild --chia-theo phien` | 3 230 mẫu · `train 2599 / val 631` (**57 âm**, 574 dương, **6 phiên**) · vân tay `6aee56341fea22ea` · 68,5 s |
| train lại | `train_verifier.py --manifest data/verifier_phien_rebuild/manifest.jsonl --goc data/verifier_phien_rebuild` | `val_auc [0,789, 0,6987, 0,7912]` → **0,7596 ± 0,0528** = **trùng khít** artifact 26-11 · 135,3 s |
| dataset chia **ngày** | `build_verifier_dataset.py --out data/verifier_ngay_rebuild --chia-theo ngay` | `train 3106 / val 124` · `theo_split_va_nhan` **thiếu hẳn khoá `val/0`** ⇒ **0 mẫu âm** · vân tay `f6a6839a17deb27f` · 60,4 s |

**Output:**

- 3 artifact mới: `data/verifier_phien_rebuild_metrics.json`, `data/verifier_chiaphien_rebuild_metrics.json`,
  `data/verifier_ngay_rebuild_metrics.json` (mỗi file tự khai sha + nhóm + tham số hiệu lực).
- `dataset.manifest_sha256 = 9e9f1ee0…` trong artifact train ⇒ "train trên partition NÀO" kiểm được mà
  **không cần dataset trên đĩa** (chỉ cần manifest; sha khoá đúng bản).
- `REGISTRY` thêm dòng *"Dataset verifier chia theo NGÀY (KHÔNG chấm được AUC)"* = **124 mẫu val**, vân tay
  `f6a6839a17deb27f` lấy bằng placeholder từ artifact ⇒ con số "0 mẫu âm" trong câu CẤM-trích của dòng trên
  không còn là số gõ tay. `docs/so-lieu-bao-cao.md` nay 38 dòng.
- 6 test mới (`TestDatasetTuKhai` 4 + `TestDinhNghiaBanMa` 1 + assert trong test e2e), **5/5 diễn tập đột
  biến ĐỎ** (bỏ block `dataset` · sha hard-code `None` · `split_nhom` đọc `phien` thay `nhom` · bỏ
  `tham_so_hieu_luc` · `git_dirty_code` bỏ helper).

**Phát hiện mới (khoá triệu chứng #4 của ticket bằng SỐ):** vân tay của lần build chia-ngày **hôm nay**
(`f6a6839a17deb27f`) trùng đúng `.dau_van_tay` đang có trong `data/verifier/` ⇒ cây ảnh trên đĩa **chính
là** bản chia-ngày của lần build 26-11 **18:38 không log**. Và `dau_van_tay(0,15; 0,25; "phien")` =
`6aee56341fea22ea` ⇒ hai cách chia **phân biệt được bằng vân tay**, không phải bằng suy luận.

**Còn nợ:** (a) chưa commit file sha của manifest để clone sạch tự kiểm (mục 3 của ticket, tuỳ chọn);
(b) "train lại ra đúng số" chỉ khoá được bằng test `slow` (135 s cho 3 seed) — hiện chỉ khoá **hình dạng**
payload; (c) `data/verifier` trên đĩa vẫn là bản chia-ngày ⇒ **đừng** chạy `train_verifier.py` trần ở đó
(`kiem_tra_so` chặn — đúng thiết kế).
