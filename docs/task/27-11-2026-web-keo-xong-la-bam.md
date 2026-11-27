# Ngày 27-11-2026 — Web: kéo xong ô là bám NGAY (bỏ nút "Bám đối tượng")

## 🎯 Mục tiêu

Theo yêu cầu của người demo: trên giao diện web, **kéo chuột chọn vật xong là phiên bám chạy luôn**,
không phải bấm thêm nút "Bám đối tượng" nữa — một thao tác thay vì hai.

## 📥 Input

- Yêu cầu trực tiếp: *"làm UI nhanh rồi chọn vật, khi kéo xong là gọi để realtime, không cần nhấn btn
  bám"*.
- `web/src/components/LivePanel.tsx` (luồng raw → chọn ô → track), `web/src/components/SelectionCanvas.tsx`
  (bắt sự kiện chuột), `web/src/selection.ts` (hàm thuần: `isClickNotDrag`, `isUsableBox`).
- `scripts/e2e_web.js` — E2E Playwright đang **bấm chính nút đó** ở 2 chỗ (dòng ~262, ~357 + câu kiểm
  ở ~570) ⇒ phải sửa theo hành vi mới, không được để test xanh trên hành vi đã bỏ.

## 🔨 Công việc đã thực hiện

1. `SelectionCanvas.tsx` — thêm prop `onBoxCommitted?: (box) => void`, gọi **sau** `onChange(box)` khi
   `isUsableBox` đúng (tức chỉ cú KÉO thật, không phải click đặt điểm). `finish` đã tự chặn gọi 2 lần
   bằng `startRef.current = null` nên `mouseup` + `mouseleave` không bắn 2 lần.
2. `LivePanel.tsx`:
   - `onTrack(chosen?: BBox | null)` nhận **ô vừa chốt qua tham số** — `box` state còn cũ vì `setState`
     bất đồng bộ; nếu đọc state thì dễ gửi ô của lần kéo TRƯỚC.
   - cờ `startingRef` chặn gọi trùng `/api/live/start` (gọi trùng = 409 `LiveBusy` + banner lỗi).
   - **bỏ nút "Bám đối tượng"**, thay bằng gợi ý `data-testid="auto-track-hint"`; giữ "Xoá điểm cuối"
     và "Huỷ".
   - cập nhật docstring đầu file (luồng mới).
3. `scripts/e2e_web.js` — dựng lại thứ tự cho khớp hành vi mới:
   - chặn `**/api/live/start` **trước mọi thao tác chuột**, đếm số lần gọi (`startGoi`);
   - kiểm nút "Bám đối tượng" **đã bị bỏ** (`count() === 0`) + có gợi ý mới;
   - điểm dương/âm đặt **trước** khi kéo (click không cần ô) — payload vẫn phải có `bbox` + `points`;
   - kiểm thêm: cú "rung 2 px" **không** gọi `/live/start`; cú kéo gọi **đúng 1 lần**.
4. `README.md` — luồng trên giao diện (kéo xong là bám ngay, điểm dương/âm đặt trước khi kéo).
5. Cài bổ sung vào `.venv` (uv): `fastapi`, `uvicorn[standard]`, `httpx`, `python-multipart` (đúng
   `requirements.txt`) — `./run e2e` cần `uvicorn` để dựng server; trước đó venv thiếu nên **không thể
   chạy E2E**. Sau khi cài, 5 file test API vốn đỏ 57 ERROR + 16 FAILED đã xanh: **180 passed** (55 s).

## 📤 Output / Kết quả

- **E2E Playwright thật: PASS — 64 ✓ / 0 ✗** (`./run e2e`, Chrome trên Windows lái từ WSL). Ba câu
  kiểm mới đều xanh:
  - `nút "Bám đối tượng" đã bị bỏ` — số nút = 0
  - `nhấn-nhả rung 2 px KHÔNG tạo ô và KHÔNG kích hoạt bám` — số lần gọi `/live/start` = 0
  - `kéo xong ô gọi /live/start ĐÚNG MỘT lần` — số lần gọi = 1; payload
    `{"mode":"track","bbox":{...},"points":[{...âm},{...dương}]}` đi hết chuỗi UI → API.
