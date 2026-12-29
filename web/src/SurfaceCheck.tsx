// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { Camera, ChevronDown, ImagePlus } from 'lucide-react'
import { docs, fa } from './data'
import { inspectSurface, MAX_SIDE, type Inspection } from './surface'
import { splits as fractureScores } from '../../docs/open-data/fracture.json'
import { runVision } from './runVision'
import type { Scope } from './vision'
import './surface.css'

type Location = { lat: number; lon: number }
type Point = { x: number; y: number }
type Crop = Point & { w: number; h: number }
type Review = { source: ImageData; overlay: ImageData; regions: number; model?: boolean }
const bottom = { x: 0, y: 0.5, w: 1, h: 0.5 }
const full = { x: 0, y: 0, w: 1, h: 1 }
const center = { x: 0.5, y: 0.5 }
const messages: Record<NonNullable<Inspection['reason']>, string> = {
  small: 'برش کوچک است. محدودهٔ بزرگ‌تری انتخاب کنید.',
  contrast: 'تفاوت تیرگی و روشنی کم است. عکس واضح‌تری بگیرید.',
  exposure: 'نور یا شفافیت تصویر مناسب نیست. عکس دیگری بگیرید.',
  texture: 'بافت کف بسیار شلوغ است. بخش کوچک‌تری را امتحان کنید.',
  soft: 'جزئیات کافی نیست. فوکوس عکس را بررسی کنید.',
}

function resize(canvas: HTMLCanvasElement, w: number, h: number, limit: number) {
  const scale = Math.min(1, limit / Math.max(w, h))
  canvas.width = Math.max(1, Math.round(w * scale))
  canvas.height = Math.max(1, Math.round(h * scale))
  const ctx = canvas.getContext('2d')
  if (!ctx) throw Error('Canvas unavailable')
  return ctx
}

async function readPhoto(file: File) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 16 * 1024 * 1024)
    throw Error('Unsupported input')
  const bitmap = await createImageBitmap(file)
  try {
    if (bitmap.width * bitmap.height > 32_000_000) throw Error('Oversize photo')
    const photo = document.createElement('canvas')
    const ctx = resize(photo, bitmap.width, bitmap.height, 2048)
    ctx.drawImage(bitmap, 0, 0, photo.width, photo.height)
    return photo
  } finally {
    bitmap.close()
  }
}

function readCrop(photo: HTMLCanvasElement, crop: Crop) {
  const canvas = document.createElement('canvas')
  const w = crop.w * photo.width
  const h = crop.h * photo.height
  const ctx = resize(canvas, w, h, MAX_SIDE)
  ctx.drawImage(photo, crop.x * photo.width, crop.y * photo.height, w, h, 0, 0, canvas.width, canvas.height)
  return ctx.getImageData(0, 0, canvas.width, canvas.height)
}

function renderMask(source: ImageData, result: Inspection): Review | string {
  if (result.reason !== null) return messages[result.reason]
  const overlay = new ImageData(source.data.slice(), source.width, source.height)
  for (let i = 0; i < result.mask.length; i++) {
    if (result.mask[i]) {
      overlay.data[4 * i] = 255
      overlay.data[4 * i + 1] = 112
      overlay.data[4 * i + 2] = 18
    }
  }
  return { source, overlay, regions: result.regions }
}

// Remount on point change so a photo cannot follow the selection to another location.
export default function SurfaceCheck({ lat, lon }: Location) {
  return <Inspector key={lat + ':' + lon} lat={lat} lon={lon} />
}

