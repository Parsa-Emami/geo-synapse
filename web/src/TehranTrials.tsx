// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import cases from '../../docs/open-data/tehran-cases.json'
import { models } from '../../docs/open-data/tehran-models.json'
import masks from '../../docs/open-data/tehran-patches.json'
import metro from '../../docs/open-data/metro-photos.json'
import streets from '../../docs/open-data/tehran-streets.json'
import { fa, docs } from './data'

type Props = { task:'crack'|'pavement'; part:'train'|'tune'|'test'; index:number }
type Prediction = { digit:number; score:number; positive:boolean }
type Entry = (typeof cases.crack | typeof cases.pavement)[number]
const photos = [...metro.photos, ...streets.photos]
function prediction(i:number, task:Props['task'], id:string) {
  return (models[i][task].predictions as Record<string, Prediction>)[id]
}

function Reference({ id }: { id: string }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const ctx = ref.current!.getContext('2d')!
    ctx.clearRect(0, 0, 160, 160)
    ctx.fillStyle = '#ffba38be'
    const runs = (masks as Record<string, number[]>)[id]
    for (let j=0; j<runs.length; j+=3) ctx.fillRect(runs[j+1], runs[j], runs[j+2], 1)
  }, [id])
  return <canvas ref={ref} width="160" height="160" aria-label="برچسب پیکسلی مجموعهٔ مرجع"/>
}

function TrialImage({ entry }: { entry: Entry }) {
  const [show, setShow] = useState(false)
  if ('xy' in entry) return <div className="tb-photo">
    <figure><img alt={'برش ' + entry.id + ' از سطح'} src={'./trials/'+entry.id+'.png'}/>
      {show && <Reference id={entry.id}/>}</figure>
    <button aria-pressed={show} onClick={() => setShow(!show)}>
      {show ? 'پنهان کردن ماسک مرجع' : 'نمایش ماسک مرجع'}
    </button>
    <small>{fa(entry.annotated)} پیکسل با برچسب ترک</small>
    <a className="out" href={docs+'TEHRAN_PATCHES.md'} target="_blank" rel="noreferrer">Supervisely · CC BY 4.0</a>
  </div>
  const photo = photos.find(p => 't'+p.id === entry.id)!
  return <div className="tb-photo">
    <img src={'./evidence/'+entry.image} alt={photo.caption}/>
    <small>{photo.caption}</small>
    <a className="out" href={photo.page} target="_blank" rel="noreferrer">{photo.credit} · {photo.license}</a>
  </div>
}

export default function TehranTrials({ task, part, index }: Props) {
  const [onlyErrors, errors] = useState(false)
  const [selected, select] = useState('')
  const items = cases[task].filter(entry => entry.split === part && (!onlyErrors ||
    prediction(index, task, entry.id).positive !== !!entry.label))
  const cursor = Math.max(0, items.findIndex(c => c.id === selected))
  const entry = items[cursor]
  const label = (positive:boolean) => task==='crack'
    ? (positive ? 'دارای ترک' : 'بدون برچسب ترک')
    : (positive ? 'سطح دیده می‌شود' : 'دید ناکافی')
  return <div className="tb-trials">
    <div className="tb-line">
      <label><input type="checkbox" checked={onlyErrors} onChange={e => { errors(e.target.checked); select('') }}/>
        فقط خطای طبقه‌بند <bdi>{models[index].name}</bdi>
      </label>
      {!!entry && <div className="tb-line">
        <button aria-label="نمونهٔ قبلی" disabled={!cursor} onClick={()=>select(items[cursor-1].id)}><ChevronRight/></button>
        <span>{fa(cursor+1)} از {fa(items.length)} · <bdi>{entry.id}</bdi></span>
        <button aria-label="نمونهٔ بعدی" disabled={cursor+1 >= items.length} onClick={()=>select(items[cursor+1].id)}><ChevronLeft/></button>
      </div>}
    </div>
    {entry ? <div className="tb-example">
      <TrialImage entry={entry}/>
      <div>
        <h3>{task==='crack' ? 'برچسب مرجع' : 'برداشت تقریبی هوش مصنوعی'} · {label(!!entry.label)}</h3>
        <p>عدد خام از صفر تا ۹ است. خروجی طبقه‌بند از صفر تا یک و آستانهٔ مثبت ۰٫۵ است.</p>
        <div className="tb-example-row"><span>مدل</span><span>خام</span><span>خروجی</span><span>مقایسه با برچسب</span></div>
        {models.map((m,i) => {
          const result = prediction(i, task, entry.id)
          const ok = result.positive === !!entry.label
          return <div className="tb-example-row" key={m.model} data-match={ok}>
            <bdi dir="ltr">{m.name}</bdi><span>{fa(result.digit)}</span><span>{fa(result.score,4)}</span>
            <b>{ok ? 'درست' : result.positive ? 'مثبت کاذب' : 'از دست رفته'}</b>
          </div>
        })}
      </div>
    </div> : <p>برای این مدل در این بخش خطایی نسبت به برچسب‌ها ثبت نشد.</p>}
  </div>
}
