import { useQuery, useQueryClient } from '@tanstack/react-query';
import { BarChart3, Search, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { createJobApi } from '../../api/jobs';
import {
  autoLabelTaskApi,
  createTaskApi,
  deleteTaskApi,
  exportTaskZipApi,
  getStoredTaskMode,
  getTaskApi,
  importTaskDatasetApi,
  listTasksApi,
  uploadTaskImagesApi,
  type BackendTask,
} from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { AutoAnnotateModal } from './AutoAnnotateModal';
import { useOrg } from '../../lib/org-context';
import { canManageTasksAndJobs } from '../../lib/org-store';
import { CreateTaskModal, type NewTaskInput } from './CreateTaskModal';
import './TasksPage.css';

function formatRelativeTime(isoDate: string): string {
  const parsed = Date.parse(isoDate);
  if (Number.isNaN(parsed)) return isoDate;
  const diffMin = Math.max(0, Math.floor((Date.now() - parsed) / 60_000));
  if (diffMin < 1) return 'Updated just now';
  if (diffMin < 60) return `Updated ${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `Updated ${diffHr}h ago`;
  return `Updated ${Math.floor(diffHr / 24)}d ago`;
}

export function TasksPage() {
  const queryClient = useQueryClient();
  const { activeOrg, activeRole } = useOrg();
  const canManage = canManageTasksAndJobs(activeRole);
  const [query, setQuery] = useState('');
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [autoLabelingTaskId, setAutoLabelingTaskId] = useState<string | null>(null);
  const [exportingTaskId, setExportingTaskId] = useState<string | null>(null);
  const [autoAnnotateTask, setAutoAnnotateTask] = useState<BackendTask | null>(null);
  const [deleteTargetTask, setDeleteTargetTask] = useState<BackendTask | null>(null);
  const [isDeletingTask, setIsDeletingTask] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);

  const { data: tasks = [], isLoading, error } = useQuery({
    queryKey: ['tasks', query.trim(), activeOrg?.id ?? 'personal'],
    queryFn: () => listTasksApi(query, activeOrg?.id),
  });

  const handleCreateTask = async (input: NewTaskInput) => {
    setFeedback(null);
    const created = await createTaskApi({
      name: input.name,
      description: input.description,
      annotation_color: input.labelColor,
      organization_id: activeOrg?.id ?? null,
      segment_size:
        input.segmentSize && input.segmentSize >= 1
          ? Math.min(input.segmentSize, 100)
          : undefined,
    });

    try {
      const files = input.files;
      if (files.length === 1 && files[0].name.toLowerCase().endsWith('.zip')) {
        await importTaskDatasetApi(created.id, files[0]);
      } else if (files.length > 0) {
        const imageFiles = files.filter((file) => /\.(jpe?g|png)$/i.test(file.name));
        if (imageFiles.length === 0) {
          throw new Error('Please upload JPG/PNG images or a single .zip dataset archive.');
        }
        await uploadTaskImagesApi(created.id, imageFiles);
      }

      const refreshed = await getTaskApi(created.id);
      // shortcut: split jobs via sequential POST /jobs calls (max 100/job); replace with backend segment_size when BE supports it
      let remaining = refreshed.unassigned_count;
      const chunkSize =
        input.segmentSize && input.segmentSize >= 1
          ? Math.min(input.segmentSize, 100)
          : 100;
      while (remaining > 0) {
        const quantity = Math.min(remaining, chunkSize);
        await createJobApi({
          task_id: created.id,
          quantity,
        });
        remaining -= quantity;
      }
    } catch (uploadError) {
      await queryClient.invalidateQueries({ queryKey: ['tasks'] });
      throw uploadError;
    }

    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['tasks'] }),
      queryClient.invalidateQueries({ queryKey: ['jobs'] }),
    ]);
  };

  const handleConfirmDeleteTask = async () => {
    if (!deleteTargetTask || isDeletingTask) return;
    const target = deleteTargetTask;
    setIsDeletingTask(true);
    setFeedback(null);
    try {
      await deleteTaskApi(target.id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['tasks'] }),
        queryClient.invalidateQueries({ queryKey: ['jobs'] }),
      ]);
      setDeleteTargetTask(null);
      setFeedback({ tone: 'info', text: `Deleted task "${target.name}".` });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to delete task.') });
    } finally {
      setIsDeletingTask(false);
    }
  };

  const handleExportZip = async (task: BackendTask) => {
    setFeedback(null);
    setExportingTaskId(task.id);
    try {
      await exportTaskZipApi(task.id, task.name, true);
      setFeedback({ tone: 'info', text: `Exported ZIP for "${task.name}".` });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to export task ZIP.') });
    } finally {
      setExportingTaskId(null);
    }
  };

  const handleAutoLabel = async (task: BackendTask) => {
    if (!activeOrg) {
      setFeedback({
        tone: 'error',
        text: 'AI Label requires an organization task.',
      });
      return;
    }
    setFeedback(null);
    setAutoLabelingTaskId(task.id);
    try {
      const res = await autoLabelTaskApi(task.id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['tasks'] }),
        queryClient.invalidateQueries({ queryKey: ['jobs'] }),
      ]);
      setFeedback({
        tone: 'info',
        text:
          res.status === 'finished'
            ? `AI Label finished for "${task.name}" (${res.job_count} ${res.job_count === 1 ? 'job' : 'jobs'}).`
            : `Queued AI Label for "${task.name}" (${res.pending} pending ${res.pending === 1 ? 'image' : 'images'}).`,
      });
    } catch (err) {
      setFeedback({
        tone: 'error',
        text: getApiErrorMessage(err, `Failed to run Auto-Label for "${task.name}".`),
      });
    } finally {
      setAutoLabelingTaskId(null);
    }
  };

  return (
    <section className="tasks-page" aria-label="Tasks Dashboard">
      <div className="tasks-page__toolbar">
        <label className="tasks-page__search">
          <Search size={16} className="tasks-page__search-icon" aria-hidden="true" />
          <input
            type="search"
            placeholder="Search datasets by name..."
            value={query}
            className="tasks-page__search-input"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>

        {canManage ? (
          <button
            type="button"
            className="tasks-page__create-btn"
            onClick={() => setIsCreateOpen(true)}
          >
            + Create Task
          </button>
        ) : null}
      </div>

      {feedback ? (
        <div
          role={feedback.tone === 'error' ? 'alert' : 'status'}
          className="tasks-page__empty"
          style={{
            padding: '12px 16px',
            textAlign: 'left',
            color: feedback.tone === 'error' ? '#dc2626' : '#047857',
            border: `1px solid ${feedback.tone === 'error' ? '#fca5a5' : '#86efac'}`,
            backgroundColor: feedback.tone === 'error' ? '#fef2f2' : '#ecfdf5',
          }}
        >
          {feedback.text}
        </div>
      ) : null}

      <div className="tasks-page__list">
        {isLoading ? (
          <div className="tasks-page__empty">Loading tasks...</div>
        ) : error ? (
          <div className="tasks-page__empty" role="alert">
            {getApiErrorMessage(error, 'Failed to load tasks from server.')}
          </div>
        ) : tasks.length === 0 ? (
          <div className="tasks-page__empty">
            No datasets yet. Click &quot;+ Create Task&quot; to upload images or a ZIP archive.
          </div>
        ) : (
          tasks.map((task) => {
            const taskMode = getStoredTaskMode(task.id, task.name);
            return (
              <article key={task.id} className="task-card">
                <div className="task-card__info">
                  <h2 className="task-card__title">
                    {task.name}{' '}
                    <span
                      style={{
                        fontSize: '12px',
                        fontWeight: 600,
                        padding: '2px 8px',
                        borderRadius: '999px',
                        backgroundColor: taskMode === 'face' ? '#dbeafe' : '#fef3c7',
                        color: taskMode === 'face' ? '#1d4ed8' : '#b45309',
                        marginLeft: '8px',
                        verticalAlign: 'middle',
                      }}
                    >
                      {taskMode.toUpperCase()}
                    </span>
                  </h2>
                  <p className="task-card__desc">
                    {task.description || 'No description provided.'}
                  </p>
                  <div className="task-card__stats">
                    {task.job_count} {task.job_count === 1 ? 'job' : 'jobs'} · {task.image_count}{' '}
                    images · {task.annotation_count} annotations
                    {task.unassigned_count > 0 ? ` · ${task.unassigned_count} unassigned` : ''}
                  </div>
                  <div className="task-card__updated">{formatRelativeTime(task.updated_at)}</div>
                </div>

                <div className="task-card__actions">
                  {task.can_manage && canManage ? (
                    <button
                      type="button"
                      aria-label={`Delete ${task.name}`}
                      className="task-card__delete-btn"
                      onClick={() => setDeleteTargetTask(task)}
                    >
                      <Trash2 size={20} strokeWidth={1.8} aria-hidden="true" />
                    </button>
                  ) : null}
                  <Link
                    to={`/tasks/${task.id}/dashboard`}
                    className="task-card__btn task-card__btn--dashboard"
                  >
                    <BarChart3 size={15} aria-hidden="true" />
                    Dashboard
                  </Link>
                  <Link
                    to={`/tasks/${task.id}/jobs`}
                    className="task-card__btn task-card__btn--open"
                  >
                    Open Jobs
                  </Link>
                  <button
                    type="button"
                    className="task-card__btn task-card__btn--export"
                    disabled={exportingTaskId === task.id}
                    onClick={() => void handleExportZip(task)}
                  >
                    {exportingTaskId === task.id ? 'Exporting...' : 'Export ZIP'}
                  </button>
                  {task.can_manage && canManage ? (
                    <button
                      type="button"
                      className="task-card__btn task-card__btn--dashboard"
                      onClick={() => setAutoAnnotateTask(task)}
                    >
                      Auto Annotate
                    </button>
                  ) : null}
                  {task.can_manage && canManage && activeOrg ? (
                    <button
                      type="button"
                      className="task-card__btn task-card__btn--dashboard"
                      disabled={autoLabelingTaskId === task.id}
                      onClick={() => void handleAutoLabel(task)}
                    >
                      {autoLabelingTaskId === task.id ? 'Auto-Labeling...' : 'Auto-Label'}
                    </button>
                  ) : null}
                </div>
              </article>
            );
          })
        )}
      </div>

      {isCreateOpen ? (
        <CreateTaskModal
          onClose={() => setIsCreateOpen(false)}
          onCreate={handleCreateTask}
        />
      ) : null}

      {autoAnnotateTask ? (
        <AutoAnnotateModal
          taskId={autoAnnotateTask.id}
          taskName={autoAnnotateTask.name}
          onClose={() => setAutoAnnotateTask(null)}
          onCompleted={() => {
            void queryClient.invalidateQueries({ queryKey: ['tasks'] });
          }}
        />
      ) : null}

      <ConfirmDialog
        open={Boolean(deleteTargetTask)}
        title="Delete Task"
        message={
          deleteTargetTask ? (
            <>
              Are you sure you want to delete{' '}
              <strong style={{ color: '#0f172a' }}>{deleteTargetTask.name}</strong> and all of its
              jobs and annotations?
            </>
          ) : null
        }
        isLoading={isDeletingTask}
        onCancel={() => setDeleteTargetTask(null)}
        onConfirm={() => void handleConfirmDeleteTask()}
      />
    </section>
  );
}
