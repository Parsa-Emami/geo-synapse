// SPDX-License-Identifier: MIT
import { linkModel } from './linkModel.ts'

// Inspection targets only. No generated link changes the routing graph.
type Point = { lat: number; lon: number }
export type Way = {
  id: number
  nodes: number[]
  geometry: Point[]
  tags: Record<string, string>
}
export type Candidate = Point & {
  id: string
  kind: 'gap' | 'rough' | 'absent'
  ways: number[]
  priority: number
  linkScore?: number
  evidence: string[]
  endpoints?: [Point, Point]
  distance?: number
}

// Local metric approximation around Tehran, shared by the batch and live scans.
const east = 90_500, north = 111_000
const dx = (a: Point, b: Point) => (b.lon - a.lon) * east
const dy = (a: Point, b: Point) => (b.lat - a.lat) * north
const length = (a: Point, b: Point) => Math.hypot(dx(a, b), dy(a, b))
const rounded = (p: Point) => ({ lat: +p.lat.toFixed(7), lon: +p.lon.toFixed(7) })
const positiveId = (id: number) => Number.isSafeInteger(id) && id > 0

function complete(w: Way) {
  return positiveId(w.id) && Array.isArray(w.nodes) && Array.isArray(w.geometry) &&
    w.nodes.length >= 2 && w.nodes.length === w.geometry.length && w.nodes.every(positiveId) &&
    w.geometry.every(p => p && Number.isFinite(p.lat) && Math.abs(p.lat) <= 90 &&
      Number.isFinite(p.lon) && Math.abs(p.lon) <= 180) && w.tags?.highway
}

function eligible({ tags: t, nodes }: Way) {
  return nodes[0] !== nodes.at(-1) && (t.area ?? 'no') === 'no' &&
    (!t.access || ['yes', 'permissive', 'designated'].includes(t.access)) &&
    (!t.foot || ['yes', 'permissive', 'designated'].includes(t.foot)) &&
    !t.construction && !t.proposed && !t['access:conditional'] && !t['foot:conditional'] &&
    (t.indoor ?? 'no') === 'no' && (t.bridge ?? 'no') === 'no' && (t.tunnel ?? 'no') === 'no' &&
    (t.layer ?? '0') === '0' && (t.level ?? '0') === '0' &&
    (!t.crossing || t.crossing === 'no') && t.footway !== 'crossing' && t.path !== 'crossing'
}

function walking(t: Way['tags']) {
  return (t.highway === 'footway' && (!t.footway || t.footway === 'sidewalk')) ||
    (t.highway === 'path' && (t.footway === 'sidewalk' || t.path === 'sidewalk'))
}

// A tag describes an entire way. Locate its marker halfway along its length,
// not at an arbitrary vertex or halfway across a bend.
function halfway(points: Point[]): Point | undefined {
  let remaining = 0
  for (let i = 1; i < points.length; i++) remaining += length(points[i - 1], points[i]) / 2
  if (!remaining) return
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i], segment = length(a, b)
    if (segment > 0 && remaining <= segment) {
      const f = remaining / segment
      return rounded({ lat: a.lat + f * (b.lat - a.lat), lon: a.lon + f * (b.lon - a.lon) })
    }
    remaining -= segment
  }
}

const severity = new Map([
  ['bad', 72], ['very_bad', 80], ['horrible', 86], ['very_horrible', 92], ['impassable', 96],
])
const streets = new Set(['residential', 'living_street', 'service', 'unclassified', 'road',
  'tertiary', 'secondary', 'primary', 'tertiary_link', 'secondary_link', 'primary_link'])

function tagged({ id, tags: t, geometry }: Way): Candidate | undefined {
  // Most city roads contribute only topology. Avoid allocating evidence
  // sets and looking up each side for those streets.
  const pedestrian = walking(t)
  if (pedestrian ? !severity.has(t.smoothness) : !streets.has(t.highway) ||
    !Object.keys(t).some(k => k === 'sidewalk' || k.startsWith('sidewalk:'))) return
  const absent = new Set<string>(), rough = new Set<string>()
  let priority = 0
  function inspect(key: string) {
    const value = t[key]
    const score = severity.get(value)
    if (score) {
      rough.add(key + '=' + value)
      priority = Math.max(priority, score)
    }
  }
  if (pedestrian) inspect('smoothness')
  else {
    // Per-side declarations take precedence. Never transfer carriageway
    // smoothness to its sidewalks, or conflate separate mapping with absence.
    let missing = 0
    for (const side of ['left', 'right']) {
      const presence = [`sidewalk:${side}`, 'sidewalk:both', 'sidewalk'].find(k => t[k] != null)
      const value = presence && t[presence]
      if (presence && (value === 'no' || value === 'none')) {
        missing++
        absent.add(presence + '=' + value)
      } else if (value !== 'separate' && value !== (side === 'left' ? 'right' : 'left')) {
        const key = [`sidewalk:${side}:smoothness`, 'sidewalk:both:smoothness', 'sidewalk:smoothness']
          .find(k => t[k] != null)
        if (key) inspect(key)
      }
    }
    if (missing < 2) absent.clear()
  }
  if (!rough.size && !absent.size) return
  const pos = halfway(geometry)
  if (!pos) return
  const kind = rough.size ? 'rough' : 'absent'
  return { ...pos, id: kind + '-' + id, kind, ways: [id], priority: priority || 50,
    evidence: [...(rough.size ? rough : absent)] }
}

