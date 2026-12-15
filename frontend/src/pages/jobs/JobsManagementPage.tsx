import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { autoLabelJobApi } from '../../api/ai';
import {
  createJobApi,
  exportJobAnnotationsApi,
  getStoredJobStage,
  importJobAnnotationsApi,
  listJobsApi,
  setStoredJobStage,
  updateJobApi,
  type BackendJob,
  type BackendJobStage,
  type BackendJobStatus,
} from '../../api/jobs';
import { getStoredTaskMode, listTasksApi } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { CreateJobModal } from './CreateJobModal';
import './Jobs.css';

const STAGE_LABELS: Record<BackendJobStage, string> = {
  annotation: 'annotation',
  validation: 'validation',
  acceptance: 'acceptance',
};

const BACKEND_JOB_STATUS_OPTIONS: ReadonlyArray<{
  value: BackendJobStatus;
  label: string;
}> = [
  { value: 'in_progress', label: 'In Progress' },
  { value: 'completed', label: 'Completed' },
];

function statusClassName(status: BackendJobStatus, selected: BackendJobStatus): string {
  const tone =
    status === 'in_progress'
      ? 'job-status-option--in-progress'
      : 'job-status-option--completed';
  return `job-status-option ${tone}${status === selected ? ' job-status-option--selected' : ''}`;
}

export function JobsManagementPage() {
  const { taskId } = useParams();
  const queryClient = useQueryClient();
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);
  const [autoLabelJobId, setAutoLabelJobId] = useState<string | null>(null);
  const importInputRef = useRef<HTMLInputElement | null>(null);
  const importTargetJobRef = useRef<BackendJob | null>(null);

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
    if (job.status === nextStatus) return;
    setFeedback(null);
    try {
      await updateJobApi(job.id, { status: nextStatus });
      await queryClient.invalidateQueries({ queryKey: ['jobs'] });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to update job status.') });
    }
  };

  const handleCreateJob = async (input: {
    task_id: string;
    quantity: number;
    stage: BackendJobStage;
  }) => {
    const created = await createJobApi({
      task_id: input.task_id,
      quantity: input.quantity,
    });
    setStoredJobStage(created.id, input.stage);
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

  const handleAutoLabel = async (job: BackendJob) => {
    if (autoLabelJobId) return;
    setFeedback({
      tone: 'info',
      text: `Auto-Label (EasyOCR) running on Job #${job.seq}…`,
    });
    setAutoLabelJobId(job.id);
    try {
      const result = await autoLabelJobApi(job.id, job.image_count, (done, total) => {
        setFeedback({
          tone: 'info',
          text: `Auto-Label Job #${job.seq}: ${done}/${total} images…`,
        });
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['jobs'] }),
        queryClient.invalidateQueries({ queryKey: ['tasks'] }),
      ]);
      if (result.errors.length > 0 && result.boxesAdded === 0) {
        setFeedback({
          tone: 'error',
          text: `Auto-Label failed for Job #${job.seq}. ${result.errors[0] ?? ''} (Is AI service on :8100 running?)`,
        });
      } else if (result.errors.length > 0) {
        setFeedback({
          tone: 'info',
          text: `Auto-Label Job #${job.seq}: added ${result.boxesAdded} boxes; ${result.errors.length} image(s) failed.`,
        });
      } else {
        setFeedback({
          tone: 'info',
          text: `Auto-Label done for Job #${job.seq}: ${result.boxesAdded} OCR boxes on ${result.imagesProcessed} images.`,
        });
      }
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: getApiErrorMessage(
          err,
          `Auto-Label failed for Job #${job.seq}. Start ai-service on port 8100.`,
        ),
      });
    } finally {
      setAutoLabelJobId(null);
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
        <button
          type="button"
          className="jobs-primary-btn"
          onClick={() => setIsCreateOpen(true)}
        >
          + Create Job
        </button>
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
            const stage = getStoredJobStage(job.id);
            const ordinalQuery =
              job.resume_ordinal !== null && job.resume_ordinal > 0
                ? `&ordinal=${job.resume_ordinal}`
                : '';
            const editorPath = `/tasks/${job.task.id}/jobs/${job.id}?mode=${editorMode}${ordinalQuery}`;
            return (
              <article key={job.id} className="job-card">
                <div className="job-card__info">
                  <p className="job-card__code">
                    Job #{job.seq} · {editorMode.toUpperCase()} · {STAGE_LABELS[stage]} ·{' '}
                    {job.image_count} images
                    {job.created_by ? ` · Owner: ${job.created_by.name}` : ''}
                  </p>
                  <p className="job-card__breadcrumb">Tasks / {job.task.name}</p>
                  <h2 className="job-card__title">
                    <Link to={editorPath} className="job-card__title-link">
                      {job.task.name} — Job #{job.seq}
                    </Link>
                  </h2>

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
                      disabled={autoLabelJobId !== null}
                      onClick={() => void handleAutoLabel(job)}
                    >
                      {autoLabelJobId === job.id ? 'Auto-Label…' : 'Auto-Label'}
                    </button>
                  </div>
                </div>

                <div className="job-status-group">
                  <span className="job-status-label">Status:</span>
                  <div
                    className="job-status-box"
                    role="radiogroup"
                    aria-label={`Job #${job.seq} status`}
                  >
                    {BACKEND_JOB_STATUS_OPTIONS.map((option, index) => (
                      <button
                        key={option.value}
                        type="button"
                        role="radio"
                        aria-checked={job.status === option.value}
                        disabled={!job.can_edit}
                        className={statusClassName(option.value, job.status)}
                        onClick={() => void handleStatusChange(job, option.value)}
                      >
                        <span>{option.label}</span>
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
    </section>
  );
}
