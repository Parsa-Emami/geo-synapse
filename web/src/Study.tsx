// SPDX-License-Identifier: MIT
import { useState, useEffect } from 'react'
import { ArrowUpLeft, ChartNoAxesColumn, Download, Images, Route, Scale, Users, ScanEye } from 'lucide-react'
import { get, docs, fa } from './data'
import { type Key, type Level, LEVELS } from './report'
import { paired } from './paired'
import readiness from '../../docs/open-data/tehran-readiness.json'
import visits from '../../docs/open-data/tehran-visits.csv?url&no-inline'
import './study.css'

const attributes = {
  safe: 'احساس امنیت',
  lively: 'سرزندگی',
  beautiful: 'زیبایی',
  wealthy: 'برخورداری ظاهری',
  depressing: 'دلگیری',
  boring: 'یکنواختی',
}
type Attribute = keyof typeof attributes
type Value = number | null
type Scores = Record<Attribute, Value>
type Errors = { small_mae: Value; large_mae: Value; midpoint_mae: Value; delta: Value }
type Mumbai = {
  attributes: Attribute[]
  audit: { raters: number; input_rows: number; distinct_photo_rater_pairs: number }
  valid: Record<'2b' | '8b', number>
  timing: { shared: number; median_seconds: Record<Size, Value> }
  sensitivity: {
    ci95: [number, number] | null
    full_delta_bounds: [number, number] | null
    missing_cells: number | null
  }
  macro: Errors
  metrics: Record<
    Attribute,
    Errors & {
      small_rho: Value
      large_rho: Value
      small_bias: Value
      large_bias: Value
      small_rmse: Value
      large_rmse: Value
      ci95: [number, number] | null
      shared: number
      small: number
      large: number
      wins: number[] | null
    }
  >
  rows: {
    id: number
    source_url: string
    reference: Record<Attribute, { median: Value; n: number }>
    small: Scores | null
    large: Scores | null
  }[]
}
type Size = '2b' | '8b'
type Cell = {
  scores: Record<Key, Value> | null
  flags: string[]
  protocol_valid: boolean
  elapsed_seconds: number
}
type Scene = {
  id: string
  scene_fa: string
  page: string
  date: string
  station: string
  credit: string
  license: string
  license_url: string
  green_pct: number
  distance_m: number
  gps_in_original: boolean
  models: Record<Size, Record<Level, Cell>>
}
type Tehran = {
  external_segmentation: {
    pooled_pixels: { iou: number; dice: number }
    equal_images: {
      gvi_mae_pp: number
      mean_iou: number
      images_with_valid_pixels: number
      images_with_nonempty_union: number
    }
  }
  views: Scene[]
  indicators: Key[]
  by_level: Record<
    Level,
    Record<Key, { small: number; large: number; shared: number; changed: number; mad: Value; delta: Value }>
  >
  retest: Record<
    Size,
    { valid_pairs: number; numeric_matches: number; hash_matches: number; changed: number; shared: number }
  >
}
type Station = {
  name: string
  station: string
  mapped_m: number
  reachable_100m: Value
  reachable_200m: Value
}
type London = {
  ratings: number
  photo_count: number
  respondents: number
  items: Record<string, { counts: number[]; median: number; mean: number }>
}
type StudyData = { mumbai: Mumbai; tehran: Tehran; stops: Station[]; london: London }
type Names = Record<Key, string>
const fixed = (n: Value | undefined, digits = 2) =>
  n == null
    ? '—'
    : n.toLocaleString('fa-IR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
const signed = (v: Value) => (
  <bdi dir="ltr">
    {v != null && v > 0 ? '+' : ''}
    {fixed(v, 3)}
  </bdi>
)
const reference = (file: string, label: string) => (
  <a className="out" href={docs + file + '.md'} target="_blank" rel="noreferrer">
    {label}
    <ArrowUpLeft size={15} />
  </a>
)
const sections = [
  ['mumbai', 'انسان و مدل در بمبئی', Users],
  ['tehran', 'عکس‌های تهران', Images],
  ['stops', 'شبکهٔ ایستگاه‌ها', Route],
  ['london', 'پیمایش لندن', ChartNoAxesColumn],
] as const
const sizes = ['2b', '8b'] as const
const levels = { BASE: 'پایه', GUIDED: 'راهنمایی‌شده', EXPERT: 'تخصصی' }
const warnings: Record<string, string> = {
  uniform_all_indices: 'یکنواختی نمره‌ها',
  repeated_reason: 'تکرار دلیل',
  check_language: 'بررسی زبان',
}

function MumbaiPanel({ data: m }: { data: Mumbai }) {
  const [attr, choose] = useState<Attribute>('safe')
  const [id, setId] = useState(0)
  const d = m.metrics[attr],
    row = m.rows[id]
  const ceiling = Math.max(
    1,
    ...m.attributes.flatMap((k) => [m.metrics[k].small_mae ?? 0, m.metrics[k].large_mae ?? 0]),
  )
  return (
    <>
      <div className="study-facts">
        <div>
          <small>مرجع انسانی</small>
          <strong>{fa(m.audit.raters)} نفر</strong>
          <span>{fa(m.rows.length)} عکس خیابانی</span>
        </div>
        {sizes.map((size, i) => (
          <div key={size} className={size === '2b' ? 'aqua' : 'gold'}>
            <small dir="ltr">Qwen3-VL · {size.toUpperCase()}</small>
            <strong>{fixed(i ? m.macro.large_mae : m.macro.small_mae, 3)}</strong>
            <span>میانگین خطا · {fa(m.valid[size])} پاسخ معتبر</span>
          </div>
        ))}
        <div>
          <small>پیش‌بینی ثابت ۴</small>
          <strong>{fixed(m.macro.midpoint_mae, 3)}</strong>
          <span>میانگین خطای روش ثابت</span>
        </div>
      </div>
      {m.sensitivity.ci95 && m.sensitivity.full_delta_bounds && (
        <aside className="study-notice">
          <strong>
            {m.sensitivity.ci95[0] <= 0 && m.sensitivity.ci95[1] >= 0
              ? 'با این داده‌ها برندهٔ روشنی نداریم'
              : 'مقایسهٔ میانگین خطاها'}
          </strong>
          <p>
            اختلاف میانگین خطا (۸B منهای ۲B) برابر {signed(m.macro.delta)} است. بازهٔ ۹۵٪ بازنمونه‌گیری عکس‌ها
            از {signed(m.sensitivity.ci95[0])} تا {signed(m.sensitivity.ci95[1])} است. اگر همهٔ نمره‌های ممکن
            برای {fa(m.sensitivity.missing_cells)} مورد بی‌پاسخ را در نظر بگیریم، اختلاف کل بین{' '}
            {signed(m.sensitivity.full_delta_bounds[0])} و {signed(m.sensitivity.full_delta_bounds[1])} قرار
            می‌گیرد.
          </p>
        </aside>
      )}
      <div className="research-grid">
        <div className="sheet">
          <h2>
            <Scale />
            فاصله تا نظر انسان
          </h2>
          <p>
            میانگین خطای مطلق در مقیاس ۱ تا ۷. عدد کوچک‌تر یعنی پاسخ مدل به میانهٔ نظر انسان‌ها نزدیک‌تر بوده
            است. برای دیدن جزئیات، یک ویژگی را انتخاب کنید.
          </p>
          <div className="error-chart" role="group" aria-label="مقایسهٔ خطای مطلق">
            <div className="error-labels">
              <span>ویژگی</span>
              <b className="aqua">2B</b>
              <b className="gold">8B</b>
              <span>مشترک</span>
            </div>
            {m.attributes.map((k) => {
              const v = m.metrics[k]
              return (
                <button type="button" aria-pressed={k === attr} key={k} onClick={() => choose(k)}>
                  <span>{attributes[k]}</span>
                  <span className="error-bars" aria-hidden="true">
                    <i style={{ width: ((v.small_mae ?? 0) * 100) / ceiling + '%' }} />
                    <i style={{ width: ((v.large_mae ?? 0) * 100) / ceiling + '%' }} />
                  </span>
                  <b className="aqua">{fixed(v.small_mae)}</b>
                  <b className="gold">{fixed(v.large_mae)}</b>
                  <span>{fa(v.shared)}</span>
                </button>
              )
            })}
          </div>
          <p>
            هر ویژگی فقط بین عکس‌هایی مقایسه می‌شود که هم مرجع انسانی و هم دو نمره دارند. شش ویژگی در میانگین
            بالا وزن برابر دارند. روش ثابت همیشه نقطهٔ وسط مقیاس را حدس می‌زند.
          </p>
        </div>
        <div className="sheet study-detail" aria-live="polite">
          <h2>{attributes[attr]}</h2>
          <p>تفاوت خطای مطلق میانگین، ۸B منهای ۲B</p>
          <div className="study-delta">{signed(d.delta)}</div>
          <p>
            {d.delta === null
              ? 'دادهٔ مشترک کافی نیست.'
              : d.delta === 0
                ? 'میانگین خطا برابر است.'
                : d.delta < 0
                  ? 'مدل ۸B در این ویژگی خطای کمتری دارد.'
                  : 'مدل ۲B در این ویژگی خطای کمتری دارد.'}
          </p>
          <dl>
            <div>
              <dt>بازهٔ ۹۵٪ اختلاف</dt>
              <dd>
                {d.ci95 ? (
                  <>
                    {signed(d.ci95[0])} تا {signed(d.ci95[1])}
                  </>
                ) : (
                  '—'
                )}
              </dd>
            </div>
            <div>
              <dt>خطای مطلق روش ثابت</dt>
              <dd>{fixed(d.midpoint_mae, 3)}</dd>
            </div>
            <div>
              <dt>پوشش ۲B و ۸B</dt>
              <dd>
                {fa(d.small)} و {fa(d.large)}
              </dd>
            </div>
            <div>
              <dt>ریشهٔ میانگین مربعات خطا</dt>
              <dd>
                <span className="aqua">۲B ‌ {fixed(d.small_rmse)}</span> ·{' '}
                <span className="gold">۸B ‌ {fixed(d.large_rmse)}</span>
              </dd>
            </div>
            <div>
              <dt>همبستگی رتبه‌ای اسپیرمن</dt>
              <dd>
                <bdi className="aqua">2B {fixed(d.small_rho, 3)}</bdi> ·{' '}
                <bdi className="gold">8B {fixed(d.large_rho, 3)}</bdi>
              </dd>
            </div>
            <div>
              <dt>میانگین نمرهٔ مدل منهای مرجع</dt>
              <dd>
                <bdi className="aqua">2B {signed(d.small_bias)}</bdi> ·{' '}
                <bdi className="gold">8B {signed(d.large_bias)}</bdi>
              </dd>
            </div>
          </dl>
          {d.wins && (
            <p>
              در {fa(d.wins[0])} عکس، ۲B نزدیک‌تر بود. در {fa(d.wins[2])} عکس، ۸B نزدیک‌تر بود. خطا در{' '}
              {fa(d.wins[1])} عکس برابر بود.
            </p>
          )}
          <small>
            بازهٔ توصیفی با ۲٬۰۰۰ بازنمونه‌گیری از عکس‌ها به دست آمده است. وابستگی مکانی و اشتراک ارزیاب‌ها در
            آن لحاظ نشده‌اند.
          </small>
        </div>
      </div>
      <div className="study-bottom">
        <div className="sheet">
          <div className="row">
            <h2>
              <ScanEye />
              مقایسهٔ هر عکس
            </h2>
            <select aria-label="عکس بمبئی" value={id} onChange={(e) => setId(+e.target.value)}>
              {m.rows.map((r) => (
                <option key={r.id} value={r.id}>
                  عکس {fa(r.id)}
                </option>
              ))}
            </select>
          </div>
          <table>
            <thead>
              <tr>
                <th>ویژگی</th>
                <th>افراد</th>
                <th>میانه</th>
                <th className="aqua">2B</th>
                <th className="gold">8B</th>
              </tr>
            </thead>
            <tbody>
              {m.attributes.map((k) => (
                <tr key={k}>
                  <th scope="row">{attributes[k]}</th>
                  <td>{fa(row.reference[k].n)}</td>
                  <td>{fa(row.reference[k].median, 2)}</td>
                  <td>{fa(row.small?.[k])}</td>
                  <td>{fa(row.large?.[k])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <a href={row.source_url} className="out" target="_blank" rel="noreferrer">
            دریافت عکس {fa(row.id)} از ناشر <ArrowUpLeft size={15} />
          </a>
        </div>
        <div className="sheet">
          <h2>چه چیزی آزموده شد؟</h2>
          <p>
            هر مدل فقط تصویر خیابان و پرسش انگلیسی را دید. {fa(m.audit.input_rows)} ردیف ارزیابی از پژوهشگران
            و متخصصان شهرسازی هند در دسترس بود. پاسخ‌های تکراری یک فرد برای یک عکس را پس از حذف یک نمرهٔ خارج
            از دامنه میانگین گرفتیم. {fa(m.audit.distinct_photo_rater_pairs)} جفت متمایز فرد و تصویر باقی
            ماند.
          </p>
          <p>
            این آزمون برداشت از صحنه را می‌سنجد. «برخورداری» برداشت از ظاهر محیط است. دربارهٔ درآمد افراد
            قضاوت نمی‌شود. نتایج این گروه برای سنجش پیاده‌روهای تهران کفایت نمی‌کند. خط تیره یعنی نمره‌ای
            موجود نیست.
          </p>
          <small dir="ltr">Verma, Jana &amp; Ramamritham · CC BY 4.0</small>
          <p>
            میانهٔ زمان پاسخ روی {fa(m.timing.shared)} عکس مشترک، برای ۲B حدود{' '}
            {fa(m.timing.median_seconds['2b'], 1)} ثانیه و برای ۸B حدود {fa(m.timing.median_seconds['8b'], 1)}{' '}
            ثانیه بود. ماشین‌های اجرا یکسان نبودند و بارگذاری وزن‌ها زمان‌گیری نشد.
          </p>
          {reference('MUMBAI_SOURCES', 'منبع، مجوز و پاک‌سازی داده‌ها')}
        </div>
      </div>
    </>
  )
}

function TehranPanel({ data: t, names }: { data: Tehran; names: Names }) {
  const [pair, setPair] = useState([0, 3])
  const options = sizes.flatMap((size) => LEVELS.map((level) => ({ size, level })))
  const chosen = pair.map((i) => options[i])
  function change(side: number, index: number) {
    setPair((old) =>
      old[1 - side] === index ? [old[1], old[0]] : old.map((i, j) => (side === j ? index : i)),
    )
  }
  const [id, setId] = useState(0)
  const view = t.views[id]
  const score = (v: Scene, side: number, k: Key) => {
    const { size, level } = chosen[side]
    const cell = v.models[size][level]
    return cell.protocol_valid ? cell.scores?.[k] : null
  }
  const comparisons = t.views.flatMap((v) =>
    t.indicators.map((k) => [score(v, 0, k), score(v, 1, k)] as const),
  )
  const shared = comparisons.filter(([a, b]) => a != null && b != null)
  const changes = shared.filter(([a, b]) => a !== b)
  const { pooled_pixels: pool, equal_images: green } = t.external_segmentation
  return (
    <>
      <div className="study-notice">
        <strong>آزمایش فنی روی {fa(t.views.length)} عکس تاریخی</strong>
        <p>
          برای این عکس‌ها رأی انسانی متناظر نداریم. اختلاف نمره را می‌توان سنجید، اما از آن نمی‌توان دقت مدل
          یا کیفیت فعلی گذر را نتیجه گرفت.
        </p>
      </div>
      <div className="study-pickers" role="group" aria-label="مقایسهٔ دو حالت">
        {pair.map((index, side) => (
          <label key={side} className={side ? 'gold' : 'aqua'}>
            <b>{side ? 'B' : 'A'}</b>
            <select
              aria-label={side ? 'حالت دوم تهران' : 'حالت اول تهران'}
              value={index}
              onChange={(e) => change(side, +e.target.value)}
            >
              {options.map(({ size, level }, i) => (
                <option key={i} value={i}>
                  {size.toUpperCase()} · {levels[level]} ({level})
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <div className="study-facts" aria-live="polite">
        {chosen.map(({ size, level }, i) => (
          <div key={i} className={i ? 'gold' : 'aqua'}>
            <small dir="ltr">
              {i ? 'B' : 'A'} · {size.toUpperCase()} · {level}
            </small>
            <strong>
              {fa(comparisons.filter((r) => r[i] != null).length)} از {fa(comparisons.length)}
            </strong>
            <span>نمرهٔ ثبت‌شده</span>
          </div>
        ))}
        <div>
          <small>مشترک بین دو حالت</small>
          <strong>{fa(shared.length)}</strong>
          <span>جفت نمره برای یک عکس و شاخص</span>
        </div>
        <div>
          <small>اختلاف غیرصفر</small>
          <strong>{fa(changes.length)}</strong>
          <span>از {fa(shared.length)} جفت نمرهٔ مشترک</span>
        </div>
      </div>
      <div className="research-grid">
        <section className="sheet">
          <h2>
            <Scale />
            اختلاف دو حالت روی عکس‌های یکسان
          </h2>
          <p>
            ستون‌های A و B تعداد نمره‌های موجود را نشان می‌دهند. فاصله برابر میانگین قدر مطلق اختلاف نمره‌ها
            در عکس‌های مشترک است. جهت اختلاف، میانگین نمرهٔ B منهای A است.
          </p>
          <table className="tehran-table">
            <thead>
              <tr>
                <th>شاخص</th>
                <th className="aqua">A</th>
                <th className="gold">B</th>
                <th>مشترک</th>
                <th>فاصله</th>
                <th>جهت</th>
              </tr>
            </thead>
            <tbody>
              {t.indicators.map((k) => {
                const v = paired(t.views.map((r) => [score(r, 0, k), score(r, 1, k)]))
                return (
                  <tr key={k}>
                    <th scope="row">{names[k]}</th>
                    <td>{fa(v.first)}</td>
                    <td>{fa(v.second)}</td>
                    <td>{fa(v.shared)}</td>
                    <td>{fixed(v.mad)}</td>
                    <td>
                      <bdi dir="ltr">{fixed(v.delta)}</bdi>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <p>
            نمره‌ها بین ۱ و ۵ هستند. کیفیت کلی جداگانه پرسیده شده است. خط تیره یعنی نمره یا جفت قابل محاسبه در
            دسترس نیست.
          </p>
          {reference('TEHRAN_PROTOCOL', 'مشخصات آزمون و محاسبات')}
        </section>
        <div className="sheet">
          <div className="row">
            <h2>
              <Images />
              جزئیات عکس
            </h2>
            <select aria-label="عکس تهران" value={id} onChange={(e) => setId(+e.target.value)}>
              {t.views.map((v, i) => (
                <option key={v.id} value={i}>
                  {fa(i + 1)} · {v.station}
                </option>
              ))}
            </select>
          </div>
          <p>{view.scene_fa}</p>
          <div className="scene">
            <div>
              <strong>{fa(view.distance_m, 1)} متر</strong>
              <small>فاصلهٔ مستقیم</small>
            </div>
            <div>
              <strong>
                {view.green_pct > 0 && view.green_pct < 0.005 ? 'کمتر از ۰٫۰۱' : fixed(view.green_pct)}٪
              </strong>
              <small>سهم گیاه در قاب</small>
            </div>
          </div>
          <p>
            <bdi>{view.date}</bdi> ·{' '}
            {view.gps_in_original ? 'مختصات فایل و ویکی‌انبار' : 'فقط مختصات ویکی‌انبار'}
          </p>
          <table className="scene-scores">
            <thead>
              <tr>
                <th>شاخص</th>
                <th className="aqua">A</th>
                <th className="gold">B</th>
              </tr>
            </thead>
            <tbody>
              {t.indicators.map((k) => (
                <tr key={k}>
                  <th scope="row">{names[k]}</th>
                  {pair.map((_, side) => (
                    <td key={side}>{fa(score(view, side, k))}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {chosen.map(({ size: s, level }, side) => {
            const cell = view.models[s][level]
            return (
              <small key={side}>
                <bdi>
                  {side ? 'B' : 'A'} · {s.toUpperCase()} · {level}
                </bdi>{' '}
                · {fa(cell.elapsed_seconds, 1)} ثانیه ·{' '}
                {!cell.protocol_valid
                  ? 'پاسخ نامعتبر'
                  : cell.flags.length
                    ? cell.flags.map((f) => warnings[f]).join('، ')
                    : 'بدون هشدار خودکار'}
              </small>
            )
          })}
          <a className="out" href={view.page} target="_blank" rel="noreferrer">
            عکس اصلی در ویکی‌انبار
            <ArrowUpLeft size={15} />
          </a>
          <small>
            <bdi>{view.credit}</bdi> ·{' '}
            <a href={view.license_url} target="_blank" rel="noreferrer">
              {view.license}
            </a>
          </small>
        </div>
      </div>
      <div className="study-bottom">
        <section className="sheet">
          <h2>پایداری در اجرای دوباره</h2>
          <p>
            دو عکس جدا از نمونهٔ بالا در چهارراه ولیعصر، هر کدام با سه پرسش ثابت، دوباره اجرا شدند. برای تطبیق
            عددی باید همهٔ نمره‌ها و محل مقادیر خالی یکسان باشند.
          </p>
          <table>
            <thead>
              <tr>
                <th>مدل</th>
                <th>جفت معتبر از ۶</th>
                <th>تطبیق عددی</th>
                <th>هش یکسان</th>
                <th>تغییر نمره</th>
              </tr>
            </thead>
            <tbody>
              {sizes.map((s) => {
                const r = t.retest[s]
                return (
                  <tr key={s}>
                    <th scope="row">{s.toUpperCase()}</th>
                    <td>{fa(r.valid_pairs)}</td>
                    <td>{fa(r.numeric_matches)}</td>
                    <td>{fa(r.hash_matches)}</td>
                    <td>
                      {fa(r.changed)} از {fa(r.shared)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <a className="out" href="#comparison">
            مقایسهٔ اجرای نخست دو عکس
            <ArrowUpLeft size={15} />
          </a>
        </section>
        <section className="sheet">
          <h2>تفسیر محدوده و سبزینگی</h2>
          <p>
            فاصله از محل ثبت‌شدهٔ دوربین تا مرکز نامزد ایستگاه، دسترسی از شبکهٔ معابر را اثبات نمی‌کند. برآورد
            مدل <bdi>PP-MobileSeg</bdi> از سهم پیکسل‌های گیاهی به قاب تصویر وابسته است. برای این هشت تصویر
            تهران ماسک مرجع دستی نداریم.
          </p>
          {reference('TEHRAN_VIEWS', 'روش انتخاب و بررسی مجوز عکس‌ها')}
          <h3>آزمون بیرونی سبزینگی · COCO</h3>
          <p>
            روی {fa(green.images_with_valid_pixels)} عکس شهری با ماسک مرجع، میانگین قدر مطلق خطای سهم گیاه{' '}
            {fixed(green.gvi_mae_pp)} واحد درصد بود. نسبت اشتراک به اجتماع (IoU) روی کل پیکسل‌ها{' '}
            {fixed(pool.iou, 3)} و میانگین این نسبت روی {fa(green.images_with_nonempty_union)} عکس دارای
            اجتماع غیرتهی {fixed(green.mean_iou, 3)} بود.
          </p>
          {reference('COCO_GREEN', 'انتخاب نمونه و اعتبارسنجی مستقل ماسک‌ها')}
          {reference('MASK_VALIDATION', 'روش سنجش سبزینگی')}
        </section>
      </div>
    </>
  )
}

function StopReadiness({ station, radius }: { station: Station; radius: 100 | 200 }) {
  const stop = readiness.stations.find((s) => s.station === station.station)
  const scope = stop?.scopes.find((s) => s.radius_m === radius)
  if (!stop || !scope || scope.mapped_reachable_m !== station[`reachable_${radius}m`])
    return <p role="alert">گزارش بازدید با نسخهٔ شبکه هم‌خوانی ندارد.</p>
  return (
    <div data-testid="stop-readiness" aria-live="polite" aria-atomic="true">
      <div className="study-stop-metrics">
        <div><strong>{fa(stop.mapped_origins)} از {fa(stop.origins.length)}</strong><small>مبدأ متصل روی نقشه</small></div>
        <div><strong>{fa(stop.technical_views)}</strong><small>عکس آزمون فنی</small></div>
        <div><strong>{fa(stop.accepted_main_views)}</strong><small>عکس مطالعهٔ اصلی</small></div>
      </div>
      <p>
        در فاصلهٔ شبکه‌ای {fa(radius)} متر، طول متصل{' '}
        {scope.mapped_reachable_m == null ? 'نامعلوم است.' : `${fa(scope.mapped_reachable_m, 1)} متر است.`}
        {' '}فاصله‌های زیر مستقیم و تا نزدیک‌ترین خط ثبت‌شده‌اند. نزدیکی به خط، اتصال یا امکان عبور را ثابت نمی‌کند.
      </p>
      <ul className="study-stop-list">
        {stop.origins.map((o, i) => (
          <li key={o.node} data-origin={o.node}>
            <div>
              <a href={`https://www.openstreetmap.org/node/${o.node}`} target="_blank" rel="noreferrer">
                {o.ref ? `سکوی ${fa(Number(o.ref))}` : `ورودی ${fa(i + 1)}`} <ArrowUpLeft aria-hidden size={14} />
              </a>
              <b className={o.mapped_origin ? 'aqua' : 'gold'}>
                {o.mapped_origin ? 'گره متصل' : o.shared_node ? 'گره مشترک' : `${fa(o.offset_m, 1)} متر تا خط`}
              </b>
            </div>
            <small>
              {!o.membership
                ? 'انتساب این ورودی به ایستگاه باید بررسی شود.'
                : o.mapped_origin
                  ? 'جهت دسترسی، ضلع و گذرگاه را در محل بررسی کنید.'
                  : 'گره مشترک پیدا نشد. مسیر واقعی اتصال را در محل بررسی کنید.'}
            </small>
          </li>
        ))}
      </ul>
      <strong className="gold">تأیید میدانی ثبت نشده است</strong>
      <small>
        عکس‌های آزمون فنی، برداشت اصلی محسوب نمی‌شوند. برای بررسی خوشه‌ها دست‌کم{' '}
        {fa(readiness.min_supported_points)} نقطهٔ امتیازدار با همسایه لازم است. برای این ایستگاه
        {' '}{fa(stop.independent_units)} واحد مستقل ثبت شده و کیفیت مسیر نامشخص است.
      </small>
    </div>
  )
}

function Stations({ rows }: { rows: Station[] }) {
  const [distance, setDistance] = useState<100 | 200>(200)
  const linked = rows.filter((r) => r.reachable_200m !== null).length
  const [selected, setSelected] = useState(() => rows.find((s) => s.reachable_200m !== null) ?? rows[0])
  return (
    <div className="research-grid study-stations">
      <section className="sheet">
        <h2>
          <Route />
          هندسهٔ شبکهٔ پیاده
        </h2>
        <p>مجموع طول شاخه‌های ترسیم‌شده و بخش‌های متصل در محدودهٔ انتخابی، بر حسب متر</p>
        <div className="study-levels" role="group" aria-label="فاصلهٔ شبکه‌ای">
          {([100, 200] as const).map((d) => (
            <button key={d} onClick={() => setDistance(d)} aria-pressed={distance === d}>
              {fa(d)} متر
            </button>
          ))}
        </div>
        <table>
          <thead>
            <tr>
              <th>نامزد ایستگاه</th>
              <th>ترسیم‌شده</th>
              <th>متصل تا {fa(distance)} متر</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => {
              const v = s[`reachable_${distance}m`]
              return (
                <tr key={s.station} className={selected === s ? 'is-selected' : ''}>
                  <th scope="row">
                    <button className="study-stop-button" data-stop={s.station} aria-pressed={selected === s}
                      aria-controls="stop-detail" onClick={() => {
                        setSelected(s)
                        if (window.matchMedia('(max-width: 960px)').matches)
                          document.getElementById('stop-detail')?.focus()
                      }}>
                      {s.name}
                    </button>
                  </th>
                  <td>{fa(s.mapped_m, 1)}</td>
                  <td className={v == null ? 'unknown' : 'aqua'}>{v == null ? 'نامعلوم' : fa(v, 1)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        <small>
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
            © OpenStreetMap contributors · ODbL 1.0
          </a>
        </small>
        <p>
          در {fa(linked)} از {fa(rows.length)} برش مبدأ متصل پیدا شد. مجموع طول چند شاخه می‌تواند از فاصلهٔ
          انتخابی بیشتر باشد. برای دیدن موارد بازدید، نام ایستگاه را انتخاب کنید.
        </p>
        {reference('STATION_PROFILES', 'روش محاسبه و محدودیت مرزها')}
      </section>
      <section className="sheet study-stop-detail" id="stop-detail" tabIndex={-1} aria-label="برنامهٔ بازدید ایستگاه">
        <h2>بازدید ورودی‌ها و سکوها</h2>
        <select data-testid="stop-selector" aria-label="ایستگاه برای بازدید" value={selected.station}
          onChange={(event) => setSelected(rows.find((s) => s.station === event.target.value) ?? rows[0])}>
          {rows.map((s) => <option key={s.station} value={s.station}>{s.name}</option>)}
        </select>
        <StopReadiness station={selected} radius={distance} />
        <a className="out" href={visits} data-testid="stop-visits" download="Tehran-station-visits.csv">
          برگهٔ بازدید {fa(readiness.totals.origin_checks)} ورودی و سکو <Download size={15} />
        </a>
        {reference('TEHRAN_READINESS', 'شواهد و معیارهای آمادگی')}
        <a className="out" href="./data/fieldwork.csv" download>
          برگهٔ بازدید تئاتر شهر
          <Download size={15} />
        </a>
      </section>
    </div>
  )
}
const items: Record<string, string> = {
  enjoyment: 'لذت پیاده‌روی',
  aesthetics: 'زیبایی',
  safety: 'احساس امنیت',
  vibrancy: 'سرزندگی',
}
function LondonPanel({ data: l }: { data: London }) {
  return (
    <div className="research-grid">
      <section className="sheet">
        <h2>
          <Users />
          توزیع نظر پاسخ‌دهندگان
        </h2>
        <p>تعداد پاسخ‌ها در هر سطح از ۱ تا ۵، از مخالفت کامل تا موافقت کامل</p>
        <table className="london-table">
          <thead>
            <tr>
              <th>گزاره</th>
              {[1, 2, 3, 4, 5].map((i) => (
                <th key={i}>{fa(i)}</th>
              ))}
              <th>میانه</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(l.items).map(([k, v]) => (
              <tr key={k}>
                <th scope="row">{items[k]}</th>
                {v.counts.map((n, i) => (
                  <td key={i} style={{ backgroundColor: 'rgba(88,235,206,' + n / 35000 + ')' }}>
                    {fa(n)}
                  </td>
                ))}
                <td>{fa(v.median)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <small dir="ltr">Cámara-Menoyo, Novack &amp; Tripp · CC BY-SA 4.0</small>
      </section>
      <section className="sheet">
        <h2>پیمایش مستقل لندن</h2>
        <p>
          {fa(l.respondents)} نفر دربارهٔ {fa(l.photo_count)} عکس مجموعاً {fa(l.ratings)} پاسخ ثبت کردند. هر
          فرد ۱۵ عکس و برای هر عکس چهار گزاره دید. این پاسخ‌ها مستقل از یکدیگر نیستند.
        </p>
        <p>
          فقط آرای تجمیع‌شده را گزارش می‌کنیم. در این بخش مدلی روی تصاویر لندن اجرا نشده است و این جدول مبنای
          مقایسهٔ شهرها نیست.
        </p>
        {reference('LONDON_CONTEXT', 'منبع پیمایش، روش و مجوز')}
      </section>
    </div>
  )
}

function currentSection() {
  return sections.find(([id]) => location.hash === '#study/' + id)?.[0] ?? 'mumbai'
}

export default function Study({ names }: { names: Names }) {
  const [data, set] = useState<StudyData>()
  const [failed, fail] = useState(false)
  const [active, setActive] = useState(currentSection)
  function select(section: (typeof sections)[number][0]) {
    setActive(section)
    history.replaceState(history.state, '', section === 'mumbai' ? '#study' : '#study/' + section)
  }
  useEffect(() => {
    const readSection = () => setActive(currentSection())
    window.addEventListener('hashchange', readSection)
    return () => window.removeEventListener('hashchange', readSection)
  }, [])
  useEffect(() => {
    let live = true
    get('data/study.json')
      .then((payload) => {
        if (payload?.schema !== 'geo-synapse-study-v1') throw Error('Study version unavailable')
        if (live) set(payload)
      })
      .catch(() => {
        if (live) fail(true)
      })
    return () => {
      live = false
    }
  }, [])
  return (
    <main className="page study">
      <div className="intro">
        <div>
          <div className="kicker">
            <ChartNoAxesColumn size={16} /> پژوهش با داده‌های باز
          </div>
          <h1>نتایج ارزیابی مدل‌ها</h1>
          <p>
            دو اندازهٔ <bdi>Qwen3-VL Instruct</bdi> روی عکس‌های یکسان، با گزارش جداگانهٔ هر مجموعه
          </p>
        </div>
        <a href="./data/study.json" className="out" download>
          <Download size={17} /> دریافت نتایج JSON
        </a>
      </div>
      <div className="study-switch" role="group" aria-label="مجموعهٔ داده">
        {sections.map(([id, label, Icon]) => (
          <button key={id} aria-pressed={active === id} onClick={() => select(id)}>
            <Icon size={18} />
            {label}
          </button>
        ))}
      </div>
      {failed ? (
        <p role="alert">نتایج دریافت نشد. صفحه را دوباره بارگیری کنید.</p>
      ) : !data ? (
        <p role="status">در حال دریافت نتایج…</p>
      ) : active === 'mumbai' ? (
        <MumbaiPanel data={data.mumbai} />
      ) : active === 'tehran' ? (
        <TehranPanel data={data.tehran} names={names} />
      ) : active === 'stops' ? (
        <Stations rows={data.stops} />
      ) : (
        <LondonPanel data={data.london} />
      )}
      <div className="study-footer">
        {reference('OPEN_RESULTS', 'گزارش کامل اجراها')}
        {reference('OPEN_PILOT', 'طرح ثبت‌شدهٔ مقایسه')}
        <a href="#comparison" className="out">
          مقایسه با گزارش محلی <ArrowUpLeft size={15} />
        </a>
      </div>
    </main>
  )
}
