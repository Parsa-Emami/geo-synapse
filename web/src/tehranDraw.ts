// SPDX-License-Identifier: MIT
import type { railLayer } from './metro'
import { fa } from './data'
import { project, kinds, type CityIndex, type View, type Target, type Fresh, type Pin, type Size } from './tehran'

export type Feature = [string, string, number[]]
export type Tile = { paths: Map<string, Path2D>; labels: [string, number, number, number][] }
export type Hit = { x: number; y: number; targets: Target[] }
export type Selection = { rail?: ReturnType<typeof railLayer>; pin?: Pin; district: number; fresh?: Fresh; targets: Target[]; paths: boolean }

function trace(path: Path2D, coords: number[]) {
  path.moveTo(coords[0] / 10, coords[1] / 10)
  for (let i = 2; i < coords.length; i += 2) path.lineTo(coords[i] / 10, coords[i+1] / 10)
}

export function prepare(items: Feature[]): Tile {
  const paths = new Map<string, Path2D>(), labels: Tile['labels'] = []
  for (const [kind, name, coords] of items) {
    if (!paths.has(kind)) paths.set(kind, new Path2D())
    trace(paths.get(kind)!, coords)
    if (name && ['avenue', 'express', 'street', 'park'].includes(kind)) {
      const i = 2 * Math.floor(coords.length / 4)
      labels.push([name, coords[i] / 10, coords[i + 1] / 10, kind === 'street' ? 1 : 0])
    }
  }
  labels.sort((a,b) => a[3] - b[3])
  return { paths, labels }
}

