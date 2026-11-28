# 56: Doc/AGENTS của cổng MẶT — số cũ 28,9 ms và 3 câu còn sai (P3 vòng 5)

**What to build:** các câu **sai sự thật** còn lại sau vòng 5 (đã sửa `--no-cong-mat` không tồn tại,
`cong_mat` mặc định `True`→`False`, và thêm test cho `cong_mat_hieu_luc`):

1. **Số chi phí cũ**: `src/face_guard.py:16,21,127,200` + `src/live_tracking.py:478,860,963,1154,1313,1322`
   + `tests/test_live_cong_mat.py:5,66,391` vẫn ghi **28,9 ms/lần dò ⇒ 14,5 ms/bước**, trong khi artifact
   của chính PR này đo **10,22 ms/dò** (`data/cong_mat_tich_hop_2026-11-28_metrics.json::yunet_ms`) ⇒
   **~5 ms/bước VOS**. Mã KHÔNG dùng hằng số (đo thật từng bước) nên số công bố không sai; chỉ docstring
   sai ⇒ agent sau trích 14,5 như hằng số.
2. `scripts/demo_preflight.py:511` còn "**10** mục kiểm"; `AGENTS.md:118` còn "**9** mục" — nay **11**
   (12 khi `--full`), đã khoá bằng `tests/test_demo_preflight.py`.
3. `video_hong: []` (`scripts/do_cong_mat.py:221-223`) **không phân biệt** "không có video hỏng" với
   "phiên chưa từng được đưa vào lệnh"; ca doc mô tả (`demoip_1128-093429` thiếu atom `moov`) **không**
   nằm trong artifact. Sửa: thêm `so_phien_thu` hoặc đưa chính phiên đó vào `lenh` để nó rơi vào
   `video_hong`; hoặc hạ câu trong doc.
4. `src/live_tracking.py:291-293` + `AGENTS.md:986-988`: câu "ba cột đếm BA trạng thái **loại trừ nhau
   ở cùng một frame**" SAI ở cặp `bam_mat × nghi_doi_tuong` — mã cộng CẢ HAI khi cùng bật (`:2130-2142`).
   Sửa thành "`nghi_doi_tuong_n` KHÔNG phải số frame có ô nét đứt" + 1 test khoá việc cùng đếm.
5. `scripts/do_cong_mat.py:110-124`: bảng offline khớp `CongMat.kiem` khi `moi_buoc = 1`, còn production
   `moi_buoc = 2` (dùng lại danh sách mặt của lần trước) và giả định `cho_phep_bam_mat = False` ⇒ bảng là
   mô hình của **LUẬT**, không phải của cổng thật. Ghi 2 caveat này vào `chiet_giai` của artifact.
