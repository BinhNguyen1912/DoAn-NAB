"""Sinh `docs/so-lieu-bao-cao.md` từ ARTIFACT thật — để báo cáo không trích số không truy được nguồn.

Chức năng: đọc danh sách "tuyên bố → artifact + đường dẫn khoá" (registry bên dưới), lấy số **trực
           tiếp từ file JSON/CSV đã commit**, rồi ghi 1 bảng markdown có cột "CẤM trích thành".
Input  : `data/*_metrics.json` (+ CSV mẫu), không cần chạy model.
Output : `docs/so-lieu-bao-cao.md` (sinh lại được, chạy 2 lần ra cùng nội dung).
Lưu ý  : (1) Thiếu artifact / thiếu khoá ⇒ ghi **`THIẾU`**, KHÔNG bịa số và KHÔNG làm hỏng cả bảng.
         (2) `None` trong artifact = CHƯA ĐO ⇒ in `null`, không in 0 (AGENTS §6).
         (3) Cột "cấm trích thành" là phần quan trọng nhất: cùng một số có thể bị đọc thành hai
         nghĩa khác nhau (`drift_iou` → "độ chính xác"; `mask_fps` → "mask 30 FPS").

Cách dùng:
    python scripts/so_lieu_bao_cao.py            # ghi docs/so-lieu-bao-cao.md
    python scripts/so_lieu_bao_cao.py --check    # chỉ kiểm, thoát mã 1 nếu file đã commit khác
"""

import argparse
import re
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]

