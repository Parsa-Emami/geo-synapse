// SPDX-License-Identifier: MIT
import type { Candidate, Way } from './sidewalk.ts'

export type Point = { lat: number; lon: number }
export type Target = Candidate & { district: number }
export type Pin = Point & { target?: Target; name?: string }
export type District = { number: number; relation: number; ring: number[]; center: [number, number] }
export type CityIndex = {
  timestamp: string; sha256: string; attribution: string; networkWays: number
  labels: ['metro' | 'place', string, number, number][]
  tiles: string[]; tileSize: number; layers: Record<string, number>
  districts: District[]; candidates: Target[]; ring: number[]
}
export type Fresh = Point & { provider?: string; timestamp: string; ways: Way[]; candidates: Target[]; radius: number }
export type View = { x: number; y: number; scale: number }
export type Size = { width: number; height: number }
export const kinds = {
  gap: { color: '#ffb767', title: 'گسست احتمالی مسیر پیاده' },
  absent: { color: '#bd9cff', title: 'نبود پیاده‌رو طبق نقشه' },
  rough: { color: '#ff7480', title: 'ناهمواری ثبت‌شده' },
}
export const project = (p: Point) => ({ x: (p.lon - 51) * 90400, y: (36 - p.lat) * 111000 })
export const unproject = (x: number, y: number) => ({ lat: 36 - y / 111000, lon: 51 + x / 90400 })
export const distance = (a: Point, b: Point) =>
  Math.hypot((a.lon - b.lon) * 90400, (a.lat - b.lat) * 111000)
export const coord = (p: Point) => p.lat.toFixed(6) + ', ' + p.lon.toFixed(6)

export function bounds(ring: number[]) {
  const x = ring.filter((_, i) => !(i % 2)), y = ring.filter((_, i) => i % 2)
  return { left: Math.min(...x) / 10, right: Math.max(...x) / 10,
    top: Math.min(...y) / 10, bottom: Math.max(...y) / 10 }
}
export function fit(ring: number[], size: Size): View {
  const { left, right, top, bottom } = bounds(ring)
  return { x: (left + right) / 2, y: (top + bottom) / 2,
    scale: Math.min((size.width - 36) / (right - left), (size.height - 100) / (bottom - top)) }
}
export function zoom(v: View, factor: number, min: number, dx = 0, dy = 0) {
  const scale = Math.min(12, Math.max(min, v.scale * factor))
  return { scale, x: v.x + dx * (1 / v.scale - 1 / scale), y: v.y + dy * (1 / v.scale - 1 / scale) }
}
export function visibleTiles(data: CityIndex, v: View, { width, height }: Size) {
  if (v.scale < .15) return []
  const d = data.tileSize, w = width / (2 * v.scale), h = height / (2 * v.scale)
  return data.tiles.filter(key => {
    const [x, y] = key.split('-').map(Number)
    return x * d <= v.x + w && (x + 1) * d >= v.x - w &&
           y * d <= v.y + h && (y + 1) * d >= v.y - h
  })
}

export function districtAt(districts: District[], p: Point) {
  const { x, y } = project(p)
  return districts.find(({ ring: r }) => {
    let inside = false
    for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) {
      if (r[i+1] > y * 10 !== r[j+1] > y * 10 &&
          x * 10 < (r[j] - r[i]) * (y * 10 - r[i+1]) / (r[j+1] - r[i+1]) + r[i]) inside = !inside
    }
    return inside
  })?.number
}

export function normalize(input: string) {
  return input.replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').replace(/آ/g, 'ا')
    .replace(/[۰-۹٠-٩]/g, n => String(n.charCodeAt(0) & 15))
    .replace(/[\s\u200c\u064b-\u065f]/g, '').toLowerCase()
}
export function coordinates(input: string) {
  const parts = input.trim().replace(/\s*[,،]\s*|\s+/g, ',').replace(/٫/g, '.').split(',')
  if (parts.length !== 2) return
  const [lat, lon] = parts.map(normalize).map(Number)
  if (lat > 35 && lat < 36 && lon > 51 && lon < 52) return { lat, lon }
}
export function exportMap(targets: Target[], data: CityIndex, fresh?: Fresh) {
  return {
    type: 'FeatureCollection', attribution: data.attribution, license: 'ODbL-1.0',
    screening: 'Inspection leads only. Not verified damage or calibrated probabilities.',
    snapshot_sha256: data.sha256, snapshot_utc: data.timestamp,
    refresh: fresh && { lat: fresh.lat, lon: fresh.lon, radius_m: fresh.radius, timestamp: fresh.timestamp, provider: fresh.provider },
    features: targets.map(({ lat, lon, ...p }) => {
      const updated = fresh?.candidates.some(t => t.id === p.id)
      return { type: 'Feature', id: p.id, geometry: { type: 'Point', coordinates: [lon, lat] },
        properties: { ...p, verified: false, source: updated ? 'OSM Overpass' : 'OSM Geofabrik',
          as_of: updated ? fresh?.timestamp : data.timestamp } }
    }),
  }
}