type End = {
  node: number
  way: number
  point: Point
  inside: Point
  source: string
  name: string
}

function endpoint(w: Way, start: boolean): End | undefined {
  const i = start ? 0 : w.nodes.length - 1, sign = start ? 1 : -1
  const point = w.geometry[i]
  // Ignore small digitisation steps when measuring the outgoing tangent.
  for (let j = i + sign; w.geometry[j]; j += sign) {
    const inside = w.geometry[j], d = length(point, inside)
    if (d >= 4 || (!w.geometry[j + sign] && d >= 2)) {
      const name = (w.tags['name:fa'] || w.tags.name || '').normalize('NFKC')
        .replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').replace(/[\s\u200c\u064b-\u065f]/g, '').toLowerCase()
      return { node: w.nodes[i], way: w.id, point, inside, name,
        source: w.tags.footway === 'sidewalk' ? 'footway=sidewalk' :
          w.tags.path === 'sidewalk' ? 'path=sidewalk' : 'highway=footway' }
    }
  }
}

function angle({ point, inside }: End, to: Point) {
  const dot = dx(inside, point) * dx(point, to) + dy(inside, point) * dy(point, to)
  const cosine = dot / (length(point, inside) * length(point, to))
  return Math.acos(Math.max(-1, Math.min(1, cosine))) * 180 / Math.PI
}

const maxGap = 18
function proposal(a: End, b: End): Candidate | undefined {
  if (a.way === b.way) return
  const d = length(a.point, b.point)
  const explicit = Number(a.source !== 'highway=footway') + Number(b.source !== 'highway=footway')
  // Two differently named alleys can face each other across a property.
  if (!explicit && a.name && b.name && a.name !== b.name) return
  if (d < 2 - 1e-6 || d > (explicit ? maxGap : 12) + 1e-6) return
  const first = angle(a, b.point), second = angle(b, a.point)
  const deviation = Math.max(first, second)
  if (deviation > (explicit ? 25 : 15)) return
  // Match the units and inward-facing tangents in scripts/train_gap.py.
  const dot = dx(a.inside, a.point)*dx(b.point, b.inside) + dy(a.inside, a.point)*dy(b.point, b.inside)
  const cosine = dot / (length(a.inside, a.point) * length(b.point, b.inside))
  const turn = Math.acos(Math.min(1, Math.max(-1, cosine))) * 180 / Math.PI
  const [bias, dist, lo, hi, bend] = linkModel.weights
  const logit = bias + dist*d/18 + lo*Math.min(first, second)/60 + hi*deviation/60 + bend*turn/120
  return {
    ...rounded({ lat: (a.point.lat + b.point.lat) / 2, lon: (a.point.lon + b.point.lon) / 2 }),
    id: 'gap-' + Math.min(a.node, b.node) + '-' + Math.max(a.node, b.node),
    endpoints: [rounded(a.point), rounded(b.point)],
    linkScore: Math.round(100 / (1 + Math.exp(-logit))),
    kind: 'gap', ways: [a.way, b.way].sort((x, y) => x - y), distance: +d.toFixed(1),
    priority: Math.round(60 + 12 * explicit - deviation / 2 - d / 2),
    evidence: [a.source === b.source ? a.source + ' × 2' : [a.source, b.source].sort().join(' + '),
      'Δθ ≤ ' + Math.ceil(deviation) + '°'],
  }
}

function intersects(a: Point, b: Point, c: Point, d: Point) {
  const side = (p: Point, q: Point, r: Point) => dx(p, q) * dy(p, r) - dy(p, q) * dx(p, r)
  const overlaps = (p: number, q: number, r: number, s: number) =>
    Math.max(Math.min(p, q), Math.min(r, s)) <= Math.min(Math.max(p, q), Math.max(r, s))
  return overlaps(a.lat, b.lat, c.lat, d.lat) && overlaps(a.lon, b.lon, c.lon, d.lon) &&
    side(a, b, c) * side(a, b, d) <= 0 && side(c, d, a) * side(c, d, b) <= 0
}

