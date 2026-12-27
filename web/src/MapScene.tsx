// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState, useLayoutEffect } from 'react'
import {
  ArrowUpRight,
  Box,
  Crosshair,
  Focus,
  Fullscreen,
  Map as MapIcon,
  Minus,
  Plus,
  RotateCw,
  Shrink,
  TrainFront,
  X,
} from 'lucide-react'
import { ground, renderPlan, screen, toMap, towers, type View, type Ctx } from './terrain'
import { fa, type P, type City, type Gate, type Sample, type Scenario, type MapLayers } from './data'

type Mark = Gate | Sample
type Center = { zoom: number; angle: number; pan: P; three: boolean }
const initial: Center = { zoom: 1, angle: -0.46, pan: [0, 0], three: true }
const dark = '#101b2b'
const mint = '#51f1cc'
const amber = '#ffbd5e'
const dot = (ctx: Ctx, x: number, y: number, size: number, fill: string, border: string, width = 1) => {
  ctx.beginPath()
  ctx.arc(x, y, size, 0, Math.PI * 2)
  ctx.fillStyle = fill
  ctx.fill()
  ctx.strokeStyle = border
  ctx.lineWidth = width
  ctx.stroke()
}
function drawLines(ctx: Ctx, v: View, s: Scenario, l: MapLayers, gates: Gate[], chosen: Mark | null) {
  ctx.clearRect(0, 0, v.width, v.height)
  ctx.lineJoin = ctx.lineCap = 'round'
  const ratio = Math.min(1.55, Math.max(0.72, v.scale * 0.79))
  ctx.save()
  ctx.translate(v.cx, v.cy)
  ctx.scale(v.scale, v.scale * Math.sin(v.pitch))
  for (const r of [100, 200, 300]) {
    const active = r === s.radius_m
    ctx.beginPath()
    ctx.arc(0, 0, r, 0, Math.PI * 2)
    ctx.fillStyle = active ? '#39edc20a' : 'transparent'
    ctx.fill()
    ctx.setLineDash(active ? [5 / v.scale, 5 / v.scale] : [1 / v.scale, 5 / v.scale])
    ctx.lineWidth = (active ? 1.4 : 1) / v.scale
    ctx.strokeStyle = active ? '#57eace91' : '#9ebcd353'
    ctx.stroke()
  }
  ctx.restore()
  if (l.route) {
    const path = new Path2D(),
      crossing = new Path2D()
    s.paths.forEach((f) =>
      f.p.forEach((p, i) => {
        const [x, y] = screen(v, p)
        if (!i) path.moveTo(x, y)
        else path.lineTo(x, y)
        if (f.crossing) {
          if (!i) crossing.moveTo(x, y)
          else crossing.lineTo(x, y)
        }
      }),
    )
    for (const [size, color] of [
      [17, '#13ecc522'],
      [10, '#00daaf46'],
      [5.5, '#083e41'],
      [3.4, '#30edc3'],
      [1, '#b5fff3'],
    ] as const) {
      ctx.lineWidth = size * ratio
      ctx.strokeStyle = color
      ctx.stroke(path)
    }
    ctx.setLineDash([3, 5])
    ctx.strokeStyle = '#fff'
    ctx.lineWidth = 2.6 * ratio
    ctx.stroke(crossing)
    ctx.setLineDash([])
  }
  if (l.samples)
    for (const p of s.samples) {
      const [x, y] = screen(v, p.pos)
      dot(ctx, x, y, 2.95 * ratio, '#d4e7ff', '#0c4867', 1.35)
    }
  if (l.gates)
    for (const g of gates) {
      const [x, y] = screen(v, g.pos)
      const color = g.included ? amber : '#ff786f'
      dot(ctx, x, y, 11, color + '27', 'transparent')
      dot(ctx, x, y, 6.5, dark, color, 2)
      dot(ctx, x, y, 2.7, color, 'transparent')
    }
  if (chosen) {
    const [x, y] = screen(v, chosen.pos)
    dot(ctx, x, y, 12, '#ffffff20', 'white', 2)
  }
}
function bound(n: number, min: number, max: number) {
  return Math.min(max, Math.max(min, n))
}
const titles: [string, P, number][] = [
  ['خیابان انقلاب', [-194, 34], 0],
  ['خیابان ولیعصر', [10, 198], 1],
  ['پارک دانشجو', [147, -67], 2],
  ['تئاتر شهر', [32, -126], 3],
  ['خیابان انقلاب', [236, -27], 0],
]

