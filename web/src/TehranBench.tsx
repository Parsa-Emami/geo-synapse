// SPDX-License-Identifier: MIT
import { lazy, Suspense, useState } from 'react'
import { ArrowUpLeft, ChartNoAxesCombined, ScanLine } from 'lucide-react'
import { fa, docs } from './data'
import { models } from '../../docs/open-data/tehran-models.json'
import { splits as first } from '../../docs/open-data/tehran-fit.json'
import { splits as next } from '../../docs/open-data/tehran-extra-fit.json'
import { all as pixels } from '../../docs/open-data/crack-results.json'
import LocalNetworks from './LocalNetworks'
import './bench.css'

const Trials = lazy(() => import('./TehranTrials'))
const tasks = { crack: 'ترک روی سطح', pavement: 'پیاده‌روی قابل مشاهده' }
const parts = { train: 'آموزش', tune: 'اعتبارسنجی', test: 'آزمون' }
type Task = keyof typeof tasks
type Part = keyof typeof parts
const pct = (n: number | null) => n == null ? '—' : fa(n * 100, 1) + '٪'
const decimal = (n: number | null) => fa(n, 3)
function Link({ path, label }: { path: string; label: string }) {
  return <a className="out" href={docs + path} target="_blank" rel="noreferrer">{label}<ArrowUpLeft size={15}/></a>
}
function Toggle<T extends string>({ items, value, label, change }: {
  items: Record<T, string>; value: T; label: string; change: (k: T) => void
}) {
  return <div className="tb-choice" role="group" aria-label={label}>
    {(Object.keys(items) as T[]).map(k => <button key={k} data-key={k}
      onClick={() => change(k)} aria-pressed={k === value}>{items[k]}</button>)}
  </div>
}

function LocalResults() {
  const [extra, setExtra] = useState(true)
  const group = extra ? next.extra : first.test
  const methods = [
    ['PP-MobileSeg', group.baseline],
    ['رنگ و بافت', group.visual],
    ['تلفیقی', group.fusion],
    ...(extra ? [['تلفیقی با آموزش بارانی', next.extra.robust] as const] : []),
  ] as const
  return <section className="sheet tb-local">
    <div className="tb-line">
      <h2><ScanLine/>تشخیص نقطه‌های روی پیاده‌رو</h2>
      <Toggle label="آزمون محلی" value={extra ? 'stations' : 'rain'} change={v => setExtra(v === 'stations')}
        items={{ stations: 'ایستگاه‌های جدید', rain: 'حومه و باران' }}/>
    </div>
    <p>ارزیابی روی {fa(group.points)} نقطه از {fa(group.images)} عکس، با {fa(group.positives)} نقطهٔ مثبت.
      {' '}{extra ? 'در مدل آخر، هشت عکس بارانی به آموزش اضافه شد.' : 'هر هشت عکس بارانی فقط در بخش آزمون هستند.'}
      {' '}این نقاط را هوش مصنوعی با مشاهدهٔ عکس‌ها برچسب زده است. در هر دو آزمون، مدل پایه بالاترین F1 را داشت و برای نقشه حفظ شد.</p>
    <div className="tb-points" aria-live="polite">
      {methods.map(([label, m]) => <div key={label}>
        <span>{label}</span><strong>{decimal(m.f1)} <small>F1</small></strong>
        <small>{fa(m.fp)} مثبت کاذب · {fa(m.fn)} از دست رفته</small>
      </div>)}
    </div>
    <p>آزمون پیکسلی ترک، آزمایشی جدا روی {fa(pixels.mlp.images)} تصویر دارای ماسک است.
      {' '}F1 آن {decimal(pixels.mlp.f1)} است. برای تأیید خرابی یا قطعی مسیر در تهران هنوز برچسب میدانی لازم است.</p>
    <div className="tb-links"><Link path="TEHRAN_FIT.md" label="آموزش، نقاط و خطاها"/>
      <a className="out" href="#metro">مشاهدهٔ ایستگاه‌ها<ArrowUpLeft size={15}/></a>
      <Link path="TEHRAN_READINESS.md" label="آمادگی مطالعهٔ میدانی"/>
    </div>
  </section>
}

