// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState } from 'react'
import { Maximize2, X } from 'lucide-react'
import screens from '../../docs/open-data/route-results.json'
import { docs, fa } from './data'

// Post-screen review of specific public frames. Keep raw predictions inspectable
// as failure cases, separate from the quantitative, labeled test set.
const unsuitable: Record<number,string> = {
  102288993: 'نور شدید جزئیات سنگ‌فرش را در محل نشانه‌ها پوشانده است.',
  10471259: 'چند نشانه روی مرز سایه‌ها و لبهٔ پله افتاده‌اند.',
  147823582: 'بخشی از نشانه‌ها الگوی تکراری سنگ‌فرش را دنبال می‌کنند.',
  130026677: 'خطوط نارنجی با شبکهٔ درزهای منظم کف هم‌راستا هستند.',
  130026681: 'نور کم است و چند نشانه روی نوار برجسته و درز کف دیده می‌شوند.',
  140030863: 'خط‌های کوتاه با درزهای تکرارشوندهٔ کف هم‌راستا هستند.',
  34822675: 'سایهٔ عابر و شیار مستقیم کنار مسیر علامت خورده‌اند.',
  77052856: 'مدل لبهٔ شیب‌راهه و سایهٔ روی کف را هم علامت زده است.',
  147821733: 'بیشتر نشانه‌ها در امتداد درزهای منظم کف هستند.',
  92368095: 'نشانه‌ها عمدتاً روی مرز آستانهٔ ورودی قرار دارند.',
  47148237: 'طرح سنگ‌فرش و حاشیهٔ مسیر برجسته با نشانه‌ها هم‌پوشانی دارند.',
  97408995: 'برخی نشانه‌ها روی حاشیهٔ باغچه دیده می‌شوند.',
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
      if (!bars || bars.length % 3) throw new Error('Missing or truncated candidate mask')
      const border = screens.borderPixels
      let total = 0, lastY = -1, lastEnd = 0
      for (let i=0; i<bars.length; i+=3) {
        const y = bars[i], x = bars[i+1], n = bars[i+2]
        if (!Number.isInteger(y) || !Number.isInteger(x) || !Number.isInteger(n) ||
            y < row.height/2 || y >= row.height-border || x < border || n < 1 || x+n > row.width-border ||
            y < lastY || (y === lastY && x <= lastEnd)) throw new Error('Misaligned candidate mask')
        total += n
        lastY = y
        lastEnd = x+n
      }
      if (total !== row.crackPixels) throw new Error('Mismatched candidate count')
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
    {marked && row && !!row.crackPixels && <Mask row={row}/>}
  </div>
  const check = row && <div className="rail-check">
    {warning && <p className="rail-warning">برای تشخیص ترک مناسب نیست. {warning}</p>}
    {row.crackPixels ? <button aria-pressed={marked} onClick={() => mark(!marked)}>
      {marked ? 'پنهان کردن نشانه‌ها' : warning ? 'بررسی خطای مدل' : 'نمایش نشانه‌های ترک'}
    </button> : <b>{row.crackPixels === 0 ? 'نشانه‌ای در محدوده پیدا نشد' : 'شواهد تصویری ناکافی'}</b>}
    <p>{warning ? 'این لایه فقط برای دیدن خطای احتمالی مدل است.' : <>
      مدل {fa(row.sidewalkPercent,1)}٪ از قاب را پیاده‌رو تشخیص داد.
      {row.reason === 'insufficient-sidewalk' && ' پس از حذف حاشیه‌ها، سطح کافی برای بررسی ترک باقی نماند.'}
      {row.crackPixels === 0 && ' نتیجهٔ صفر به معنی سلامت مسیر نیست.'}
      {!!row.crackPixels && ' در بخش داخلیِ بررسی‌شده '+fa(row.crackPixels)+' پیکسل مشکوک است. تأیید میدانی لازم است.'}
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
