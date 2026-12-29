// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState, type PointerEvent, type KeyboardEvent } from 'react'
import { groupIds } from '../../docs/open-data/tehran-extra-fit.json'
import { photos } from '../../docs/open-data/tehran-points.json'
import { photos as extra } from '../../docs/open-data/tehran-extra-points.json'
import { docs, fa } from './data'
import { download } from './FieldFiles'
import { today } from './fieldwork'
import { runs, sampled, stroke, type Pixel, type Ink } from './drawing'

const frames = new Map([...photos, ...extra].map(({ id, width, height, sha256 }) =>
  [id, { width, height, sha256 }]))
const ids = [...groupIds.train, ...groupIds.tune, ...groupIds.extra]
const inks = [[1, 'پیاده‌رو'], [0, 'غیرپیاده‌رو'], [255, 'نامشخص']] as const
type Mark = (value: boolean) => void

function Drawing({ id, mark }: { id: number; mark: Mark }) {
  const { width, height, sha256 } = frames.get(id)!
  const canvas = useRef<HTMLCanvasElement>(null)
  const labels = useRef<Uint8Array>(new Uint8Array(0))
  const history = useRef<Uint8Array[]>([])
  const drag = useRef<{ last: Pixel; pointer: number } | undefined>(undefined)
  const cursor = useRef({ x: width>>1, y: height>>1 })
  const [ready, setReady] = useState<'loading' | 'error' | 'ready'>('loading')
  const [ink, choose] = useState<Ink>(1)
  const [radius, size] = useState(10)
  const [counts, stats] = useState([0,0])
  const [undo, available] = useState(false)
  const [reviewer, name] = useState('')
  const [license, terms] = useState('')
  const [attested, attest] = useState(false)
  const [visible, show] = useState(true)
  const [saved, done] = useState(false)

  const original = useRef<ImageData | undefined>(undefined)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function load() {
      const response = await fetch('./evidence/'+id+'.webp', { signal, mode: 'same-origin', redirect: 'error' })
      if (!response.ok) throw Error('Preview unavailable')
      const bytes = await response.arrayBuffer()
      const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
      if (Array.from(hash, b => b.toString(16).padStart(2, '0')).join('') !== sha256) throw Error('Image mismatch')
      const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/webp' }))
      try {
        if (signal.aborted) return
        if (bitmap.width !== width || bitmap.height !== height) throw Error('Size mismatch')
        const ctx = canvas.current!.getContext('2d')!
        ctx.drawImage(bitmap, 0, 0)
        original.current = ctx.getImageData(0, 0, width, height)
        labels.current = new Uint8Array(width*height).fill(255)
        setReady('ready')
      } finally { bitmap.close() }
    }
    load().catch(() => { if (!signal.aborted) setReady('error') })
    return () => controller.abort()
  }, [id, width, height, sha256])

  function render(reveal: boolean, focus = false) {
    if (!original.current) return
    const ctx = canvas.current!.getContext('2d')!
    const image = new ImageData(original.current.data.slice(), width, height)
    const data = image.data
    const all = [0,0]
    for (let i = 0; i < labels.current.length; i++) {
      const value = labels.current[i]
      if (value === 255) continue
      all[value]++
      if (!reveal) continue
      data[4*i] = data[4*i]*.42 + (value ? 13 : 149)
      data[4*i+1] = data[4*i+1]*.42 + (value ? 134 : 58)
      data[4*i+2] = data[4*i+2]*.42 + (value ? 108 : 25)
    }
    ctx.putImageData(image, 0, 0)
    if (focus) {
      ctx.beginPath()
      ctx.arc(cursor.current.x, cursor.current.y, Math.max(3, radius), 0, Math.PI*2)
      ctx.strokeStyle = '#ffffff'
      ctx.lineWidth = 2
      ctx.stroke()
    }
    stats(all)
  }
  function edit(start: boolean) {
    if (start) {
      history.current.push(labels.current.slice())
      if (history.current.length > 16) history.current.shift()
    }
    available(history.current.length > 0)
    mark(true)
    attest(false)
    done(false)
  }
  function point(e: PointerEvent<HTMLCanvasElement>): Pixel {
    const box = e.currentTarget.getBoundingClientRect()
    return {
      x: Math.max(0, Math.min(width-1, Math.floor((e.clientX-box.left)*width/box.width))),
      y: Math.max(0, Math.min(height-1, Math.floor((e.clientY-box.top)*height/box.height))),
    }
  }
  function paint(e: PointerEvent<HTMLCanvasElement>) {
    if (!visible || ready !== 'ready') return
    const p = point(e)
    if (e.type === 'pointerdown') {
      if (drag.current || e.button !== 0) return
      e.currentTarget.setPointerCapture(e.pointerId)
      drag.current = { last: p, pointer: e.pointerId }
      edit(true)
    }
    if (drag.current?.pointer !== e.pointerId) return
    stroke(labels.current, width, drag.current.last, p, radius, ink)
    drag.current.last = p
    cursor.current = p
    render(true)
  }
  function key(e: KeyboardEvent<HTMLCanvasElement>) {
    if (!visible || ready !== 'ready') return
    const p = cursor.current
    const step = e.shiftKey ? 10 : 1
    switch (e.key) {
      case 'ArrowLeft': p.x = Math.max(0, p.x-step); break
      case 'ArrowRight': p.x = Math.min(width-1,p.x+step); break
      case 'ArrowUp': p.y = Math.max(0,p.y-step); break
      case 'ArrowDown': p.y = Math.min(height-1,p.y+step); break
      case 'Enter': case ' ':
        edit(true)
        stroke(labels.current, width, p, p, radius, ink)
        break
      default: return
    }
    e.preventDefault()
    render(true, true)
  }

  const usable = counts.some(Boolean) && sampled(labels.current, width)
  function save() {
    const drawing = { schema: 'tehran-mask-drawing-v1', id, imageSha256: sha256, width, height,
      reviewedBy: reviewer.trim(), reviewedOn: today(), maskLicense: license.trim(),
      humanReviewed: attested, runs: runs(labels.current, width) }
    if (!attested || !drawing.reviewedBy || !drawing.maskLicense || !drawing.runs.length || drag.current) return
    download('mask-'+id+'.json', JSON.stringify(drawing))
    mark(false)
    done(true)
  }

  return <>
    <div className="fr-actions">
      {inks.map(([v, label]) => <button key={v} aria-pressed={ink === v} onClick={() => choose(v)}>{label}</button>)}
      <label>شعاع قلم · {fa(radius)} <input type="range" min="0" max="32" value={radius}
        onChange={e => size(Number(e.target.value))}/></label>
      <button disabled={!undo} onClick={() => {
        labels.current = history.current.pop()!
        edit(false)
        render(visible)
      }}>واگرد</button>
      <button aria-pressed={visible} onClick={() => { show(!visible); render(!visible) }}>نمایش رنگ‌ها</button>
    </div>
    {ready !== 'ready' && <p role="status">{ready === 'error' ? 'عکس تأیید نشد.' : 'در حال بررسی عکس…'}</p>}
    <canvas width={width} height={height} ref={canvas} tabIndex={0} aria-label="ترسیم ماسک معبر"
      data-ready={ready} onPointerDown={paint} onPointerMove={paint}
      onLostPointerCapture={e => { if (drag.current?.pointer === e.pointerId) drag.current = undefined }}
      onKeyDown={key} onFocus={() => render(visible, true)} onBlur={() => render(visible)} />
    <p aria-live="polite">فیروزه‌ای · {fa(counts[1])} پیکسل معبر، نارنجی · {fa(counts[0])} پیکسل غیرمعبر،
      بدون رنگ · {fa(width*height-counts[1]-counts[0])} نامشخص</p>
    <div className="fr-actions">
      <label>شناسهٔ مستعار بازبین <input value={reviewer} maxLength={80}
        onChange={e => { name(e.target.value); attest(false); done(false) }}/></label>
      <label>مجوز ماسک <input value={license} maxLength={100}
        onChange={e => { terms(e.target.value); attest(false); done(false) }}/></label>
    </div>
    <label className="fr-confirm"><input type="checkbox" checked={attested}
      onChange={e => attest(e.target.checked)}/>خودم پیکسل‌های رنگ‌شده را بررسی کرده‌ام و مجوز ثبت‌شده برای ماسک معتبر است.</label>
    {counts.some(Boolean) && !usable && <p role="alert">اثر قلم در اندازهٔ مدل دیده نمی‌شود. شعاع قلم را بزرگ‌تر کنید.</p>}
    <button className="fr-accent" disabled={!attested || !reviewer.trim() || !license.trim() || !usable}
      onClick={save}>دریافت ماسک JSON</button>
    {saved && <p role="status">فایل محلی را بررسی و نگهداری کنید. هیچ برچسبی به سرور ارسال نشده است.</p>}
  </>
}