export default function TehranBench() {
  const [task, setTask] = useState<Task>('crack')
  const [part, setPart] = useState<Part>('test')
  const [index, setIndex] = useState(0)
  const [inspect, setInspect] = useState(false)
  const curr = models[index]
  const row = curr[task].splits[part]
  const m = row.head
  return <div className="tehran-bench">
    <section className="sheet">
      <div className="tb-line">
        <h2><ChartNoAxesCombined/>آزمایش مدل‌های ۲ تا ۲۰ میلیارد پارامتری</h2>
        <Toggle items={tasks} value={task} change={setTask} label="هدف آزمایش"/>
      </div>
      <p>{task === 'crack'
        ? 'آیا در این برش ترک دیده می‌شود؟ از هر تصویر واقعی مجموعهٔ Supervisely یک برش ۱۶۰ در ۱۶۰ پیکسلی انتخاب شده است. این آزمون مختص تهران نیست.'
        : 'آیا سطح معبر پیاده در جلوی تصویر دیده می‌شود؟ ۳۴ عکس از تهران و شبکهٔ مترو با برچسب تقریبی هوش مصنوعی استفاده شده‌اند. وضعیت خرابی در این آزمون سنجیده نمی‌شود.'}</p>
      <div className="tb-line tb-split">
        <Toggle items={parts} value={part} change={setPart} label="بخش داده"/>
        <span>{fa(row.n)} نمونه · {fa(row.positive)} مثبت · {fa(row.n - row.positive)} منفی</span>
      </div>
      <div className="tb-grid">
        <div>
          <div className="tb-row tb-legend"><span>مدل</span><span>F1 خام</span><span>F1 آموزش‌دیده</span><span>دقت مثبت</span><span>بازیابی</span></div>
          {models.map((model, i) => {
            const r = model[task].splits[part]
            return <button className="tb-row" key={model.model} aria-pressed={i === index} onClick={() => setIndex(i)}>
              <bdi dir="ltr">{model.name}</bdi>
              <span>{decimal(r.raw.f1)}</span>
              <strong>{decimal(r.head.f1)}<i><b style={{ width: (r.head.f1 ?? 0)*100+'%' }}/></i></strong>
              <span>{pct(r.head.precision)}</span><span>{pct(r.head.recall)}</span>
            </button>
          })}
        </div>
        <div className="tb-focus" aria-live="polite">
          <div className="kicker">{parts[part]} · پس از آموزش</div>
          <h3 dir="ltr">{curr.name}</h3>
          <div className="tb-counts">
            <span>مثبت درست<b>{fa(m.tp)}</b></span><span>مثبت کاذب<b>{fa(m.fp)}</b></span>
            <span>منفی درست<b>{fa(m.tn)}</b></span><span>از دست رفته<b>{fa(m.fn)}</b></span>
          </div>
          <p>صحت {pct(m.accuracy)} · خطای بریر {decimal(m.brier)}<br/>میانهٔ پردازش {fa(row.medianMs / 1000, 2)} ثانیه</p>
          <p>بازهٔ F1 با حذف یک تصویر در هر بار<br/>{decimal(row.omitOneF1[0])} تا {decimal(row.omitOneF1[1])}</p>
          <Link path={'open-data/tehran-vlm/' + curr.model + '-' + task + '.json'} label="پاسخ عددی هر تصویر"/>
        </div>
      </div>
      <button className="tb-expand" aria-expanded={inspect} onClick={() => setInspect(!inspect)}>
        <ScanLine size={18}/>{inspect ? 'بستن بازبینی نمونه‌ها' : 'مشاهدهٔ تصاویر، پاسخ‌ها و خطاها'}
      </button>
      {inspect && <Suspense fallback={<p>در حال بارگذاری نمونه‌ها…</p>}>
        <Trials key={task + part} task={task} part={part} index={index}/>
      </Suspense>}
      <p>وزن مدل‌های پایه ثابت ماند. برای هر مدل و هر هدف، یک طبقه‌بند لجستیک روی توزیع پاسخ‌های عددی آموزش دید.
        {' '}نسخهٔ ۲۰B از افزونهٔ بینایی SoAI استفاده می‌کند. زمان‌ها روی پردازنده‌های جدا ثبت شده‌اند.
        {' '}تعداد نمونه کم است و این نتایج برای رتبه‌بندی قطعی مدل‌ها یا ایستگاه‌ها کافی نیست.</p>
      <div className="tb-links"><Link label="روش آزمایش و مشخصات مدل‌ها" path="TEHRAN_BENCH.md"/>
        <Link label="وزن‌های آموزش‌دیده و نتایج" path="open-data/tehran-models.json"/></div>
    </section>
    <LocalResults/>
    <LocalNetworks/>
  </div>
}
