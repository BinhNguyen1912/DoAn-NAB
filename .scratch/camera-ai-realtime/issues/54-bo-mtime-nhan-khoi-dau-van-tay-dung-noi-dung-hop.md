# 54: Bỏ `mtime` nhãn khỏi `dau_van_tay` — dùng NỘI DUNG hộp; chỉ làm CÙNG LÚC sinh lại mask

**What to build:** `dau_van_tay` của `scripts/make_pseudo_masks.py` (ghi ở `data/gt_pseudo/.dau_van_tay`)
gồm `image_size` + checkpoint + `model_cfg` + **mtime/size của mọi** file nhãn/CSV/video. Hệ quả đo được:

- **Chỉ cần gán thêm MỘT nhãn** là `mtime` của `data/nhan/*.jsonl` đổi ⇒ vân tay đổi ⇒ lần chạy đầy đủ
  kế tiếp đòi `--xoa-cache`, tức xoá **1 251 PNG** trong `data/gt_pseudo/` — đúng thư mục đang là đích
  sửa tay của **308 ca "nghi"** — rồi SAM 2 sinh lại **không tất định** ⇒ `rong/nho/tran/cham_bien`
  của artifact đổi mà **không phải mask tốt lên**.
- Từ 27-11 đã có cổng chặn xoá tự phát (`don_cache_neu_can(..., cho_xoa=False)` ⇒ `ValueError`, thoát 1)
  nên tai nạn mất dữ liệu đã bị chặn; cái còn lại là **ma sát**: `--xoa-cache` thành phản xạ.

Hướng sửa: thay `mtime` bằng **nội dung** của các dòng có hộp — hash chuỗi `(phien, buoc, bbox_dung)`
sau khi chuẩn hoá thứ tự — để thêm nhãn KHÔNG đổi vân tay, còn **sửa hộp** thì đổi (đúng ý định).
Cân nhắc thêm những thứ hiện **chưa** gồm và đã ghi trong `ghi_chu_pham_vi_dau_van_tay`: nội dung
checkpoint, phiên bản `src/tracker_engine.py` + chính script, `data/<phiên>_web.mp4` (fallback của
`_mo_video`).

**Ràng buộc thời điểm (quan trọng):** đổi công thức vân tay ⇒ xoá 1 251 mask. Nên **chỉ làm cùng lúc
sinh lại mask** (việc đang chờ ở Next steps của `docs/task/27-11-2026-mask-gia-sua-theo-review.md`),
không làm lẻ trước đó.

**Blocked by:** None (điều kiện là *thời điểm*, không phải ticket khác)

**Status:** needs-triage

- [ ] Hash `(phien, buoc, bbox_dung)` thay `mtime`; test: **thêm** một dòng nhãn ⇒ vân tay KHÔNG đổi; **sửa** một `bbox_dung` ⇒ vân tay đổi (kèm `--xoa-cache` mới cho xoá)
- [ ] Test bắt hồi quy: vân tay đổi mà không có `--xoa-cache` ⇒ `ValueError`, PNG còn nguyên (giữ test cũ `test_van_tay_doi_ma_KHONG_cho_xoa_thi_TU_CHOI`)
- [ ] Artifact ghi phiên bản công thức vân tay (`dau_van_tay_phien_ban`) để đọc được artifact cũ
- [ ] Quyết định + ghi lý do cho phần **chưa** gồm (checkpoint/script) — hoặc thêm, hoặc giữ nguyên và ghi rõ
- [ ] `./run lint` + `tests/test_make_pseudo_masks.py` xanh
