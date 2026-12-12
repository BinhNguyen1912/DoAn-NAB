/**
 * FrameTimeline — thanh tua video upload để TÌM FRAME CÓ VẬT rồi chọn ô ở đó.
 *
 * Chức năng: slider theo SỐ FRAME (không theo giây — xem ghi chú ở `timeline.ts`), nút ±1 và ±10
 * frame, nhãn "frame N / tổng · m:ss".
 * Input  : info (VideoInfo từ backend), frame (đang chọn), onFrame (callback).
 * Output : JSX; **không render gì** khi backend không đọc được video hoặc video chỉ có 1 frame.
 * Lưu ý  : hoàn toàn không gọi API — App giữ `frame` rồi truyền vào `SelectionCanvas` qua `src`.
 *          Tách khỏi SelectionCanvas để không trộn "toán vẽ ô" với "điều hướng thời gian".
 */

import type { VideoInfo } from '../api'
import { canScrub, clampFrame, frameLabel, maxFrameIndex } from '../timeline'

interface Props {
  info: VideoInfo | null
  frame: number
  onFrame: (frame: number) => void
  /** Khoá thanh tua khi job đang chạy (đổi frame giữa phiên là vô nghĩa và gây tải). */
  disabled?: boolean
}

export function FrameTimeline({ info, frame, onFrame, disabled = false }: Props): JSX.Element | null {
  // Không có thông tin video ⇒ KHÔNG vẽ slider. Vẽ slider 1 nấc (max=0) thì nó trông như tính
  // năng hỏng: người dùng kéo mà không có gì xảy ra, không biết vì sao.
  if (!canScrub(info)) return null

  const max = maxFrameIndex(info)
  const hienTai = clampFrame(frame, info)
  const buoc = (delta: number): void => onFrame(clampFrame(hienTai + delta, info))

  return (
    <div className="timeline" data-testid="frame-timeline">
      <label htmlFor="frame-range" className="timeline-label">
        Tua để tìm frame có vật
      </label>
      <div className="timeline-controls">
        <button type="button" onClick={() => buoc(-10)} disabled={disabled || hienTai === 0}
                aria-label="Lùi 10 frame">
          «10
        </button>
        <button type="button" onClick={() => buoc(-1)} disabled={disabled || hienTai === 0}
                aria-label="Lùi 1 frame">
          ‹
        </button>
        <input
          id="frame-range"
          type="range"
          min={0}
          max={max}
          step={1}
          value={hienTai}
          disabled={disabled}
          onChange={(event) => onFrame(clampFrame(event.target.value, info))}
        />
        <button type="button" onClick={() => buoc(1)} disabled={disabled || hienTai === max}
                aria-label="Tiến 1 frame">
          ›
        </button>
        <button type="button" onClick={() => buoc(10)} disabled={disabled || hienTai === max}
                aria-label="Tiến 10 frame">
          10»
        </button>
      </div>
      <p className="hint timeline-pos" data-testid="frame-label">
        {frameLabel(hienTai, info)}
      </p>
    </div>
  )
}
