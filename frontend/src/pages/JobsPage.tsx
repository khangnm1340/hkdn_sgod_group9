import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { listDatasets, listJobs, updateJobStatus } from '../api/client'
import type { Job, JobStatus } from '../api/types'
import CreateJobModal from '../components/CreateJobModal'
import ExportDatasetModal from '../components/ExportDatasetModal'
import { STAGE_LABEL } from '../components/format'
import ImportAnnotationsModal from '../components/ImportAnnotationsModal'
import StatusSelect from '../components/StatusSelect'

type Dialog = { kind: 'create' } | { kind: 'import'; job: Job } | { kind: 'export'; job: Job } | null

/** 07 · Jobs Management. ?project=<id> narrows the list to one project. */
export default function JobsPage() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const project = params.get('project') ?? ''
  const [dialog, setDialog] = useState<Dialog>(null)
  const [statusError, setStatusError] = useState('')

  const datasets = useQuery({ queryKey: ['datasets', ''], queryFn: () => listDatasets('') })
  const jobs = useQuery({ queryKey: ['jobs', project], queryFn: () => listJobs(project) })
  const owned = (datasets.data ?? []).filter((d) => d.current_user_role === 'owner')

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['jobs'] })
    qc.invalidateQueries({ queryKey: ['datasets'] })
  }

  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: JobStatus }) => updateJobStatus(id, status),
    onMutate: () => setStatusError(''),
    onSuccess: refresh,
    onError: (err) => setStatusError(err.message),
  })

  return (
    <>
      <div className="toolbar end">
        <div>
          {project && (
            <span className="filter-chip">
              Project: {(datasets.data ?? []).find((d) => d.id === project)?.name ?? '…'}
              <button type="button" aria-label="Bỏ lọc theo project" onClick={() => setParams({})}>×</button>
            </span>
          )}
        </div>
        <button type="button" className="btn primary" disabled={!owned.length}
          title={owned.length ? undefined : 'Chỉ owner của project mới tạo được job.'}
          onClick={() => setDialog({ kind: 'create' })}>+ Create Job</button>
      </div>

      {statusError && <div className="note r" role="alert">{statusError}</div>}
      {jobs.isPending && <p className="hint">Đang tải…</p>}
      {jobs.isError && <div className="note r" role="alert">{jobs.error.message}</div>}
      {jobs.data?.length === 0 && (
        <p className="hint">
          Chưa có job nào{project ? ' trong project này' : ''}. {owned.length ? 'Bấm “+ Create Job” để chia ảnh của project cho user.' : ''}
        </p>
      )}

      {jobs.data?.map((j) => (
        <article className="card job-card" key={j.id} title={`${j.assignee.name} · ${STAGE_LABEL[j.stage]} · ${j.approved_count}/${j.image_count} approved`}>
          <div className="job-main">
            <b className="job-no">Job #{j.seq}</b>
            <p className="hint">Projects / {j.dataset.name}</p>
            <h2 className="job-title">{j.dataset.name}</h2>
            <p className="updated job-people">
              Worker: <b>{j.worker.name}</b> · Created by: {j.created_by?.name ?? '—'}
            </p>
            <div className="actions">
              <Link className="btn cream" to={`/jobs/${j.id}`}>Open</Link>
              {j.can_edit && (
                <button type="button" className="btn" onClick={() => setDialog({ kind: 'import', job: j })}>Import annotations</button>
              )}
              <button type="button" className="btn" onClick={() => setDialog({ kind: 'export', job: j })}>Export annotations</button>
            </div>
          </div>
          <div className="job-status">
            <span id={`st-${j.id}`}>Status:</span>
            <StatusSelect
              value={j.status} labelledBy={`st-${j.id}`}
              disabled={!j.can_edit || (setStatus.isPending && setStatus.variables?.id === j.id)}
              onChange={(status) => setStatus.mutate({ id: j.id, status })}
            />
          </div>
        </article>
      ))}

      {dialog?.kind === 'create' && (
        <CreateJobModal datasets={owned} initialDatasetId={project} onClose={() => setDialog(null)} onCreated={refresh} />
      )}
      {dialog?.kind === 'import' && (
        <ImportAnnotationsModal
          scope={{ kind: 'job', id: dialog.job.id }} title={`Job #${dialog.job.seq} — ${dialog.job.dataset.name}`}
          onClose={() => setDialog(null)} onDone={refresh}
        />
      )}
      {dialog?.kind === 'export' && (
        <ExportDatasetModal
          target={{ kind: 'job', id: dialog.job.id, title: `Job #${dialog.job.seq} — ${dialog.job.dataset.name}`,
            fileBase: `${dialog.job.dataset.name}-job-${dialog.job.seq}`, imageCount: dialog.job.image_count }}
          onClose={() => setDialog(null)}
        />
      )}
    </>
  )
}