export default function FieldMasks({ dirty, mark }: { dirty: boolean; mark: Mark }) {
  const [id, select] = useState(ids[0])
  const [revision, reset] = useState(0)
  function change(next: number) {
    if (dirty && !window.confirm('ماسک دریافت نشده است. تغییرات این عکس پاک شوند؟')) return
    mark(false)
    select(next)
    reset(v => v+1)
  }
  return <section className="sheet fr-mask">
    <h2>ترسیم ماسک انسانی روی عکس‌های تهران</h2>
    <p>فقط سطح قابل مشاهدهٔ پیاده‌رو را مشخص کنید. خیابان، سکو و فضای داخلی معبر پیاده نیستند.
      {' '}بخش‌های مبهم را بدون رنگ بگذارید. برای حرکت از کلیدهای جهت و برای رنگ‌کردن از Enter استفاده کنید.</p>
    <div className="fr-actions">
      <label>عکس مرجع <select dir="ltr" value={id} onChange={e => change(Number(e.target.value))}>
        {ids.map((code, i) => <option key={code} value={code}>{i+1} / {ids.length} · {code}</option>)}
      </select></label>
      <button onClick={() => change(id)}>شروع دوباره</button>
      <a className="out" href={docs+'TEHRAN_P6.md'} target="_blank" rel="noreferrer">تبدیل ماسک و آموزش</a>
    </div>
    <Drawing key={revision} id={id} mark={mark}/>
  </section>
}