function Inspector({ lat, lon }: Location) {
  const gallery = useRef<HTMLInputElement>(null)
  const camera = useRef<HTMLInputElement>(null)
  const preview = useRef<HTMLCanvasElement>(null)
  const request = useRef(0)
  const worker = useRef<Worker | null>(null)
  const [mode, setMode] = useState<'lines' | 'mlp' | 'onnx'>('lines')
  const [scope, setScope] = useState<Scope>('scene')
  const [cpu, setCpu] = useState(false)
  const cancel = useRef<(() => void) | undefined>(undefined)
  const [busy, setBusy] = useState(false)
  const [photo, setPhoto] = useState<HTMLCanvasElement>()
  const [crop, setCrop] = useState<Crop>(bottom)
  const [anchor, setAnchor] = useState<Point>()
  const [cursor, setCursor] = useState<Point>()
  const [review, setReview] = useState<Review>()
  const [highlight, setHighlight] = useState(true)
  const [message, setMessage] = useState('')

  useEffect(() => () => {
    request.current++
    cancel.current?.()
    cancel.current = undefined
    worker.current?.terminate()
  }, [])

  function select(area: Crop) {
    cancel.current?.()
    cancel.current = undefined
    worker.current?.terminate()
    worker.current = null
    setBusy(false)
    setCrop(area)
    setAnchor(undefined)
    setCursor(undefined)
    setReview(undefined)
    setMessage('')
  }
  function clear() {
    request.current++
    setPhoto(undefined)
    select(mode === 'onnx' && scope === 'scene' ? full : bottom)
  }
  async function load(input: HTMLInputElement) {
    const file = input.files?.[0]
    input.value = ''
    if (!file) return
    clear()
    const ticket = request.current
    setMessage('در حال آماده‌سازی عکس…')
    try {
      const image = await readPhoto(file)
      if (ticket !== request.current) return
      setPhoto(image)
      setMessage('')
    } catch {
      if (ticket === request.current)
        setMessage('عکس باز نشد. از JPEG، PNG یا WebP تا ۱۶ مگابایت و ۳۲ مگاپیکسل استفاده کنید.')
    }
  }

  useEffect(() => {
    const canvas = preview.current
    if (!photo || !canvas) return
    if (review) {
      const { width, height } = review.source
      resize(canvas, width, height, MAX_SIDE).putImageData(highlight ? review.overlay : review.source, 0, 0)
      return
    }
    const ctx = resize(canvas, photo.width, photo.height, MAX_SIDE)
    const { width: w, height: h } = canvas
    ctx.drawImage(photo, 0, 0, w, h)
    ctx.fillStyle = '#061320aa'
    ctx.rect(0, 0, w, h)
    ctx.rect(crop.x * w, crop.y * h, crop.w * w, crop.h * h)
    ctx.fill('evenodd')
    ctx.lineWidth = Math.max(1, w / 170)
    ctx.strokeStyle = '#58ebce'
    ctx.strokeRect(crop.x * w, crop.y * h, crop.w * w, crop.h * h)
    for (const point of [anchor, cursor]) {
      if (!point) continue
      ctx.fillStyle = point === anchor ? '#ffbd5a' : '#fff'
      ctx.beginPath()
      ctx.arc(point.x * w, point.y * h, w / 46, 0, Math.PI * 2)
      ctx.fill()
    }
  }, [photo, crop, anchor, cursor, review, highlight])

  function choose(e: MouseEvent<HTMLButtonElement>) {
    const rect = preview.current!.getBoundingClientRect()
    const next = e.detail === 0 ? (cursor ?? center) : {
      x: (e.clientX - rect.left) / rect.width,
      y: (e.clientY - rect.top) / rect.height,
    }
    if (next.x < 0 || next.y < 0 || next.x > 1 || next.y > 1) return
    if (!anchor) {
      setMessage('')
      setAnchor(next)
      setCursor(undefined)
      return
    }
    const w = Math.abs(anchor.x - next.x), h = Math.abs(anchor.y - next.y)
    if (w * photo!.width < 64 || h * photo!.height < 64) {
      setMessage(messages.small)
      return
    }
    select({ x: Math.min(anchor.x, next.x), y: Math.min(anchor.y, next.y), w, h })
  }

  function move(e: KeyboardEvent<HTMLButtonElement>) {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowDown', 'ArrowUp'].includes(e.key)) return
    e.preventDefault()
    const clamp = (x: number) => Math.max(0, Math.min(1, x))
    const { x, y } = cursor ?? anchor ?? center
    setCursor({
      x: clamp(x + (e.key === 'ArrowLeft' ? -0.05 : e.key === 'ArrowRight' ? 0.05 : 0)),
      y: clamp(y + (e.key === 'ArrowUp' ? -0.05 : e.key === 'ArrowDown' ? 0.05 : 0)),
    })
  }

  function finish(source: ImageData, inspection: Inspection) {
    const result = renderMask(source, inspection)
    if (typeof result === 'string') {
      setMessage('نتیجه نامشخص است. ' + result)
      return
    }
    setReview(result)
    setHighlight(true)
    setMessage(result.regions
      ? fa(result.regions) + ' ناحیه با خطوط تیره برای بازبینی پیدا شد. درز و سایه هم ممکن است شبیه ترک باشند.'
      : 'خط باریکی پیدا نشد. ممکن است خرابی در این تصویر دیده نشود.')
  }

  function analyzeModel(source: ImageData) {
    if (Math.min(source.width, source.height) < 128) return setMessage(messages.small)
    let min = 255, max = 0
    for (let i = 0; i < source.data.length; i += 4) {
      if (source.data[i+3] < 250) return setMessage(messages.exposure)
      const level = (source.data[i] + source.data[i+1] + source.data[i+2])/3
      min = Math.min(level, min)
      max = Math.max(level, max)
    }
    if (max - min < 24) return setMessage(messages.contrast)
    setBusy(true)
    cancel.current = runVision(source, scope, cpu,
      provider => setMessage(provider === 'webgpu' ? 'در حال اجرای WebGPU روی دستگاه…' : 'در حال اجرای WebAssembly روی دستگاه…'),
      result => {
        setBusy(false)
        if (!result) return setMessage('بارگیری یا اجرای مدل ممکن نشد. اتصال و پشتیبانی مرورگر را بررسی کنید.')
        const engine = result.provider === 'webgpu' ? 'WebGPU' : 'WebAssembly'
        setReview({ source, overlay: result.overlay, regions: 0, model: true })
        setHighlight(true)
        const zone = scope === 'scene' ? result.pavement : result.pixels
        if (!zone) return setMessage(engine + ' · سطح معبر تشخیص داده نشد. محدودهٔ کف را دستی انتخاب کنید.')
        const area = scope === 'scene' ? 'سطح احتمالی معبر ' + fa(100*zone/result.pixels, 1) + '٪ قاب · ' : ''
        setMessage(engine + ' · ' + area + (result.cracks
          ? fa(result.cracks) + ' پیکسل مشکوک به ترک در شبکهٔ ۵۱۲ × ۵۱۲. درز و سایه را بررسی کنید.'
          : 'نشانه‌ای بالاتر از آستانه پیدا نشد. سلامت مسیر تأیید نشده است.'))
      })
  }

  function analyze() {
    if (!photo || busy) return
    const source = readCrop(photo, crop)
    if (mode === 'onnx') return analyzeModel(source)
    if (mode === 'lines') return finish(source, inspectSurface(source))
    setBusy(true)
    setMessage('در حال بررسی عکس روی دستگاه…')
    const failed = () => {
      select(crop)
      setMessage('اجرای مدل ممکن نشد. روش خطوط تیره را امتحان کنید.')
    }
    try {
      const job = new Worker(new URL('./crack.worker.ts', import.meta.url), { type: 'module' })
      worker.current = job
      job.onmessage = (e: MessageEvent<Inspection>) => {
        if (worker.current !== job) return
        job.terminate()
        worker.current = null
        setBusy(false)
        finish(source, e.data)
      }
      job.onerror = job.onmessageerror = () => { if (worker.current === job) failed() }
      job.postMessage(source)
    } catch {
      failed()
    }
  }

  return (
    <details className="surface-check" onToggle={(e) => { if (!e.currentTarget.open) clear() }}>
      <summary><Camera size={17} /> بررسی عکس کف پیاده‌رو <ChevronDown size={15} /></summary>
      <p>عکس همین نقطه را انتخاب کنید. تحلیل موقت در مرورگر انجام می‌شود و عکس ارسال نمی‌شود.</p>
      <bdi dir="ltr">{lat.toFixed(5)}, {lon.toFixed(5)}</bdi>
      <input hidden type="file" accept="image/jpeg,image/png,image/webp" ref={gallery}
        onChange={(e) => load(e.currentTarget)} />
      <input hidden type="file" accept="image/jpeg,image/png,image/webp" capture="environment" ref={camera}
        onChange={(e) => load(e.currentTarget)} />
      <div className="surface-row">
        <button type="button" onClick={() => gallery.current?.click()}><ImagePlus size={16} /> انتخاب عکس</button>
        <button type="button" onClick={() => camera.current?.click()}><Camera size={16} /> دوربین</button>
      </div>
      {photo && <>
        <div className="surface-row" role="group" aria-label="روش بررسی عکس">
          <button type="button" aria-pressed={mode === 'lines'}
            onClick={() => { select(crop); setMode('lines') }}>خطوط تیره</button>
          <button type="button" aria-pressed={mode === 'mlp'}
            onClick={() => { select(crop); setMode('mlp') }}>مدل آموزش‌دیده</button>
          <button type="button" aria-pressed={mode === 'onnx'} data-testid="local-onnx"
            onClick={() => { select(full); setScope('scene'); setMode('onnx') }}>مدل تهران · ONNX</button>
        </div>
        {mode === 'onnx' && <>
          <div className="surface-row" role="group" aria-label="ورودی شبکه">
            <button type="button" aria-pressed={scope === 'scene'}
              onClick={() => { select(full); setScope('scene') }}>نمای مسیر</button>
            <button type="button" aria-pressed={scope === 'surface'}
              onClick={() => { select(bottom); setScope('surface') }}>برش دستی کف</button>
          </div>
          <p>{scope === 'scene'
            ? 'فیروزه‌ای محدودهٔ احتمالی معبر است و نارنجی نشانه‌های ترک داخل آن. مدل ممکن است سواره‌رو را با پیاده‌رو اشتباه بگیرد.'
            : 'فقط کف را انتخاب کنید. مدل ترک بدون تشخیص محدودهٔ معبر اجرا می‌شود.'}
            {' '}مدل در آزمون نانجینگ فقط {fa(fractureScores.test.recall*100, 1)}٪ پیکسل‌های ترک را پیدا کرد. اعتبارسنجی میدانی تهران انجام نشده است.</p>
          {!review && <>
            <label><input type="checkbox" checked={cpu} disabled={busy} onChange={e => setCpu(e.target.checked)}/> فقط پردازندهٔ مرکزی</label>
            <p>بارگیری اولیهٔ موتور محلی حدود ۱۵ تا ۳۰ مگابایت است.</p>
          </>}
        </>}
        {mode === 'mlp' && <p>مدل با عکس‌های واقعی سطوح مختلف آموزش دیده است. دقت آن در تهران مشخص نیست.{' '}
          <a href={docs + 'CRACK_MODEL.md'} target="_blank" rel="noreferrer">روش و نتایج آزمون</a>
        </p>}
        {!review && <p>دو گوشهٔ مقابل بخش کف را بزنید یا با کلیدهای جهت و Enter مشخص کنید.</p>}
        <button type="button" className="surface-preview" onClick={choose} onKeyDown={move}
          disabled={!!review || busy} aria-label={review ? 'برش بررسی‌شده' : 'انتخاب محدوده روی عکس'}>
          <canvas ref={preview} />
        </button>
        {!review && <>
          <div className="surface-row">
            <button type="button" onClick={() => select(bottom)}>نیمهٔ پایین</button>
            <button type="button" onClick={() => select(full)}>کل عکس</button>
          </div>
          <button type="button" className="surface-scan" disabled={!!anchor || busy} onClick={analyze}>
            بررسی محدوده
          </button>
        </>}
      </>}
      <div className="surface-status" role="status">
        {message || (anchor ? 'گوشهٔ مقابل را مشخص کنید.' : '')}
      </div>
      {review && <div className="surface-row">
        {review.model && <button type="button" onClick={() => setHighlight(!highlight)}
          aria-pressed={highlight}>نمایش ماسک</button>}
        {review.regions > 0 && <button type="button" onClick={() => setHighlight(!highlight)}
          aria-pressed={highlight}>نشانه‌های نارنجی</button>}
        <button type="button" onClick={() => select(crop)}>تغییر محدوده</button>
      </div>}
      {photo && <button type="button" className="surface-clear" onClick={clear}>پاک کردن عکس</button>}
      <p>این بررسی آزمایشی است. تأیید خرابی به بازبینی انسانی نیاز دارد.</p>
    </details>
  )
}
