import type { DatasetReport, ImportReport } from '../api/types'

function Tile({ label, value, tone }: { label: string; value: number; tone?: 'good' | 'bad' }) {
  return (
    <div className={`tile ${tone ?? ''}`}>
      <span>{label}</span>
      <b>{value}</b>
    </div>
  )
}

/** Summary tiles, warnings and error list of a validate response (no buttons). */
/** Accepts the two-step validate report or the report of a background dataset import. */
export default function ValidationReport({ report: r }: { report: (ImportReport | DatasetReport) & { batch_name?: string; expires_at?: string } }) {
  const failed = r.status === 'failed'
  const s = r.summary
  return (
    <>
      <div className="row">
        <h3>
          {r.batch_name ? `Batch: ${r.batch_name}` : 'Import report'}
          {'format' in r && r.format ? <small className="hint"> · format {r.format}</small> : null}
        </h3>
        <span className={`status ${failed ? 'err' : 'ok'}`}>● Status: {failed ? 'Failed' : 'Validated'}</span>
      </div>
      <div className="stats">
        <Tile label="Images Found" value={s.images_found} />
        <Tile label="Annotations" value={s.annotations_found} />
        <Tile label="OCR Regions" value={s.ocr_regions} />
        <Tile label="Face Regions" value={s.face_regions} />
        <Tile label="Errors" value={s.errors_count} tone={s.errors_count ? 'bad' : 'good'} />
      </div>
      {r.warnings.map((w, i) => (
        <div className="warn" key={i}>Cảnh báo: [{w.location}] {w.message}</div>
      ))}
      {failed && (
        <>
          <ul className="errlist">
            {r.errors.map((e, i) => (
              <li key={i}>• [{e.location}] {e.message}</li>
            ))}
          </ul>
          {s.errors_count > r.errors.length && (
            <p className="hint">… và {s.errors_count - r.errors.length} lỗi khác chưa hiển thị.</p>
          )}
        </>
      )}
      {!failed && r.expires_at && (
        <p className="hint">
          Bản lưu tạm hết hạn lúc: {new Date(r.expires_at).toLocaleString('vi-VN', { timeZone: 'UTC' })} UTC ·
          Sẵn sàng khởi tạo dataset.
        </p>
      )}
    </>
  )
}