type Link = { a: End; b: End; candidate: Candidate; blocked: boolean }
const cellX = (p: Point) => Math.floor((p.lon - 51) * east / maxGap)
const cellY = (p: Point) => Math.floor((p.lat - 35) * north / maxGap)
const key = (x: number, y: number) => x + ':' + y

// Reject an implied link through any supplied segment, even where OSM IDs
// differ. The grid indexes only the short proposals, not the whole city.
function blockIntersections(ways: Way[], links: Link[]) {
  if (!links.length) return
  const index = new Map<string, Link[]>()
  for (const link of links) {
    const { a, b } = link
    for (let x = Math.min(cellX(a.point), cellX(b.point)); x <= Math.max(cellX(a.point), cellX(b.point)); x++)
      for (let y = Math.min(cellY(a.point), cellY(b.point)); y <= Math.max(cellY(a.point), cellY(b.point)); y++) {
        const k = key(x, y)
        if (!index.has(k)) index.set(k, [])
        index.get(k)!.push(link)
      }
  }
  for (const w of ways) {
    for (let i = 1; i < w.geometry.length; i++) {
      const c = w.geometry[i - 1], d = w.geometry[i]
      const check = (link: Link) => {
        if (link.blocked) return
        const { a, b } = link
        if ([a.node, b.node].some(n => n === w.nodes[i - 1] || n === w.nodes[i])) return
        if (intersects(a.point, b.point, c, d)) link.blocked = true
      }
      const x0 = Math.min(cellX(c), cellX(d)), x1 = Math.max(cellX(c), cellX(d))
      const y0 = Math.min(cellY(c), cellY(d)), y1 = Math.max(cellY(c), cellY(d))
      if ((x1 - x0 + 1) * (y1 - y0 + 1) > links.length) links.forEach(check)
      else for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) index.get(key(x, y))?.forEach(check)
    }
  }
}

/** Pass complete, uncut ways from a buffered region. Crop the returned points, never the inputs. */
export function predict(ways: Way[]): Candidate[] {
  const unique = new Map<number, Way>(), visits = new Map<number, number>()
  for (const w of ways) {
    if (!w || !complete(w) || unique.has(w.id)) continue
    unique.set(w.id, w)
    if (walking(w.tags)) {
      visits.set(w.nodes[0], 0)
      visits.set(w.nodes.at(-1)!, 0)
    }
  }
  // Count all ways touching a candidate end, including steps, crossing
  // interiors and restricted ways. Unrelated node IDs need no storage.
  for (const w of unique.values()) {
    for (const n of w.nodes) {
      const count = visits.get(n)
      if (count !== undefined) visits.set(n, count + 1)
    }
  }
  const result: Candidate[] = []
  // A dense cluster of loose ends within an 18 m square is not a reliable
  // continuation. Null cells veto the entire adjacent search neighbourhood.
  const grid = new Map<string, End[] | null>()
  for (const w of unique.values()) {
    if (!eligible(w)) continue
    const tag = tagged(w)
    if (tag) result.push(tag)
    if (!walking(w.tags) || w.tags.noexit === 'yes' || w.tags.junction) continue
    for (const start of [true, false]) {
      if (visits.get(start ? w.nodes[0] : w.nodes.at(-1)!) !== 1) continue
      const a = endpoint(w, start)
      if (!a) continue
      const k = key(cellX(a.point), cellY(a.point))
      const bucket = grid.get(k)
      if (bucket === undefined) grid.set(k, [a])
      else if (bucket && bucket.length < 64) bucket.push(a)
      else grid.set(k, null)
    }
  }
  // A fork invalidates both pairings. Keep at most one proposal per end.
  const matches = new Map<number, Link | null>()
  for (const bucket of grid.values()) {
    if (!bucket) continue
    const x = cellX(bucket[0].point), y = cellY(bucket[0].point)
    for (let i = x - 1; i <= x + 1; i++) for (let j = y - 1; j <= y + 1; j++) {
      const neighbours = grid.get(key(i, j))
      if (neighbours === undefined) continue
      if (neighbours === null) {
        for (const a of bucket) matches.set(a.node, null)
        continue
      }
      for (const a of bucket) for (const b of neighbours) {
        if (a.node >= b.node) continue
        const candidate = proposal(a, b)
        if (!candidate) continue
        const link = { a, b, candidate, blocked: false }
        for (const n of [a.node, b.node]) matches.set(n, matches.has(n) ? null : link)
      }
    }
  }
  const pairs: Link[] = []
  for (const [n, link] of matches) {
    if (link && link.a.node === n && matches.get(link.b.node) === link) pairs.push(link)
  }
  blockIntersections([...unique.values()], pairs)
  for (const pair of pairs) if (!pair.blocked) result.push(pair.candidate)
  return result.sort((a, b) => b.priority - a.priority || a.id.localeCompare(b.id, 'en'))
}