- `npx tsc --noEmit` sạch; `npx vitest run` = **102 passed**; `node --check scripts/e2e_web.js` OK.
- Làn nhanh Python (`pytest -m "not slow"`) sau khi cài đủ gói API: **2 289 passed, 2 skipped,
  6 deselected** (499 s) — làn nhanh **xanh lần đầu trên máy này**.
- `web/dist` được build lại trong `./run e2e` (18:50 hôm nay) ⇒ hết cảnh báo "dist CŨ hơn web/src" của
  `./run democheck`.
- File thay đổi:
  - `web/src/components/SelectionCanvas.tsx` — prop `onBoxCommitted`.
  - `web/src/components/LivePanel.tsx` — tự bám khi chốt ô, bỏ nút, chặn gọi trùng.
  - `scripts/e2e_web.js` — thứ tự mới + 3 câu kiểm mới.
  - `README.md` — luồng giao diện.
  - `docs/task/27-11-2026-web-keo-xong-la-bam.md` — log này.

## 🐞 Vấn đề gặp phải & cách xử lý

1. **E2E cũ bấm chính cái nút vừa bỏ.** Không sửa thì E2E sẽ timeout ở `getByRole('button', …)`; sửa
   bằng cách đổi THỨ TỰ (điểm trước, kéo sau) chứ không xoá câu kiểm — payload vẫn được chứng minh có
   cả `bbox` lẫn `points`.
2. **Bẫy "gọi 2 lần":** `finish` của canvas chạy từ cả `mouseup` và `mouseleave`. Đã chặn bằng
   `startingRef` + test E2E đếm đúng 1 lần gọi. Nếu không chặn, lần gọi thứ hai nhận 409 `LiveBusy` và
   người dùng thấy banner lỗi ngay sau khi bám thành công.
3. **Mất khả năng chỉnh ô trước khi bám** (trước đây kéo nhiều lần rồi mới bấm nút). Hành vi mới: kéo
   là chạy; muốn đổi ô thì bấm "Chọn đối tượng để bám" lần nữa. Điểm dương/âm vẫn dùng được bằng cách
   click TRƯỚC khi kéo (click không cần ô) — đã ghi trong gợi ý trên UI và trong README.
4. **`./run e2e` không chạy được vì `.venv` thiếu `uvicorn`** (thiếu cả `fastapi/httpx`). Đây là gói
   trong `requirements.txt` nhưng chưa được cài; đã cài bằng `uv pip install --python ./.venv/bin/python`.
   Cài xong vẫn còn 57 ERROR: FastAPI cần thêm **`python-multipart`** cho `multipart/form-data` (cũng có
   trong `requirements.txt`) ⇒ cài nốt, test API mới xanh.

## 📌 Việc cần làm tiếp (Next steps)

- [ ] Cân nhắc cho phép **kéo lại để chỉnh ô** mà không khởi động phiên mới (vd. giữ nút "Bám" chỉ hiện
      khi ô đã có và người dùng đã kéo ≥ 2 lần) — hiện tại kéo là chạy ngay, đúng yêu cầu nhưng cứng.
- [ ] Đường web vẫn còn nhãn `NGHI` + banner (`src/live_tracking.py`) — xem
      `docs/task/27-11-2026-bo-chu-nghi-khoi-hud.md`.

## 📚 Tài liệu tham khảo

- `docs/task/21-11-2026-ui-cham-diem-prompt-tren-canvas.md` — vì sao có điểm dương/âm trên canvas.
- `docs/task/13-11-2026-ui-moi-va-tu-dong-do-nguon.md` — danh sách label/testid mà E2E đang khoá.
- `docs/task/08-11-2026-web-fastapi-react-va-tang-runner.md` — luồng `mode=track` + bbox.
- `web/src/selection.ts` — `isClickNotDrag`, `isUsableBox` (ngưỡng click/kéo ở không gian người dùng).
