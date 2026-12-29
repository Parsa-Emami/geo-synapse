// SPDX-License-Identifier: MIT
import { project, normalize, type Point } from './tehran.ts'

export type Station = Point & { name: string }
export type Line = {
  id: string; name: string; color: string; relations: number[]
  stations: Station[]; paths: [number, number][][]
}
export type MetroData = { timestamp: string; attribution: string; lines: Line[] }

export function railLayer(line: Line) {
  const path = new Path2D()
  const ring: number[] = []
  for (const segment of line.paths) {
    segment.forEach(([lon, lat], i) => {
      const { x, y } = project({ lon, lat })
      ring.push(x * 10, y * 10)
      if (i === 0) path.moveTo(x, y)
      else path.lineTo(x, y)
    })
  }
  return { path, ring, stations: line.stations, color: line.color }
}

export type Photo = {
  id: number
  station: string
  lines: string[]
  category: string
  nearby?: boolean
  caption: string
  captured: string | null
  captured_at?: string
  published?: string
  date_basis: string
  credit: string
  license: string
  license_url: string
  source?: string
  page: string
  lat?: number
  lon?: number
}
type Membership = Partial<Record<string, number>>
export type Stop = {
  line: Line
  ordinal: number
  station: Station
  photos: Photo[]
}
export type Catalogue = {
  rows: Stop[]
  byLine: Map<string, Stop[]>
  photoCount: number
}

// A stop belongs to a particular service. An interchange or a photo near
// several stations is linked only to the reviewed line/ordinal pairs.
export function catalogue(network: MetroData, original: Photo[], links: Record<string, Membership>,
                          extra: (Photo & { stops: Membership })[]): Catalogue {
  const byLine = new Map<string, Stop[]>()
  for (const line of network.lines) {
    if (byLine.has(line.id)) throw Error('Duplicate metro service')
    byLine.set(line.id, line.stations.map((station, i) => ({
      line, ordinal: i + 1, station, photos: [],
    })))
  }
  if (Object.keys(links).length !== original.length) throw Error('Review metro stop links')
  const seen = new Set<number>()
  function add(photo: Photo, stops: Membership) {
    if (seen.has(photo.id) || !stops || !photo.lines.length ||
      new Set(photo.lines).size !== photo.lines.length || photo.lines.length !== Object.keys(stops).length)
      throw Error('Ambiguous photo membership ' + photo.id)
    if (photo.captured == null ? photo.date_basis !== 'publication' || !photo.published || photo.captured_at
      : photo.date_basis === 'publication') throw Error('Ambiguous photo date ' + photo.id)
    seen.add(photo.id)
    for (const id of photo.lines) {
      const ordinal = stops[id]
      if (ordinal == null) throw Error('Missing stop for photo ' + photo.id)
      const row = byLine.get(id)?.[ordinal - 1]
      if (!row || !Number.isInteger(ordinal) || row.ordinal !== ordinal)
        throw Error('Unknown stop for photo ' + photo.id)
      row.photos.push(photo)
    }
  }
  for (const p of original) add(p, links[p.id])
  for (const p of extra) add(p, p.stops)
  const rows = [...byLine.values()].flat()
  for (const row of rows) row.photos.sort(newest)
  return { rows, byLine, photoCount: seen.size }
}

// A publication timestamp must never displace the most recent known capture.
const newest = (a: Photo, b: Photo) => (b.captured || '').localeCompare(a.captured || '')
  || (!a.captured && !b.captured ? (b.published || '').localeCompare(a.published || '') : 0)
  || a.id - b.id
export function linePhotos(rows: Stop[]) {
  return rows.flatMap(row => row.photos).sort(newest)
}

export function nearbyPhoto(p: Photo) {
  return p.category === 'street' || p.nearby === true
}

export function nearbyOnly(photos: Photo[]) {
  return photos.length > 0 && photos.every(nearbyPhoto)
}

export type CoverageFilter = 'all' | 'covered' | 'missing'

