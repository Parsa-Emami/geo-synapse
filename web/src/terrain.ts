// SPDX-License-Identifier: MIT
import type { City, P } from './data'
export type View = {
  width: number
  height: number
  cx: number
  cy: number
  scale: number
  angle: number
  pitch: number
}
export function matrix(v: View) {
  const a = Math.cos(v.angle) * v.scale,
    c = Math.sin(v.angle) * v.scale,
    k = Math.sin(v.pitch)
  return [a, c * k, c, -a * k, v.cx, v.cy] as const
}
export function screen(v: View, p: P, h = 0): P {
  const [a, b, c, d, x, y] = matrix(v)
  return [a * p[0] + c * p[1] + x, b * p[0] + d * p[1] + y - h * Math.cos(v.pitch) * v.scale]
}
export function toMap(v: View, p: P): P {
  const [a, b, c, d, x, y] = matrix(v),
    det = a * d - b * c
  return [((p[0] - x) * d - (p[1] - y) * c) / det, ((p[1] - y) * a - (p[0] - x) * b) / det]
}
export type Building = { p: P[]; h: number; roof: string; sides: string[]; key: number }
export function towers(city: City): Building[] {
  const arr: Building[] = []
  const add = (p: P[], h: number, roof: string, mask = 0) => {
    const sides = p.map(([x, y], i) => {
      const [a, b] = p[(i + 1) % p.length]
      const k = Math.atan2(b - y, a - x)
      const light = 0.5 + 0.5 * Math.cos(k - 2.3)
      return mask === 1
        ? '#19394a'
        : 'rgb(' +
            Math.round(14 + 18 * light) +
            ',' +
            Math.round(31 + 28 * light) +
            ',' +
            Math.round(49 + 34 * light) +
            ')'
    })
    arr.push({ p, h, roof, sides, key: arr.length })
  }
  for (const { p, h } of city.buildings) {
    const theatre = h === 35 && p.length > 20
    const n = arr.length
    add(p, h, theatre ? '#5d829c' : ['#36516d', '#3d5871', '#2f4b63', '#415973', '#315069'][n % 5])
    if (theatre) {
      const ring = (r: number): P[] => p.map(([x, y]) => [30.5 + (x - 30.5) * r, -123.8 + (y + 123.8) * r])
      add(ring(0.87), h + 0.5, '#233d54', 1)
      add(ring(0.68), h + 1, '#456781')
    }
  }
  return arr
}
export type Ctx = CanvasRenderingContext2D
export function line(ctx: Ctx, points: P[], close = false) {
  ctx.beginPath()
  for (const [x, y] of points) ctx.lineTo(x, y)
  if (close) ctx.closePath()
}
const widths: Record<string, number> = {
  primary: 10,
  secondary: 8,
  tertiary: 7,
  busway: 4,
  residential: 5,
  service: 3.2,
  footway: 1.55,
}
export function ground(city: City) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 2048
  const ctx = canvas.getContext('2d')!
  ctx.translate(1024, 1024)
  ctx.scale(1024 / 375, -1024 / 375)
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'
  ctx.fillStyle = '#101f30'
  ctx.fillRect(-375, -375, 750, 750)
  for (const p of city.blocks) {
    line(ctx, p, true)
    ctx.fillStyle = '#182d42'
    ctx.fill()
    ctx.lineWidth = 0.6
    ctx.strokeStyle = '#31475b'
    ctx.stroke()
  }
  for (const [list, fill, border] of [
    [city.parks, '#14413f', '#20716a'],
    [city.plazas, '#28425a', '#354f69'],
    [city.water, '#105a83', '#318db2'],
  ] as const) {
    for (const p of list) {
      line(ctx, p, true)
      ctx.fillStyle = fill
      ctx.fill()
      ctx.lineWidth = 0.75
      ctx.strokeStyle = border
      ctx.stroke()
    }
  }
  ctx.fillStyle = '#6da4c724'
  for (let x = -375; x < 375; x += 4) for (let y = -375; y < 375; y += 4) ctx.fillRect(x, y, 0.38, 0.38)
  for (const f of city.buildings) {
    ctx.save()
    ctx.translate(0.23 * f.h, -0.35 * f.h)
    line(ctx, f.p, true)
    ctx.fillStyle = '#050e1b8a'
    ctx.shadowColor = '#091423'
    ctx.shadowBlur = 9
    ctx.fill()
    ctx.restore()
  }
  for (const pass of [0, 1, 2]) {
    for (const { p, kind } of city.roads) {
      const w = widths[kind]
      if (pass === 2 && w < 5) continue
      line(ctx, p)
      ctx.strokeStyle =
        pass === 0
          ? '#496178'
          : pass === 1
            ? w > 6
              ? '#293e55'
              : kind === 'footway'
                ? '#49657a'
                : '#203449'
            : '#819bb180'
      ctx.lineWidth = pass === 0 ? w + 0.8 : pass === 1 ? w : 0.3
      ctx.setLineDash(pass === 2 ? [2, 3] : [])
      ctx.stroke()
    }
  }
  ctx.setLineDash([])
  let seed = 300
  function leaf(x: number, y: number) {
    seed = (seed * 16807) % 2147483647
    const r = 1.6 + (seed % 21) * 0.07
    ctx.fillStyle = '#061e24ad'
    ctx.beginPath()
    ctx.arc(x + 0.5, y - 0.7, r + 0.32, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = ['#226354', '#28705e', '#1f5951'][seed % 3]
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = '#66ab813a'
    ctx.beginPath()
    ctx.arc(x - 0.5, y + 0.4, r * 0.75, 0, Math.PI * 2)
    ctx.fill()
  }
  for (const row of city.treeRows)
    for (let i = 1; i < row.length; i++) {
      const [x, y] = row[i - 1],
        dx = row[i][0] - x,
        dy = row[i][1] - y,
        n = Math.hypot(dx, dy) / 6
      for (let j = 0; j < n; j++) leaf(x + (dx * j) / n, y + (dy * j) / n)
    }
  return canvas
}
export function renderPlan(
  v: View,
  ctx: Ctx,
  texture: HTMLCanvasElement,
  blocks: Building[],
  solid: boolean,
) {
  ctx.clearRect(0, 0, v.width, v.height)
  ctx.save()
  ctx.transform(...matrix(v))
  ctx.scale(1, -1)
  ctx.drawImage(texture, -375, -375, 750, 750)
  ctx.restore()
  const list = blocks
    .map((f) => ({ f, y: Math.max(...f.p.map((p) => screen(v, p)[1])) }))
    .sort((a, b) => a.y - b.y)
  for (const { f } of list) {
    const base = f.p.map((p) => screen(v, p))
    const top = f.p.map((p) => screen(v, p, solid ? f.h : 0))
    if (solid)
      base.forEach((p, i) => {
        const j = (i + 1) % base.length,
          q = base[j]
        if (p[0] > q[0]) return
        line(ctx, [p, q, top[j], top[i]], true)
        ctx.fillStyle = f.sides[i]
        ctx.fill()
      })
    line(ctx, top, true)
    ctx.fillStyle = f.roof
    ctx.fill()
    ctx.lineWidth = 0.65
    ctx.strokeStyle = '#6593ac90'
    ctx.stroke()
  }
}
