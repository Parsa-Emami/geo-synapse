/* SPDX-License-Identifier: MIT */
import { useMemo, useState } from 'react'
import { CalendarDays, Download } from 'lucide-react'
import { fa } from './data'
import { download, Picker } from './FieldFiles'
import { labels, parseKey, parseSheet, selectKeys, statusLabels, type ResearchKey, type Sheet } from './fieldwork.ts'
import { changes, compareRounds, eligible, fieldReport, followUp, issues, tiers, type Tier } from './changes.ts'

const files = ['1-A', '1-B', '2-A', '2-B'] as const
type Inputs = { Key?: ResearchKey } & Partial<Record<typeof files[number], Sheet>>
type Result = ReturnType<typeof compareRounds>

function Results({ data, independent }: { data: Result; independent: boolean }) {
  const [filter, select] = useState<Tier | 'all'>('all')
  const [page, move] = useState(0)
  const [approved, update] = useState(new Set<string>())
  const { rows } = data
  const filtered = rows.filter(r => filter === 'all' || filter === r.tier)
  const reasons = (signs: (keyof typeof issues)[]) => signs.map(k => issues[k]).join('، ') || 'بدون نشانهٔ منتخب'
  const count = (tier: Tier) => rows.filter(r => r.tier === tier).length
  return <section className="sheet fr-rounds">
    <h2>صف بررسی میدانی</h2>
    <p>اولویت با موانع عبور، قطع فیزیکی و نبود پیاده‌رو در نوبت دوم است. سپس آسیب کف، موارد مبهم و نقاط پایش می‌آیند.
      تغییر مشاهده به‌تنهایی ساخت یا تعمیر را اثبات نمی‌کند.</p>
    <div className="fr-findings">
      <div>قابل مقایسه<strong>{fa(rows.length - count('revisit'))} از {fa(rows.length)}</strong></div>
      <div>نشانهٔ تازه<strong>{fa(rows.filter(r => r.change === 'emerged').length)}</strong></div>
      <div>تأیید برای ارجاع<strong>{fa(approved.size)} از {fa(count('access') + count('surface'))}</strong></div>
    </div>
    <div className="fr-actions">
      <button aria-pressed={filter === 'all'} onClick={() => { select('all'); move(0) }}>همه · {fa(rows.length)}</button>
      {(Object.keys(tiers) as Tier[]).map(k => <button key={k} aria-pressed={filter === k}
        onClick={() => { select(k); move(0) }}>{tiers[k]} · {fa(count(k))}</button>)}
    </div>
    {!filtered.length && <p role="status">نقطه‌ای در این گروه وجود ندارد.</p>}
    {filtered.slice(page * 12, page * 12 + 12).map(row => {
      const { id, tier, change, first, second, reason } = row
      const cell = (r: typeof first, key: keyof typeof first.left) =>
        r.left[key] === r.right[key] ? r.left[key] || '—' : [r.left[key] || '—', r.right[key] || '—'].join(' / ')
      return <details key={id} data-testid={'change-' + id}>
        <summary><bdi>{id}</bdi> · {tiers[tier]} · {changes[change]} {approved.has(id) && '✓'}</summary>
        <small>منطقهٔ {fa(first.feature.properties.district)} · <bdi dir="ltr" className="fr-coords">
          {first.feature.geometry.coordinates.slice().reverse().join(', ')}</bdi></small>
        {reason ? <p>{reason} مقادیر متفاوت به ترتیب بازبین A و B آمده‌اند.</p> :
          <p>نوبت اول · {reasons(row.before)}<br />نوبت دوم · {reasons(row.after)}</p>}
        <div className="fr-row"><b>مشاهده</b><b>نوبت اول</b><b>نوبت دوم</b></div>
        <div className="fr-row"><span>تطبیق</span><span>{statusLabels[first.status]}</span><span>{statusLabels[second.status]}</span></div>
        {(['visit_date', ...selectKeys] as const).map(k => <div key={k} className="fr-row"
          data-different={cell(first, k) !== cell(second, k)}>
          <span>{k === 'visit_date' ? 'تاریخ' : labels[k]}</span><bdi>{cell(first, k)}</bdi><bdi>{cell(second, k)}</bdi>
        </div>)}
        {eligible(row) && <label className="fr-confirm">
          <input type="checkbox" checked={approved.has(id)} onChange={e => {
            const next = new Set(approved)
            if (e.target.checked) next.add(id)
            else next.delete(id)
            update(next)
          }} />
          محل و ضلع یکسان، تازگی و شواهد میدانی این نقطه را بررسی کرده‌ام و ارجاع برای ارزیابی را تأیید می‌کنم.
        </label>}
      </details>
    })}
    {filtered.length > 12 && <div className="fr-actions">
      <button disabled={!page} onClick={() => move(page-1)}>قبلی</button>
      <small>{fa(page+1)} از {fa(Math.ceil(filtered.length/12))}</small>
      <button disabled={(page+1)*12 >= filtered.length} onClick={() => move(page+1)}>بعدی</button>
    </div>}
    <div className="fr-actions">
      <button data-testid="changes-export" onClick={() => download('Field-changes.geojson',
        JSON.stringify(fieldReport(data, { independent, approved })))}><Download size={16} />گزارش همهٔ نقاط</button>
      <button className="fr-accent" disabled={!approved.size} data-testid="changes-refer" onClick={() =>
        download('Field-referrals.geojson', JSON.stringify(fieldReport(data, { independent, approved, referralsOnly: true })))}>
        <Download size={16} />ارجاع برای ارزیابی · {fa(approved.size)}</button>
    </div>
    <small>خروجی شامل مختصات دقیق است و باید خصوصی بماند. یادداشت، کد عکس، شناسهٔ جلسه و پیش‌بینی نقشه حذف می‌شوند.
      تغییر هر فایل، برداشتن تأیید استقلال یا خروج از این بخش تأییدهای شما را پاک می‌کند.</small>
  </section>
}

