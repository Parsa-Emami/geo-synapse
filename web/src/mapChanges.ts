// SPDX-License-Identifier: MIT
import { distance, type Fresh, type Target } from './tehran.ts'

type Marker = Omit<Target, 'priority' | 'linkScore'>
export type Archive = { timestamp: string; sha256: string; candidates: Marker[] }
type Current = { timestamp: string; sha256: string; candidates: Target[] }
type Difference = {
  id: string; change: 'added' | 'removed' | 'revised'; before?: Marker; after?: Target
  position_only?: boolean; offset_m?: number
}

// Keep endpoint order, way order, model scores and display priority out of the comparison.
function observation(p: Marker) {
  const { kind, district, evidence, endpoints, ways, distance } = p
  return { kind, district, ways: ways.slice().sort((a, b) => a - b),
    evidence: evidence.slice().sort(), endpoints: endpoints?.map(q => [q.lon, q.lat]).sort(), distance }
}

function evidence(p: Marker) {
  return { lat: p.lat, lon: p.lon, ...observation(p) }
}

export function mapChanges(archive: Archive, city: Current, fresh?: Fresh) {
  const start = fresh ? city : archive, end = fresh ?? city
  if (!(Date.parse(start.timestamp) < Date.parse(end.timestamp)) || (!fresh && start.sha256 === city.sha256))
    return { error: 'برای مقایسه، دو نسخه با زمان متفاوت و ترتیب معتبر لازم است.' }
  // A live response covers just one circle. Do not count the rest of the city as removals.
  const inScope = (p: Marker) => !fresh || distance(p, fresh) <= fresh.radius
  const a = start.candidates.filter(inScope), b = end.candidates.filter(inScope)
  const past = new Map(a.map(p => [p.id, p])), current = new Map(b.map(p => [p.id, p]))
  if (a.length !== past.size || b.length !== current.size)
    return { error: 'شناسهٔ تکراری در دادهٔ نقشه وجود دارد. مقایسه ممکن نیست.' }
  const rows: Difference[] = []
  for (const [id, after] of current) {
    const before = past.get(id)
    if (!before) rows.push({ id, change: 'added', after })
    else {
      const sameEvidence = JSON.stringify(observation(before)) === JSON.stringify(observation(after))
      const offset = distance(before, after)
      if (offset > 0 || !sameEvidence) rows.push({
        id, change: 'revised', before, after, position_only: sameEvidence, offset_m: +offset.toFixed(2),
      })
    }
  }
  for (const [id, before] of past) {
    if (!current.has(id)) rows.push({ id, change: 'removed', before })
  }
  return { data: { rows, from: start.timestamp, to: end.timestamp,
    from_sha256: start.sha256, to_sha256: fresh ? null : city.sha256,
    provider: fresh?.provider,
    scope: fresh ? { center: [fresh.lon, fresh.lat], radius_m: fresh.radius } : 'Tehran',
    before_count: a.length, after_count: b.length } }
}

export function exportChanges({ rows, ...metadata }: NonNullable<ReturnType<typeof mapChanges>['data']>) {
  return { type: 'FeatureCollection', ...metadata,
    credit: '© OpenStreetMap contributors · ODbL 1.0 · https://www.openstreetmap.org/copyright',
    licence: 'https://opendatacommons.org/licenses/odbl/1-0/', purpose: 'osm_screening_changes_only',
    features: rows.map(({ id, before, after, change, position_only, offset_m }) => {
      const p = after ?? before!
      return { type: 'Feature', id, geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
        properties: { change, verified: false, position_only, offset_m, before: before ? evidence(before) : null,
          after: after ? evidence(after) : null } }
    }) }
}
