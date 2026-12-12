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

import { useEffect, useRef, useState } from 'react'

import type { VideoInfo } from '../api'
import { taoBoGop } from '../timeline'
import { canScrub, clampFrame, frameLabel, maxFrameIndex } from '../timeline'

interface Props {
  info: VideoInfo | null
  frame: number
  onFrame: (frame: number) => void
  /** Khoá thanh tua khi job đang chạy (đổi frame giữa phiên là vô nghĩa và gây tải). */
  disabled?: boolean
}

/**
 * Chờ bao lâu sau lần kéo CUỐI mới gọi `onFrame` (ms).
 *
 * Vì sao BẮT BUỘC (đo 12-12): mỗi `onFrame` = một request `/preview` = mở `VideoCapture` mới.
 * `input type=range` phát `onChange` theo TỪNG pixel kéo ⇒ kéo 1 giây sinh ~30 request.
 *   video 640×480 : 11,3 ms/ảnh  ⇒ 30 request = 339 ms (chịu được)
 *   video 4K      : **153,8 ms/ảnh + 5,3 MB + 32 MB RAM** ⇒ 30 request = 4,6 s VÀ ramp RAM
 * Trước khi có debounce, kéo trên clip 4K làm threadpool (40 token) nghẽn ⇒ cả
 * `GET /api/jobs` (poll 1 s) cũng chậm theo ⇒ **UI đứng**.
 */
const TREO_MS = 120

export function FrameTimeline({ info, frame, onFrame, disabled = false }: Props): JSX.Element | null {
  // Giá trị ĐANG KÉO, hiện ngay trên slider; `onFrame` chỉ gọi sau `TREO_MS` im lặng.
  // Tách làm hai state: nếu dùng chung thì slider "giật" về vị trí cũ mỗi lần cha re-render.
  const [dangKeo, setDangKeo] = useState<number | null>(null)
  const chot = useRef(onFrame)
  chot.current = onFrame
  // Bộ gộp nằm ở `timeline.taoBoGop` (hàm thuần, CÓ TEST) — repo không có jsdom nên logic đặt
  // trong component là logic không ai canh.
  const gop = useRef<ReturnType<typeof taoBoGop<number>> | null>(null)
  if (gop.current === null) {
    gop.current = taoBoGop<number>((gia) => {
      chot.current(gia)
      setDangKeo(null)
    }, TREO_MS)
  }
  useEffect(() => () => gop.current?.huy(), [])

  const datFrame = (gia: number): void => {
    setDangKeo(gia)
    gop.current?.dat(gia)
  }

  // Không có thông tin video ⇒ KHÔNG vẽ slider. Vẽ slider 1 nấc (max=0) thì nó trông như tính
  // năng hỏng: người dùng kéo mà không có gì xảy ra, không biết vì sao.
  if (!canScrub(info)) return null

  const max = maxFrameIndex(info)
  const hienTai = clampFrame(dangKeo ?? frame, info)
  // Nút ±1/±10 phải đi NGAY (một cú bấm = một request, không phải kéo) — debounce ở đây sẽ làm
  // bấm 3 lần liền chỉ nhảy 1 nấc.
  const buoc = (delta: number): void => {
    gop.current?.huy()
    setDangKeo(null)
    chot.current(clampFrame(hienTai + delta, info))
  }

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
          onChange={(event) => datFrame(clampFrame(event.target.value, info))}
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
