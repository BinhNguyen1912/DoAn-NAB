# Ngày 03-12-2026 — Smoke test tái nhận diện vật thể trên clip Phase 3 có sẵn

## 🎯 Mục tiêu
- Dùng các video Phase 3 hiện có để kiểm tra sơ bộ đường `--reid --reid-cue object` trên bài toán một target được người dùng chọn, bị che/mất dấu rồi xuất hiện lại.
- Không yêu cầu quay clip mới, không sửa pipeline sản xuất, không kết luận hiệu quả tổng quát từ một lượt chạy.

## 📥 Input
- Video cắt sẵn từ dữ liệu người dùng: `.scratch/phase3_cat_clip/01_remote_reappear.mp4`, `02_remote_phone.mp4`, `05_long_absence.mp4`.
- GT thưa tại `docs/gt/phase3/{01_remote_reappear,02_remote_phone,05_long_absence}/`; trạng thái trong index vẫn là `HUMAN_SAVED_UNREVIEWED`.
- Bảng kết quả no-ReID pilot n=1: `data/phase3_miou_01_remote_reappear_lan1_metrics.json`, `data/phase3_miou_02_remote_phone_lan1_metrics.json`, `data/phase3_miou_05_long_absence_lan1_metrics.json`.
- Mã ở `git_rev=10b9183`; SAM 2.1 tiny, `image_size=192`, CPU i7-1195G7, không CUDA.
- Phạm vi do người dùng xác nhận: một target; mặt/vật khác chỉ là nhiễu nếu có trong clip; fail-closed; dùng clip có sẵn; không kiểm hai remote cùng loại ở lượt này.

## 🔨 Công việc đã thực hiện
1. Kiểm tra trực tiếp thư mục clip và ảnh khởi tạo. Dùng worktree tách rời tại `.scratch/phase3_reid_clean_20261203` ở HEAD `10b9183`; chỉ liên kết thư mục `samurai/` và `models/` hiện có. Video, GT và output giữ nguyên ở vị trí cũ hoặc trong `.scratch`; không đổi annotation.
2. Chạy một lượt mỗi clip bằng `tools/run_live.py --image-size 192 --reid --reid-cue object`, bbox lấy từ mask GT đầu của clip con, dump các frame GT và CSV mỗi frame. Các lệnh/`run_info` đầy đủ nằm trong:
   - `.scratch/phase3_reid_clean_20261203/.scratch/phase3_reid_smoke/01_object_reid/summary_run_info.json`
   - `.scratch/phase3_reid_clean_20261203/.scratch/phase3_reid_smoke/02_remote_phone_object_reid/summary_run_info.json`
   - `.scratch/phase3_reid_clean_20261203/.scratch/phase3_reid_smoke/05_long_absence_object_reid/summary_run_info.json`
3. Chấm output mask bằng `scripts/score_miou.py score` vào các thư mục smoke tương ứng. Đây là một lượt/clip; không chạy A/B 3 lần và không dùng các số này để tuyên bố cấu hình tốt hơn.
4. Cập nhật `GLOSSARY.md` với các thuật ngữ đã thống nhất: `Mất dấu`, `Nhận nhầm`, `Mask FPS`, `Display FPS`, `Target`, `Target ID`, `Identity Anchor`, `Xác minh nhận lại`.
5. Kiểm tra: `./run lint` xanh. `./run test` trong worktree: 2704 passed, 6 deselected, 1 test `tests/test_check_artifact_provenance.py::TestArtifactThatTrongRepo::test_khong_artifact_nao_trong_data_co_loi_SCHEMA` timeout 120 s khi quét provenance; chạy riêng đúng test đó ngay sau đó thì PASS. Không chạy lại full lane; vì vậy full quick suite **chưa được xác nhận xanh**.

## 📤 Output / Kết quả
> Các số dưới đây là smoke n=1 trên từng clip, không phải A/B kết luận. GT thưa chưa được duyệt độc lập; mIoU chỉ chấm các frame có GT target.