export function directory(rows: Stop[], text: string, mode: CoverageFilter, since = '') {
  const term = normalize(text)
  const entries: { stop: Stop; photos: Photo[] }[] = []
  const unique = new Set<number>()
  let covered = 0, missing = 0
  for (const stop of rows) {
    if (term && !normalize(stop.station.name).includes(term) && !normalize(stop.line.name).includes(term)
      && !stop.photos.some(p => normalize(p.station).includes(term))) continue
    // Capture dates use ISO calendar days. A publication alone cannot qualify.
    const photos = since ? stop.photos.filter(p => p.captured != null && p.captured >= since) : stop.photos
    if (photos.length) covered++
    else missing++
    for (const p of photos) unique.add(p.id)
    if (mode === 'all' || (mode === 'covered') === (photos.length > 0)) entries.push({ stop, photos })
  }
  return { entries, covered, missing, unique: unique.size }
}

export function exportCoverage(network: MetroData, index: Catalogue) {
  return {
    type: 'FeatureCollection', attribution: network.attribution, license: 'ODbL-1.0',
    snapshot_utc: network.timestamp, unique_photos: index.photoCount,
    description: 'Line-stop locations. Archival photographs only. Missing imagery means unknown condition.',
    features: index.rows.map(({ station, ordinal, line, photos }) => ({
      type: 'Feature', id: line.id + '/' + ordinal,
      geometry: { type: 'Point', coordinates: [station.lon, station.lat] },
      properties: {
        line: line.id, line_name: line.name, ordinal, station: station.name,
        photo_count: photos.length, nearby_only: nearbyOnly(photos), latest_capture: photos[0]?.captured ?? null,
        coverage: photos.length ? 'archive' : 'unknown', current_condition: null,
        photos: photos.map(p => ({
          id: p.id, category: p.category, nearby: nearbyPhoto(p), captured: p.captured,
          captured_at: p.captured_at, published: p.published, date_basis: p.date_basis,
          credit: p.credit, source: p.source || 'ویکی‌انبار', page: p.page,
          license: p.license, license_url: p.license_url,
        })),
      },
    })),
  }
}

// Prioritize missing evidence, including a publication without a capture date.
// Even a recent entrance photo needs a human check for visibility of the ground.
const reasons = ['missing', 'vicinity_only', 'no_entrance_view', 'undated', 'outdated', 'review_surface'] as const
export function visits(stops: Stop[], since: string) {
  return stops.map(stop => {
    const direct = stop.photos.filter(p => !nearbyPhoto(p) && p.category === 'entrance')
    const latest = direct.map(p => p.captured ?? '').sort().at(-1) || ''
    const rank = !stop.photos.length ? 0 : nearbyOnly(stop.photos) ? 1 : !direct.length ? 2
      : !latest ? 3 : latest < since ? 4 : 5
    return { stop, latest, rank, reason: reasons[rank] }
  }).sort((a, b) => a.rank - b.rank || a.latest.localeCompare(b.latest))
}

export function captureSheet(plan: ReturnType<typeof visits>, since: string, attribution: string) {
  const quote = (value: number | string) => {
    const s = String(value).replaceAll('"', '""')
    return '"' + (/^\s*[=+@-]/.test(s) ? "'" : '') + s + '"'
  }
  const rows = [['line', 'ordinal', 'station', 'station_lat', 'station_lon', 'reason', 'since',
    'latest_entrance_capture', 'camera_lat', 'camera_lon', 'captured_at', 'heading_deg',
    'photo_id', 'credit', 'license', 'mask_id', 'reviewer', 'station_source']]
  const data = plan.map(({ stop: { line, ordinal, station }, reason, latest }) =>
    [line.id, ordinal, station.name, station.lat, station.lon, reason, since, latest,
      '', '', '', '', '', '', '', '', '', attribution])
  return '\ufeff' + [...rows, ...data].map(row => row.map(quote).join(',')).join('\r\n') + '\r\n'
}
