// SPDX-License-Identifier: MIT
import { useState } from 'react'
import { Cpu } from 'lucide-react'
import { docs, fa } from './data'
import sidewalk from '../../docs/open-data/p6-model.json'
import crack from '../../docs/open-data/fracture.json'
import external from '../../docs/open-data/fracture-transfer.json'

const parts = { train: 'آموزش', tune: 'اعتبارسنجی', test: 'آزمون' }
type Part = keyof typeof parts
type Scores = { f1: number | null; precision: number | null; recall: number | null; fp: number; fn: number }

function Score({ title, data, note }: { title: string; data: Scores; note: string }) {
  return <article data-f1={data.f1}>
    <h3>{title}</h3><small>{note}</small>
    <strong dir="ltr">F1 {fa(data.f1, 3)}</strong>
    <span>دقت مثبت {fa(data.precision, 3)} · بازیابی {fa(data.recall, 3)}</span>
    <small>{fa(data.fp)} مثبت کاذب · {fa(data.fn)} از دست رفته</small>
  </article>
}

export default function LocalNetworks() {
  const [part, change] = useState<Part>('test')
  const local = sidewalk.tehran[part]
  const global = sidewalk.coco[part]
  const nj = crack.splits[part === 'tune' ? 'validation' : part]
  return <section className="sheet local-networks" data-testid="local-networks">
    <div className="tb-line">
      <h2><Cpu/>مدل‌های قابل اجرا در مرورگر</h2>
      <div className="tb-choice" role="group" aria-label="دادهٔ مدل‌های محلی">
        {(Object.keys(parts) as Part[]).map(k => <button key={k} data-split={k}
          aria-pressed={part === k} onClick={() => change(k)}>{parts[k]}</button>)}
      </div>
    </div>
    <p>مدل معبر با {fa(sidewalk.parameters)} پارامتر و مدل ترک با {fa(crack.parameters)} پارامتر آموزش دیده‌اند.
      {' '}ردیف‌های تهران بر اساس نقطه و بقیه بر اساس پیکسل محاسبه شده‌اند. فقط نتیجه‌های هم‌هدف روی دادهٔ یکسان قابل مقایسه‌اند.</p>
    <div className="network-metrics" aria-live="polite">
      <Score title="معبر · تهران" data={local} note={fa(local.valid) + ' نقطه در ' + fa(local.images) + ' عکس · برچسب هوش مصنوعی'}/>
      {part === 'test' && <Score title="مرجع · PP-MobileSeg" data={sidewalk.baseline}
        note={fa(sidewalk.baseline.valid) + ' نقطه روی همان عکس‌های تهران'}/>}
      <Score title="سطح معبر · COCO" data={global} note={fa(global.images) + ' عکس با ماسک انسانی'}/>
      <Score title="ترک · نانجینگ" data={nj} note={fa(nj.frames) + ' عکس با ماسک دستی'}/>
      {part === 'test' && <Score title="ترک · مشهد" data={external} note={fa(external.frames) + ' عکس آسفالت · آزمون مستقل'}/>}
    </div>
    <p>عکس‌های مشهد در انتخاب مدل یا آستانه دخالت ندارند. برای سنجش خرابی پیاده‌روهای تهران هنوز به ماسک انسانیِ محلی نیاز داریم. در آزمون تهران مدل مرجع مثبت کاذب کمتری داشت و روی نقشه حفظ شد.</p>
    <div className="tb-links">
      <a className="out" href="#tehran">بررسی عکس روی نقشه</a>
      <a className="out" href={docs+'TEHRAN_P6.md'}>روش آموزش مدل معبر</a>
      <a className="out" href={docs+'TEHRAN_FRACTURE.md'}>روش آزمون ترک</a>
    </div>
  </section>
}