export default function FieldChanges() {
  const [inputs, update] = useState<Inputs>({})
  const [confirmed, confirm] = useState(false)
  const result = useMemo(() => {
    const { Key, '1-A': a, '1-B': b, '2-A': c, '2-B': d } = inputs
    if (!Key || !a || !b || !c || !d) return
    try { return { data: compareRounds(Key, a, b, c, d) } }
    catch (e) { return { error: (e as Error).message } }
  }, [inputs])
  return <>
    <section className="sheet">
      <h2><CalendarDays />دو نوبت برداشت از نقاط ثابت</h2>
      <p>کلید خصوصی برداشت اولیه و دو جفت برگهٔ نهایی را انتخاب کنید. بازبین‌ها باید در هر نوبت در یک روز،
        از همان نقطه و ضلع دیدن کنند. برای برداشت مجدد فقط برگه‌های خالی را به بازبین‌ها بدهید.</p>
      <div className="fr-grid fr-round-inputs">
        <Picker id="field-round-Key" title="کلید مشترک پژوهشگر" ready={!!inputs.Key}
          clear={() => { update(s => ({ ...s, Key: undefined })); confirm(false) }}
          read={text => {
            const Key = parseKey(text)
            update(s => ({ ...s, Key }))
          }} />
        {files.map(slot => <Picker key={slot} id={'field-round-' + slot}
          title={('نوبت ' + (slot.startsWith('1') ? 'اول' : 'دوم')) + ' · ' + slot.slice(-1)}
          ready={!!inputs[slot]} clear={() => { update(s => ({ ...s, [slot]: undefined })); confirm(false) }}
          read={text => {
            const sheet = parseSheet(text, slot.endsWith('A') ? 'A' : 'B', true)
            update(s => ({ ...s, [slot]: sheet }))
          }} />)}
      </div>
      {inputs.Key && <div className="fr-actions">{['A', 'B'].map(role =>
        <button key={role} data-testid={'follow-up-' + role} onClick={() =>
          download('Review-' + role + '-blank.geojson', JSON.stringify(followUp(inputs.Key!)))}>
          <Download size={16} />برگهٔ خالی بازدید مجدد {role}
        </button>)}</div>}
      {result?.error && <p role="alert">{result.error}</p>}
      {result?.data && <label className="fr-confirm"><input data-testid="rounds-attest" type="checkbox"
        checked={confirmed} onChange={e => confirm(e.target.checked)} />
        در هر دو نوبت، دو بازبین مستقل بدون دیدن کلید یا پاسخ‌های قبلی برداشت کرده‌اند.</label>}
    </section>
    {confirmed && result?.data && <Results data={result.data} independent={confirmed} />}
  </>
}
