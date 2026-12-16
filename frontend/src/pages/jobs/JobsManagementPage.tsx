import { useQuery, useQueryClient } from '@tanstack/react-query';
import axios from 'axios';
import {
  CheckCircle2,
  ChevronDown,
  Clock,
  Eye,
  PencilLine,
  Trash2,
  XCircle,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  createJobApi,
  deleteJobApi,
  exportJobAnnotationsApi,
  getStoredJobAssignee,
  getStoredJobStage,
  importJobAnnotationsApi,
  listJobsApi,
  setStoredJobAssignee,
  setStoredJobMeta,
  setStoredJobStage,
  updateJobApi,
  type BackendJob,
  type BackendJobStage,
  type BackendJobStatus,
  type FrameSelectionMethod,
  type JobType,
} from '../../api/jobs';
import { getStoredTaskMode, listTasksApi } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { useOrg } from '../../lib/org-context';
import {
  canManageTasksAndJobs,
  checkValidatorDistinct,
  getJobOrgMeta,
  saveJobOrgMeta,
} from '../../lib/org-store';
import { CreateJobModal } from './CreateJobModal';
import './Jobs.css';

const STAGE_OPTIONS: ReadonlyArray<{ value: BackendJobStage; label: string }> = [
  { value: 'annotation', label: 'annotation' },
  { value: 'validation', label: 'validation' },
  { value: 'acceptance', label: 'acceptance' },
];

const STATE_OPTIONS: ReadonlyArray<{ value: BackendJobStatus; label: string }> = [
  { value: 'in_progress', label: 'in progress' },
  { value: 'rejected', label: 'rejected' },
  { value: 'completed', label: 'completed' },
];

function StageIcon({ stage }: { stage: BackendJobStage }) {
  if (stage === 'validation') return <Eye size={15} strokeWidth={1.8} aria-hidden="true" />;
  if (stage === 'acceptance') {
    return <CheckCircle2 size={15} strokeWidth={1.8} aria-hidden="true" />;
  }
  return <PencilLine size={15} strokeWidth={1.8} aria-hidden="true" />;
}

function StateIcon({ state }: { state: BackendJobStatus }) {
  if (state === 'rejected') return <XCircle size={15} strokeWidth={1.8} aria-hidden="true" />;
  if (state === 'completed') {
    return <CheckCircle2 size={15} strokeWidth={1.8} aria-hidden="true" />;
  }
  return <Clock size={15} strokeWidth={1.8} aria-hidden="true" />;
}

function stateLabel(state: BackendJobStatus): string {
  return STATE_OPTIONS.find((opt) => opt.value === state)?.label ?? state;
}

function formatJobTimestamp(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return isoDate;
  const month = date.toLocaleString('en-US', { month: 'short' });
  const day = date.getDate();
  const suffix =
    day % 10 === 1 && day !== 11
      ? 'st'
      : day % 10 === 2 && day !== 12
        ? 'nd'
        : day % 10 === 3 && day !== 13
          ? 'rd'
          : 'th';
  const year = date.getFullYear();
  const hh = String(date.getHours()).padStart(2, '0');
  const mm = String(date.getMinutes()).padStart(2, '0');
  return `${month} ${day}${suffix} ${year} ${hh}:${mm}`;
}

