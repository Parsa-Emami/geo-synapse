// SPDX-License-Identifier: MIT
import { ArrowUpLeft, Images } from 'lucide-react'
import { fa } from './data'
import type { Key, Level } from './report'

const descriptions = {
  uniform_all_indices: 'نمرهٔ یکسان در هر ۱۰ شاخص',
  repeated_reason: 'دلیل تکراری',
  check_language: 'نیازمند بررسی زبان',
}
type ViewScore = {
  view: number
  level: Level
  valid: boolean
  tokens: number
  flags: (keyof typeof descriptions)[]
  scores: Record<Key, number | null> | null
}
export type Probe = Record<string, ViewScore[]>
type Choice = [string, Level]
type Props = { probe: Probe; a: Choice; b: Choice; indicator: Key; label: string }
const photos = [
  'https://commons.wikimedia.org/wiki/File:Valiasr_Intersections_-_panoramio_%281%29.jpg',
  'https://commons.wikimedia.org/wiki/File:Valiasr_Intersections_-_panoramio.jpg',
]

export default function ProbeDetails({ probe, a, b, indicator, label }: Props) {
  const cell = ([name, level]: Choice, view: number, id: string) => {
    const row = probe[name]?.find((x) => x.level === level && x.view === view)
    return (
      <div className={id}>
        <b>{fa(row?.scores?.[indicator])}</b>
        <small>
          {!row
            ? 'فاقد پاسخ'
            : !row.valid
              ? 'پاسخ نامعتبر'
              : row.scores?.[indicator] == null
                ? 'بدون نمره'
                : fa(row.tokens) + ' توکن خروجی'}
        </small>
        {row?.flags.map((f) => (
          <span className="flag" key={f}>
            {descriptions[f]}
          </span>
        ))}
      </div>
    )
  }
  return (
    <section className="sheet photo-detail">
      <h2>
        <Images />
        نتیجهٔ هر عکس
      </h2>
      <div className="photo-head">
        <span>{label}</span>
        <b className="A">A</b>
        <b className="B">B</b>
      </div>
      {photos.map((url, i) => (
        <div className="photo-row" key={url}>
          <a href={url} target="_blank" rel="noreferrer">
            نمای {fa(i + 1)} <ArrowUpLeft size={14} />
          </a>
          {cell(a, i + 1, 'A')}
          {cell(b, i + 1, 'B')}
        </div>
      ))}
      <p>توکن‌ها مربوط به کل پاسخ‌اند. هشدارهای خودکار باعث حذف نمره نمی‌شوند.</p>
      <small>
        عکس‌ها از علی صفدریان، ویکی‌انبار ·{' '}
        <a href="https://creativecommons.org/licenses/by/3.0/" target="_blank" rel="noreferrer" dir="ltr">
          CC BY 3.0
        </a>
      </small>
    </section>
  )
}