export function MapScene({
  city,
  s,
  layers,
  gates,
  range,
}: {
  city: City
  s: Scenario
  layers: MapLayers
  gates: Gate[]
  range: number
}) {
  const stage = useRef<HTMLDivElement>(null),
    fg = useRef<HTMLCanvasElement>(null),
    bg = useRef<HTMLCanvasElement>(null)
  const [view, setView] = useState<Center>(initial)
  const [size, setSize] = useState([0, 0])
  const [full, setFull] = useState(false)
  const [selected, select] = useState<Mark | null>(null)
  const [hint, setHint] = useState(false)
  const [over, setOver] = useState(false)
  const [w, h] = size
  const zoom = (k: number) => setView((old) => ({ ...old, zoom: bound(old.zoom * k, 0.65, 3.8) }))
  const scale = Math.max(0.4, Math.min(w / 647, h / (view.three ? 555 : 705))) * view.zoom
  const v: View = {
    width: w,
    height: h,
    cx: w / 2 + view.pan[0],
    cy: h * 0.495 + view.pan[1],
    angle: view.angle,
    pitch: view.three ? 0.9 : Math.PI / 2 - 0.00001,
    scale,
  }
  const engine = useRef<{ draw: (v: View, solid: boolean) => void } | null>(null)
  const live = useRef({ v, layers })
  live.current = { v, layers }
  const pointers = useRef(new Map<number, P>())
  const moved = useRef(0)
  const drag = useRef<P>([0, 0])
  const pick = (x: number, y: number) => {
    let res: Mark | null = null,
      best = 15
    for (const f of [...(layers.gates ? gates : []), ...(layers.samples ? s.samples : [])]) {
      const [a, b] = screen(v, f.pos)
      const distance = Math.hypot(x - a, y - b)
      if (distance < best) {
        best = distance
        res = f
      }
    }
    return res
  }
  const reset = () => {
    setView(initial)
    select(null)
    setHint(false)
  }
  useEffect(() => {
    const node = stage.current!
    const resize = new ResizeObserver(() => setSize([node.clientWidth, node.clientHeight]))
    resize.observe(node)
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      const cur = live.current.v
      const rect = node.getBoundingClientRect()
      const x = event.clientX - rect.left,
        y = event.clientY - rect.top
      setView((old) => {
        const z = bound(old.zoom * Math.exp(-0.0014 * event.deltaY), 0.65, 3.8)
        const ratio = 1 - z / old.zoom
        return {
          ...old,
          zoom: z,
          pan: [old.pan[0] + (x - cur.cx) * ratio, old.pan[1] + (y - cur.cy) * ratio],
        }
      })
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        select(null)
        setFull(false)
        setHint(false)
      }
    }
    node.addEventListener('wheel', wheel, { passive: false })
    window.addEventListener('keydown', escape)
    return () => {
      node.removeEventListener('wheel', wheel)
      window.removeEventListener('keydown', escape)
      resize.disconnect()
    }
  }, [])
  useEffect(() => {
    select(null)
    setHint(false)
  }, [s, layers])
  useEffect(() => {
    if (full) document.body.classList.add('expanded')
    return () => document.body.classList.remove('expanded')
  }, [full])
  useLayoutEffect(() => {
    const node = bg.current!,
      canvas = ground(city),
      buildings = towers(city)
    const ctx = node.getContext('2d')!
    let active = true
    const plan = (v: View, solid: boolean) => {
      const ratio = Math.min(2, devicePixelRatio)
      if (node.width !== Math.round(v.width * ratio) || node.height !== Math.round(v.height * ratio)) {
        node.width = Math.round(v.width * ratio)
        node.height = Math.round(v.height * ratio)
      }
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      renderPlan(v, ctx, canvas, buildings, solid)
    }
    const fallback = () => {
      engine.current = { draw: plan }
      node.hidden = false
      node.dataset.engine = 'canvas'
      plan(live.current.v, live.current.layers.buildings)
    }
    fallback()
    const gl = document.createElement('canvas')
    let dispose = () => {}
    if (gl.getContext('webgl2', { alpha: true, antialias: true, powerPreference: 'low-power' })) {
      import('./renderer')
        .then((m) => {
          if (!active) return
          const layer = m.makeRenderer(gl, canvas, buildings)
          dispose = layer.dispose
          gl.className = 'terrain'
          node.after(gl)
          engine.current = { draw: layer.render }
          const { v, layers } = live.current
          if (v.width) layer.render(v, layers.buildings)
          node.hidden = true
          node.dataset.engine = 'three'
          gl.addEventListener('webglcontextlost', () => {
            if (active) {
              gl.remove()
              fallback()
            }
          })
        })
        .catch(() => {
          if (active) {
            gl.remove()
            fallback()
          }
        })
    }
    return () => {
      active = false
      engine.current = null
      dispose()
      gl.remove()
    }
  }, [city])
  useLayoutEffect(() => {
    if (!w || !h) return
    const out = fg.current!,
      factor = Math.min(2, devicePixelRatio)
    if (out.width !== Math.round(w * factor) || out.height !== Math.round(h * factor)) {
      out.width = Math.round(w * factor)
      out.height = Math.round(h * factor)
    }
    const ctx = out.getContext('2d')!
    ctx.setTransform(factor, 0, 0, factor, 0, 0)
    drawLines(ctx, v, s, layers, gates, selected)
  })
  useLayoutEffect(() => {
    if (w && h) engine.current?.draw(v, layers.buildings)
  }, [w, h, layers.buildings, view])
  const refresh = (a: number) => setView((old) => ({ ...old, angle: a }))
  const focus = (p: Mark) => {
    const [x, y] = screen({ ...v, cx: 0, cy: 0 }, p.pos)
    setView((old) => ({ ...old, pan: [-x, 50 - y] }))
    select(p)
  }
  const loc = toMap(v, [w / 2, h * 0.495])
  const meters = scale >= 2 ? 25 : scale < 1 ? 100 : 50
  const streetAngle = (line: P) => {
    const [x, y] = screen({ ...v, cx: 0, cy: 0 }, line)
    const deg = (Math.atan2(y, x) * 180) / Math.PI
    return ((deg + 270) % 180) - 90
  }
  const selectedPt = selected ? screen(v, selected.pos) : [0, 0]
  return (
    <div className={'map-area' + (full ? ' full' : '')} ref={stage}>
      <canvas className="terrain" ref={bg} aria-hidden="true" />
      <canvas
        ref={fg}
        className="map-overlay"
        tabIndex={0}
        aria-label="نقشهٔ تئاتر شهر، حرکت با کلیدهای جهت، بزرگ‌نمایی با مثبت و منفی، انتخاب موقعیت با اینتر"
        style={{ cursor: over ? 'pointer' : 'grab' }}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            select(null)
            setHint(true)
          }
          if (e.key === '+' || e.key === '=') zoom(1.24)
          else if (e.key === '-') zoom(0.8)
          else if (e.key === 'Home') reset()
          else if (e.key.startsWith('Arrow')) {
            e.preventDefault()
            setView({
              ...view,
              pan: [
                view.pan[0] + (e.key === 'ArrowLeft' ? 30 : e.key === 'ArrowRight' ? -30 : 0),
                view.pan[1] + (e.key === 'ArrowUp' ? 30 : e.key === 'ArrowDown' ? -30 : 0),
              ],
            })
          }
        }}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId)
          moved.current = pointers.current.size ? 20 : 0
          drag.current = [e.clientX, e.clientY]
          pointers.current.set(e.pointerId, [e.clientX, e.clientY])
        }}
        onPointerMove={(e) => {
          const pts = pointers.current,
            old = pts.get(e.pointerId)
          if (!old) {
            setOver(!!pick(e.nativeEvent.offsetX, e.nativeEvent.offsetY))
            return
          }
          const next: P = [e.clientX, e.clientY]
          pts.set(e.pointerId, next)
          const dx = next[0] - old[0],
            dy = next[1] - old[1]
          moved.current += Math.hypot(dx, dy)
          if (pts.size === 2) {
            const other = Array.from(pts.values()).find((p) => p !== next)!
            const distance = (a: P) => Math.max(1, Math.hypot(a[0] - other[0], a[1] - other[1]))
            zoom(distance(next) / distance(old))
          } else if (e.shiftKey) refresh(view.angle + dx * 0.006)
          else if (moved.current > 3)
            setView((old) => ({
              ...old,
              pan: [
                bound(old.pan[0] + dx, -360 * scale, 360 * scale),
                bound(old.pan[1] + dy, -360 * scale, 360 * scale),
              ],
            }))
        }}
        onPointerCancel={(e) => pointers.current.delete(e.pointerId)}
        onPointerUp={(e) => {
          pointers.current.delete(e.pointerId)
          if (moved.current < 6 && Math.hypot(e.clientX - drag.current[0], e.clientY - drag.current[1]) < 6) {
            select(pick(e.nativeEvent.offsetX, e.nativeEvent.offsetY))
            setHint(false)
          }
        }}
      />
      <div className="shade" />
      {titles.map(([name, pos, k], i) => {
        const [x, y] = screen(v, pos, k === 3 && layers.buildings ? 36 : 0)
        if (
          x < 42 ||
          x > w - 42 ||
          y < 20 ||
          y > h - 66 ||
          (x < 112 && y < 310) ||
          (Math.abs(x - v.cx) < 85 && y > v.cy - 106 && y < v.cy + 26)
        )
          return null
        const angle = k === 0 ? streetAngle([10, -1]) : k === 1 ? streetAngle([1.2, 10]) : 0
        return (
          <span
            key={i}
            style={{ left: x, top: y, transform: 'translate(-50%,-50%) rotate(' + angle + 'deg)' }}
            className={'map-text t' + k}
          >
            {name}
          </span>
        )
      })}
      {!selected && (
        <button
          className="station-tag"
          title="انتخاب ورودی یا نقطهٔ برداشت"
          onClick={() => setHint(!hint)}
          style={{ left: v.cx, top: v.cy }}
          aria-expanded={hint}
        >
          <TrainFront size={17} />
          تئاتر شهر
        </button>
      )}
      {hint && !selected && (
        <aside className="pick-card gate-list" aria-label="انتخاب موقعیت">
          <div className="row">
            <b>ورودی‌های مترو</b>
            <button aria-label="بستن ورودی‌ها" onClick={() => setHint(false)}>
              <X size={16} />
            </button>
          </div>
          {gates.map((g) => (
            <button
              key={g.id}
              onClick={() => {
                setHint(false)
                focus(g)
              }}
            >
              {g.name}
              <small>{g.included ? 'متصل' : 'نیازمند بازدید'}</small>
            </button>
          ))}
          {layers.samples && (
            <label className="point-list">
              نقطهٔ برداشت
              <select
                defaultValue=""
                onChange={(e) => {
                  const sample = s.samples.find((row) => row.id === e.target.value)
                  if (sample) {
                    setHint(false)
                    focus(sample)
                  }
                }}
              >
                <option value="" disabled>
                  انتخاب از {fa(s.samples.length)} نقطه
                </option>
                {s.samples.map((sample) => (
                  <option key={sample.id} value={sample.id}>
                    {sample.id}
                  </option>
                ))}
              </select>
            </label>
          )}
        </aside>
      )}
      {selected && (
        <aside
          className="pick-card"
          style={{
            left: bound(selectedPt[0] - 105, 10, w - 224),
            top: bound(selectedPt[1] - 169, 12, h - 200),
          }}
        >
          <div className="row">
            <b>{'name' in selected ? 'ورودی ' + selected.name : <bdi>{selected.id}</bdi>}</b>
            <button onClick={() => select(null)} aria-label="بستن جزئیات">
              <X size={16} />
            </button>
          </div>
          <p>
            {'name' in selected
              ? selected.included
                ? fa(selected.distances[range], 1) + ' متر مسیر متصل به این ورودی'
                : 'اتصال این ورودی نیاز به بررسی دارد'
              : selected.crossing
                ? 'بازبینی گذرگاه'
                : 'پیشنهاد برداشت میدانی'}
          </p>
          <div className="mono" dir="ltr">
            {selected.coord[1].toFixed(5)} , {selected.coord[0].toFixed(5)}
          </div>
          <a
            target="_blank"
            rel="noreferrer"
            href={
              'https://www.openstreetmap.org/' +
              ('name' in selected
                ? 'node/' + selected.id
                : '?mlat=' + selected.coord[1] + '&mlon=' + selected.coord[0])
            }
          >
            مشاهده در OSM <ArrowUpRight size={14} />
          </a>
        </aside>
      )}
      <div className="map-tools">
        <button
          className="compass glass"
          title="رو به شمال"
          aria-label="رو به شمال"
          onClick={() => refresh(0)}
        >
          <svg
            viewBox="0 0 48 48"
            width="45"
            style={{ transform: 'rotate(' + (view.angle * 180) / Math.PI + 'deg)' }}
            aria-hidden="true"
          >
            <text x="24" y="12" fill="#fff" textAnchor="middle" fontSize="10">
              N
            </text>
            <path fill="#39edc4" d="M24 15 33 37 24 32 15 37Z" />
            <path fill="#21acaa" d="M24 15V32L15 37Z" />
          </svg>
        </button>
        <div className="glass">
          <button aria-label="بزرگ‌نمایی" disabled={view.zoom >= 3.8} onClick={() => zoom(1.3)}>
            <Plus />
          </button>
          <button aria-label="کوچک‌نمایی" disabled={view.zoom <= 0.65} onClick={() => zoom(1 / 1.3)}>
            <Minus />
          </button>
          <button aria-label="چرخش نقشه" title="چرخش نقشه" onClick={() => refresh(view.angle + 0.45)}>
            <RotateCw />
          </button>
        </div>
        <button aria-label="بازنشانی نقشه" title="بازنشانی نقشه" className="glass" onClick={reset}>
          <Focus />
        </button>
        <button
          aria-label={full ? 'خروج از تمام‌صفحه' : 'تمام‌صفحه'}
          title="تمام‌صفحه"
          className="glass"
          onClick={() => setFull(!full)}
        >
          {full ? <Shrink /> : <Fullscreen />}
        </button>
      </div>
      <div className="map-view glass" dir="ltr">
        <button aria-pressed={!view.three} onClick={() => setView({ ...view, three: false, angle: 0 })}>
          <MapIcon />
          2D
        </button>
        <button
          aria-pressed={view.three}
          onClick={() => setView({ ...view, three: true, angle: initial.angle })}
        >
          <Box />
          3D
        </button>
      </div>
      <div className="coord" dir="ltr">
        <Crosshair size={13} />
        {(city.origin[1] + loc[1] / 111195).toFixed(5)}° N &nbsp;{' '}
        {(city.origin[0] + loc[0] / (111195 * Math.cos((city.origin[1] * Math.PI) / 180))).toFixed(5)}° E
      </div>
      <div className="scale" style={{ width: meters * scale }}>
        {fa(meters)} م
      </div>
      <div className="credit">
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer" dir="ltr">
          © OpenStreetMap contributors
        </a>{' '}
        · ارتفاع‌ها عمدتاً نمایشی‌اند
      </div>
    </div>
  )
}
