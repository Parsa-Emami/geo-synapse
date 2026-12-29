// SPDX-License-Identifier: MIT
import { useRef, useState } from 'react'
import {
  ArrowLeftRight,
  ArrowUpLeft,
  ChartNoAxesColumn,
  CircleHelp,
  FileUp,
  GitCompareArrows,
  Users,
  X,
} from 'lucide-react'
import { fa, num, docs } from './data'
import {
  parseReport,
  MAX_REPORT_BYTES,
  KEYS,
  LEVELS,
  GROUPS,
  type Report,
  type Key,
  type Level,
  type Condition,
  type Indicator,
} from './report'

import TehranBench from './TehranBench'
import ProbeDetails, { type Probe } from './ProbeDetails'
type Choice = [string, Level]
type Props = {
  names: Record<Key, string>
  demo: Report
  probe: Probe
  uploaded: Report | null
  upload: (report: Report | null) => void
}
const levels = { BASE: 'ساده', GUIDED: 'هدایت‌شده', EXPERT: 'تخصصی' }
const model = (name: string) => name.replace('qwen3-vl:', 'Qwen3-VL ').replace('b-instruct', 'B')
const matches = (x: Choice, y: Choice) => x[0] === y[0] && x[1] === y[1]
function defaults(r: Report): [Choice, Choice] {
  return [[r.models[0], 'BASE'], r.models[1] ? [r.models[1], 'BASE'] : [r.models[0], 'EXPERT']]
}

