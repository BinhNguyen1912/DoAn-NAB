/**
 * SelectionCanvas — vẽ frame đầu của video, cho người dùng kéo chuột chọn ô VÀ click điểm dương/âm.
 *
 * Chức năng: hiển thị ảnh preview trên <canvas>, bắt sự kiện chuột:
 *   - KÉO chuột  → tạo ô chữ nhật (như cũ)
 *   - CLICK      → thêm điểm DƯƠNG (thuộc vật) ở chỗ vừa click
 *   - Ctrl/Shift/Alt + CLICK → thêm điểm ÂM (vùng bám sai: nền, cửa, tường cùng tông)
 * Input  : src, value (ô đang chọn), points (điểm prompt), onChange, onPointsChange.
 * Output : toạ độ ĐÃ QUY ĐỔI về pixel gốc của video.
 * Lưu ý  : toàn bộ toán học nằm ở `selection.ts` (hàm thuần, có test vitest), gồm cả
 *          `isClickNotDrag` — nếu coi mọi thao tác chuột là kéo thì một cú click sẽ tạo ô 0×0 và
 *          XOÁ MẤT ô đang chọn (lỗi cũ). Component này chỉ vẽ + nối sự kiện.
 *
 * Vì sao có điểm âm: ca thật 21-11, vật be trơn bị bám sang cửa/tường be cùng tông; đo mask-cos
 * vùng sai 0,752–0,989 vs ca đúng 0,905 ⇒ không có ngưỡng cos nào tách được (AGENTS §6). Cách chữa
 * rẻ nhất là để người dùng chỉ thẳng vùng sai ngay ở bước prompt.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import type { BBox } from '../api'
import {
  addPoint,
  boxFromPoints,
  clampPointInCanvas,
  clickToleranceImagePx,
  describeBox,
  describePoints,
  isClickNotDrag,
  isUsableBox,
  pointMergeRadiusImagePx,
  toImagePoint,
  type CanvasSize,
  type DisplayRect,
  type Point,
  type PromptPoint,
} from '../selection'

interface Props {
  src: string
  originalSize?: { width: number; height: number } | null
  disabled?: boolean
  value: BBox | null
  onChange: (box: BBox | null) => void
  /**
   * Điểm prompt dương/âm — TUỲ CHỌN vì đường job offline chưa nhận điểm: `SelectRequest` KHAI
   * `points` nhưng `routes.select_object` chỉ chuyển bbox xuống service (routes.py:124), tức gửi
   * điểm lên đó sẽ bị bỏ IM LẶNG. Đường LIVE đã nối đủ (API → bbox.json → live_tracking).
   */
  points?: PromptPoint[]
  onPointsChange?: (points: PromptPoint[]) => void
  /**
   * Ô vừa được CHỐT bằng một cú kéo (không phải bằng click điểm) — dùng để bắt đầu bám NGAY, không
   * cần nút "Bám đối tượng" thứ hai (yêu cầu 27-11: kéo xong là chạy realtime).
   *
   * Chỉ gọi khi `isUsableBox` đúng và chỉ MỘT lần cho mỗi cú kéo: `finish` được gọi từ cả
   * `onMouseUp` và `onMouseLeave`, nên nó đã tự chặn bằng `startRef.current = null`.
   */
  onBoxCommitted?: (box: BBox) => void
}