| Clip | Kết quả một lượt `reid-cue=object` | Tốc độ/chi phí trên CPU |
|---|---|---|
| `01_remote_reappear` | 1581 frame; mIoU **0,1249 / 49 frame**; GT rỗng 24, có mask trên **7/24** frame GT rỗng. `reacquired=1` ở frame 107; rơi vào LOST/SEARCHING từ frame 735 tới hết clip; các frame GT có target 953–960 không có mask dự đoán. | `mean_latency_ms=102,1` (n=730 bước tracking; tương đương 9,79 bước tracking/s); tìm lại **256,3 ms/bước** (n=851); wall 327,0 s; toàn clip **4,83 frame/s** (1581/wall). File headless, không đo FPS GUI/webcam. |
| `05_long_absence` | 1427 frame; mIoU **0,7545 / 27 frame**; GT rỗng 32, có mask **0/32** frame GT rỗng. `reacquired=1` ở frame 995; frame GT đầu tiên quanh lúc target xuất hiện là 993 và frame 995 có IoU **0,8316**. Mốc sự kiện vẫn là nhãn thưa, chưa chốt frame biên chính xác. | `mean_latency_ms=137,8` (n=557 bước tracking; tương đương 7,26 bước tracking/s); tìm lại **344,2 ms/bước** (n=221); wall 198,2 s; toàn clip **7,20 frame/s** (1427/wall). File headless, không đo FPS GUI. |
| `02_remote_phone` | 1258 frame; mIoU **0,306 / 42 frame**; GT rỗng 14, có mask **8/14** frame GT rỗng; ghi nhận 6 sự kiện `reacquired`. Worker cảnh báo không lưu được mẫu target ở khởi tạo do vùng mask/ô bị cắt sát biên. Không suy đoán các mask đó là mặt hay vật nào nếu chưa xem ảnh từng frame. | `mean_latency_ms=126,2` (n=980 bước tracking; tương đương 7,93 bước tracking/s); tìm lại **158,8 ms/bước** (n=224); wall 206,8 s; toàn clip **6,08 frame/s** (1258/wall). File headless, không đo FPS GUI. |

- Kiểm ảnh trực tiếp: `01_remote_reappear` frame 120 có mask sai ở vùng bàn tay/ghế phía dưới trái, **không phải mặt**. Ở frame 953, target remote trắng hiện rõ: A/B cho thấy no-ReID vẽ mask trên remote (IoU 0,8012), còn object-ReID không vẽ mask. `05_long_absence` frame 995 có mask phủ remote theo GT (IoU 0,8316). Owner xác nhận tại `02_remote_phone` f539: remote trắng bên trái là target, chuột vàng/cam bên phải là sai/vật che. Quan sát A/B cho thấy **cả hai** đường (no-ReID và object-ReID) vẽ mask trên chuột sai, lần lượt 51 043 và 53 867 px. Mã GT hiện đang gán f539 là không có target; không sửa GT trong lượt này, không dùng frame này làm GT-rỗng và không tính mIoU tại đây cho tới khi có silhouette GT được người gán. Ảnh A/B: `.scratch/phase3_reid_clean_20261203/.scratch/phase3_visual_checks/02_f539_ab.jpg`.
- **A/B chính thức, 3 cặp xen kẽ cho mỗi cấu hình**, trên worktree sạch `git_rev=10b9183`, `git_dirty_code=false`, cùng bbox/size/clip. Artifact và CSV từng lượt nằm dưới `.scratch/phase3_reid_clean_20261203/.scratch/phase3_ab_n3/`.

