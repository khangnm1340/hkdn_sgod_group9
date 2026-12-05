import type { RequestInfo } from '../api/types'

const STATUS: Record<RequestInfo['status'], string> = {
  queued: 'Đang chờ trong hàng đợi',
  started: 'Đang xử lý',
  finished: 'Hoàn tất',
  failed: 'Thất bại',
}

/** Status line + bar for a background request (CVAT shows the same in its Requests page). */
export default function RequestProgress({ request: r, uploadPercent }: { request: RequestInfo | null; uploadPercent?: number }) {
  if (!r) {
    if (uploadPercent == null) return null
    return (
      <>
        <div className="bar" role="progressbar" aria-valuenow={uploadPercent} aria-valuemin={0} aria-valuemax={100}>
          <i style={{ width: `${uploadPercent}%` }} />
        </div>
        <p className="hint">{uploadPercent < 100 ? `Đang tải lên theo từng phần… ${uploadPercent}% (mất mạng sẽ tự gửi tiếp)` : 'Đã tải lên, đang tạo request…'}</p>
      </>
    )
  }
  const pct = Math.round((r.status === 'finished' ? 1 : r.progress) * 100)
  return (
    <div className={`rq rq-${r.status}`}>
      <div className="row">
        <b>{STATUS[r.status]}</b>
        <span className="mono hint">rq_id {r.id.slice(0, 8)} · {r.operation.format}</span>
      </div>
      {r.status !== 'failed' && (
        <div className="bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <i style={{ width: `${pct}%` }} />
        </div>
      )}
      {r.message && <p className="hint">{r.message}</p>}
    </div>
  )
}
