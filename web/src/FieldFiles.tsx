// SPDX-License-Identifier: MIT
import { useState } from 'react'
import { FileUp } from 'lucide-react'
import { MAX_FIELD_BYTES } from './fieldwork.ts'

export function download(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: name.endsWith('.geojson') ? 'application/geo+json' : 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

export function Picker({ id, title, read, clear, ready }: {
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