| Clip | No-ReID (3 lượt) | Object-ReID cũ (3 lượt) | So sánh cặp trên frame GT dương |
|---|---|---|---|
| `01_remote_reappear` | mIoU **0,7792** cả 3 lượt; mask ở **3/24** frame GT rỗng; không có sự kiện `reacquired` (tắt Re-ID). | mIoU **0,1249** cả 3 lượt; mask ở **7/24** frame GT rỗng; `reacquired` tại f107, sau đó không nhận lại target; ở f953 target hiện nhưng mask rỗng. | Cả 3 cặp trùng từng frame: n=49, object-ReID thấp hơn ở **45**, bằng ở 4, cao hơn ở 0; Δ mean **−0,6544**, median **−0,7475**. |
| `05_long_absence` | mIoU **0,7766** cả 3 lượt; mask ở **20/32** frame GT rỗng. | mIoU **0,7545** cả 3 lượt; mask ở **0/32** frame GT rỗng; nhận lại f995, f995 IoU **0,8316**. | Mỗi cặp n=27: Re-ID thấp hơn ở 9, bằng 11, cao hơn 7; Δ mean **−0,0221**, median **0**. |
| `02_remote_phone` | mIoU **0,2466** cả 3 lượt; trước xác nhận owner, mask ở **7/14** frame gán GT rỗng. | mIoU **0,2194** cả 3 lượt; trước xác nhận owner, mask ở **8/14** frame gán GT rỗng; 6 `reacquired` lặp lại tại [420, 469, 838, 944, 1082, 1233]. | Mỗi cặp n=25: Re-ID thấp hơn ở 7, bằng 18, cao hơn 0; Δ mean **−0,0272**, median **0**. Owner xác nhận f539 là target-present; cả hai đường vẽ trên chuột sai. Nếu chỉ loại riêng f539 khỏi GT-rỗng thì count tạm là 6/13 và 7/13; nhãn khác chưa duyệt. |
| `08_never_return` | mIoU **0,7882** cả 3 lượt; mask ở **28/35** frame GT rỗng; không có `reacquired` (Re-ID tắt). | mIoU **0,7882** cả 3 lượt; mask ở **35/35** frame GT rỗng; 5 lần `reacquired` tại [531, 904, 907, 946, 1144]. | mIoU bằng nhau trên 21 GT-positive frames. f539 mask object-ReID nằm trên khung cửa/tường, không phải target; boundary rời khung chính xác còn pending nên chưa phân loại f531. |

- Kết quả cho thấy trade-off theo clip: object-ReID cũ giảm mask trên GT-rỗng ở `05` nhưng không cải thiện mIoU; trên `01` nó thua rõ no-ReID và bỏ lỡ target tại f953. Ở clip no-return `08`, Re-ID có 5 lần nhận lại dù target không quay lại; trên `02` cả hai đường cùng mask nhầm chuột ở f539 theo owner xác nhận. Đây là kết quả của các clip/điều kiện đã đo, không phải cam kết chung cho mọi video.
- Tốc độ đầy đủ từng lượt, `loadavg` và latency/search-step đã được ghi trong `summary.json`/`summary_run_info.json`; tải máy biến động (loadavg khoảng 1,48–6,56), nên không kết luận cấu hình nhanh hơn chỉ từ thời gian wall của các clip khác nhau. Đây là xử lý file headless, không đo GUI/webcam FPS.
- Các artifact smoke/A-B mới đều nằm dưới `.scratch/phase3_reid_clean_20261203/`; không thêm metric công bố vào `data/`/REGISTRY.
- Số no-ReID đã có trước đó: 01 = 0,7775; 02 = 0,5595; 05 = 0,7849 (mỗi clip n=1). Không so hơn/kém từ các cặp n=1 vì SAM 2 không tất định và GT chưa được duyệt độc lập.
- Đường `--reid-cue object` hiện tại là implementation cũ, có veto và giới hạn tìm kiếm cục bộ; **không phải** thiết kế mới đã thống nhất (mốc cố định, không học lúc LOST/VERIFYING, full-frame search, fail-closed).
- Không cần quay thêm clip ở bước này. Clip `03_two_remotes` được để ngoài phạm vi như người dùng yêu cầu. A/B `08` đã chạy; ranh giới target rời khung chính xác vẫn pending (xem `@event.2026-12-02-phase3-crop-boundary-review-correction`).
- Kế hoạch: chưa sửa thuật toán. Đây là thay đổi kiến trúc/thuật toán >4 giờ; trước khi code phải làm plan 3 góc nhìn, 2 vòng phản biện theo `AGENTS.md` §9.2. Lượt này chỉ thu bằng chứng smoke trên clip có sẵn.
- File thay đổi trong lượt này:
  - `GLOSSARY.md` — thêm thuật ngữ đã thống nhất về danh tính target, mất dấu, xác minh nhận lại và tách tốc độ mask/hiển thị.
  - `docs/task/03-12-2026-smoke-test-reid-bang-clip-phase3.md` — log kết quả lượt này.
  - `.scratch/phase3_reid_clean_20261203/` — worktree/output tạm, không phải artifact công bố.
