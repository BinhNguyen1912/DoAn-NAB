/**
 * FrameStrip — lưới ảnh mẫu để người dùng THẤY frame nào có vật rồi bấm nhảy tới đó.
 *
 * Chức năng: gọi `/thumbnails` một lần, hiện lưới ảnh nhỏ, bấm ảnh nào thì nhảy slider tới `index`
 * của ảnh đó.
 * Input  : jobId, onPick(index), disabled.
 * Output : JSX; **không render gì** khi không lấy được ảnh (kèm lý do ở `hint`).
 * Lưu ý  : mỗi ảnh PHẢI mang `index` do backend trả — không tự suy `i*(frames-1)/(n-1)`: lệch một
 *          nấc là người dùng bấm vào ảnh frame 200 rồi vẽ ô trên frame thật sự khác (đúng lỗi đã
 *          vá ở `--start-frame`).
 *
 * Vì sao lưới ảnh chứ không phải "tự tìm frame có vật":
 *   - Đo 12-12: YOLO-World trả **0 box** trên `clip_be2` (clip chủ lực) với 3 mô tả, và detect mất
 *     **327 ms/frame** ⇒ quét 400 frame = 131 s để ra một gợi ý SAI.
 *   - Lấy 16 ảnh mẫu: **239 ms / 645 KB** (đo) ⇒ rẻ hơn ~500× và người dùng tự quyết.
 */

import { useEffect, useState } from 'react'

import { thumbnailsUrl, type Thumbnail } from '../api'

interface Props {
  jobId: string
  onPick: (index: number) => void
  disabled?: boolean
}

export function FrameStrip({ jobId, onPick, disabled = false }: Props): JSX.Element | null {
  const [items, setItems] = useState<Thumbnail[] | null>(null)
  const [lyDo, setLyDo] = useState<string | null>(null)

  useEffect(() => {
    let huy = false
    setItems(null)
    setLyDo(null)
    void fetch(thumbnailsUrl(jobId))
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`HTTP ${res.status}`))))
      .then((body: { items?: Thumbnail[]; ly_do?: string }) => {
        if (huy) return
        setItems(body.items ?? [])
        setLyDo(body.ly_do ?? null)
      })
      .catch((err: Error) => {
        if (!huy) setLyDo(`Không tải được lưới ảnh (${err.message})`)
      })
    return () => {
      huy = true
    }
  }, [jobId])

  if (lyDo) {
    // Nói LÝ DO thay vì im lặng: nếu không, người dùng thấy mất một tính năng mà không biết vì sao.
    return <p className="hint" data-testid="frame-strip-loi">Lưới ảnh: {lyDo}</p>
  }
  if (items === null) {
    return <p className="hint" data-testid="frame-strip-dang-tai">Đang tải lưới ảnh…</p>
  }
  if (items.length === 0) {
    return null
  }

  return (
    <div className="frame-strip" data-testid="frame-strip">
      <p className="hint" style={{ marginTop: 0 }}>
        Bấm ảnh có vật để nhảy tới frame đó
      </p>
      <div className="frame-strip-grid">
        {items.map((it) => (
          <button
            key={it.index}
            type="button"
            className="frame-strip-item"
            title={`frame ${it.index}`}
            data-frame={it.index}
            disabled={disabled}
            onClick={() => onPick(it.index)}
          >
            <img src={`data:image/jpeg;base64,${it.jpeg}`} alt={`frame ${it.index}`} loading="lazy" />
            <span>{it.index}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
