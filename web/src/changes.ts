// SPDX-License-Identifier: MIT
import { blank, compareReviews, statusLabels, type ResearchKey, type Sheet, type Visit } from './fieldwork.ts'

type Review = ReturnType<typeof compareReviews>['rows'][number]
export const changes = {
  unresolved: 'نیاز به بازدید دوباره', emerged: 'نشانهٔ تازه', persistent: 'تکرار نشانه',
  shifted: 'تغییر نوع نشانه', cleared: 'در نوبت دوم دیده نشد', none: 'بدون نشانهٔ منتخب',
}
export const tiers = {
  access: 'بررسی دسترسی', surface: 'بررسی کف‌سازی', revisit: 'رفع ابهام', monitor: 'پایش',
}
export type Tier = keyof typeof tiers
export const issues = {
  absent: 'نبود پیاده‌رو', gap: 'قطع فیزیکی', obstacle: 'مانع',
  fracture: 'شکستگی', crack: 'ترک', uneven: 'ناهمواری',
}
type Issue = keyof typeof issues
type Change = keyof typeof changes
type Row = {
  id: string; first: Review; second: Review; reason: string
  before: Issue[]; after: Issue[]; tier: Tier; change: Change
}

function signs(v: Visit) {
  const found: Issue[] = []
  if (v.sidewalk === 'ندارد') found.push('absent')
  if (v.continuity === 'قطع فیزیکی') found.push('gap')
  if (v.obstacle === 'دارد') found.push('obstacle')
  if (v.surface === 'شکستگی') found.push('fracture')
  if (v.surface === 'ترک') found.push('crack')
  if (v.surface === 'ناهمواری') found.push('uneven')
  return found
}

function blocked(a: Review, b: Review, start: string) {
  if (a.status !== 'agreed') return 'نوبت اول · ' + statusLabels[a.status]
  if (b.status !== 'agreed') return 'نوبت دوم · ' + statusLabels[b.status]
  if (a.left.visit_date < start) return 'بازدید پیش از تاریخ نقشهٔ مبناست.'
  if (b.left.visit_date <= a.left.visit_date) return 'تاریخ نوبت دوم باید پس از نوبت اول باشد.'
  if (a.left.street_side !== b.left.street_side) return 'ضلع دو بازدید متفاوت است.'
  if (a.left.street_side !== 'هر دو ضلع' && (a.feature.properties.kind === 'absent' ||
      a.left.sidewalk === 'ندارد' || b.left.sidewalk === 'ندارد')) return 'بررسی نبود پیاده‌رو به مشاهدهٔ هر دو ضلع نیاز دارد.'
  return ''
}

export function compareRounds(key: ResearchKey, a1: Sheet, b1: Sheet, a2: Sheet, b2: Sheet) {
  if (new Set([a1.session, b1.session, a2.session, b2.session]).size !== 4)
    throw Error('هر چهار برگه باید شناسهٔ جلسهٔ جداگانه داشته باشند.')
  // Each pair is matched to the same immutable sampling frame, in key order.
  const one = compareReviews(a1, b1, key), two = compareReviews(a2, b2, key)
  const start = new Date(Date.parse(key.timestamp) + 3.5 * 3600_000).toISOString().slice(0, 10)
  const rows = one.rows.map((first, i): Row => {
    const second = two.rows[i], id = first.feature.id
    const reason = blocked(first, second, start)
    if (reason) return { id, first, second, reason, before: [], after: [], tier: 'revisit', change: 'unresolved' }
    const before = signs(first.left), after = signs(second.left)
    const change = !after.length ? (before.length ? 'cleared' : 'none') : !before.length ? 'emerged'
      : before.join() === after.join() ? 'persistent' : 'shifted'
    const tier = !after.length ? 'monitor' : after.some(k => ['absent', 'gap', 'obstacle'].includes(k))
      ? 'access' : 'surface'
    return { id, first, second, reason, before, after, tier, change }
  })
  const order = Object.keys(tiers)
  rows.sort((a, b) => order.indexOf(a.tier) - order.indexOf(b.tier) || a.id.localeCompare(b.id))
  return { rows, timestamp: key.timestamp, snapshot_sha256: key.snapshot_sha256, licence: key.licence }
}

export function followUp(key: ResearchKey) {
  const { credit, timestamp, licence, snapshot_sha256 } = key
  return { type: 'FeatureCollection', credit, timestamp, licence, snapshot_sha256,
    features: key.features.map(({ id, geometry, properties }) =>
      ({ type: 'Feature', id, geometry, properties: blank(properties) })) }
}

export const eligible = (row: Row) => row.tier === 'access' || row.tier === 'surface'

export function fieldReport(result: ReturnType<typeof compareRounds>, {
  independent, approved, referralsOnly = false,
}: { independent: boolean; approved: ReadonlySet<string>; referralsOnly?: boolean }) {
  if (!independent) throw Error('تأیید استقلال بازبین‌ها لازم است.')
  const { timestamp, snapshot_sha256, licence } = result
  return { type: 'FeatureCollection', credit: '© OpenStreetMap contributors · ODbL 1.0',
    timestamp, snapshot_sha256, licence, source: 'paired_field_reviews', independent_reviews_attested: independent,
    purpose: referralsOnly ? 'assess_intervention' : 'review',
    features: result.rows.flatMap(row => {
      const referred = eligible(row) && approved.has(row.id)
      if (referralsOnly && !referred) return []
      const { id, first, second, change, tier, before, after, reason } = row
      // Do not emit either reviewer's disputed answers or free text.
      return [{ type: 'Feature', id, geometry: first.feature.geometry, properties: {
        review_id: id, district: first.feature.properties.district, change, tier, referred,
        first_status: first.status, second_status: second.status,
        ...(reason ? { reason } : { side: first.left.street_side,
          first_date: first.left.visit_date, second_date: second.left.visit_date, before, after }),
      } }]
    }) }
}