# Mỗi dòng: (tuyên bố, artifact, đường dẫn khoá trong JSON, đơn vị, cấm trích thành)
# Đường dẫn khoá dạng "a.b.0.c" — số nguyên là chỉ số mảng.
REGISTRY = [
    # ---- 24-11: mIoU mask-vs-GT (thước đo DUY NHẤT cho "bám có đúng không") ----
    # Mỗi dòng PHẢI in kèm `n` frame đã chấm: 0,8625 (n=8) không phải "độ chính xác 86 % trên mọi clip".
    ("mIoU phân đoạn — vật be, ra/vào khung + tay che (n=8)", "data/miou_be2_full_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "CẤM trích thành \"độ chính xác 86 %\" chung: n=8 frame, 1 clip, GT người tô. `mIoU_p05` = None vì "
     "n < 30. Mask NGOÀI GT 5,2 % ⇒ phần hụt chưa nói gì về tràn."),
    ("mIoU phân đoạn — chai binh1 (n=7)", "data/miou_b1_2026-11-20_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "Clip cũ; 113/333 frame mask rỗng nhưng 107 trong số đó là vật NGOÀI khung ⇒ cấm đọc thành \"mất dấu 34 %\"."),
    ("mIoU phân đoạn — túi TRẮNG MỜ trên tường TRẮNG (n=5)", "data/miou_tran_nen_truoc_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "Ca KHÓ NHẤT có GT. n=5 ⇒ không công bố p05. Lỗi chính là HỤT (~18 % diện tích GT) + khởi tạo f0 "
     "(tràn 36,9 % tại f0); 4/5 frame còn lại mask NHỎ hơn GT."),
    ("Mask NGOÀI vật trung bình — ca cùng tông nền", "data/miou_tran_nen_truoc_2026-11-24_metrics.json",
     "ket_qua.mask_ngoai_gt_mean", "tỉ lệ",
     "Trung bình 5 frame; tệ nhất 36,9 % ở f0. KHÔNG phải mIoU và KHÔNG nói mask phủ đủ."),
    ("Trần RECALL nếu cắt sạch phần tràn (dùng GT để cắt)", "data/miou_tran_nen_truoc_2026-11-24_metrics.json",
     "ket_qua.tran_recall_dung_gt", "tỉ lệ",
     "ĐÂY LÀ TRẦN LÝ THUYẾT, tính bằng GT (|mask ∩ GT| / |GT|) ⇒ cấm trình bày như \"cải thiện đạt được\"."),
    ("Bịa mask ở frame vật VẮNG — be2 (0/3 frame)", "data/miou_be2_full_2026-11-24_metrics.json",
     "ket_qua.mask_px_gt_rong.so_frame_bia", "số frame",
     "n = 3 frame GT rỗng: ít. Cấm viết \"không bao giờ vẽ bừa\" từ 3 frame."),
    ("Bịa mask ở frame vật VẮNG — túi trắng (1/1 frame, 3 713 px)", "data/miou_tran_nen_truoc_2026-11-24_metrics.json",
     "ket_qua.mask_px_gt_rong.mean", "px",
     "n = 1 frame ⇒ chỉ là ví dụ, không phải tỉ lệ. Ở ca này model tô lên MẶT người quay."),
    ("Cổng 'có vật' của SAM 2 = 0 (thay vì −1 của config) — binh1", "data/miou_gate_0_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "ÂM TÍNH: không cải thiện mIoU (0,7794 y hệt) mà TẠO phantom ở frame GT rỗng (1/5, 3 408 px) — "
     "ngưỡng −1 trong config là TỐT NHẤT đo được, đừng 'sửa' nó."),
    ("Cổng 'có vật' TẮT HẲN (−100) — chẩn đoán, binh1", "data/miou_gate_-100_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "ÂM TÍNH: 0,7206 (< 0,7794) và bịa 2/5 frame ⇒ cổng KHÔNG che một model tốt hơn; nó đang giúp."),
    # ---- 24-11: KẾT QUẢ ÂM TÍNH (đo rồi, để không ai đề xuất lại) ----
    ("ÂM TÍNH — checkpoint base_plus @192 (so tiny 0,6987)", "data/miou_tran_nen_baseplus_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "Nâng checkpoint làm mIoU RƠI 0,44. Không phải lỗi config (thử cả config gốc SAM 2: 0,2741)."),
    ("ÂM TÍNH — checkpoint small @192 (config SAMURAI)", "data/miou_tran_nen_small_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "Như trên; small với config GỐC cho 0,5258 — vẫn dưới tiny."),
    ("ÂM TÍNH — image_size 320 vs 192 (cùng 5 frame)", "data/miou_tran_nen_320_2026-11-24_metrics.json",
     "ket_qua.mIoU", "tỉ lệ (0–1)",
     "Chênh +0,0282 nhưng CI95 cặp [-0,0416, +0,1126] CHỨA 0, sign test p=1,00 ⇒ KHÔNG PHÂN BIỆT ĐƯỢC. "
     "Giá: 534 ms/frame (1,9 FPS)."),
    ("Tốc độ model ở `image_size 192` (đường live)", "data/lan2_chai_binh1_lan1_metrics.json",
     "worker_status.vos_ms", "ms/frame",
     "KHÔNG phải \"thời gian xử lý một frame người xem thấy\" — thiếu `pre_ms` (14,3 ms) và thời "
     "gian vẽ; xem artifact chu kỳ."),
    ("Nhịp mask ở `vos_every 3` (đường live)", "data/lan2_chai_binh1_lan1_metrics.json",
     "worker_status.vos_fps", "lần/giây",
     "CẤM viết \"mask 30 FPS\": HUD 29,9 FPS là nhịp VẼ, mask chỉ ~8–10 lần/giây."),
    ("Tuổi dữ liệu ảnh, định nghĩa CŨ (age + vos)", "data/lan2_chai_binh1_lan1_metrics.json",
     "worker_status.mask_age_p95", "ms (p95)",
     "Chỉ dùng để SO với số trước 14-11. Số mới là `mask_age_total_ms` (tuổi dữ liệu thật)."),
    ("Tuổi dữ liệu ảnh, tuổi THẬT (queue+pre+vos+post+age)", "data/chu_ky_chai_binh1_1vong_lan2_metrics.json",
     "worker_status.mask_age_p95", "ms (p95)",
     "Một lần chạy 11 s (1 vòng) — 3 lần cho 268,7–301,2 ms. KHÔNG so với 271–273 ms của bộ số 13-11 "
     "(định nghĩa CŨ: chỉ age+vos)."),
    ("Chu kỳ VOS (1/vos_fps thực)", "data/chu_ky_chai_binh1_1vong_lan2_metrics.json",
     "worker_status.cycle_ms", "ms",
     "3 lần: 101,5–121,6 ms. Các pha là **mẫu của lần VOS gần nhất**, KHÔNG cùng một chu kỳ ⇒ đừng "
     "cộng 4 pha rồi đòi khớp `cycle_ms`."),
    ("Tiền xử lý mỗi frame (resize + tensor)", "data/chu_ky_chai_binh1_1vong_lan2_metrics.json",
     "worker_status.pre_ms", "ms",
     "3 lần: 11,6–13,1 ms. KHÔNG cộng vào `vos_ms` khi báo cáo (đếm hai lần) — nhưng PHẢI cộng khi "
     "nói \"một frame tốn bao lâu\"."),
    ("Frame chờ trong worker trước khi được xử lý", "data/chu_ky_chai_binh1_1vong_lan1_metrics.json",
     "worker_status.queue_ms", "ms",
     "Mẫu của lần VOS CUỐI, dao động mạnh: 3 lần cho 2,1–75,9 ms (một lần đo n=1 từng ra 0,33 ms ⇒ "
     "cấm trích một lần chạy làm \"queue ≈ 0\")."),
    ("Tỉ lệ mask rỗng khi vật CÒN trong khung (`binh1`, chai)",
     "data/sach_chai_binh1_1vong_metrics.json", "cua_so_frame.trong_khung.empty_frac", "tỉ lệ",
     "CẤM trích tỉ lệ rỗng cả phiên (0,36) thành \"model mất dấu 36 %\": phần lớn là vật ngoài khung."),
    ("Tỉ lệ mask rỗng khi vật CÒN trong khung (`binh2`, chai trắng)",
     "data/sach_chai_binh2_1vong_metrics.json", "cua_so_frame.trong_khung.empty_frac", "tỉ lệ",
     "Cùng cảnh báo trên; và ô cũ `200,400,300,500` phủ 2 chai + 2 tay nên số cũ không dùng."),
    ("Độ tự nhất quán ô bao ↔ mask VOS (`binh2`, trong khung)",
     "data/sach_chai_binh2_1vong_metrics.json", "cua_so_frame.trong_khung.drift_iou_mean", "IoU",
     "CẤM gọi là \"độ chính xác bám\" — đây là độ TỰ NHẤT QUÁN (AGENTS §6); độ chính xác cần GT mask."),
    ("Số vòng nguồn file đã phát lại", "data/sach_lap27vong_binh1_metrics.json",
     "cua_so_frame.so_vong", "vòng",
     "Chỉ là ước tính từ frame đã phát/xử lý chia số frame clip; nguồn mạng ⇒ `null`."),
    ("mIoU mask vs GT bị che 50 % (fixture TỔNG HỢP, `image_size 320`)",
     "data/occlusion_metrics_320_metrics.json", "ket_qua.che 50%.mask_miou_trong", "IoU",
     "ĐÂY LÀ CẬN TRÊN trên ảnh tổng hợp (GT = pixel một ô vuông màu, prompt = đúng bbox GT) — CẤM "
     "trích như \"mIoU trên video thật/DAVIS\"."),
    ("Watchdog phát hiện worker chết (mode worker, `kill -9`)", "data/watchdog_2026-11-09_metrics.json",
     "tom_tat.tg_bao_error_ms.mean", "ms",
     "Nhanh vì `proc.poll()` bắt được; ca \"sống mà treo\" mất ~15 s, CẤM trích 0,1 s cho ca đó."),
    # ── Việc #5 (14-11): bảng cấu hình đo bằng 3 lần chạy worker thật trên máy CPU này ──────────
    ("Nhịp mask ở `vos_every 2` (cấu hình nhanh nhất, `image_size 192`)",
     "data/bang_cau_hinh_2026-11-15_metrics.json",
     "cau_hinh.192_2.vos_fps.mean", "lần/giây",
     "CẤM viết 'mask 30 FPS' và CẤM so với FPS phát 29,7 — hai nhịp khác nhau.",
     {"std": "cau_hinh.192_2.vos_fps.std", "n": "cau_hinh.192_2.vos_fps.n"}),
    ("Tuổi dữ liệu ảnh p95 ở `image_size 192`, `vos_every 3`", "data/bang_cau_hinh_2026-11-15_metrics.json",
     "cau_hinh.192_3.mask_age_p95.mean", "ms (p95)",
     "`vos_ms` chỉ là phần model; 'một frame tốn bao lâu' phải cộng `pre_ms`. p95 dựa trên "
     "`cau_hinh.192_3.age_n` mẫu — đọc kèm, n nhỏ thì p95 ≈ max.",
     {"std": "cau_hinh.192_3.mask_age_p95.std", "n": "cau_hinh.192_3.age_n.mean"}),
    ("Tuổi dữ liệu ảnh p95 ở `image_size 320`, `vos_every 3` (chi tiết vật nhỏ)",
     "data/bang_cau_hinh_2026-11-15_metrics.json",
     "cau_hinh.320_3.mask_age_p95.mean", "ms (p95)",
     "Chỉ được nói 'cũ hơn hẳn' nếu chênh với 192 LỚN HƠN `std` lớn hơn của hai dòng (đọc `std` ngay "
     "trong cột này, đừng gõ tay).",
     {"std": "cau_hinh.320_3.mask_age_p95.std", "n": "cau_hinh.320_3.age_n.mean"}),
    # ── Ticket #24 (17-11): `vos_every = 1` (đơn luồng) nay CŨNG đo tuổi mask ─────────
    ("Tuổi dữ liệu ảnh p95 ở `vos_every 1` (đơn luồng, KHÔNG LK)",
     "data/bang_cau_hinh_2026-11-17_every1_metrics.json",
     "cau_hinh.192_1.mask_age_p95.mean", "ms (p95)",
     "Ổ **đơn luồng**: `FPS phát` = `Nhịp mask` (mỗi frame đều chạy model, không có LK lấp) ⇒ KHÔNG "
     "so FPS của dòng này với 29,8 của `vos_every ≥ 2`. Tuổi ≈ `vos_ms + pre_ms + post_ms` (age = 0 "
     "vì frame vừa VOS chính là frame đang phát); vì sao tuổi **mẫu cuối** "
     "({{cau_hinh.192_1.mask_age_total_ms.mean}} ms, KHÔNG phải p95 ở cột Số) lớn hơn `vos_ms` "
     "({{cau_hinh.192_1.vos_ms.mean}} ms): `pre_ms` ({{cau_hinh.192_1.pre_ms.mean}} ms) + `post_ms` "
     "(**suy ra** = tuổi − vos − pre, không có cột riêng) nằm TRONG tuổi nhưng NGOÀI `vos_ms`. Trước 17-11 dòng này không tồn tại vì nhánh inline không "
     "ghi gì (ticket #24). **Điều kiện**: `image_size 192`, clip `binh1.mp4`, ô chai "
     "`300,275,150,410` (đọc `meta.clip`/`meta.bbox_xywh` trong artifact) — ô khác thì số khác.",
     {"std": "cau_hinh.192_1.mask_age_p95.std", "n": "cau_hinh.192_1.age_n.mean"}),
    # ── Việc #6 (14-11): mIoU vs GT — thước đo DUY NHẤT nói được đúng/sai ───────────────────────
    ("mIoU mask vs GT trên fixture TỔNG HỢP (ô vuông trên nền nhiễu)", "data/miou_synthetic_2026-11-14_metrics.json",
     "ket_qua.mIoU", "IoU",
     "CẬN TRÊN: GT ≡ pixel ô vuông, prompt = đúng bbox của nó. Số này chấm trên `ket_qua.n_cham` "
     "frame trong tổng `ket_qua.so_frame_tong` — CẤM nói 'mIoU cả clip'. CẤM trích như mIoU trên video "
     "thật — muốn số thật thì gán tay (`scripts/score_miou.py label --dang-gt silhouette`). "
     "Artifact này sinh TRƯỚC 15-11 nên KHÔNG có `meta.dang_gt`/`mask_ngoai_gt` (GT của nó là "
     "silhouette theo cấu trúc fixture). ĐỪNG trích `ket_qua.mIoU_p05` của nó (0,9239): chỉ 5 frame "
     "⇒ từ 17-11 ngưỡng công bố phân vị là 30 (`ticket #23`), và ở n=5 thì \"p05\" chính là frame xấu "
     "nhất. Artifact mới có `mIoU_p05_n`/`mIoU_p05_nguong` ngay cạnh con số.",
     {"n": "ket_qua.n_cham"}),
    # ── 15-11: mIoU trên VIDEO THẬT (`binh1`), nhưng GT là HỘP BAO — phải gọi đúng tên ─────────
    ("IoU mask vs HỘP BAO chai trên 12 frame VIDEO THẬT (`binh1`, `image_size 192`, `vos_every 1`)",
     "data/miou_binh1_hopbao_2026-11-15_metrics.json",
     "ket_qua.mIoU", "IoU",
     "**CẤM gọi là 'mIoU phân đoạn'**: GT là HỘP BAO chữ nhật (không phải silhouette — xem "
     "`ket_qua.gt_dang = hop_bao` / `meta.dang_gt = hop_bao`, kèm `ket_qua.mIoU_dinh_nghia` ngay cạnh "
     "con số), hộp lớn hơn vật nên **chặn trên ~0,75–0,85**; muốn mIoU phân đoạn "
     "thì phải tô silhouette (`scripts/score_miou.py label`, `docs/thuoc-do-bam-dung.md`). Số này "
     "chỉ nói mask có nằm ĐÚNG VÙNG chai — n=12 frame, một clip. `mIoU_p05` của artifact này là "
     "`None` vì 12 < 30 mẫu (ticket #23) — đừng đọc đó là \"chưa đo\" hay \"p05 = 0\".",
     {"n": "ket_qua.n_cham"}),
    ("Phần mask TRÀN ra ngoài vùng chai (12 frame thật, `binh1`)",
     "data/miou_binh1_hopbao_2026-11-15_metrics.json",
     "ket_qua.mask_ngoai_gt_mean", "tỉ lệ (thấp = tốt)",
     "Đây KHÔNG phải mIoU và nó **một phía**: 0 nghĩa là mask không tràn ra ngoài hộp, KHÔNG có nghĩa "
     "mask phủ đủ vật (mask tí xíu nằm trong hộp cũng cho 0). Đọc kèm `mask_ngoai_gt_max` + "
     "`mask_ngoai_gt_max_frame` + `mask_ngoai_gt_n` (mẫu số có thể < `n_cham`); frame tệ nhất ở đây là "
     "frame GT sửa tay ⇒ đọc kèm, đừng quy hết cho model.",
     {"n": "ket_qua.n_cham"}),
    # ── 02-12: chi phí của bước bị cổng NHẬN loại (trước đó ghi 0 ms ⇒ biến mất khỏi mọi mean) ────
    ("Chi phí MỘT bước bị cổng NHẬN loại (chạy `engine.start` rồi vứt kết quả)",
     "data/chi_phi_bi_vu_2026-12-02_metrics.json",
     "chi_tiet.0.chi_phi_bi_vu.median_ms", "ms/bước",
     "Gồm TRỌN bước (tìm + `engine.start` + kiểm mask), KHÔNG phải chỉ `engine.start()` — cái đó đo "
     "riêng 64,5–86,0 ms @192 (xem `dinh_chinh` của artifact). Median theo TỪNG lần chạy: lan1 140,4 "
     "· lan2 123,3 ms (n = 9 mỗi lần; `chi_tiet.*.chi_phi_bi_vu.median_ms`). Lô đo lúc loadavg "
     "4,0–4,2 có ngoại lai tới 612 ms nên BỊ LOẠI khỏi artifact (`canh_bao`) ⇒ cấm trích một con số "
     "làm hằng số. Đừng trích 210–280 ms của log 21-11: không tái lập được ở @192.",
     {"n": "chi_tiet.0.chi_phi_bi_vu.n"}),
    ("Chi phí tìm lại trung bình — định nghĩa CŨ (bỏ các bước bị vứt)",
     "data/chi_phi_bi_vu_2026-12-02_metrics.json",
     "chi_tiet.0.search_mean_ms_dinh_nghia_cu", "ms/bước",
     "CHỈ để so với artifact trước 02-12 (khi `_abandon_reacquire` trả `elapsed_ms = 0` nên "
     "`search_mean_ms` loại chúng). Số hiện hành là `search_mean_ms` 68,9–80,9 ms; lấy số cũ để nói "
     "hệ chậm hơn là so hai định nghĩa.",
     {"n": "chi_tiet.0.search_n_dinh_nghia_cu"}),
    # ── 03-12: bộ KIỂM của re-ID (`verifier`) — mọi số phải đọc kèm CÁCH CHIA ────────────────
    # `verifier_baseline` (14:03, `fe68b0a`) và `verifier_chiaphien` (18:52, `1301a29`) báo CÙNG
    # `val_auc` vì chúng là **cùng một partition**: ở `fe68b0a` mặc định chia theo PHIÊN, còn
    # `--chia-theo` (mặc định `ngay`) chỉ có từ `1301a29`. Kiểm bằng chính `nhom_cua()`/`tach()`
    # của repo: val theo phiên = **631 mẫu / 57 âm / 574 dương / 6 phiên** — trùng khít số của cả hai.
    ("Bộ kiểm verifier — AUC val (chia theo PHIÊN; `baseline` và `chiaphien` là CÙNG partition)",
     "data/verifier_baseline_metrics.json",
     "val_auc_trung_binh", "AUC (0,5 = đoán)",
     "**CẤM đọc thành hai giao thức validation**: artifact `verifier_chiaphien` cho cùng số vì cùng "
     "partition ({{so_mau.val}} mẫu: {{so_mau.val_am}} âm / {{so_mau.val_duong}} dương, "
     "{{so_mau.val_phien}} phiên), không phải \"hai cách chia ra cùng kết quả\". **CẤM trích thành "
     "\"hệ bám đúng 76 %\"**: đây là bộ PHÂN LOẠI học từ nhãn **1 người** trên ảnh crop, và chia theo "
     "phiên KHÔNG cách ly cảnh (6/6 phiên val có phiên CÙNG NGÀY ở train ⇒ cùng phòng/ánh sáng/vật) "
     "⇒ **cận trên**. 3 seed: {{val_auc.0}} · {{val_auc.1}} · {{val_auc.2}} (std {{val_auc_std}}) — "
     "so từng seed là so nhiễu, đừng trích 1 seed. Cách chia theo NGÀY ở `ti_le_val 0,25` (tính lại "
     "bằng `nhom_cua()`/`tach()`: 124 mẫu / **0 âm**) ⇒ AUC **không định nghĩa được**, không phải "
     "\"chưa đo\". Số cách ly cảnh nằm ở `verifier_loao_ngay`. **Tái lập ĐÃ kiểm 03-12** "
     "(`git_rev 8ae46da`, `git_dirty_code=false`): build `--out data/verifier_phien_rebuild "
     "--chia-theo phien` → vân tay `6aee56341fea22ea` → train lại cho `val_auc` **trùng khít** "
     "`[0,789, 0,6987, 0,7912]`; artifact `data/verifier_chiaphien_rebuild_metrics.json` tự khai "
     "`dataset.manifest_sha256` = `9e9f1ee0…` + đúng 6 phiên val. Ngược lại `lenh` **trần** của "
     "artifact `baseline` KHÔNG tái lập được: `data/verifier/manifest.jsonl` trên đĩa nay là bản chia "
     "**NGÀY** — chứng minh bằng máy ở dòng `data/verifier_ngay_rebuild_metrics.json` bên dưới."),
    ("Bộ kiểm verifier — AUC leave-one-NGÀY-out (cách ly cảnh)", "data/verifier_loao_ngay_metrics.json",
     "auc_trung_binh", "AUC (0,5 = đoán)",
     "Chỉ **3/9 ngày** chấm được (`nhom_cham_duoc` = 1123/1124/1125); 6 ngày bị BỎ vì **0 mẫu âm** "
     "(ngưỡng `min_am_nhom` = {{min_am_nhom}}) ⇒ **CẤM nói \"9 ngày\"**. Ba ngày chấm được vẫn **cùng "
     "một phòng** ⇒ vẫn là cận trên cho \"ngày/cảnh mới\". Ngưỡng đặc trưng sẵn có "
     "`ngong_auc_trung_binh` {{ngong_auc_trung_binh}} ⇒ con số chỉ nhích **~6,4 điểm** trên ngưỡng. "
     "Seed lệch {{auc_min}}–{{auc_max}} (`auc_min`/`auc_max`). Đây là **trung bình CỘNG theo ngày** "
     "(`la_trung_binh_cong_theo_ngay`), **không** trọng số theo số mẫu — trọng số theo mẫu sẽ khác "
     "(log 26-11 tính 0,6105 vì ngày 1124 chiếm gần nửa số mẫu)."),
    ("Bộ kiểm verifier — AUC leave-one-PHIÊN-out", "data/verifier_loao_phien_metrics.json",
     "auc_trung_binh", "AUC (0,5 = đoán)",
     "10 phiên chấm được (`nhom_cham_duoc`); 21 phiên bị bỏ (20 phiên **0 mẫu âm**, "
     "`demoip_1125-084425` chỉ 4 âm < ngưỡng {{min_am_nhom}}) ⇒ CẤM đọc là \"trên mọi phiên\". "
     "`so_lan_chay` = {{so_lan_chay}} = **10 nhóm × 3 seed**, **không** phải số phiên (có 31 phiên). "
     "**9/10** phiên còn phiên CÙNG NGÀY ở train (riêng `demoip_1123-162154` là phiên duy nhất của "
     "ngày `1123` nên không rò cùng ngày) ⇒ lạc quan về cảnh; muốn cách ly cảnh thì dùng "
     "`--nhom-theo ngay`. Là **trung bình CỘNG theo phiên** (`la_trung_binh_cong_theo_ngay`), không "
     "trọng số theo mẫu. Seed lệch {{auc_min}}–{{auc_max}}."),
    # Dòng này KHÔNG có chất lượng — nó tồn tại để con số "val 0 mẫu âm" (lý do mọi câu "cách ly cảnh"
    # phải lấy từ `--loao`) là số ĐỌC TỪ artifact thay vì gõ tay trong câu cảnh báo của dòng trên.
    ("Dataset verifier chia theo NGÀY (KHÔNG chấm được AUC)",
     "data/verifier_ngay_rebuild_metrics.json",
     "theo_split.val", "mẫu val",
     "Đây là **số mẫu**, KHÔNG phải chất lượng. `theo_split_va_nhan` **thiếu hẳn khoá `val/0`** ⇒ val "
     "**0 mẫu âm** ⇒ AUC **không định nghĩa được** (≠ \"chưa đo\"). Vì thế mọi câu \"cách ly cảnh\" "
     "phải lấy từ `verifier_loao_ngay`. Vân tay `{{dau_van_tay}}` **trùng** vân tay đang có trong "
     "`data/verifier/.dau_van_tay` ⇒ cây ảnh `data/verifier` trên đĩa chính là bản chia-NGÀY (lần build "
     "26-11 18:38 không log) ⇒ `lenh` trần của artifact `baseline` trỏ vào đó nên không tái lập được."),
]

HEADER = """# Số liệu dùng cho báo cáo — sinh tự động, đừng sửa tay

> File này do `python scripts/so_lieu_bao_cao.py` sinh từ **artifact đã commit** (`data/*`).
> Sửa tay sẽ bị ghi đè; nếu cần thêm dòng thì thêm vào `REGISTRY` trong script.
> Chạy `python scripts/so_lieu_bao_cao.py --check` để CI báo khi file lệch artifact.
>
> Cột **CẤM trích thành** là phần quan trọng nhất: cùng một con số có thể bị đọc thành hai nghĩa
> khác nhau, và repo này đã 3 lần suýt trích sai (`drift_iou` → "độ chính xác"; tỉ lệ rỗng cả phiên
> → "model mất dấu"; `mask_fps` → "mask 30 FPS").
"""


def _get(data, path: str):
    """Lấy giá trị theo đường dẫn `"a.b.0.c"`; thiếu bất kỳ khúc nào ⇒ `_THIEU`."""
    node = data
    for part in path.split("."):
        if isinstance(node, list):
            try:
                node = node[int(part)]
            except (ValueError, IndexError):
                return _THIEU
        elif isinstance(node, dict):
            if part not in node:
                return _THIEU
            node = node[part]
        else:
            return _THIEU
    return node


class _Thieu:
    """Đánh dấu "artifact/khoá không tồn tại" — khác hẳn `None` (chưa đo)."""

    def __repr__(self) -> str:
        return "THIẾU"

    def __str__(self) -> str:
        return "THIẾU"


_THIEU = _Thieu()


def _fmt(value) -> str:
    if value is _THIEU:
        return "THIẾU"          # dòng trong bảng đã tự bọc `**…**`
    if value is None:
        return "`null` (chưa đo)"
    if isinstance(value, float):
        return f"{value:g}".replace(".", ",")
    return str(value)


_MAU_SO = re.compile(r"\{\{([^}]+)\}\}")


def _dien_so(text: str, data) -> str:
    """Thay `{{đường.dẫn.khoá}}` trong câu chữ bằng số ĐỌC TỪ artifact.

    Vì sao: bản trước để phép cộng trong **chuỗi tĩnh** ("98,9 = 87,3 + 11,0 + 0,6") ⇒ artifact sinh lại
    thì câu chữ thành sai mà `--check` vẫn xanh (nó chỉ so cột Số). Nay số nằm trong câu cũng là số của
    artifact nên `--check` đỏ khi lệch (P3 audit sau merge 17-11).
    """
    if data is None:
        return text

    def _thay(m):
        v = _get(data, m.group(1))
        if v is _THIEU or v is None:
            return "CHƯA ĐO"
        return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)

    return _MAU_SO.sub(_thay, text)


def build_table() -> str:
    """Sinh bảng markdown (hàm thuần, không ghi file) — test so được từng dòng.

    Dòng REGISTRY có thể có **phần tử thứ 6** (dict): `{"std": "khoá.std", "n": "khoá_n"}`. Khi có,
    script tự in `mean ± std (n)` **đọc từ artifact** thay vì để người viết gõ tay "± 0,4" vào cột
    cảnh báo — chính các số gõ tay đó đã sai (0,4 là của cấu hình khác; ±55 ms trong khi artifact ghi
    32,05) — review độc lập 14-11, P1.
    """
    lines = ["| Tuyên bố | Số | Đơn vị | Artifact | Lệnh / khoá | CẤM trích thành |",
             "|---|---|---|---|---|---|"]
    for row in REGISTRY:
        claim, artifact, key, unit, cam = row[:5]
        extra = row[5] if len(row) > 5 else {}
        path = _REPO_ROOT / artifact
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        value = _THIEU if data is None else _get(data, key)
        hien = _fmt(value)
        if data is not None and extra.get("std"):
            std = _get(data, extra["std"])
            n = _get(data, extra["n"]) if extra.get("n") else _THIEU
            if std is not _THIEU and std is not None:
                hien = f"{hien} ± {_fmt(std).strip('`')}"
                if n is not _THIEU and n is not None:
                    hien += f" (n = {_fmt(n)})"
        cam = _dien_so(cam, data)          # câu giải thích nay lấy số TỪ artifact (không còn chuỗi tĩnh)
        lines.append(f"| {claim} | **{hien}** | {unit} | `{artifact}` | "
                     f"`{key}` | {cam} |")
    return "\n".join(lines)


def build_document() -> str:
    thieu = [row for row in REGISTRY
             if not (_REPO_ROOT / row[1]).exists()]
    canh_bao = ""
    if thieu:
        canh_bao = ("\n> ⚠️ Thiếu artifact: " + ", ".join(f"`{a}`" for _, a, *_ in thieu)
                    + " — các dòng đó in `THIẾU`, **không** được trích.\n")
    return HEADER + canh_bao + "\n" + build_table() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="docs/so-lieu-bao-cao.md")
    parser.add_argument("--check", action="store_true",
                        help="không ghi; thoát mã 1 nếu file đang có khác bản sinh ra")
    args = parser.parse_args()
    out = Path(args.out)
    if not out.is_absolute():
        out = _REPO_ROOT / out
    moi = build_document()
    if args.check:
        cu = out.read_text(encoding="utf-8") if out.exists() else ""
        if cu != moi:
            print(f"[LECH] {out} không khớp artifact — chạy `python scripts/so_lieu_bao_cao.py` "
                  f"rồi commit lại")
            return 1
        print(f"[OK] {out} khớp artifact")
        return 0
    out.write_text(moi, encoding="utf-8")
    print(f"Ghi: {out} ({len(REGISTRY)} dòng)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
