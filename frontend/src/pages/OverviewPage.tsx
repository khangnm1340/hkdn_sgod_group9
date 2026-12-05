import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { downloadResult, getMe, listDatasets, listJobs, listRequests } from '../api/client'
import { JOB_STATUS, STAGE_LABEL } from '../components/format'

/** Overview: totals across the user's projects and the jobs assigned to them. */
export default function OverviewPage() {
  const me = useQuery({ queryKey: ['me'], queryFn: getMe })
  const datasets = useQuery({ queryKey: ['datasets', ''], queryFn: () => listDatasets('') })
  const jobs = useQuery({ queryKey: ['jobs', ''], queryFn: () => listJobs('') })
  // CVAT "Requests": background imports/exports; refresh while one is still running.
  const requests = useQuery({
    queryKey: ['requests'], queryFn: listRequests,
    refetchInterval: (q) => (q.state.data?.results.some((r) => r.status === 'queued' || r.status === 'started') ? 2000 : false),
  })

  if (datasets.isPending || jobs.isPending) return <p className="hint">Đang tải…</p>
  if (datasets.isError) return <div className="note r" role="alert">{datasets.error.message}</div>
  if (jobs.isError) return <div className="note r" role="alert">{jobs.error.message}</div>

  const ds = datasets.data
  const all = jobs.data
  const mine = all.filter((j) => me.data && String(j.assignee.id) === String(me.data.id))
  const sum = (f: (d: (typeof ds)[number]) => number) => ds.reduce((s, d) => s + f(d), 0)
  const tiles = [
    { label: 'Projects', value: ds.length },
    { label: 'Images', value: sum((d) => d.image_count) },
    { label: 'Annotations', value: sum((d) => d.annotation_count) },
    { label: 'Jobs', value: all.length },
    { label: 'Completed jobs', value: all.filter((j) => j.status === 'completed').length },
  ]

  return (
    <>
      <h1>Overview</h1>
      <p className="sub">Tổng quan các project bạn tham gia.</p>
      <div className="stats overview">
        {tiles.map((t) => (
          <div className="tile" key={t.label}><span>{t.label}</span><b>{t.value}</b></div>
        ))}
      </div>
      <div className="card">
        <h2>Job được giao cho bạn</h2>
        {mine.length === 0 && <p className="hint">Chưa có job nào được giao cho bạn.</p>}
        <ul className="plain-list">
          {mine.map((j) => (
            <li key={j.id}>
              <Link to={`/jobs/${j.id}`}>Job #{j.seq} — {j.dataset.name}</Link>
              <span className="hint">
                {STAGE_LABEL[j.stage]} · {j.approved_count}/{j.image_count} approved ·{' '}
                <span className={JOB_STATUS[j.status].cls}>{JOB_STATUS[j.status].label}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div className="card">
        <h2>Requests (import / export dataset)</h2>
        {requests.data?.results.length === 0 && <p className="hint">Chưa có request nào.</p>}
        <ul className="plain-list">
          {requests.data?.results.map((r) => {
            const project = ds.find((d) => d.id === r.operation.project_id)?.name ?? r.operation.project_id.slice(0, 8)
            return (
              <li key={r.id}>
                <span>
                  {r.operation.type === 'import:dataset' ? 'Import' : 'Export'} · {project} · {r.operation.format}
                  {r.operation.type === 'export:dataset' && (r.operation.save_images ? ' · có ảnh' : ' · không ảnh')}
                </span>
                <span className="hint">
                  <span className={`rq-st rq-${r.status}`}>{r.status}</span>
                  {r.status === 'started' && ` ${Math.round(r.progress * 100)}%`} · {new Date(r.created_date).toLocaleString('vi-VN')}
                  {r.result_url && (
                    <> · <button type="button" className="link" onClick={() => downloadResult(r.result_url!, r.operation.filename ?? 'dataset.zip')}>Download</button></>
                  )}
                  {r.status === 'failed' && r.message && ` · ${r.message}`}
                </span>
              </li>
            )
          })}
        </ul>
      </div>
    </>
  )
}
