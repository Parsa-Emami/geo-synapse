// SPDX-License-Identifier: MIT
// Field sheets contain no predictions. Only the analyst opens the private key.
export const MAX_FIELD_BYTES = 6 * 1024 * 1024
const unknown = 'نامشخص'
export const na = 'موضوعیت ندارد'
export const choices = {
  street_side: ['هر دو ضلع', 'شمالی', 'جنوبی', 'شرقی', 'غربی', unknown],
  visibility: ['کامل', 'ناقص', unknown],
  sidewalk: ['دارد', 'ندارد', unknown],
  continuity: ['پیوسته', 'قطع فیزیکی', 'پایان طراحی‌شده', 'گذرگاه', unknown, na],
  surface: ['سالم', 'ترک', 'شکستگی', 'ناهمواری', unknown, na],
  obstacle: ['دارد', 'ندارد', unknown],
}
export type Choice = keyof typeof choices
export const labels: Record<Choice, string> = {
  street_side: 'ضلع مشاهده', visibility: 'وضوح مشاهده', sidewalk: 'پیاده‌رو',
  continuity: 'پیوستگی', surface: 'وضعیت کف', obstacle: 'مانع',
}
export const selectKeys = Object.keys(choices) as Choice[]
export type Role = 'A' | 'B' | 'C'
type Base = { review_id: string; district: number }
export type Visit = Base & Record<Choice | 'visit_date' | 'photo_code' | 'notes', string>
type Key = Base & { kind: 'gap' | 'absent' | 'unmarked_sample'; id: string }
type Feature<T> = {
  type: 'Feature'
  id: string
  geometry: { type: 'Point'; coordinates: [number, number] }
  properties: T
}
type Collection<T> = {
  type: 'FeatureCollection'
  credit: string
  licence: string
  snapshot_sha256: string
  timestamp: string
  features: Feature<T>[]
}
export type Sheet = Collection<Visit> & { reviewer: Role; session: string; locked: boolean }
export type ResearchKey = Collection<Key>
export const today = () => new Date(Date.now() + 3.5 * 3600_000).toISOString().slice(0, 10)
const invalid = 'ساختار فایل، شناسه‌ها یا هندسهٔ نقاط معتبر نیست.'
function check(ok: unknown, reason = invalid): asserts ok {
  if (!ok) throw Error(reason)
}
function object(o: unknown): o is Record<string, unknown> {
  return !!o && typeof o === 'object' && !Array.isArray(o)
}
function exact(o: object, fields: string[]) {
  return Object.keys(o).length === fields.length && fields.every(k => Object.hasOwn(o, k))
}
export function blank({ review_id, district }: Base): Visit {
  return { review_id, district, visit_date: '', street_side: '', visibility: '', sidewalk: '',
    continuity: '', surface: '', obstacle: '', photo_code: '', notes: '' }
}

export function validateVisit(v: Visit) {
  check(exact(v, Object.keys(blank(v))), 'فقط برگهٔ ناشناس بازبین را انتخاب کنید.')
  for (const k of selectKeys) check(v[k] === '' || choices[k].includes(v[k]))
  check(typeof v.visit_date === 'string' && (!v.visit_date ||
    (/^20\d\d-\d\d-\d\d$/.test(v.visit_date) && Number.isFinite(Date.parse(v.visit_date)) &&
      new Date(v.visit_date).toISOString().slice(0, 10) === v.visit_date && v.visit_date <= today())),
    'تاریخ بازدید باید یک روز میلادی معتبر تا امروز باشد.')
  check(typeof v.photo_code === 'string' && (!v.photo_code ||
    /^[A-Za-z][A-Za-z0-9_-]{0,23}$/.test(v.photo_code) && !/\d{8}/.test(v.photo_code)),
    'کد عکس را با حرف لاتین آغاز کنید. فقط حروف لاتین، رقم، خط تیره و زیرخط تا ۲۴ نویسه مجازند.')
  check(typeof v.notes === 'string' && v.notes.length <= 400 &&
    !/[@\u0000-\u0008\u000b-\u001f]|https?:|www\.|[0-9۰-۹٠-٩]{8}/i.test(v.notes),
    'یادداشت باید حداکثر ۴۰۰ نویسه و بدون نشانی اینترنتی، شماره تماس یا ایمیل باشد.')
  for (const k of ['surface', 'continuity'] as const) {
    check(!v[k] || (v.sidewalk === 'ندارد' ? v[k] === na || v[k] === unknown : v[k] !== na),
      'وضعیت کف و پیوستگی را با وجود پیاده‌رو تطبیق دهید.')
  }
}