export function JobsManagementPage() {
  const { taskId } = useParams();
  const queryClient = useQueryClient();
  const { activeOrg, activeRole } = useOrg();
  const canManage = canManageTasksAndJobs(activeRole);
  const orgWorkers = (activeOrg?.members ?? []).filter((m) => m.role === 'worker');

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [pendingDeleteJob, setPendingDeleteJob] = useState<BackendJob | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);
  const [openMenuKey, setOpenMenuKey] = useState<string | null>(null);
  const [stageOverrides, setStageOverrides] = useState<Record<string, BackendJobStage>>({});
  const [assigneeOverrides, setAssigneeOverrides] = useState<Record<string, string>>({});
  const importInputRef = useRef<HTMLInputElement | null>(null);
  const importTargetJobRef = useRef<BackendJob | null>(null);

  useEffect(() => {
    if (!openMenuKey) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpenMenuKey(null);
    };
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (!target?.closest('[data-job-dropdown="true"]')) {
        setOpenMenuKey(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('mousedown', onPointerDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('mousedown', onPointerDown);
    };
  }, [openMenuKey]);

  useEffect(() => {
    if (!pendingDeleteJob) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isDeleting) setPendingDeleteJob(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [pendingDeleteJob, isDeleting]);

  const {
    data: jobs = [],
    isLoading: isJobsLoading,
    error: jobsError,
  } = useQuery({
    queryKey: ['jobs', taskId ?? 'all'],
    queryFn: () => listJobsApi(taskId),
  });

  const { data: tasks = [] } = useQuery({
    queryKey: ['tasks', ''],
    queryFn: () => listTasksApi(),
  });

  const currentTask = taskId ? tasks.find((task) => task.id === taskId) : undefined;
  const nextJobNumber =
    jobs.reduce((max, item) => Math.max(max, item.seq || 0), 0) + 1;

  const handleStatusChange = async (job: BackendJob, nextStatus: BackendJobStatus) => {
    setOpenMenuKey(null);
    if (job.status === nextStatus) return;
    setFeedback(null);
    try {
      await updateJobApi(job.id, { status: nextStatus });
      await queryClient.invalidateQueries({ queryKey: ['jobs'] });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to update job state.') });
    }
  };

  const handleStageChange = (jobId: string, nextStage: BackendJobStage) => {
    setStoredJobStage(jobId, nextStage);
    setStageOverrides((prev) => ({ ...prev, [jobId]: nextStage }));
    setOpenMenuKey(null);
  };

  const handleAssigneeChange = (jobId: string, value: string, stage: BackendJobStage) => {
    if (activeOrg) {
      const meta = getJobOrgMeta(jobId);
      if (stage === 'validation') {
        const distinctErr = checkValidatorDistinct(meta.annotatorEmail, value);
        if (distinctErr) {
          setFeedback({ tone: 'error', text: distinctErr });
          return;
        }
        saveJobOrgMeta(jobId, { ...meta, validatorEmail: value });
      } else if (stage === 'annotation') {
        saveJobOrgMeta(jobId, { ...meta, annotatorEmail: value });
      }
      setFeedback(null);
    }
    setAssigneeOverrides((prev) => ({ ...prev, [jobId]: value }));
    setStoredJobAssignee(jobId, value);
  };

  const handleCreateJob = async (input: {
    task_id: string;
    quantity: number;
    jobType: JobType;
    frameSelectionMethod: FrameSelectionMethod;
    frameCount: number;
    seed?: string;
  }) => {
    const created = await createJobApi({
      task_id: input.task_id,
      quantity: input.quantity,
    });
    setStoredJobStage(created.id, 'annotation');
    setStoredJobMeta(created.id, {
      jobType: input.jobType,
      frameSelectionMethod: input.frameSelectionMethod,
      frameCount: input.frameCount,
      seed: input.seed,
    });
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['jobs'] }),
      queryClient.invalidateQueries({ queryKey: ['tasks'] }),
    ]);
  };

  const handleImportFile = async (file: File, job: BackendJob) => {
    setFeedback(null);
    try {
      await importJobAnnotationsApi(job.id, file, 'merge');
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['jobs'] }),
        queryClient.invalidateQueries({ queryKey: ['tasks'] }),
      ]);
      setFeedback({
        tone: 'info',
        text: `Imported "${file.name}" into Job #${job.seq} (${job.task.name}).`,
      });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: getApiErrorMessage(err, `Failed to import "${file.name}".`),
      });
    }
  };

  const handleExportAnnotations = async (job: BackendJob) => {
    setFeedback(null);
    try {
      await exportJobAnnotationsApi(job.id, job.seq, false);
      setFeedback({
        tone: 'info',
        text: `Exported annotations for Job #${job.seq} (${job.task.name}).`,
      });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: getApiErrorMessage(err, 'Failed to export job annotations.'),
      });
    }
  };

  const confirmDeleteJob = async () => {
    if (!pendingDeleteJob || isDeleting) return;
    setFeedback(null);
    setIsDeleting(true);
    try {
      await deleteJobApi(pendingDeleteJob.id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['jobs'] }),
        queryClient.invalidateQueries({ queryKey: ['tasks'] }),
      ]);
      setFeedback({
        tone: 'info',
        text: `Deleted Job #${pendingDeleteJob.seq} (${pendingDeleteJob.task.name}).`,
      });
      setPendingDeleteJob(null);
    } catch (err) {
      const message =
        axios.isAxiosError(err) && err.response?.status === 405
          ? 'Backend chưa hỗ trợ xóa Job (DELETE /api/v1/jobs/{id}/).'
          : getApiErrorMessage(err, `Failed to delete Job #${pendingDeleteJob.seq}.`);
      setFeedback({ tone: 'error', text: message });
      setPendingDeleteJob(null);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <section className="jobs-page" aria-label="Jobs Management">
      <div className="jobs-toolbar">
        <div className="jobs-toolbar__summary">
          {taskId ? (
            <>
              <Link to="/tasks" className="jobs-toolbar__back">
                ← Tasks
              </Link>
              <span className="jobs-toolbar__title">
                {currentTask?.name ?? `Task`} ({jobs.length}{' '}
                {jobs.length === 1 ? 'job' : 'jobs'})
              </span>
            </>
          ) : (
            <span className="jobs-toolbar__title">
              All Jobs ({jobs.length} {jobs.length === 1 ? 'job' : 'jobs'})
            </span>
          )}
        </div>
        {canManage ? (
          <button
            type="button"
            className="jobs-primary-btn"
            onClick={() => setIsCreateOpen(true)}
          >
            + Create Job
          </button>
        ) : null}
      </div>

      {feedback ? (
        <p
          className="jobs-feedback"
          role={feedback.tone === 'error' ? 'alert' : 'status'}
          style={
            feedback.tone === 'error'
              ? {
                  backgroundColor: '#fef2f2',
                  borderColor: '#fca5a5',
                  color: '#dc2626',
                }
              : undefined
          }
        >
          {feedback.text}
        </p>
      ) : null}

      <input
        ref={importInputRef}
        type="file"
        accept=".json"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          const targetJob = importTargetJobRef.current;
          if (file && targetJob) {
            void handleImportFile(file, targetJob);
          }
          event.target.value = '';
        }}
      />

      <div className="jobs-list">
        {isJobsLoading ? (
          <p className="jobs-feedback">Loading jobs...</p>
        ) : jobsError ? (
          <p
            className="jobs-feedback"
            role="alert"
            style={{
              backgroundColor: '#fef2f2',
              borderColor: '#fca5a5',
              color: '#dc2626',
            }}
          >
            {getApiErrorMessage(jobsError, 'Failed to load jobs.')}
          </p>
        ) : jobs.length === 0 ? (
          <p className="jobs-feedback">
            No jobs yet. Upload images into a task and click &quot;+ Create Job&quot; to assign a
            batch.
          </p>
        ) : (
          jobs.map((job) => {
            const editorMode = getStoredTaskMode(job.task.id, job.task.name);
            const stage = stageOverrides[job.id] ?? getStoredJobStage(job.id);
            const defaultAssignee = job.created_by?.name || job.created_by?.email || '';
            const assignee =
              job.id in assigneeOverrides
                ? assigneeOverrides[job.id]
                : getStoredJobAssignee(job.id, defaultAssignee);
            const ordinalQuery =
              job.resume_ordinal !== null && job.resume_ordinal > 0
                ? `&ordinal=${job.resume_ordinal}`
                : '';
            const editorPath = `/tasks/${job.task.id}/jobs/${job.id}?mode=${editorMode}${ordinalQuery}`;
            const stageMenuKey = `stage:${job.id}`;
            const stateMenuKey = `state:${job.id}`;

            return (
              <article key={job.id} className="job-card">
                <div className="job-card__info">
                  <p className="job-card__code">
                    <Link to={editorPath} className="job-card__code-link">
                      Job #{job.seq}
                    </Link>
                    <span className="job-card__meta-badge">{editorMode.toUpperCase()}</span>
                    <span className="job-card__meta-count">{job.image_count} images</span>
                  </p>
                  <p className="job-card__breadcrumb">Tasks / {job.task.name}</p>
                  <div className="job-card__timestamps">
                    <span>
                      Created: <span className="job-card__time-val">{formatJobTimestamp(job.created_at)}</span>
                    </span>
                    <span>
                      Updated: <span className="job-card__time-val">{formatJobTimestamp(job.updated_at)}</span>
                    </span>
                  </div>

                  <div className="job-card__actions">
                    <Link to={editorPath} className="job-btn job-btn--open">
                      Open
                    </Link>
                    <button
                      type="button"
                      className="job-btn job-btn--gray"
                      onClick={() => {
                        importTargetJobRef.current = job;
                        importInputRef.current?.click();
                      }}
                    >
                      Import annotations
                    </button>
                    <button
                      type="button"
                      className="job-btn job-btn--gray"
                      onClick={() => void handleExportAnnotations(job)}
                    >
                      Export annotations
                    </button>
                    <button
                      type="button"
                      className="job-btn job-btn--dark"
                      onClick={() =>
                        setFeedback({
                          tone: 'info',
                          text: `Auto-Label is not enabled on backend yet (Job #${job.seq}).`,
                        })
                      }
                    >
                      Auto-Label
                    </button>
                    {canManage ? (
                      <button
                        type="button"
                        className="job-delete-icon-btn"
                        aria-label={`Delete Job #${job.seq}`}
                        title={`Delete Job #${job.seq}`}
                        onClick={() => setPendingDeleteJob(job)}
                      >
                        <Trash2 size={20} strokeWidth={1.8} aria-hidden="true" />
                      </button>
                    ) : null}
                  </div>
                </div>

                <div className="job-card__controls">
                  {/* Assignee */}
                  <div className="job-control-field">
                    <label htmlFor={`job-assignee-${job.id}`} className="job-control-label">
                      Assignee:
                    </label>
                    {activeOrg ? (
                      <select
                        id={`job-assignee-${job.id}`}
                        className="job-assignee-input"
                        disabled={!canManage}
                        value={assignee}
                        onChange={(event) =>
                          handleAssigneeChange(job.id, event.target.value, stage)
                        }
                      >
                        <option value="">Select a worker</option>
                        {orgWorkers.map((member) => (
                          <option key={member.id} value={member.email}>
                            {member.name}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        id={`job-assignee-${job.id}`}
                        type="text"
                        className="job-assignee-input"
                        placeholder="Select a user"
                        value={assignee}
                        onChange={(event) =>
                          handleAssigneeChange(job.id, event.target.value, stage)
                        }
                      />
                    )}
                  </div>

                  {/* Stage */}
                  <div className="job-control-field" data-job-dropdown="true">
                    <span className="job-control-label">Stage:</span>
                    <div className="stage-select stage-select--compact">
                      <button
                        type="button"
                        aria-haspopup="listbox"
                        aria-expanded={openMenuKey === stageMenuKey}
                        className={`stage-select__trigger${
                          openMenuKey === stageMenuKey ? ' stage-select__trigger--open' : ''
                        }`}
                        onClick={() =>
                          setOpenMenuKey((curr) => (curr === stageMenuKey ? null : stageMenuKey))
                        }
                      >
                        <span className="stage-select__value">
                          <StageIcon stage={stage} />
                          <span>{stage}</span>
                        </span>
                        <ChevronDown size={14} className="stage-select__caret" aria-hidden="true" />
                      </button>

                      {openMenuKey === stageMenuKey ? (
                        <ul className="stage-select__menu" role="listbox" aria-label={`Job #${job.seq} stage`}>
                          {STAGE_OPTIONS.map((opt) => (
                            <li key={opt.value} role="option" aria-selected={stage === opt.value}>
                              <button
                                type="button"
                                className={`stage-select__option${
                                  stage === opt.value ? ' stage-select__option--selected' : ''
                                }`}
                                onClick={() => handleStageChange(job.id, opt.value)}
                              >
                                <StageIcon stage={opt.value} />
                                <span>{opt.label}</span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  </div>

                  {/* State */}
                  <div className="job-control-field" data-job-dropdown="true">
                    <span className="job-control-label">State:</span>
                    <div className="stage-select stage-select--compact">
                      <button
                        type="button"
                        aria-haspopup="listbox"
                        aria-expanded={openMenuKey === stateMenuKey}
                        disabled={!job.can_edit}
                        className={`stage-select__trigger job-state-trigger--${job.status}${
                          openMenuKey === stateMenuKey ? ' stage-select__trigger--open' : ''
                        }`}
                        onClick={() =>
                          setOpenMenuKey((curr) => (curr === stateMenuKey ? null : stateMenuKey))
                        }
                      >
                        <span className="stage-select__value">
                          <StateIcon state={job.status} />
                          <span>{stateLabel(job.status)}</span>
                        </span>
                        <ChevronDown size={14} className="stage-select__caret" aria-hidden="true" />
                      </button>

                      {openMenuKey === stateMenuKey ? (
                        <ul className="stage-select__menu" role="listbox" aria-label={`Job #${job.seq} state`}>
                          {STATE_OPTIONS.map((opt) => (
                            <li key={opt.value} role="option" aria-selected={job.status === opt.value}>
                              <button
                                type="button"
                                className={`stage-select__option job-state-option--${opt.value}${
                                  job.status === opt.value ? ' stage-select__option--selected' : ''
                                }`}
                                onClick={() => void handleStatusChange(job, opt.value)}
                              >
                                <StateIcon state={opt.value} />
                                <span>{opt.label}</span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  </div>
                </div>
              </article>
            );
          })
        )}
      </div>

      {isCreateOpen && (
        <CreateJobModal
          open={isCreateOpen}
          nextJobNumber={nextJobNumber}
          tasks={tasks}
          defaultTaskId={taskId}
          onClose={() => setIsCreateOpen(false)}
          onCreate={handleCreateJob}
        />
      )}

      {pendingDeleteJob && (
        <div
          className="job-modal-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget && !isDeleting) {
              setPendingDeleteJob(null);
            }
          }}
        >
          <div
            className="delete-confirm-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-job-title"
          >
            <h2 id="delete-job-title" className="delete-confirm-card__title">
              Delete Job #{pendingDeleteJob.seq}?
            </h2>
            <p className="delete-confirm-card__desc">
              Bạn có chắc chắn muốn xóa Job #{pendingDeleteJob.seq} ({pendingDeleteJob.task.name})?
              Hành động này không thể hoàn tác.
            </p>
            <div className="delete-confirm-card__actions">
              <button
                type="button"
                className="delete-confirm-card__cancel"
                disabled={isDeleting}
                onClick={() => setPendingDeleteJob(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="delete-confirm-card__confirm"
                disabled={isDeleting}
                onClick={() => void confirmDeleteJob()}
              >
                {isDeleting ? 'Deleting...' : 'Delete Job'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