export function draw(canvas: HTMLCanvasElement, index: CityIndex, v: View, size: Size,
                     base: Tile, tiles: Tile[], selection: Selection): Hit[] {
  const ctx = canvas.getContext('2d')!
  const dpr = Math.min(2, window.devicePixelRatio || 1), { width, height } = size
  if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
    canvas.width = Math.round(width * dpr)
    canvas.height = Math.round(height * dpr)
  }
  const { district, pin, targets, fresh, paths, rail } = selection
  const s = v.scale, tx = width / 2 - v.x * s, ty = height / 2 - v.y * s
  const screen = (p: {x:number; y:number}) => ({ x: p.x * s + tx, y: p.y * s + ty })
  const visible = (x: number, y: number, pad = 0) =>
    x >= -pad && x < width + pad && y >= -pad && y < height + pad
  const reset = () => ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  reset()
  ctx.fillStyle = '#081521'
  ctx.fillRect(0, 0, width, height)
  ctx.fillStyle = '#152938'
  for (let x = tx % 24; x < width; x += 24)
    for (let y = ty % 24; y < height; y += 24) ctx.fillRect(x, y, 1, 1)
  ctx.translate(tx, ty)
  ctx.scale(s, s)
  const boundary = new Path2D()
  trace(boundary, index.ring)
  ctx.fillStyle = '#13283a'
  ctx.fill(boundary)
  ctx.save()
  ctx.clip(boundary)
  const lines = tiles.length ? tiles : [base]
  const road = Math.min(16, Math.max(1, s * 6))
  const detail = tiles.length > 0
  function layer(kind: string, color: string, weight = 0) {
    ctx.lineWidth = weight / s
    ctx.strokeStyle = ctx.fillStyle = color
    for (const tile of lines) {
      const path = tile.paths.get(kind)
      if (path) weight ? ctx.stroke(path) : ctx.fill(path)
    }
  }
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'
  layer('park', '#1b4945')
  layer('lake', '#1a5773')
  layer('water', '#235273', Math.max(.75, road * .4))
  layer('minor', '#243d51', Math.max(.75, road * .44))
  layer('street', '#304b60', Math.max(1, road * .78))
  layer('avenue', detail ? '#435d72' : '#31495e', detail ? Math.max(1.8, road * 1.3) : .7)
  layer('express', detail ? '#5b7486' : '#49657a', detail ? Math.max(2.5, road * 1.8) : 1.2)
  if (fresh && paths) {
    const {x,y} = project(fresh)
    ctx.beginPath()
    ctx.arc(x, y, fresh.radius, 0, Math.PI * 2)
    ctx.fillStyle = '#51e5d513'
    ctx.fill()
    ctx.strokeStyle = '#46daca'
    ctx.lineWidth = 1.6 / s
    ctx.stroke()
    // Keep the dated geometry outside the review circle only.
    ctx.save()
    const clip = new Path2D(boundary)
    clip.moveTo(x + fresh.radius, y)
    clip.arc(x, y, fresh.radius, 0, Math.PI * 2)
    ctx.clip(clip, 'evenodd')
  }
  if (paths) {
    layer('walk', '#479f9c', Math.max(1.45, Math.min(5, s * 1.5)))
    layer('sidewalk', '#67f6cf', Math.max(2.2, Math.min(6, s * 1.8)))
  }
  if (fresh && paths) {
    ctx.restore()
    ctx.save()
    ctx.beginPath()
    const p = project(fresh)
    ctx.arc(p.x, p.y, fresh.radius, 0, Math.PI * 2)
    ctx.clip()
    for (const way of fresh.ways) {
      if (!['footway','path','steps','pedestrian'].includes(way.tags.highway)) continue
      ctx.beginPath()
      for (const pt of way.geometry) {
        const {x, y} = project(pt)
        ctx.lineTo(x,y)
      }
      ctx.strokeStyle = way.tags.footway === 'sidewalk' ? '#67f6cf' : '#479f9c'
      ctx.lineWidth = 2.8 / s
      ctx.stroke()
    }
    ctx.restore()
  }
  ctx.restore()
  ctx.lineWidth = 1.5 / s
  ctx.strokeStyle = '#446478'
  ctx.stroke(boundary)
  for (const d of index.districts) {
    if (d.number !== district && s > .2) continue
    const outline = new Path2D()
    trace(outline, d.ring)
    ctx.strokeStyle = d.number === district ? '#5be1cb' : '#537288'
    ctx.lineWidth = (d.number === district ? 2 : .7) / s
    ctx.setLineDash(d.number === district ? [] : [4/s, 5/s])
    ctx.stroke(outline)
  }
  ctx.setLineDash([])
  if (rail) {
    ctx.lineJoin = ctx.lineCap = 'round'
    ctx.lineWidth = 7 / s
    ctx.strokeStyle = '#06121f'
    ctx.stroke(rail.path)
    ctx.strokeStyle = rail.color
    ctx.lineWidth = 4 / s
    ctx.stroke(rail.path)
  }
  reset()
  ctx.lineJoin = 'round'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  const used = new Set<string>(), occupied: number[][] = []
  function label(text:string, x:number, y:number, color:string, font:number) {
    if (!visible(x, y, -10) || used.has(text)) return
    ctx.font = '600 ' + font + 'px Vazir, sans-serif'
    const w = ctx.measureText(text).width / 2 + 8
    if (x < w || x + w > width || occupied.some(([a,b,l]) => Math.abs(a-x) < l+w && Math.abs(b-y) < 26)) return
    used.add(text)
    occupied.push([x,y,w])
    ctx.lineWidth = 4
    ctx.strokeStyle = '#0c1c29'
    ctx.strokeText(text, x, y)
    ctx.fillStyle = color
    ctx.fillText(text, x, y)
  }
  // Group only at low zoom. Every singleton retains its underlying feature.
  const hits = new Map<string, Hit>()
  const bucket = s < .08 ? 42 : s < .8 ? 28 : 0
  for (const t of targets) {
    const {x,y} = screen(project(t))
    if (!visible(x, y, 12)) continue
    const id = bucket ? [Math.floor(x / bucket), Math.floor(y / bucket)].join('/') : t.id
    const group = hits.get(id) ?? {x, y, targets: []}
    group.x += (x - group.x) / (group.targets.length + 1)
    group.y += (y - group.y) / (group.targets.length + 1)
    group.targets.push(t)
    hits.set(id, group)
  }
  // Adjacent grid cells may still place their circles on top of one another.
  if (bucket) {
    const groups = [...hits.entries()]
    for (let i = 0; i < groups.length; i++) {
      const [id, a] = groups[i]
      if (!hits.has(id)) continue
      for (let j = i + 1; j < groups.length; j++) {
        const [key, b] = groups[j]
        if (hits.has(key) && Math.hypot(a.x - b.x, a.y - b.y) < 29) {
          const portion = b.targets.length / (a.targets.length + b.targets.length)
          a.x += (b.x - a.x) * portion
          a.y += (b.y - a.y) * portion
          a.targets.push(...b.targets)
          hits.delete(key)
        }
      }
    }
  }
  for (const {x,y} of hits.values()) occupied.push([x,y,13])
  if (rail) {
    const stops = rail.stations.map(st => ({ ...screen(project(st)), name:st.name }))
    for (const {x,y} of stops) {
      if (!visible(x,y,8)) continue
      ctx.beginPath()
      ctx.arc(x, y, s > .04 ? 6 : 4, 0, Math.PI * 2)
      ctx.fillStyle = '#fff'
      ctx.fill()
      ctx.strokeStyle = '#101b29'
      ctx.lineWidth = 2
      ctx.stroke()
      occupied.push([x,y,6])
    }
    // Make room for termini first, then label the other visible stops.
    for (const {x,y,name} of [stops[0], stops[stops.length-1], ...stops]) {
      const w = name.length * 3.8 + 22
      label(name, x + (x + 2*w < width ? w : -w), y, '#f6fbff', 12)
    }
  }
  if (!rail && s < .1) {
    for (const d of index.districts) {
      const {x,y} = screen(project({lon:d.center[0],lat:d.center[1]}))
      label('منطقه ' + fa(d.number), x, y, '#d1e7f1', 12)
    }
  }
  if (s >= .05) {
    for (const [kind, name, lon, lat] of index.labels) {
      const {x,y} = screen(project({lon,lat}))
      if (kind === 'metro' && (rail || s < .24)) continue
      label(kind === 'metro' ? 'Ⓜ ' + name : name, x, y, kind === 'metro' ? '#93d5ff' : '#d4e4eb', 13)
    }
    for (const tile of tiles) for (const [name, u, w, rank] of tile.labels) {
      if (rank && s < .55) continue
      label(name, u*s+tx, w*s+ty, rank ? '#a6bdce' : '#d3dde7', rank ? 10 : 11)
    }
  }
  for (const {x, y, targets: group} of hits.values()) {
    const mixed = group.some(t => t.kind !== group[0].kind)
    const color = mixed ? '#c9e1f4' : kinds[group[0].kind].color
    const cluster = group.length > 1
    ctx.beginPath()
    ctx.arc(x, y, cluster ? 13 : 5.5, 0, Math.PI * 2)
    ctx.fillStyle = cluster ? '#182538' : color
    ctx.strokeStyle = cluster ? color : '#0d1825'
    ctx.lineWidth = 2
    ctx.fill()
    ctx.stroke()
    if (cluster) {
      ctx.fillStyle = '#fff'
      ctx.font = 'bold 12px Vazir'
      ctx.fillText(fa(group.length), x, y+1)
    }
  }
  if (pin) {
    if (pin.target?.endpoints && s >= 2) {
      const [a, b] = pin.target.endpoints.map(p => screen(project(p)))
      ctx.beginPath()
      ctx.moveTo(a.x,a.y)
      ctx.lineTo(b.x,b.y)
      ctx.setLineDash([3,4])
      ctx.strokeStyle = kinds.gap.color
      ctx.lineWidth = 2
      ctx.stroke()
      ctx.setLineDash([])
      for (const pt of [a,b]) {
        ctx.fillStyle = kinds.gap.color
        ctx.fillRect(pt.x-3, pt.y-3, 6, 6)
      }
    }
    const {x,y} = screen(project(pin))
    ctx.strokeStyle = '#fff'
    ctx.lineWidth = 2
    ctx.beginPath()
    ctx.arc(x, y, 11, 0, Math.PI * 2)
    ctx.stroke()
    ctx.fillStyle = pin.target ? kinds[pin.target.kind].color : '#58ebce'
    ctx.beginPath()
    ctx.arc(x, y, 5, 0, Math.PI * 2)
    ctx.fill()
  }
  return [...hits.values()]
}
