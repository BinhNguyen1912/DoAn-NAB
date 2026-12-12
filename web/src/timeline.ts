/**
 * timeline.ts — toán học của THANH TUA video upload (hàm THUẦN, test bằng vitest).
 *
 * Chức năng: quy đổi giữa "vị trí slider" và "số frame", và chặn các ca biên mà nếu để component
 * tự xử sẽ ra số vô nghĩa (chia 0, frame âm, vượt tổng).
 * Input  : VideoInfo (backend trả), giá trị slider.
 * Output : toạ độ frame / nhãn hiển thị.
 * Lưu ý  : `frames` phải > 0 — backend trả `null` khi không đọc được, và UI phải ẨN thanh tua
 *          trong ca đó thay vì vẽ slider 1 nấc. Đây là bẫy "0 ≠ chưa đo" của AGENTS §6.
 */

import type { VideoInfo } from './api'

/**
 * Số nấc thật của slider = `frames - 1` (frame cuối là `frames - 1`, không phải `frames`).
 *
 * Vì sao cần hàm riêng: `frames = 1` (video 1 frame, hoặc ảnh) cho `max = 0` và `<input range>`
 * với `max=0` bị trình duyệt coi là hỏng — nó vẫn vẽ nhưng mọi thao tác ra 0.
 */
export function maxFrameIndex(info: VideoInfo | null): number {
  if (!info || !Number.isFinite(info.frames) || info.frames <= 0) return 0
  return Math.max(0, Math.floor(info.frames) - 1)
}

/**
 * Có dựng được thanh tua không. `false` ⇒ UI phải ẩn hẳn (không vẽ slider chết).
 *
 * Ngưỡng là **≥ 2 frame**: 1-frame thì kéo cũng chỉ ra frame 0 ⇒ thanh tua vô nghĩa, chỉ tốn chỗ.
 */
export function canScrub(info: VideoInfo | null): boolean {
  return Boolean(info && Number.isFinite(info.frames) && info.frames >= 2)
}

/**
 * Kẹp chỉ số frame vào `[0, max]`. Dùng cho cả slider lẫn nút ±1 bước.
 *
 * Không viết inline trong component: `input type=range` cho CHUỖI, còn `Number("")` là `0` —
 * cộng thêm việc người dùng kéo ra ngoài biên trên thiết bị cảm ứng, nên cần một chỗ kẹp duy nhất.
 */
export function clampFrame(value: number | string, info: VideoInfo | null): number {
  const so = typeof value === 'string' ? Number.parseInt(value, 10) : Math.trunc(Number(value))
  if (!Number.isFinite(so)) return 0
  return Math.min(Math.max(0, so), maxFrameIndex(info))
}

/**
 * Nhãn thời gian của một frame: `m:ss` (dưới 1 giờ) hoặc `h:mm:ss`.
 *
 * **Cảnh báo phải nói kèm khi hiển thị số này:** `fps` là fps DANH NGHĨA. Video VFR (điện thoại
 * quay, màn hình ghi) có fps trung bình sai ⇒ nhãn giây chỉ là XẤP XỈ. Thứ chính xác là SỐ FRAME,
 * nên UI luôn hiện "frame N / tổng" bên cạnh, đừng chỉ hiện giây.
 */
export function formatTimecode(frame: number, fps: number): string {
  const giay = fps > 0 ? frame / fps : 0
  const tong = Math.max(0, Math.round(giay))
  const gio = Math.floor(tong / 3600)
  const phut = Math.floor((tong % 3600) / 60)
  const gi = tong % 60
  const hai = (n: number): string => String(n).padStart(2, '0')
  return gio > 0 ? `${gio}:${hai(phut)}:${hai(gi)}` : `${phut}:${hai(gi)}`
}

/**
 * Nhãn đầy đủ cho dòng dưới slider: `frame 123 / 444 · 0:04`.
 *
 * Tách khỏi component để test được: đây là câu DUY NHẤT nói người dùng đang ở đâu, và nó phải
 * khớp với frame thật sự được gửi lên `/preview?index=`.
 */
export function frameLabel(frame: number, info: VideoInfo | null): string {
  if (!info || info.frames <= 0) return ''
  const f = clampFrame(frame, info)
  return `frame ${f} / ${info.frames - 1} · ${formatTimecode(f, info.fps)}`
}