function read(text: string, key: boolean) {
  check(text.length <= MAX_FIELD_BYTES && new TextEncoder().encode(text).length <= MAX_FIELD_BYTES,
    'حداکثر حجم هر فایل ۶ مگابایت است.')
  let obj: unknown
  try {
    obj = JSON.parse(text)
    const countKeys = (s: string) => s.match(/"(?:[^"\\]|\\.)*"\s*:/g)?.length
    check(countKeys(text) === countKeys(JSON.stringify(obj)))
  } catch { throw Error('فایل GeoJSON خوانا نیست یا کلید تکراری دارد.') }
  check(object(obj) && obj.type === 'FeatureCollection' && Array.isArray(obj.features) &&
    obj.features.length > 0 && obj.features.length <= 2000)
  const fields = ['type', 'credit', 'licence', 'snapshot_sha256', 'timestamp', 'features']
  const resumed = !key && Object.hasOwn(obj, 'reviewer')
  check(exact(obj, resumed ? [...fields, 'reviewer', 'session', 'locked'] : fields))
  check(typeof obj.snapshot_sha256 === 'string' && /^[a-f0-9]{64}$/.test(obj.snapshot_sha256) &&
    typeof obj.timestamp === 'string' && /^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(obj.timestamp) &&
    Number.isFinite(Date.parse(obj.timestamp)) && Date.parse(obj.timestamp) <= Date.now() &&
    new Date(obj.timestamp).toISOString() === obj.timestamp.slice(0, -1) + '.000Z' &&
    typeof obj.credit === 'string' && obj.credit.includes('OpenStreetMap contributors') &&
    obj.credit.length <= 180 && obj.licence === 'https://opendatacommons.org/licenses/odbl/1-0/',
    'زمان، اثر انگشت یا انتساب منبع معتبر نیست.')
  const seen = new Set<string>(), targets = new Set<string>()
  for (const f of obj.features) {
    check(object(f) && exact(f, ['id', 'type', 'geometry', 'properties']) && f.type === 'Feature' &&
      typeof f.id === 'string' && /^TH-\d{3,6}$/.test(f.id) && !seen.has(f.id) &&
      object(f.geometry) && exact(f.geometry, ['type', 'coordinates']) && f.geometry.type === 'Point' &&
      Array.isArray(f.geometry.coordinates) && f.geometry.coordinates.length === 2)
    seen.add(f.id)
    const [lon, lat] = f.geometry.coordinates
    check(Number.isFinite(lon) && lon >= 51 && lon <= 51.8 &&
      Number.isFinite(lat) && lat >= 35.4 && lat <= 35.95)
    const p = f.properties
    check(object(p) && p.review_id === f.id && typeof p.district === 'number' &&
      Number.isInteger(p.district) && p.district >= 1 && p.district <= 22)
    if (key) {
      check(typeof p.id === 'string' && !targets.has(p.id) && p.verified === false &&
        Array.isArray(p.ways) && p.ways.length === (p.kind === 'gap' ? 2 : 1) &&
        p.ways.every(w => Number.isSafeInteger(w) && w > 0) &&
        ((p.kind === 'gap' && /^gap-\d+-\d+$/.test(p.id)) ||
         (p.kind === 'absent' && p.id === 'absent-' + p.ways[0]) ||
         (p.kind === 'unmarked_sample' && p.id === 'comparison-' + p.ways[0])),
        'کلید پژوهشگر با طرح برداشت سازگار نیست.')
      targets.add(p.id)
    } else {
      validateVisit(p as Visit)
    }
  }
  return obj
}

export function parseSheet(text: string, role: Role, final = false): Sheet {
  const obj = read(text, false)
  if (!Object.hasOwn(obj, 'reviewer')) {
    check(!final, 'نسخهٔ نهاییِ خروجی بازبین را انتخاب کنید.')
    return { ...obj, reviewer: role, session: crypto.randomUUID(), locked: false } as Sheet
  }
  check(obj.reviewer === role && typeof obj.session === 'string' &&
    /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(obj.session) &&
    typeof obj.locked === 'boolean', 'نقش بازبین یا شناسهٔ جلسه سازگار نیست.')
  check(!final || obj.locked, 'نسخهٔ نهاییِ خروجی بازبین را انتخاب کنید.')
  return obj as Sheet
}
export function parseKey(text: string): ResearchKey {
  return read(text, true) as ResearchKey
}
export function saveSheet(sheet: Sheet, lock: boolean) {
  for (const row of sheet.features) {
    try { validateVisit(row.properties) }
    catch (e) { throw Error(row.id + ' · ' + (e as Error).message) }
  }
  const text = JSON.stringify({ ...sheet, locked: sheet.locked || lock })
  check(new TextEncoder().encode(text).length <= MAX_FIELD_BYTES, 'حجم خروجی بیش از حد مجاز است.')
  return text
}
export function complete(v: Visit) {
  return !!v.visit_date && selectKeys.every(k => !!v[k])
}

