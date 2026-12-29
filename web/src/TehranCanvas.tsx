// SPDX-License-Identifier: MIT
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Crosshair, Footprints, House, Minus, Plus } from 'lucide-react'
import { fa } from './data'
import { bounds, fit, project, unproject, visibleTiles, zoom, type CityIndex, type Pin, type Point, type View } from './tehran'
import { draw, prepare, type Tile, type Hit, type Selection } from './tehranDraw'

type XY = { x: number; y: number }
type Props = Selection & {
  data: CityIndex
  base: Tile
  focus: { point?: Point; ring?: number[] }
  choose: (p: Pin) => void
  home: () => void
  toggle: () => void
}

export default function TehranCanvas(props: Props) {
  const { data, base, focus, choose, home, toggle, paths, rail } = props
  const canvas = useRef<HTMLCanvasElement>(null)
  const hits = useRef<Hit[]>([])
  const [size, resize] = useState({ width: 0, height: 0 })
  const [v, move] = useState<View>({ x: 0, y: 0, scale: 1 })
  const extent = useMemo(() => rail ? data.ring.concat(rail.ring) : data.ring, [data, rail])
  const box = useMemo(() => bounds(extent), [extent])
  const overview = useMemo(() => {
    const view = fit(extent, { ...size, width: size.width - 48 })
    if (view.scale > 0) view.x -= 24 / view.scale
    return view
  }, [extent, size])
  const cache = useRef(new Map<string, Tile>())
  const [version, update] = useState(0)
  const [failure, failed] = useState(false)
  const [retry, again] = useState(0)
  const active = useRef(new Map<number, XY>())
  const origin = useRef<XY | null>(null)
  const initialized = useRef(false)
  const lastFocus = useRef(focus)
  function limit(view: View) {
    return { ...view, x: Math.max(box.left, Math.min(box.right, view.x)), y: Math.max(box.top, Math.min(box.bottom, view.y)) }
  }
  function scale(by: number) {
    move(prev => zoom(prev, by, overview.scale))
  }
  useLayoutEffect(() => {
    const el = canvas.current!
    const obs = new ResizeObserver(([e]) => {
      const {width, height} = e.contentRect
      if (width > 0 && height > 100) resize({width, height})
    })
    obs.observe(el)
    return () => obs.disconnect()
  }, [])
  useLayoutEffect(() => {
    if (!size.width) return
    function fitFocus(ring:number[]) {
      if (!rail) return fit(ring, size)
      // Leave the toolbar clear, even when a western terminus is near the top.
      const view = fit(ring, {width:size.width-52, height:size.height-34})
      view.x -= 26 / view.scale
      view.y -= 7 / view.scale
      return view
    }
    if (initialized.current && focus === lastFocus.current) {
      move(old => rail && !focus.point ? fitFocus(rail.ring) :
        old.scale <= overview.scale * 1.3 ? overview : old)
      return
    }
    initialized.current = true
    lastFocus.current = focus
    move(focus.point ? {...project(focus.point), scale: props.pin?.target?.kind === 'gap' ? 7 : 1.4} : focus.ring ? fitFocus(focus.ring) : overview)
  }, [focus, overview, size])
  useEffect(() => {
    const el = canvas.current!
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      const factor = Math.exp(Math.min(.65, Math.max(-.65, -e.deltaY * (e.deltaMode ? .04 : .003))))
      move(old => limit(zoom(old, factor, overview.scale, e.clientX - rect.left - rect.width / 2,
        e.clientY - rect.top - rect.height / 2)))
    }
    el.addEventListener('wheel', wheel, {passive: false})
    return () => el.removeEventListener('wheel', wheel)
  }, [overview])
  const keys = size.width ? visibleTiles(data, v, size).join(',') : ''
  useEffect(() => {
    failed(false)
    if (!keys) return
    const controller = new AbortController()
    const signal = controller.signal, store = cache.current
    const visible = keys.split(',')
    // Wait for continuous zoom and drag to settle. Reuse tiles while in view.
    const timer = window.setTimeout(() => {
      const pending = visible.filter(k => !store.has(k))
      async function load() {
        while (pending.length && !signal.aborted) {
          const key = pending.shift()!
          try {
            const r = await fetch('./tehran/' + key + '.json?v=' + data.sha256.slice(0,12), { signal })
            if (!r.ok) throw Error('Missing tile')
            const items = await r.json()
            if (signal.aborted) return
            store.set(key, prepare(items))
            for (const id of store.keys()) {
              if (store.size <= 24) break
              if (!visible.includes(id)) store.delete(id)
            }
            update(n => n + 1)
          } catch { if (!signal.aborted) failed(true) }
        }
      }
      for (let i=0; i<4; i++) void load()
    }, 110)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [keys, data, retry])
  const tiles = useMemo(() => keys ? keys.split(',').flatMap(k => cache.current.get(k) ?? []) : [], [keys,version])
  const ready = keys && tiles.length === keys.split(',').length
  useEffect(() => {
    if (!size.width) return
    const frame = requestAnimationFrame(() => {
      hits.current = draw(canvas.current!, data, v, size, base, ready ? tiles : [], props)
    })
    return () => cancelAnimationFrame(frame)
  }, [size, data, v, base, props, tiles, ready])

  function down(e: PointerEvent<HTMLCanvasElement>) {
    if (e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    const p = { x: e.clientX, y: e.clientY }
    active.current.set(e.pointerId, p)
    origin.current = active.current.size === 1 ? p : null
  }
  function drag(e: PointerEvent<HTMLCanvasElement>) {
    const old = active.current.get(e.pointerId)
    if (!old) return
    const now = {x:e.clientX, y:e.clientY}
    active.current.set(e.pointerId, now)
    if (origin.current && Math.hypot(now.x - origin.current.x, now.y - origin.current.y) > 5) origin.current = null
    const other = [...active.current.values()].find(p => p !== now)
    if (other) {
      const rect = e.currentTarget.getBoundingClientRect()
      const factor = Math.hypot(now.x - other.x, now.y - other.y) / Math.max(1, Math.hypot(old.x - other.x, old.y - other.y))
      move(prev => limit(zoom(prev, factor, overview.scale, other.x - rect.left - size.width/2, other.y - rect.top - size.height/2)))
    } else move(prev => limit({...prev, x:prev.x+(old.x-now.x)/prev.scale, y:prev.y+(old.y-now.y)/prev.scale}))
  }
  function up(e: PointerEvent<HTMLCanvasElement>) {
    if (!active.current.delete(e.pointerId) || !origin.current) return
    origin.current = null
    const rect = e.currentTarget.getBoundingClientRect()
    const x = e.clientX - rect.left, y = e.clientY - rect.top
    if (rail) {
      const station = rail.stations.map(st => {
        const p = project(st)
        return { st, d: Math.hypot((p.x-v.x)*v.scale+size.width/2-x, (p.y-v.y)*v.scale+size.height/2-y) }
      }).sort((a,b) => a.d-b.d)[0]
      if (station.d <= 16) return choose(station.st)
    }
    const dist = (a: Hit) => Math.hypot(a.x-x, a.y-y)
    const hit = hits.current.filter(a => dist(a) <= 16).sort((a,b) => dist(a)-dist(b))[0]
    if (hit && hit.targets.length > 1) {
      move({x:v.x+(hit.x-size.width/2)/v.scale, y:v.y+(hit.y-size.height/2)/v.scale, scale:v.scale*3})
    } else if (hit) choose({ ...hit.targets[0], target: hit.targets[0] })
    else choose(unproject(v.x+(x-size.width/2)/v.scale, v.y+(y-size.height/2)/v.scale))
  }
  const metres = [10000,5000,2000,1000,500,200,100,50,20,10,5].find(n => n * v.scale < 110) || 5
  return <section className="th-canvas">
    <canvas ref={canvas} tabIndex={0} aria-label="نقشه تهران، با کلیدهای جهت حرکت کنید و با اینتر مرکز را انتخاب کنید"
      onPointerDown={down} onPointerMove={drag} onPointerUp={up}
      onLostPointerCapture={e => active.current.delete(e.pointerId)}
      onKeyDown={e => {
        const d = 64 / v.scale
        if (e.key === '+' || e.key === '=') scale(1.7)
        else if (e.key === '-') scale(1/1.7)
        else if (e.key === 'Home') home()
        else if (e.key === 'Enter') choose(unproject(v.x,v.y))
        else if (e.key.startsWith('Arrow')) move(limit({...v,
          x:v.x+(e.key === 'ArrowLeft' ? -d : e.key === 'ArrowRight' ? d : 0),
          y:v.y+(e.key === 'ArrowUp' ? -d : e.key === 'ArrowDown' ? d : 0)}))
        else return
        e.preventDefault()
      }} data-detail={ready ? 'ready' : keys ? 'loading' : 'overview'} />
    <div className="th-tools">
      <button title={rail ? 'نمای کل خط' : 'نمای کل تهران'} aria-label={rail ? 'نمای کل خط' : 'نمای کل تهران'} onClick={home}><House/></button>
      <button aria-label="بزرگ‌نمایی تهران" onClick={() => scale(1.8)}><Plus/></button>
      <button aria-label="کوچک‌نمایی تهران" onClick={() => scale(1/1.8)}><Minus/></button>
      <button aria-label="بررسی مرکز نقشه" title="بررسی مرکز نقشه" onClick={() => choose(unproject(v.x,v.y))}><Crosshair/></button>
      <button aria-label="مسیرهای پیاده" aria-pressed={paths} title="مسیرهای پیاده" onClick={toggle}><Footprints/></button>
    </div>
    <div className="th-corner">
      <span style={{width: metres * v.scale}}>{metres >= 1000 ? fa(metres / 1000)+' کیلومتر' : fa(metres)+' متر'}</span>
      <a dir="ltr" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap · ODbL</a>
    </div>
    <div className="th-note">
      {failure ? <button onClick={() => again(n => n+1)}>خطای نمایش جزئیات · تلاش دوباره</button>
        : keys && !ready ? 'دریافت جزئیات…' : paths && ready ? 'فیروزه‌ای · مسیرهای پیاده' : 'روی نقشه نقطه‌ای انتخاب کنید'}
    </div>
  </section>
}
