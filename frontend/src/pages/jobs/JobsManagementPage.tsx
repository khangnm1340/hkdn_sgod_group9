import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  ChevronDown,
  Clock,
  Eye,
  PencilLine,
  XCircle,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  assignJobApi,
  exportJobAnnotationsApi,
  getStoredJobAssignee,
  getStoredJobStage,
  importJobAnnotationsApi,
  listJobsApi,
  setStoredJobAssignee,
  setStoredJobStage,
  transitionJobApi,
  updateJobApi,
  type BackendJob,
  type BackendJobStage,
  type BackendJobState,
  type BackendJobStatus,
  type BackendWorkflowAction,
} from '../../api/jobs';
import { getStoredTaskMode, listTasksApi } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { useAuth } from '../../lib/auth-context';
import { useOrg } from '../../lib/org-context';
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
  const { activeOrg } = useOrg();
  const orgMembers = activeOrg?.members ?? [];
  const orgManagers = orgMembers.filter((m) => m.role === 'owner' || m.role === 'supervisor');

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
            No jobs yet. Create a task with images to generate jobs.
          </p>
        ) : (
          jobs.map((job) => {
            const isOrgJob = Boolean(job.organization_id);
            const isAiJob = isOrgJob && job.mode === 'ai_label';
            const aiPending = job.ai_progress?.pending ?? 0;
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
            const assignableMembers =
              !isAiJob && stage === 'acceptance' ? orgManagers : orgMembers;
            const transitionAction: BackendWorkflowAction | null = isAiJob
              ? null
              : stage === 'annotation' && orgState === 'completed'
                ? 'to_validation'
                : stage === 'validation' && orgState === 'rejected'
                  ? 'return_to_annotation'
                  : stage === 'validation' && orgState === 'completed'
                    ? 'to_acceptance'
                    : null;
            const canRunTransition = isOrgJob && !isAiJob && job.can_manage && transitionAction !== null;
            const needsTransitionAssignee =
              canRunTransition && transitionAction !== 'return_to_annotation';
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
                    {isAiJob ? (
                      <span className="job-card__meta-badge">AI LABEL</span>
                    ) : null}
                    <span className="job-card__meta-count">{job.image_count} images</span>
                    {isAiJob && job.ai_progress ? (
                      <span className="job-card__meta-count">
                        AI: {job.ai_progress.correct} correct · {job.ai_progress.return} return ·{' '}
                        {job.ai_progress.pending} pending
                      </span>
                    ) : isOrgJob && job.qc_progress ? (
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
                    {isAiJob && isAssignee && orgState === 'new' && aiPending === 0 ? (
                      <button
                        type="button"
                        className="job-btn job-btn--gray"
                        disabled={isJobBusy}
                        onClick={() => void handleWorkflowAction(job, 'start')}
                      >
                        Start
                      </button>
                    ) : null}
                    {isAiJob &&
                    isAssignee &&
                    (orgState === 'new' || orgState === 'in_progress') ? (
                      <button
                        type="button"
                        className="job-btn job-btn--dark"
                        disabled={isJobBusy || aiPending > 0}
                        title={
                          aiPending > 0
                            ? 'Wait for AI Label to finish processing pending images'
                            : 'Mark AI Label job as completed'
                        }
                        onClick={() => void handleWorkflowAction(job, 'done')}
                      >
                        Done
                      </button>
                    ) : null}
                    {isOrgJob && !isAiJob && isAssignee && (stage === 'annotation' || stage === 'validation') && orgState === 'new' ? (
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
                    !isAiJob &&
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
                    {isOrgJob && !isAiJob && job.can_manage && stage === 'acceptance' && orgState !== 'completed' ? (
                      <button
                        type="button"
                        className="job-btn job-btn--dark"
                        disabled={isJobBusy}
                        onClick={() => void handleWorkflowAction(job, 'accept')}
                      >
                        Accept Job
                      </button>
                    ) : null}
                    {canRunTransition && transitionAction === 'return_to_annotation' ? (
                      <button
                        type="button"
                        className="job-btn job-btn--dark"
                        disabled={isJobBusy}
                        title="Return job to the previous annotator"
                        onClick={() => void handleWorkflowAction(job, 'return_to_annotation')}
                      >
                        Return to Annotation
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
                  {!isAiJob ? (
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
                  ) : null}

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
    </section>
  );
}
