import { useDeferredValue, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { getAbout, listDatasets } from '../api/client'
import type { Dataset } from '../api/types'
import CreateTaskModal from '../components/CreateTaskModal'
import DeleteTaskModal from '../components/DeleteTaskModal'
import ExportDatasetModal, { taskTarget } from '../components/ExportDatasetModal'
import ImportDatasetModal from '../components/ImportDatasetModal'
import UploadImagesModal from '../components/UploadImagesModal'
import { ago } from '../components/format'

type Dialog = { kind: 'create' } | { kind: 'import' | 'upload' | 'export' | 'delete'; dataset: Dataset } | null

/** 04 · Tasks Dashboard. "Open Jobs" goes to Jobs Management filtered by the task. */
export default function TasksPage() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const deferred = useDeferredValue(search)
  const [dialog, setDialog] = useState<Dialog>(null)
  const q = useQuery({ queryKey: ['datasets', deferred], queryFn: () => listDatasets(deferred) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['datasets'] })
  const about = useQuery({ queryKey: ['about'], queryFn: getAbout })

  return (
    <>
      <div className="toolbar">
        <div className="search-wrap">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" />
          </svg>
          <input type="search" className="search" placeholder="Search datasets by name..." aria-label="Search datasets by name"
            value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <button type="button" className="btn primary" onClick={() => setDialog({ kind: 'create' })}>+ Create Task</button>
      </div>

      {q.isPending && <p className="hint">Đang tải…</p>}
      {q.isError && <div className="note r" role="alert">{q.error.message}</div>}
      {q.data?.length === 0 && (
        <p className="hint">{deferred ? 'Không có task nào khớp.' : 'Chưa có task nào. Bấm “+ Create Task” để import dữ liệu đầu tiên.'}</p>
      )}

      {q.data?.map((d) => (
        <article className="card task-card" key={d.id}>
          <div className="task-main">
            <h2>{d.name}</h2>
            <p className="hint">{d.description || 'Không có mô tả.'}</p>
            <p className="meta">{d.image_count} images · {d.annotation_count} annotations</p>
            <p className="updated">
              Created by {d.created_by_user?.name ?? '—'} · Updated {ago(d.updated_at)}
            </p>
          </div>
          <div className="task-side">
            <button type="button" className="btn outline" onClick={() => navigate(`/jobs?task=${d.id}`)}>Open Jobs</button>
            {d.current_user_role !== 'reviewer' && (
              <button type="button" className="btn" onClick={() => setDialog({ kind: 'import', dataset: d })}>Import dataset</button>
            )}
            {d.current_user_role !== 'reviewer' && (
              <button type="button" className="btn" onClick={() => setDialog({ kind: 'upload', dataset: d })}>Upload images</button>
            )}
            <button type="button" className="btn" onClick={() => setDialog({ kind: 'export', dataset: d })}>Export dataset</button>
            {d.current_user_role === 'owner' && (
              <button type="button" className="btn danger" onClick={() => setDialog({ kind: 'delete', dataset: d })}>Delete</button>
            )}
          </div>
        </article>
      ))}

      {about.data && (
        <p className="hint backend-info" title="GET /api/v1/server/about/">
          Backend PID {about.data.pid} · Database: {about.data.database} · Files: {about.data.storage}
        </p>
      )}
      {dialog?.kind === 'create' && <CreateTaskModal onClose={() => setDialog(null)} onCreated={refresh} />}
      {dialog?.kind === 'import' && (
        <ImportDatasetModal task={dialog.dataset} onClose={() => setDialog(null)} onDone={refresh} />
      )}
      {dialog?.kind === 'upload' && (
        <UploadImagesModal task={dialog.dataset} onClose={() => setDialog(null)} onDone={refresh} />
      )}
      {dialog?.kind === 'export' && <ExportDatasetModal target={taskTarget(dialog.dataset)} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'delete' && (
        <DeleteTaskModal task={dialog.dataset} onClose={() => setDialog(null)}
          onDeleted={() => { refresh(); qc.invalidateQueries({ queryKey: ['requests'] }); qc.invalidateQueries({ queryKey: ['jobs'] }) }} />
      )}
    </>
  )
}
