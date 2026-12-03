import { Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { CreateJobModal } from './CreateJobModal';
import {
  createJobRecord,
  getJobsSnapshot,
  JOB_STATUS_OPTIONS,
  setJobsSnapshot,
  type JobItem,
  type JobStatus,
} from './jobs-data';
import './Jobs.css';

function statusClassName(status: JobStatus, selected: JobStatus): string {
  const tone =
    status === 'In Progress'
      ? 'job-status-option--in-progress'
      : status === 'Rejected'
        ? 'job-status-option--rejected'
        : 'job-status-option--completed';
  return `job-status-option ${tone}${status === selected ? ' job-status-option--selected' : ''}`;
}

export function JobsManagementPage() {
  const { projectId = '1' } = useParams();
  const [jobs, setJobs] = useState<JobItem[]>(() => getJobsSnapshot());
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [pendingDeleteJob, setPendingDeleteJob] = useState<JobItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const importInputRef = useRef<HTMLInputElement | null>(null);
  const importTargetJobRef = useRef<string | null>(null);

  useEffect(() => {
    if (!pendingDeleteJob) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPendingDeleteJob(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [pendingDeleteJob]);

  const updateJobs = (next: JobItem[]) => {
    setJobsSnapshot(next);
    setJobs(next);
  };

  const confirmDeleteJob = () => {
    if (!pendingDeleteJob) return;
    updateJobs(jobs.filter((job) => job.id !== pendingDeleteJob.id));
    setPendingDeleteJob(null);
  };

  const handleStatusChange = (jobId: string, nextStatus: JobStatus) => {
    updateJobs(
      jobs.map((job) => (job.id === jobId ? { ...job, status: nextStatus } : job)),
    );
  };

  const handleCreateJob = (input: {
    assignee: string;
    stage: string;
    status: JobStatus;
    quantity: number;
    createdAt: string;
    updatedAt: string;
  }) => {
    const created = createJobRecord(jobs, { ...input, projectId });
    updateJobs([...jobs, created]);
  };

  const handleExportAnnotations = (job: JobItem) => {
    // shortcut: client-side sample JSON export until GET /api/jobs/:id/export is available
    const payload = JSON.stringify(
      { format: 'annotation-platform', version: 1, job_id: job.id, title: job.title, annotations: [] },
      null,
      2,
    );
    const blob = new Blob([payload], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `job-${job.id}-annotations.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const nextJobNumber =
    jobs.reduce((max, item) => Math.max(max, Number(item.id) || 0), 0) + 1;

  return (
    <section className="jobs-page" aria-label="Jobs Management">
      <div className="jobs-toolbar">
        <button
          type="button"
          className="jobs-primary-btn"
          onClick={() => setIsCreateOpen(true)}
        >
          + Create Job
        </button>
      </div>

      {notice && (
        <p className="jobs-feedback" role="status">
          {notice}
        </p>
      )}

      <input
        ref={importInputRef}
        type="file"
        accept=".json,.zip"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file && importTargetJobRef.current) {
            setNotice(`Selected "${file.name}" for Job #${importTargetJobRef.current}.`);
          }
          event.target.value = '';
        }}
      />

      <div className="jobs-list">
        {jobs.map((job) => (
          <article key={job.id} className="job-card">
            <div className="job-card__info">
              <p className="job-card__code">Job #{job.id}</p>
              <p className="job-card__breadcrumb">Projects / {job.projectName}</p>
              <h2 className="job-card__title">{job.title}</h2>

              <div className="job-card__actions">
                <Link
                  to={`/projects/${job.projectId}/jobs/${job.id}`}
                  className="job-btn job-btn--open"
                >
                  Open
                </Link>
                <button
                  type="button"
                  className="job-btn job-btn--gray"
                  onClick={() => {
                    importTargetJobRef.current = job.id;
                    importInputRef.current?.click();
                  }}
                >
                  Import annotations
                </button>
                <button
                  type="button"
                  className="job-btn job-btn--gray"
                  onClick={() => handleExportAnnotations(job)}
                >
                  Export annotations
                </button>
                <button
                  type="button"
                  className="job-btn job-btn--dark"
                  onClick={() =>
                    setNotice(`Auto-Label queued for Job #${job.id} (${job.title}).`)
                  }
                >
                  Auto-Label
                </button>
                <button
                  type="button"
                  className="job-delete-icon-btn"
                  aria-label={`Delete Job #${job.id}`}
                  title={`Delete Job #${job.id}`}
                  onClick={() => setPendingDeleteJob(job)}
                >
                  <Trash2 size={22} strokeWidth={1.8} aria-hidden="true" />
                </button>
              </div>
            </div>

            <div className="job-status-group">
              <span className="job-status-label">Status:</span>
              <div
                className="job-status-box"
                role="radiogroup"
                aria-label={`Job #${job.id} status`}
              >
                {JOB_STATUS_OPTIONS.map((option, index) => (
                  <button
                    key={option}
                    type="button"
                    role="radio"
                    aria-checked={job.status === option}
                    className={statusClassName(option, job.status)}
                    onClick={() => handleStatusChange(job.id, option)}
                  >
                    <span>{option}</span>
                    {index === 0 && (
                      <span className="job-status-caret" aria-hidden="true">
                        ▾
                      </span>
                    )}
                  </button>
                ))}
              </div>
            </div>
          </article>
        ))}
      </div>

      {isCreateOpen && (
        <CreateJobModal
          open={isCreateOpen}
          nextJobNumber={nextJobNumber}
          onClose={() => setIsCreateOpen(false)}
          onCreate={handleCreateJob}
        />
      )}

      {pendingDeleteJob && (
        <div
          className="job-modal-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) setPendingDeleteJob(null);
          }}
        >
          <div
            className="delete-confirm-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-job-title"
          >
            <h2 id="delete-job-title" className="delete-confirm-card__title">
              Delete Job #{pendingDeleteJob.id}?
            </h2>
            <p className="delete-confirm-card__desc">
              Bạn có chắc chắn muốn xóa &quot;{pendingDeleteJob.title}&quot;? Hành động này không
              thể hoàn tác.
            </p>
            <div className="delete-confirm-card__actions">
              <button
                type="button"
                className="delete-confirm-card__cancel"
                onClick={() => setPendingDeleteJob(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="delete-confirm-card__confirm"
                onClick={confirmDeleteJob}
              >
                Delete Job
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