- Independent review: reviewer không thấy lỗi thuật ngữ trong 8 định nghĩa và xác nhận chúng phù hợp với ADR; phạm vi rà soát gồm LOST, false reacquisition, Mask/Display FPS, Target/Target ID/Identity Anchor và verification. Reviewer không truy cập được Git diff nên đối chiếu theo danh sách thay đổi đã nêu; không có test chạy trong lượt review. Chưa merge/commit.

## 🐞 Vấn đề gặp phải & cách xử lý
- Không dùng các brackets 1 giây trong inventory làm ranh giới sự kiện chính xác. Báo lại số frame GT được gán, và giữ ranh giới reappearance là gần đúng cho đến khi xem tuần tự frame gốc.
- Đợt A/B đầu tiên của `01` ghi `git_dirty_code=true` vì ba ảnh kiểm tạm được tạo ở root của worktree. Đã chuyển ảnh vào `.scratch/`, bỏ toàn bộ output đợt đó và chạy lại 3 cặp; số trong bảng chỉ lấy từ lượt chạy sạch `git_dirty_code=false`.
- Owner xác nhận `02_remote_phone` f539: bên trái là target, bên phải là sai. Mã GT vẫn để nguyên; không tính f539 là GT-rỗng và chưa chấm mIoU frame này nếu chưa có silhouette do người gán. Cả hai cấu hình đều bám sai con chuột ở f539.
- `08_never_return` có 5 lần `reacquired` của object-ReID; f539 mask nằm trên khung cửa/tường. Owner đã chọn clip này làm no-return, nhưng thời điểm target rời khung chính xác vẫn pending.
- Làn test nhanh có một timeout ở kiểm tra provenance; chạy riêng kiểm tra đó thành công. Lint xanh, nhưng chưa ghi nhận full quick suite xanh.

## 📌 Việc cần làm tiếp (Next steps)
- [x] Chạy A/B 3 cặp xen kẽ trên `01`, `05`, `02`, `08`; giữ riêng từng run/provenance trong `.scratch/phase3_ab_n3/`.
- [ ] Nếu cần mIoU tại `02_remote_phone` f539, tạo silhouette GT do người gán qua công cụ GT hiện có; nếu không, loại riêng frame này khỏi thống kê GT-rỗng và giữ nguyên file GT.
- [ ] Rà tuần tự đoạn target rời khung trong `08` để chốt boundary; không sửa GT/seed âm thầm.
- [ ] Tính lại false mask/nhận nhầm chỉ trên frame có target-state đã xác nhận; báo riêng mIoU, độ trễ nhận lại, latency tìm kiếm và throughput toàn clip.
- [ ] Trước thay đổi kiến trúc/thuật toán, lập plan 3 góc nhìn và phản biện 2 vòng theo `AGENTS.md` §9.2; không triển khai chỉ từ smoke này.
- [ ] Ghi kết quả independent review glossary khi có; nếu cần merge thay đổi docs thì xử lý finding và gate còn đỏ trước.

## 📚 Tài liệu tham khảo
- `GLOSSARY.md`
- `docs/research/12-identity-gated-long-term-object-tracking-design.md`
- `docs/research/14-identity-benchmark-phase3-inventory.md`
- `docs/research/15-phase3-execution-status-and-gt-review.md`
- `docs/task/03-12-2026-lan-dau-cham-miou-phase3.md`
- ADR-0001, ADR-0002, ADR-0003, ADR-0004
