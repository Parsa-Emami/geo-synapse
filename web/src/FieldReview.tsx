// SPDX-License-Identifier: MIT
import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, Download, FileUp, LockKeyhole, MapPin, ShieldCheck } from 'lucide-react'
import { fa } from './data'
import {
  MAX_FIELD_BYTES, choices, compareReviews, complete, labels, na, parseKey, parseSheet, saveSheet,
  selectKeys, statusLabels, thirdOpinions, today, type ResearchKey, type Role, type Sheet, type Status, type Visit,
} from './fieldwork.ts'
import './fieldwork.css'

function download(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: 'application/geo+json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

function Picker({ id, title, read, clear, ready }: {
  id: string; title: string; read: (text: string) => void; clear?: () => void; ready?: boolean
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <div className="fr-picker">
    <label data-ready={ready}>
      <FileUp size={20} /><b>{title}</b>
      <span>{busy ? 'در حال بررسی…' : ready ? 'بارگذاری شد · تغییر' : 'انتخاب فایل'}</span>
      <input type="file" aria-label={title} data-testid={id} accept=".geojson,.json" disabled={busy}
        onChange={async e => {
          const file = e.target.files?.[0]
          if (!file) return
          e.target.value = ''
          setError('')
          setBusy(true)
          clear?.()
          try {
            if (file.size > MAX_FIELD_BYTES) throw Error('حداکثر حجم فایل ۶ مگابایت است.')
            const role = /^Review-([ABC])(?:\.|-)/i.exec(file.name)?.[1].toUpperCase()
            if (role && !id.endsWith('-' + role)) throw Error('فایل با جایگاه انتخاب‌شده هماهنگ نیست.')
            read(await file.text())
          } catch (err) {
            setError((err as Error).message)
          } finally { setBusy(false) }
        }} />
    </label>
    {error && <p role="alert">{error}</p>}
  </div>
}

function Reviewer({ dirty, mark }: { dirty: boolean; mark: (value: boolean) => void }) {
  const [sheet, set] = useState<Sheet>()
  const [index, move] = useState(0)
  const [issue, warn] = useState('')
  const [message, say] = useState('')
  if (!sheet) return <section className="sheet fr-start">
    <h2><LockKeyhole />برگهٔ مستقل خود را باز کنید</h2>
    <p>فقط فایل GeoJSON تحویلی خود را انتخاب کنید. برای ادامه، نسخهٔ ذخیره‌شده را در همان جایگاه باز کنید.
      داور سوم فقط نقاط ارجاعی را دریافت می‌کند.</p>
    <div className="fr-grid">
      {(['A', 'B', 'C'] as Role[]).map(role =>
        <Picker key={role} id={'field-' + role} title={(role === 'C' ? 'داور ' : 'بازبین ') + role}
          read={text => { set(parseSheet(text, role)); move(0); warn(''); say('') }} />)}
    </div>
    <small>اطلاعات در حافظهٔ همین صفحه می‌ماند. پیش از خروج، پیش‌نویس را دریافت کنید.</small>
  </section>

  const { features, reviewer, locked } = sheet
  const row = features[index], v = row.properties
  const done = features.filter(f => complete(f.properties)).length
  const incomplete = features.findIndex((_, i) => !complete(features[(index + i + 1) % features.length].properties))
  function change(k: keyof Visit, value: string) {
    const properties = { ...v, [k]: value }
    if (k === 'sidewalk' && value !== v.sidewalk && (value === 'ندارد' || v.sidewalk === 'ندارد')) {
      properties.continuity = properties.surface = value === 'ندارد' ? na : ''
    }
    const updated = [...features]
    updated[index] = { ...row, properties }
    set({ ...sheet!, features: updated })
    mark(true)
    warn('')
    say('')
  }
  function output(final: boolean) {
    try {
      const content = saveSheet(sheet!, final)
      download('Review-' + reviewer + (final ? '-final' : '-draft') + '.geojson', content)
      if (final) set({ ...sheet!, locked: true })
      mark(false)
      warn('')
      say(final ? 'برگه نهایی شد. فایل دریافتی را برای پژوهشگر نگه دارید.' :
        'پیش‌نویس آماده شد. فایل دریافتی برای ادامهٔ کار لازم است.')
    } catch (e) { warn((e as Error).message) }
  }
  return <div className="fr-layout">
    <aside className="sheet fr-aside">
      <h2><MapPin /> بازبین {reviewer} · منطقهٔ {fa(v.district)}</h2>
      <label>شناسهٔ نقطه
        <select aria-label="شناسهٔ نقطه" dir="ltr" value={index} onChange={e => move(Number(e.target.value))}>
          {features.map((f, i) => <option key={f.id} value={i}>
            {f.id}{complete(f.properties) ? ' ✓' : ''}
          </option>)}
        </select>
      </label>
      <div className="fr-nav">
        <button disabled={!index} onClick={() => move(index - 1)}><ArrowRight size={15} /> قبلی</button>
        <button disabled={index === features.length - 1} onClick={() => move(index + 1)}>بعدی <ArrowLeft size={15} /></button>
      </div>
      <small>عرض و طول جغرافیایی</small>
      <bdi className="fr-coords" dir="ltr">{row.geometry.coordinates.slice().reverse().join(', ')}</bdi>
      <p>نقطه ممکن است روی سواره‌رو باشد. از جای امن بررسی کنید. مشاهدهٔ ناممکن را «نامشخص» ثبت کنید.</p>
      <progress aria-label="پیشرفت ثبت" max={features.length} value={done} />
      <small>{fa(done)} از {fa(features.length)} ثبت کامل · {locked ? 'نهایی' : dirty ? 'تغییرات ذخیره نشده' : 'پیش‌نویس'}</small>
      <button disabled={incomplete < 0} onClick={() => move((index + incomplete + 1) % features.length)}>
        نقطهٔ ناتمام بعدی
      </button>
    </aside>
    <section className="sheet">
      <h2>مشاهدهٔ میدانی <bdi>{row.id}</bdi></h2>
      <fieldset disabled={locked} className="fr-fields">
        <label>تاریخ بازدید میلادی<input dir="ltr" name="visit_date" type="date" value={v.visit_date}
          min="2000-01-01" max={today()} onChange={e => change('visit_date', e.target.value)} /></label>
        {selectKeys.map(k => <label key={k}>{labels[k]}
          <select name={k} value={v[k]} onChange={e => change(k, e.target.value)}
            disabled={v.sidewalk === 'ندارد' && (k === 'continuity' || k === 'surface')}>
            <option value="">ثبت نشده</option>
            {choices[k].filter(s => s !== na || v.sidewalk === 'ندارد').map(s => <option key={s}>{s}</option>)}
          </select>
        </label>)}
        <label>کد محلی عکس · اختیاری<input name="photo_code" dir="ltr" placeholder="IMG-A17"
          autoComplete="off" maxLength={24} value={v.photo_code} onChange={e => change('photo_code', e.target.value)} /></label>
        <label className="fr-full">یادداشت · جهت، تفاوت دو ضلع یا علت تردید
          <textarea name="notes" rows={3} maxLength={400} value={v.notes} onChange={e => change('notes', e.target.value)}
            placeholder="نام افراد، اطلاعات تماس، نشانی عکس و چهره ثبت نشود." />
        </label>
      </fieldset>
      <p>برای دو ضلع متفاوت، نتیجهٔ هر سمت را جدا در یادداشت بنویسید و پاسخ مشترک نامطمئن را «نامشخص» بگذارید.
        نسخهٔ نهایی فقط خواندنی است. ردیف ناتمام در تحلیل کنار گذاشته می‌شود.</p>
      <div className="fr-actions">
        {!locked && <button data-testid="field-export" onClick={() => output(false)}><Download size={16} />دریافت پیش‌نویس</button>}
        <button className="fr-accent" data-testid="field-lock" onClick={() => output(true)}>
          <LockKeyhole size={16} />{locked ? 'دریافت نسخهٔ نهایی' : 'نهایی‌سازی و دریافت'}</button>
        <button disabled={dirty} onClick={() => set(undefined)}>بستن برگه</button>
      </div>
      <small>نسخهٔ نقشه <bdi>{sheet.timestamp}</bdi> · © OpenStreetMap contributors · ODbL</small>
      {issue && <p role="alert">{issue}</p>}
      {message && <p role="status">{message}</p>}
    </section>
  </div>
}

function Findings({ summary }: { summary: ReturnType<typeof compareReviews>['summary'] }) {
  const percent = (n: number) => fa(100 * n, 1) + '٪'
  return <div className="fr-findings">
    {(['absent', 'gap'] as const).map(kind => {
      const { total, eligible, positive, interval } = summary[kind]
      return <div key={kind}>
        <b>{kind === 'absent' ? 'نبود پیاده‌رو در هر دو ضلع' : 'قطع فیزیکی مسیر قابل مشاهده'}</b>
        <small>پوشش بررسی · {fa(eligible)} از {fa(total)} نقطه</small>
        {interval ? <>
          <strong>{fa(positive)} از {fa(eligible)} · {percent(interval.rate)}</strong>
          <small>بازهٔ ویلسون ۹۵٪ · {percent(interval.low)} تا {percent(interval.high)}</small>
        </> : <small>نمونهٔ واجد شرایط وجود ندارد.</small>}
        {kind === 'gap' && eligible > 0 && <small>پایان طراحی‌شده {fa(summary.intentional)} · گذرگاه {fa(summary.crossings)}</small>}
      </div>
    })}
    <div><b>نمونه‌های مقایسه</b>
      <small>توافق کامل در {fa(summary.controls.agreed)} از {fa(summary.controls.total)} نقطه</small>
      <small>بدون فرض سالم‌بودن یا محاسبهٔ نرخ</small>
    </div>
    <small>نرخ‌ها فقط مربوط به زوج‌های روشن و هم‌نظر در همین نمونه‌اند. گزینش نقاط و هم‌بستگی مکانی در بازهٔ ویلسون لحاظ نشده‌اند. این اعداد قابل تعمیم به تهران نیستند.</small>
  </div>
}

type Inputs = { A?: Sheet; B?: Sheet; Key?: ResearchKey }
function Analyst() {
  const [input, update] = useState<Inputs>({})
  const [filter, select] = useState<Status | 'all'>('all')
  const [page, setPage] = useState(0)
  const [confirmed, confirm] = useState(false)
  const [third, setThird] = useState<Map<string, Visit>>()
  const [independent, attest] = useState(false)
  function clearThird() { setThird(undefined); attest(false) }
  const comparison = useMemo(() => {
    const { A, B, Key } = input
    if (!A || !B || !Key) return
    try { return { data: compareReviews(A, B, Key) } }
    catch (e) { return { error: (e as Error).message } }
  }, [input])
  const result = confirmed ? comparison?.data : undefined
  const rows = result?.rows.filter(r => filter === 'all' || filter === r.status) ?? []
  const types = { gap: 'گسست احتمالی', absent: 'نبود ثبت‌شده', unmarked_sample: 'نمونهٔ مقایسه' }
  return <>
    <section className="sheet">
      <h2><ShieldCheck />تطبیق سه فایل محلی</h2>
      <p>دو نسخهٔ نهایی و کلید خصوصی همان برداشت را انتخاب کنید. کلید را در اختیار بازبین‌ها نگذارید.</p>
      <div className="fr-grid">{(['A', 'B', 'Key'] as const).map(k => <Picker key={k} id={'field-analysis-' + k}
        title={k === 'Key' ? 'کلید پژوهشگر' : 'نسخهٔ نهایی ' + k} ready={!!input[k]}
        clear={() => { update(s => ({ ...s, [k]: undefined })); setPage(0); select('all'); confirm(false); clearThird() }}
        read={text => {
          const value = k === 'Key' ? parseKey(text) : parseSheet(text, k, true)
          update(s => ({ ...s, [k]: value }))
        }} />)}</div>
      {comparison?.error && <p role="alert">{comparison.error}</p>}
      {comparison?.data && <label className="fr-confirm"><input type="checkbox" checked={confirmed}
        onChange={e => confirm(e.target.checked)} />دو بازبین جداگانه و بدون دیدن کلید یا پاسخ یکدیگر برداشت کرده‌اند.</label>}
    </section>
    {result && <section className="sheet">
      <h2>مقایسهٔ مشاهدات مستقل</h2>
      <p>فقط ثبت‌های کامل، روشن، هم‌تاریخ و مربوط به ضلع یکسان مقایسه می‌شوند.
        توافق بازبین‌ها معیار صحت پیش‌بینی نیست. نقاط مقایسه را سالم فرض نکنید.</p>
      <Findings summary={result.summary} />
      <div className="fr-actions">
        <button aria-pressed={filter === 'all'} onClick={() => { select('all'); setPage(0) }}>همه · {fa(result.rows.length)}</button>
        {(Object.keys(statusLabels) as Status[]).map(k => <button key={k} aria-pressed={filter === k}
          onClick={() => { select(k); setPage(0) }}>{statusLabels[k]} · {fa(result.counts[k])}</button>)}
      </div>
      {!result.counts.agreed && !result.counts.conflict &&
        <p role="status">شواهد برای مقایسه کافی نیست. هیچ نتیجهٔ منفی یا امتیازی ثبت نشد.</p>}
      {rows.slice(page * 12, page * 12 + 12).map(({ feature, left, right, status }) =>
        <details key={feature.id}>
          <summary><bdi>{feature.id}</bdi> · {types[feature.properties.kind]} · {statusLabels[status]}</summary>
          <div className="fr-row"><b>مشاهده</b><b>بازبین A</b><b>بازبین B</b></div>
          {(['visit_date', ...selectKeys] as const).map(k =>
            <div key={k} className="fr-row" data-different={left[k] !== right[k]}>
              <span>{k === 'visit_date' ? 'تاریخ' : labels[k]}</span>
              <bdi>{left[k] || '—'}</bdi><bdi>{right[k] || '—'}</bdi>
            </div>)}
          <div className="fr-row"><span>کد محلی عکس</span>
            <bdi>{left.photo_code || '—'}</bdi><bdi>{right.photo_code || '—'}</bdi>
          </div>
          <div className="fr-row"><span>یادداشت</span>
            <span>{left.notes || '—'}</span><span>{right.notes || '—'}</span>
          </div>
          {status === 'conflict' && independent && third?.has(feature.id) &&
            <div className="fr-opinion"><b>نظر داور سوم · بدون تغییر نتیجهٔ دو بازبین</b>
              {(['visit_date', ...selectKeys] as const).map(k =>
                <small key={k}>{k === 'visit_date' ? 'تاریخ' : labels[k]} · {third.get(feature.id)![k] || '—'}</small>)}
            </div>}
          {status === 'agreed' && feature.properties.kind === 'absent' && left.street_side !== 'هر دو ضلع' &&
            <p>برای بررسی نبود پیاده‌رو در دو ضلع، مشاهدهٔ یک ضلع کافی نیست.</p>}
        </details>)}
      <div className="fr-actions">
        {rows.length > 12 && <>
          <button disabled={!page} onClick={() => setPage(page-1)}>قبلی</button>
          <small>{fa(page+1)} از {fa(Math.ceil(rows.length/12))}</small>
          <button disabled={(page+1)*12 >= rows.length} onClick={() => setPage(page+1)}>بعدی</button>
        </>}
        <button disabled={!result.queue.features.length} className="fr-accent" onClick={() =>
          download('Review-C.geojson', JSON.stringify(result.queue))}>
          <Download size={16} />برگهٔ ناشناس داور سوم · {fa(result.counts.conflict)}
        </button>
      </div>
      {result.queue.features.length > 0 && <div className="fr-third">
        <Picker id="field-analysis-C" title="نسخهٔ نهایی داور C · اختیاری" ready={!!third} clear={clearThird}
          read={text => setThird(thirdOpinions(result.queue, parseSheet(text, 'C', true), input.A!, input.B!))} />
        {third && <label className="fr-confirm"><input type="checkbox" checked={independent}
          onChange={e => attest(e.target.checked)} />داور سوم مستقل بوده است. نظر او فقط در جزئیات موارد اختلاف نمایش داده شود.</label>}
      </div>}
    </section>}
  </>
}

export default function FieldReview() {
  const [analyst, mode] = useState(false)
  const [dirty, mark] = useState(false)
  useEffect(() => {
    if (!dirty) return
    const leave = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true }
    const navigate = (e: MouseEvent) => {
      if (e.target instanceof Element && e.target.closest('a[href^="#"]') &&
        !window.confirm('تغییرات ذخیره نشده‌اند. بدون دریافت پیش‌نویس خارج می‌شوید؟')) e.preventDefault()
    }
    window.addEventListener('beforeunload', leave)
    document.addEventListener('click', navigate, true)
    return () => {
      window.removeEventListener('beforeunload', leave)
      document.removeEventListener('click', navigate, true)
    }
  }, [dirty])
  return <main className="page field-review">
    <div className="fr-head">
      <div><h1>بازبینی میدانی تهران</h1><p>پردازش روی همین دستگاه است. برگه‌ها به سرور ارسال نمی‌شوند.</p></div>
      <div className="fr-actions">
        <button aria-pressed={!analyst} data-testid="field-review" onClick={() => mode(false)}>ثبت مشاهده</button>
        <button aria-pressed={analyst} data-testid="field-analyst" disabled={dirty}
          onClick={() => mode(true)}>تحلیل پژوهشگر</button>
      </div>
    </div>
    {analyst ? <Analyst /> : <Reviewer dirty={dirty} mark={mark} />}
  </main>
}