function match(key: Collection<Base>, sheet: Sheet, role: Role) {
  check(sheet.locked && sheet.reviewer === role && key.timestamp === sheet.timestamp &&
    key.snapshot_sha256 === sheet.snapshot_sha256 && key.credit === sheet.credit &&
    key.licence === sheet.licence && key.features.length === sheet.features.length,
    'نسخه، نقش بازبین، منبع یا تعداد ردیف‌ها با کلید منطبق نیست.')
  const rows = new Map(sheet.features.map(f => [f.id, f]))
  return key.features.map(k => {
    const f = rows.get(k.id)
    check(f && f.properties.district === k.properties.district &&
      f.geometry.coordinates.every((v, i) => v === k.geometry.coordinates[i]),
      'شناسه، منطقه یا مختصات با کلید تطابق ندارد.')
    return f.properties
  })
}

export const statusLabels = {
  pending: 'ثبت ناتمام', unknown: 'شواهد ناکافی', conflict: 'داوری سوم', agreed: 'توافق کامل',
}
export type Status = keyof typeof statusLabels

// Wilson score interval, conditional on this selected subset of agreeing pairs.
function estimate(total: number, eligible: number, positive: number) {
  if (!eligible) return { total, eligible, positive, interval: null }
  const z = 1.95996398454, p = positive / eligible
  const k = z * z / eligible
  const center = (p + k / 2) / (1 + k)
  const radius = z * Math.sqrt((p * (1 - p) + k / 4) / eligible) / (1 + k)
  return { total, eligible, positive, interval: {
    rate: p, low: Math.max(0, center - radius), high: Math.min(1, center + radius),
  } }
}

export function thirdOpinions(queue: Collection<Visit>, c: Sheet, a: Sheet, b: Sheet) {
  check(c.session !== a.session && c.session !== b.session, 'داور سوم باید جلسهٔ مستقلی داشته باشد.')
  const reviews = match(queue, c, 'C')
  return new Map(reviews.map(v => [v.review_id, v]))
}

export function compareReviews(a: Sheet, b: Sheet, key: ResearchKey) {
  check(a.session !== b.session, 'شناسهٔ دو جلسه یکی است. برگه‌های مستقل را انتخاب کنید.')
  const first = match(key, a, 'A'), second = match(key, b, 'B')
  const counts = { pending: 0, unknown: 0, conflict: 0, agreed: 0 }
  const rows = key.features.map((feature, i) => {
    const left = first[i], right = second[i]
    const differences = selectKeys.filter(k => left[k] !== right[k])
    let status: Status
    if (!complete(left) || !complete(right)) status = 'pending'
    else if (left.visibility !== 'کامل' || right.visibility !== 'کامل' ||
      left.visit_date !== right.visit_date || left.street_side !== right.street_side ||
      selectKeys.some(k => left[k] === unknown || right[k] === unknown)) status = 'unknown'
    else status = differences.length ? 'conflict' : 'agreed'
    counts[status]++
    return { feature, left, right, status, differences }
  })
  // Export just the coordinates and empty observation fields to the third reviewer.
  const { credit, licence, timestamp, snapshot_sha256 } = key
  const queue: Collection<Visit> = { type: 'FeatureCollection', credit, licence, timestamp, snapshot_sha256,
    features: rows.filter(row => row.status === 'conflict').map(({ feature: f }) => ({
      type: 'Feature', id: f.id, geometry: f.geometry, properties: blank(f.properties),
    })) }
  const group = (kind: Key['kind']) => rows.filter(r => r.feature.properties.kind === kind)
  const absent = group('absent'), gaps = group('gap'), controls = group('unmarked_sample')
  const both = absent.filter(r => r.status === 'agreed' && r.left.street_side === 'هر دو ضلع')
  const visible = gaps.filter(r => r.status === 'agreed' && r.left.sidewalk === 'دارد')
  const continuity = (label: string) => visible.filter(r => r.left.continuity === label).length
  const summary = {
    absent: estimate(absent.length, both.length, both.filter(r => r.left.sidewalk === 'ندارد').length),
    gap: estimate(gaps.length, visible.length, continuity('قطع فیزیکی')),
    intentional: continuity('پایان طراحی‌شده'), crossings: continuity('گذرگاه'),
    controls: { total: controls.length, agreed: controls.filter(r => r.status === 'agreed').length },
  }
  return { counts, rows, queue, summary }
}