function paired(indicator: Indicator, a: Choice, b: Choice) {
  const pair = indicator.pairs.find(
    (p) => (matches(p.left, a) && matches(p.right, b)) || (matches(p.left, b) && matches(p.right, a)),
  )
  if (!pair) return null
  const reverse = matches(pair.right, a)
  const delta = (x: number | null) => (x === null ? null : reverse ? -x : x)
  return {
    pair,
    reverse,
    delta,
    left: reverse ? pair.right_mean : pair.left_mean,
    right: reverse ? pair.left_mean : pair.right_mean,
  }
}
function Coverage({ id, item }: { id: string; item: Condition }) {
  return (
    <div className="coverage">
      <b className={id}>{id}</b>
      <span>{fa(item.judgeable)} نمره</span>
      <span>{fa(item.unjudgeable)} غیرقابل قضاوت</span>
      <span>{fa(item.missing)} بدون پاسخ معتبر</span>
    </div>
  )
}
export default function Compare({ names, demo, uploaded, upload, probe }: Props) {
  const r = uploaded ?? demo
  const [[a, b], choose] = useState(() => defaults(r))
  const [key, select] = useState<Key>(KEYS[0])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const file = useRef<HTMLInputElement>(null)
  const details = useRef<HTMLElement>(null)
  function setReport(report: Report | null) {
    upload(report)
    choose(defaults(report ?? demo))
    setError('')
    select(KEYS[0])
  }
  async function read(f: File) {
    setLoading(true)
    try {
      if (f.size > MAX_REPORT_BYTES) {
        setError('حداکثر اندازهٔ گزارش ۸ مگابایت است.')
        return
      }
      setReport(parseReport(await f.text()))
    } catch {
      setError('گزارش معتبر نیست. فایل خلاصهٔ JSON نسخهٔ ۱ را انتخاب کنید.')
    } finally {
      setLoading(false)
    }
  }
  const config = (id: 'A' | 'B', c: Choice, change: (v: Choice) => void) => (
    <div className={'config ' + id}>
      <b>{id}</b>
      <select
        aria-label={'مدل ' + id}
        value={c[0]}
        onChange={(e) => change([e.target.value, c[1]])}
        dir="ltr"
      >
        {r.models.map((m) => (
          <option key={m} value={m}>
            {model(m)}
          </option>
        ))}
      </select>
      <select
        aria-label={'پرامپت ' + id}
        value={c[1]}
        onChange={(e) => change([c[0], e.target.value as Level])}
      >
        {LEVELS.map((l) => (
          <option key={l} value={l}>
            {levels[l]}
          </option>
        ))}
      </select>
    </div>
  )
  const info = r.indicators[key],
    result = paired(info, a, b)
  const cond = (v: Choice) => info.conditions.find((c) => c.model === v[0] && c.level === v[1])!
  return (
    <main className="page compare">
      <div className="intro">
        <div>
          <span className="kicker">
            <GitCompareArrows size={17} />
            {uploaded ? 'گزارش محلی شما' : 'آزمایش بینایی ماشین · تهران'}
          </span>
          <h1>مقایسهٔ مدل‌های بینایی</h1>
          {uploaded ? (
            <p>{fa(r.image_count)} تصویر از {fa(r.cluster_count)} خوشه · {fa(r.models.length)} مدل · ۳ سطح پرامپت</p>
          ) : <p>نتایج آموزش و آزمون روی تصاویر عمومی، همراه با خطاهای هر مدل</p>}
        </div>
        <div className="file-tools">
          <input
            ref={file}
            hidden
            type="file"
            accept=".json,application/json"
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) void read(f)
            }}
          />
          {uploaded && (
            <button className="clear-report" disabled={loading} onClick={() => setReport(null)}>
              <X size={16} />
              بازگشت به نمونه
            </button>
          )}
          <button className="primary" disabled={loading} onClick={() => file.current?.click()}>
            <FileUp size={18} />
            باز کردن گزارش محلی
          </button>
          <small>فایل فقط در همین مرورگر خوانده می‌شود.</small>
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!uploaded && <>
        <TehranBench/>
        <h2>مقایسهٔ پرامپت‌ها روی نمونهٔ ویکی‌مدیا</h2>
        <p>{fa(r.image_count)} تصویر از {fa(r.cluster_count)} نقطه · {fa(r.models.length)} مدل · ۳ سطح پرامپت</p>
      </>}
      <div className="configs">
        {config('A', a, (x) => choose([x, b]))}
        <button className="swap glass" aria-label="جابه‌جایی دو حالت" onClick={() => choose([b, a])}>
          <ArrowLeftRight size={18} />
        </button>
        {config('B', b, (x) => choose([a, x]))}
      </div>
      {a[0] !== b[0] && a[1] !== b[1] && (
        <p className="note">
          مدل و پرامپت هر دو تغییر کرده‌اند. برای بررسی اثر یکی، دیگری را ثابت نگه دارید.
        </p>
      )}
      {!result ? (
        <p className="note" role="status">
          هر دو انتخاب یکسان‌اند. مدل یا پرامپت یکی را تغییر دهید.
        </p>
      ) : (
        <div className="comparison-grid">
          <section className="sheet matrix">
            <h2>
              <ChartNoAxesColumn />
              میانگین نمره‌های مشترک
            </h2>
            <p>
              برای هر شاخص فقط عکس‌هایی را می‌بینید که هر دو حالت به آن‌ها نمره داده‌اند. برای دیدن جزئیات، یک
              ردیف را انتخاب کنید.
            </p>
            <div className="matrix-row tablehead">
              <span>شاخص</span>
              <span className="ticks" dir="ltr">
                {[1, 2, 3, 4, 5].map((i) => (
                  <i key={i}>{fa(i)}</i>
                ))}
              </span>
              <b className="A">A</b>
              <b className="B">B</b>
              <span>عکس</span>
            </div>
            {KEYS.map((k) => {
              const p = paired(r.indicators[k], a, b)!
              return (
                <button
                  key={k}
                  aria-pressed={key === k}
                  className="matrix-row indicator"
                  onClick={() => {
                    select(k)
                    if (matchMedia('(max-width:880px)').matches)
                      details.current?.scrollIntoView({ block: 'nearest' })
                  }}
                >
                  <span>{names[k]}</span>
                  <span className="track" aria-hidden="true">
                    {[p.left, p.right].map((v, i) =>
                      v === null ? null : (
                        <i className={i ? 'B' : 'A'} style={{ width: 20 * v + '%' }} key={i} />
                      ),
                    )}
                  </span>
                  <b className="A">{num(p.left)}</b>
                  <b className="B">{num(p.right)}</b>
                  <span>{fa(p.pair.image_count)}</span>
                </button>
              )
            })}
          </section>
          <aside>
            <section ref={details} className="sheet detail" aria-live="polite">
              <div className="kicker">
                {fa(result.pair.image_count)} عکس مشترک از {fa(result.pair.cluster_count)}{' '}
                {r.technical_only ? 'نقطه' : 'خوشهٔ مکانی'}
              </div>
              <h2>{names[key]}</h2>
              <div className="pair">
                <div>
                  <span>
                    اختلاف میانگین <b dir="ltr">B − A</b>
                  </span>
                  <strong dir="ltr">{num(result.delta(result.pair.delta_score))}</strong>
                </div>
                <div>
                  <span>میانگین فاصلهٔ مطلق</span>
                  <strong>{num(result.pair.mean_gap)}</strong>
                </div>
              </div>
              {!result.pair.image_count && (
                <p>برای این شاخص نمرهٔ مشترکی وجود ندارد. خط تیره به معنی نبود داده است.</p>
              )}
              <Coverage id="A" item={cond(a)} />
              <Coverage id="B" item={cond(b)} />
            </section>
            <section className="sheet panels">
              <h2>
                <Users />
                مقایسه با ارزیابی انسانی
              </h2>
              {r.technical_only ? (
                <p>
                  این دو عکس از یک نقطه در سال ۲۰۱۶ گرفته شده‌اند و نظر انسانی ندارند. نمرهٔ بالاتر به‌تنهایی
                  نشانهٔ دقت بیشتر مدل نیست.
                </p>
              ) : (
                <>
                  <p>
                    میانگین خطای مطلق نسبت به میانهٔ نظر هر گروه محاسبه می‌شود. خطای کمتر یعنی توافق بیشتر با
                    همان گروه.
                  </p>
                  {GROUPS.map((g) => {
                    const m = result.pair.panels[g]
                    const ci = m?.ci95
                    return (
                      <div className="panel" key={g}>
                        <h3>{g === 'URBAN_EXPERT' ? 'کارشناسان' : 'شهروندان'}</h3>
                        {m?.image_count ? (
                          <>
                            <span>
                              {fa(m.image_count)} عکس مشترک از {fa(m.cluster_count)} خوشه
                            </span>
                            <div dir="ltr">
                              <b className="A">A {num(result.reverse ? m.right_mae : m.left_mae)}</b> ·{' '}
                              <b className="B">B {num(result.reverse ? m.left_mae : m.right_mae)}</b> · B − A
                              = {num(result.delta(m.delta_mae))}
                            </div>
                            <span>
                              {ci
                                ? 'بازهٔ ۹۵٪ از ' +
                                  num(result.reverse ? -ci[1] : ci[0]) +
                                  ' تا ' +
                                  num(result.reverse ? -ci[0] : ci[1])
                                : 'کمتر از پنج خوشه برای بازهٔ اطمینان'}
                            </span>
                          </>
                        ) : (
                          <span>نظر کامل و مشترک در دسترس نیست.</span>
                        )}
                      </div>
                    )
                  })}
                </>
              )}
              {r.technical_only && (
                <div>
                  <div>
                    <a className="out" href="#study/tehran">
                      آزمایش تازه روی هشت عکس تهران
                      <ArrowUpLeft size={16} />
                    </a>
                  </div>
                  <div>
                    <a className="out" href="#study">
                      مقایسه با مرجع انسانی بمبئی
                      <ArrowUpLeft size={16} />
                    </a>
                  </div>
                  <a className="out" href={docs + 'COMMONS_PROBE.md'} target="_blank" rel="noreferrer">
                    مشخصات عکس‌ها و پاسخ‌های مدل
                    <ArrowUpLeft size={16} />
                  </a>
                </div>
              )}
              <a className="out" href={docs + 'MODEL_COMPARISON.md'} target="_blank" rel="noreferrer">
                <CircleHelp size={16} />
                روش محاسبه و ساخت گزارش
                <ArrowUpLeft size={16} />
              </a>
            </section>
            {!uploaded && <ProbeDetails a={a} b={b} probe={probe} indicator={key} label={names[key]} />}
          </aside>
        </div>
      )}
    </main>
  )
}
