import { useQuery } from '@tanstack/react-query'
import { getFormats } from '../api/client'

/** Default for "Import format": detect from the file (one image → images only). */
export const AUTO_FORMAT = 'auto'
/** Default for "Export format". */
export const DEFAULT_FORMAT = 'Label Space 1.0'

const label = (name: string) => (name === AUTO_FORMAT ? 'Auto (tự nhận diện)' : name)

/** "Import format" / "Export format" dropdown filled from GET /server/annotation/formats/ (CVAT names). */
export default function FormatSelect(
  { kind, value, onChange, disabled }: { kind: 'importers' | 'exporters'; value: string; onChange: (v: string) => void; disabled?: boolean },
) {
  const q = useQuery({ queryKey: ['formats'], queryFn: getFormats, staleTime: Infinity })
  const fallback = kind === 'importers' ? AUTO_FORMAT : DEFAULT_FORMAT
  const list = q.data?.[kind] ?? [{ name: fallback, ext: 'ZIP', description: '' }]
  const current = list.find((f) => f.name === value)
  return (
    <div className="format-field">
      <select className="format-select" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}
        aria-label={kind === 'importers' ? 'Import format' : 'Export format'}>
        {list.map((f) => <option key={f.name} value={f.name}>{label(f.name)}</option>)}
      </select>
      {current?.description && <small className="hint">{current.description}</small>}
    </div>
  )
}