export function SelectionCanvas({
  src,
  value,
  onChange,
  originalSize,
  disabled = false,
  points = [],
  onPointsChange,
  onBoxCommitted,
}: Props): JSX.Element {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const imageRef = useRef<HTMLImageElement | null>(null)
  const startRef = useRef<Point | null>(null)
  const [draft, setDraft] = useState<BBox | null>(null)
  const [size, setSize] = useState<{ w: number; h: number } | null>(null)
  // 12-12: cỡ GỐC của video (header `X-Video-*`) — xem `useEffect` nạp ảnh.
  const originalWidth = originalSize?.width
  const originalHeight = originalSize?.height
  const [loiTai, setLoiTai] = useState<string | null>(null)

  const paint = useCallback((box: BBox | null, diem: PromptPoint[]) => {
    const canvas = canvasRef.current
    const img = imageRef.current
    if (!canvas || !img) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    if (box) {
      ctx.lineWidth = Math.max(2, canvas.width / 320)
      ctx.strokeStyle = onPointsChange ? '#ffd400' : '#f5231e'
      ctx.strokeRect(box.x, box.y, box.w, box.h)
      ctx.fillStyle = onPointsChange ? 'rgba(255, 212, 0, 0.15)' : 'rgba(245, 35, 30, 0.10)'
      ctx.fillRect(box.x, box.y, box.w, box.h)
    }
    // Điểm prompt: xanh = dương (vật), đỏ = âm (vùng KHÔNG phải vật).
    const r = Math.max(4, canvas.width / 140)
    for (const p of diem) {
      ctx.beginPath()
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2)
      ctx.fillStyle = p.label === 1 ? '#22c55e' : '#ef4444'
      ctx.fill()
      ctx.lineWidth = Math.max(1.5, r / 3)
      ctx.strokeStyle = '#ffffff'
      ctx.stroke()
      // Dấu + / − để người mù màu vẫn phân biệt được hai loại điểm.
      ctx.beginPath()
      ctx.lineWidth = Math.max(1.5, r / 3)
      ctx.strokeStyle = '#0b0b0b'
      ctx.moveTo(p.x - r / 2, p.y)
      ctx.lineTo(p.x + r / 2, p.y)
      if (p.label === 1) {
        ctx.moveTo(p.x, p.y - r / 2)
        ctx.lineTo(p.x, p.y + r / 2)
      }
      ctx.stroke()
    }
  }, [onPointsChange])

  // Nạp ảnh preview: canvas chỉ được render SAU khi biết kích thước thật của video.
  // Lý do (bug thật phát hiện bằng E2E 08-11): <canvas> chưa có width/height mặc định là
  // 300×150 → vừa nhấp nháy sai tỉ lệ, vừa làm boundingBox đổi giữa lúc kéo chuột ⇒ toạ độ lệch.
  // 12-12: ảnh preview được RESIZE phía server (cạnh dài ≤ 960 để video 4K không nổ RAM), nhưng
  // ô chọn luôn tính bằng **pixel VIDEO GỐC** (service kiểm bằng `probe_size`). Nếu lấy
  // `img.naturalWidth` làm hệ toạ độ thì trên video 4K ô lệch **4×** — và lỗi đó im lặng: ảnh
  // trông đúng, ô vẽ đúng chỗ người dùng thấy, chỉ có bbox gửi lên là sai.
  // ⇒ Dùng cỡ GỐC từ header `X-Video-Width/Height`; thiếu header (server cũ) thì lùi về natural.
  useEffect(() => {
    let huy = false
    let headers: Headers | null = null
    startRef.current = null
    setDraft(null)
    setSize(null)
    setLoiTai(null)
    imageRef.current = null
    const img = new Image()
    img.onload = () => {
      if (huy) return
      const wHeader = Number(headers?.get('X-Video-Width') ?? 0)
      const hHeader = Number(headers?.get('X-Video-Height') ?? 0)
      imageRef.current = img
      setSize(originalWidth && originalHeight
        ? { w: originalWidth, h: originalHeight }
        : wHeader > 0 && hHeader > 0
          ? { w: wHeader, h: hHeader }
          : { w: img.naturalWidth, h: img.naturalHeight },
      )
    }
    img.onerror = () => {
      // 12-12: trước đây `onerror` KHÔNG có handler ⇒ `size` mãi null ⇒ hiện "Đang tải khung
      // hình…" VĨNH VIỄN, người dùng tưởng app treo. Nay nói lỗi ra.
      if (!huy) setLoiTai(`Không tải được khung hình (${src})`)
    }
    // HEAD để lấy cỡ gốc TRƯỚC khi gán src (song song được nhưng cần header trước `onload`;
    // gán src sau khi HEAD xong để không phải chờ ảnh tải hai lần).
    if (originalWidth && originalHeight) img.src = src
    else void fetch(src, { method: 'HEAD' })
      .then((res) => {
        headers = res.headers
      })
      .catch(() => {
        headers = null          // server cũ / lỗi mạng ⇒ lùi về naturalWidth
      })
      .finally(() => {
        if (!huy) img.src = src
      })
    return () => {
      huy = true
      img.onload = null
      img.onerror = null
    }
  }, [src, originalWidth, originalHeight])

  // Vẽ lại khi ảnh sẵn sàng hoặc khi hộp chọn thay đổi (canvas đã mount ở lần render này)
  useEffect(() => {
    if (size) paint(draft ?? value, points)
  }, [size, value, draft, points, paint])

  const loading = size === null && !loiTai

  /** `rect` + `canvas` của lần tương tác này — cần để quy đổi ngưỡng click/kéo theo tỉ lệ hiển thị. */
  const geometryOf = (): { rect: DisplayRect; canvas: CanvasSize } | null => {
    const canvas = canvasRef.current
    if (!canvas) return null
    const r = canvas.getBoundingClientRect()
    return { rect: r, canvas: { width: canvas.width, height: canvas.height } }
  }

  const pointOf = (event: React.PointerEvent<HTMLCanvasElement>): Point => {
    const g = geometryOf()
    if (!g) return { x: 0, y: 0 }
    return toImagePoint(event.clientX, event.clientY, g.rect, g.canvas)
  }

  const onMouseDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (loading || disabled) return
    // Chỉ chuột TRÁI: chuột phải/giữa là thao tác "huỷ/ngữ cảnh" theo thói quen — nếu nhận thì một cú
    // right-click vô tình lại đặt ĐIỂM DƯƠNG (review độc lập 22-11, P1).
    if (!event.isPrimary || event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    event.preventDefault()
    const point = pointOf(event)
    startRef.current = point
    setDraft({ x: point.x, y: point.y, w: 0, h: 0 })
  }

  const onMouseMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!event.isPrimary || !startRef.current) return
    // Mất sự kiện mouseup (chuột ra ngoài cửa sổ, chuyển app) ⇒ `startRef` treo và lần di chuột sau
    // sẽ vẽ ô từ một điểm cũ. Không còn nút nào đang nhấn ⇒ bỏ trạng thái kéo.
    if (event.buttons === 0) {
      startRef.current = null
      setDraft(null)
      return
    }
    setDraft(boxFromPoints(startRef.current, pointOf(event)))
  }

  const finish = (event: React.PointerEvent<HTMLCanvasElement>) => {
    // Chỉ chuột TRÁI: nhả chuột phải/giữa giữa lúc đang kéo không được "chốt" ô hay điểm.
    if (!event.isPrimary || event.button !== 0) return
    const start = startRef.current
    if (!start) return
    const end = pointOf(event)
    startRef.current = null
    setDraft(null)

    // Không có hình học ⇒ KHÔNG làm gì. Trước đây nhánh này lặng lẽ dùng ngưỡng px ảnh cũ, tức
    // đúng cái bug P0 vẫn còn nằm sau một nhánh vô hình (review vòng 2, P3).
    const g = geometryOf()
    if (!g) return
    const nguong = clickToleranceImagePx(g.rect, g.canvas)
    if (isClickNotDrag(start, end, nguong)) {
      // CLICK = đặt ĐIỂM, không phải vẽ ô. Giữ nguyên ô đang có (trước đây click lạc xoá mất ô).
      // Ctrl/Shift/Alt/Meta = điểm ÂM (vùng bám sai); click thường = điểm DƯƠNG (thuộc vật).
      const am = event.ctrlKey || event.shiftKey || event.altKey || event.metaKey
      const banKinh = pointMergeRadiusImagePx(g.rect, g.canvas)
      // Kẹp vào TRONG khung: `engine.start` đòi `0 <= x < w`, điểm ở px cuối làm chết cả phiên live.
      const diem = clampPointInCanvas(end, g.canvas)
      onPointsChange?.(addPoint(points, { x: diem.x, y: diem.y, label: am ? 0 : 1 }, banKinh))
      return
    }
    // Kéo ngắn hơn `MIN_BOX_SIDE` px ẢNH: KHÔNG xoá ô đang có. Trước đây nó gọi `onChange(null)`,
    // mà `MIN_BOX_SIDE` là px ảnh trong khi ngưỡng click là CSS px ⇒ trên khung nhỏ hiển thị rộng có
    // một khoảng kéo (≈6,6–26,5 CSS px) làm MẤT ô (review vòng 2, P3). Muốn bỏ chọn thì đã có nút "Huỷ".
    const box = boxFromPoints(start, end)
    if (!disabled && isUsableBox(box)) {
      onChange(box)
      onBoxCommitted?.(box)
    }
  }

  return (
    <div className="canvas-wrap">
      {size && (
        <canvas
          ref={canvasRef}
          data-preview={src}
          width={size.w}
          height={size.h}
          onPointerDown={onMouseDown}
          onPointerMove={onMouseMove}
          onPointerUp={finish}
          onContextMenu={(event) => event.preventDefault()}
          onLostPointerCapture={() => {
            if (startRef.current) {
              startRef.current = null
              setDraft(null)
            }
          }}
        />
      )}
      {loading && <p className="hint">Đang tải khung hình…</p>}
      {loiTai && <p className="error" role="alert">{loiTai}</p>}
      <p className="hint" data-testid="bbox-hint">
        <strong>Kéo</strong> chuột vẽ ô quanh vật thể cần bám. Toạ độ đang chọn: {describeBox(value)}
      </p>
      {onPointsChange && (
        <p className="hint" data-testid="points-hint">
          <strong>Click</strong> = điểm <span style={{ color: '#22c55e' }}>dương</span> (thuộc vật) ·{' '}
          <strong>Ctrl/Shift/Alt + Click</strong> = điểm <span style={{ color: '#ef4444' }}>âm</span>{' '}
          (vùng bám <em>sai</em>: nền, cửa, tường cùng tông).
          <br />
          <em>Chỉ dùng khi mask TRÀN ra ngoài vật.</em> Đo 22-11 trên clip `binh2` (lỗi ở đó là mask
          HỤT): thêm điểm âm quanh ô <strong>không</strong> cải thiện mIoU, còn ở `image_size 512` với ô
          rộng thì <strong>giảm 0,074</strong>. Điểm đang đặt: {describePoints(points)}
        </p>
      )}
    </div>
  )
}
