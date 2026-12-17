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
  assignJobApi,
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
  transitionJobApi,
  updateJobApi,
  type BackendJob,
  type BackendJobStage,
  type BackendJobState,
  type BackendJobStatus,
  type BackendWorkflowAction,
  type FrameSelectionMethod,
  type JobType,
} from '../../api/jobs';
import { getStoredTaskMode, listTasksApi } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { useAuth } from '../../lib/auth-context';
import { useOrg } from '../../lib/org-context';
import { canManageTasksAndJobs } from '../../lib/org-store';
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

function StateIcon({ state }: { state: BackendJobStatus | BackendJobState }) {
  if (state === 'rejected') return <XCircle size={15} strokeWidth={1.8} aria-hidden="true" />;
  if (state === 'completed') {
    return <CheckCircle2 size={15} strokeWidth={1.8} aria-hidden="true" />;
  }
  return <Clock size={15} strokeWidth={1.8} aria-hidden="true" />;
}

function stateLabel(state: BackendJobStatus | BackendJobState): string {
  if (state === 'new') return 'new';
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
  const { user } = useAuth();
  const { activeOrg, activeRole } = useOrg();
  const canManage = canManageTasksAndJobs(activeRole);
  const orgMembers = activeOrg?.members ?? [];
  const orgManagers = orgMembers.filter((m) => m.role === 'owner' || m.role === 'supervisor');

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [pendingDeleteJob, setPendingDeleteJob] = useState<BackendJob | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [nextAssigneeByJob, setNextAssigneeByJob] = useState<Record<string, string>>({});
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
    queryKey: ['tasks', '', activeOrg?.id ?? 'personal'],
    queryFn: () => listTasksApi(undefined, activeOrg?.id),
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

  const handleOrgAssign = async (job: BackendJob, rawUserId: string) => {
    const userId = Number(rawUserId);
    if (!Number.isInteger(userId) || userId <= 0) return;
    setFeedback(null);
    setBusyJobId(job.id);
    try {
      await assignJobApi(job.id, userId);
      await queryClient.invalidateQueries({ queryKey: ['jobs'] });
      setFeedback({ tone: 'info', text: `Assigned Job #${job.seq}.` });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to assign job.') });
    } finally {
      setBusyJobId(null);
    }
  };

  const handleWorkflowAction = async (
    job: BackendJob,
    action: BackendWorkflowAction,
    assigneeId?: number,
  ) => {
    setFeedback(null);
    setBusyJobId(job.id);
    try {
      await transitionJobApi(
        job.id,
        assigneeId ? { action, assignee_id: assigneeId } : { action },
      );
      await queryClient.invalidateQueries({ queryKey: ['jobs'] });
      setFeedback({ tone: 'info', text: `Updated Job #${job.seq} (${action.replace(/_/g, ' ')}).` });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: getApiErrorMessage(err, `Failed to run ${action} on Job #${job.seq}.`),
      });
    } finally {
      setBusyJobId(null);
    }
  };

  const handleAssigneeChange = (jobId: string, value: string) => {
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
            const isOrgJob = Boolean(job.organization_id);
            const editorMode = getStoredTaskMode(job.task.id, job.task.name);
            const stage = isOrgJob
              ? (job.stage ?? 'annotation')
              : (stageOverrides[job.id] ?? getStoredJobStage(job.id));
            const orgState: BackendJobState = job.state ?? 'new';
            const isAssignee = isOrgJob && user !== null && job.assignee_id === user.id;
            const isJobBusy = busyJobId === job.id;
            const defaultAssignee = job.created_by?.name || job.created_by?.email || '';
            const assignee =
              job.id in assigneeOverrides
                ? assigneeOverrides[job.id]
                : getStoredJobAssignee(job.id, defaultAssignee);
            const assignableMembers = stage === 'acceptance' ? orgManagers : orgMembers;
            const needsTransitionAssignee =
              isOrgJob &&
              job.can_manage &&
              ((stage === 'annotation' && orgState === 'completed') ||
                (stage === 'validation' &&
                  (orgState === 'rejected' || orgState === 'completed')));
            const transitionAction: BackendWorkflowAction | null =
              stage === 'annotation' && orgState === 'completed'
                ? 'to_validation'
                : stage === 'validation' && orgState === 'rejected'
                  ? 'return_to_annotation'
                  : stage === 'validation' && orgState === 'completed'
                    ? 'to_acceptance'
                    : null;
            const transitionCandidates =
              transitionAction === 'to_acceptance' ? orgManagers : orgMembers;
            const selectedNextAssignee = nextAssigneeByJob[job.id] ?? '';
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
                    {isOrgJob && job.qc_progress ? (
                      <span className="job-card__meta-count">
                        QC: {job.qc_progress.accepted} ok · {job.qc_progress.rejected} rej ·{' '}
                        {job.qc_progress.pending + job.qc_progress.resubmitted} pending
                      </span>
                    ) : null}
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
                    {isOrgJob && isAssignee && (stage === 'annotation' || stage === 'validation') && orgState === 'new' ? (
                      <button
                        type="button"
                        className="job-btn job-btn--gray"
                        disabled={isJobBusy}
                        onClick={() => void handleWorkflowAction(job, 'start')}
                      >
                        Start
                      </button>
                    ) : null}
                    {isOrgJob &&
                    isAssignee &&
                    (stage === 'annotation' || stage === 'validation') &&
                    (orgState === 'new' || orgState === 'in_progress' || orgState === 'rejected') ? (
                      <button
                        type="button"
                        className="job-btn job-btn--dark"
                        disabled={isJobBusy}
                        onClick={() => void handleWorkflowAction(job, 'submit')}
                      >
                        Submit
                      </button>
                    ) : null}
                    {isOrgJob && job.can_manage && stage === 'acceptance' && orgState !== 'completed' ? (
                      <button
                        type="button"
                        className="job-btn job-btn--dark"
                        disabled={isJobBusy}
                        onClick={() => void handleWorkflowAction(job, 'accept')}
                      >
                        Accept Job
                      </button>
                    ) : null}
                    {needsTransitionAssignee && transitionAction ? (
                      <>
                        <select
                          aria-label={`Next assignee for Job #${job.seq}`}
                          className="job-assignee-input"
                          style={{ width: 'auto', minWidth: '150px' }}
                          disabled={isJobBusy}
                          value={selectedNextAssignee}
                          onChange={(event) =>
                            setNextAssigneeByJob((prev) => ({
                              ...prev,
                              [job.id]: event.target.value,
                            }))
                          }
                        >
                          <option value="">Choose assignee...</option>
                          {transitionCandidates.map((member) => (
                            <option key={member.id} value={member.userId}>
                              {member.email} ({member.role})
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="job-btn job-btn--dark"
                          disabled={isJobBusy || !selectedNextAssignee}
                          onClick={() =>
                            void handleWorkflowAction(
                              job,
                              transitionAction,
                              Number(selectedNextAssignee),
                            )
                          }
                        >
                          {transitionAction === 'to_validation'
                            ? 'To Validation'
                            : transitionAction === 'return_to_annotation'
                              ? 'Return to Annotation'
                              : 'To Acceptance'}
                        </button>
                      </>
                    ) : null}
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
                    {isOrgJob ? (
                      job.can_manage && assignableMembers.length > 0 ? (
                        <select
                          id={`job-assignee-${job.id}`}
                          className="job-assignee-input"
                          disabled={isJobBusy || orgState === 'completed'}
                          value={job.assignee_id ? String(job.assignee_id) : ''}
                          onChange={(event) => void handleOrgAssign(job, event.target.value)}
                        >
                          <option value="">Select a member</option>
                          {assignableMembers.map((member) => (
                            <option key={member.id} value={member.userId}>
                              {member.email} ({member.role})
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          id={`job-assignee-${job.id}`}
                          type="text"
                          className="job-assignee-input"
                          readOnly
                          value={job.assignee?.email || job.assignee?.name || 'Unassigned'}
                        />
                      )
                    ) : (
                      <input
                        id={`job-assignee-${job.id}`}
                        type="text"
                        className="job-assignee-input"
                        placeholder="Select a user"
                        value={assignee}
                        onChange={(event) => handleAssigneeChange(job.id, event.target.value)}
                      />
                    )}
                  </div>

                  {/* Stage */}
                  <div className="job-control-field" data-job-dropdown="true">
                    <span className="job-control-label">Stage:</span>
                    <div className="stage-select stage-select--compact">
                      <button
                        type="button"
                        aria-haspopup={isOrgJob ? undefined : 'listbox'}
                        aria-expanded={isOrgJob ? undefined : openMenuKey === stageMenuKey}
                        disabled={isOrgJob}
                        className={`stage-select__trigger${
                          !isOrgJob && openMenuKey === stageMenuKey
                            ? ' stage-select__trigger--open'
                            : ''
                        }`}
                        onClick={() => {
                          if (!isOrgJob) {
                            setOpenMenuKey((curr) => (curr === stageMenuKey ? null : stageMenuKey));
                          }
                        }}
                      >
                        <span className="stage-select__value">
                          <StageIcon stage={stage} />
                          <span>{stage}</span>
                        </span>
                        {!isOrgJob ? (
                          <ChevronDown size={14} className="stage-select__caret" aria-hidden="true" />
                        ) : null}
                      </button>

                      {!isOrgJob && openMenuKey === stageMenuKey ? (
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
                        aria-haspopup={isOrgJob ? undefined : 'listbox'}
                        aria-expanded={isOrgJob ? undefined : openMenuKey === stateMenuKey}
                        disabled={isOrgJob || !job.can_edit}
                        className={`stage-select__trigger job-state-trigger--${
                          isOrgJob ? (orgState === 'new' ? 'in_progress' : orgState) : job.status
                        }${
                          !isOrgJob && openMenuKey === stateMenuKey
                            ? ' stage-select__trigger--open'
                            : ''
                        }`}
                        onClick={() => {
                          if (!isOrgJob) {
                            setOpenMenuKey((curr) => (curr === stateMenuKey ? null : stateMenuKey));
                          }
                        }}
                      >
                        <span className="stage-select__value">
                          <StateIcon state={isOrgJob ? orgState : job.status} />
                          <span>{stateLabel(isOrgJob ? orgState : job.status)}</span>
                        </span>
                        {!isOrgJob ? (
                          <ChevronDown size={14} className="stage-select__caret" aria-hidden="true" />
                        ) : null}
                      </button>

                      {!isOrgJob && openMenuKey === stateMenuKey ? (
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
