// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState } from 'react'
import { Maximize2, X } from 'lucide-react'
import screens from '../../docs/open-data/route-results.json'
import { docs, fa } from './data'

// Post-screen review of specific public frames. Keep raw predictions inspectable
// as failure cases, separate from the quantitative, labeled test set.
const unsuitable: Record<number,string> = {
  203148109: 'آب، تنهٔ درخت و جدول در ناحیهٔ علامت‌گذاری‌شده دیده می‌شوند.',
  203148111: 'آب‌گرفتگی مانع دیدن کف مسیر است.',
  203148118: 'درخت و جریان آب جزئیات کف را پوشانده‌اند.',
  203148897: 'بخش اصلی تصویر مربوط به تقاطع و گذرگاه سواره‌رو است.',
  147225934: 'مدل احتمالاً سنگ‌فرش سواره‌رو را هم در محدودهٔ پیاده‌رو قرار داده است.',
}
type Result = (typeof screens.photos)[number]
function Mask({ row }: { row:Result }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const [error, fail] = useState(false)
  useEffect(() => {
    let active = true
    import('../../docs/open-data/route-runs.json').then(({default:runs}) => {
      if (!active) return
      const ctx = ref.current!.getContext('2d')!
      const bars = (runs as Record<string,number[]>)[String(row.id)]
      ctx.clearRect(0,0,row.width,row.height)
      ctx.fillStyle = '#ff751b'
      for (let i=0; i<bars.length; i+=3) ctx.fillRect(bars[i+1],bars[i],bars[i+2],1)
      ref.current!.dataset.ready = 'true'
    }).catch(() => { if (active) fail(true) })
    return () => { active = false }
  }, [row])
  return error ? <span role="alert">دریافت نشانه‌ها ممکن نشد.</span> :
    <canvas ref={ref} width={row.width} height={row.height} aria-label="نشانه‌های مدل روی عکس"/>
}

export default function PhotoMask({ id, caption }: { id:number; caption:string }) {
  const row = screens.photos.find(p => p.id === id)
  const warning = unsuitable[id]
  const [marked, mark] = useState(false)
  const [open, expand] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const image = <div className="rail-image">
    <img alt={caption} src={'./evidence/'+id+'.webp'} />
    {marked && row && <Mask row={row}/>}
  </div>
  const check = row && <div className="rail-check">
    {warning && <p className="rail-warning">برای تشخیص ترک مناسب نیست. {warning}</p>}
    {row.crackPixels ? <button aria-pressed={marked} onClick={() => mark(!marked)}>
      {marked ? 'پنهان کردن نشانه‌ها' : warning ? 'بررسی خطای مدل' : 'نمایش نشانه‌های ترک'}
    </button> : <b>{row.crackPixels === 0 ? 'نشانه‌ای در محدوده پیدا نشد' : 'شواهد تصویری ناکافی'}</b>}
    <p>{warning ? 'این لایه فقط برای دیدن خطای احتمالی مدل است.' : <>
      مدل {fa(row.sidewalkPercent,1)}٪ از قاب را پیاده‌رو تشخیص داد.
      {row.crackPixels != null && ' در بخش داخلیِ بررسی‌شده '+fa(row.crackPixels)+' پیکسل مشکوک است.'}
      {' '}آب، سایه و درز کاشی می‌توانند نتیجه را تغییر دهند.</>} <a href={docs+'ROUTE_EVIDENCE.md'} target="_blank" rel="noreferrer">روش و خطاها</a></p>
  </div>
  return <>
    <button className="rail-enlarge" aria-label="بزرگ‌نمایی عکس"
      onClick={() => { expand(true); dialog.current?.showModal() }}>{image}<Maximize2 size={16}/></button>
    {check}
    <dialog className="rail-dialog" ref={dialog} onClose={() => expand(false)} aria-label="نمای بزرگ عکس">
      <button className="rail-close" aria-label="بستن عکس" onClick={() => dialog.current?.close()}><X size={20}/></button>
      {open && <>{image}<p>{caption}</p>{check}</>}
    </dialog>
  </>
}
