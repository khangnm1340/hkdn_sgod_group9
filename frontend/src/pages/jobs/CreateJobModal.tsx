import { HelpCircle } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import type { FrameSelectionMethod, JobType } from '../../api/jobs';
import type { BackendTask } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import './Jobs.css';

interface CreateJobModalProps {
  open: boolean;
  nextJobNumber: number;
  tasks: BackendTask[];
  defaultTaskId?: string;
  onClose: () => void;
  onCreate: (input: {
    task_id: string;
    quantity: number;
    jobType: JobType;
    frameSelectionMethod: FrameSelectionMethod;
    frameCount: number;
    seed?: string;
  }) => Promise<void>;
}

export function CreateJobModal({
  open,
  tasks,
  defaultTaskId,
  onClose,
  onCreate,
}: CreateJobModalProps) {
  const initialTaskId = defaultTaskId ?? tasks[0]?.id ?? '';
  const initialTask = tasks.find((t) => t.id === initialTaskId);

  const [selectedTaskId, setSelectedTaskId] = useState(initialTaskId);
  const [jobType, setJobType] = useState<JobType>('ground_truth');
  const [frameSelectionMethod, setFrameSelectionMethod] =
    useState<FrameSelectionMethod>('random');
  const [quantity, setQuantity] = useState(() =>
    String(Math.min(5, Math.max(1, initialTask?.unassigned_count || 5))),
  );
  const [frameCount, setFrameCount] = useState(() =>
    String(Math.max(1, initialTask?.image_count || 1)),
  );
  const [seed, setSeed] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [createdSuccess, setCreatedSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resolvedTaskId = selectedTaskId || defaultTaskId || tasks[0]?.id || '';
  const selectedTask = tasks.find((t) => t.id === resolvedTaskId);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isSubmitting) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose, isSubmitting]);

  if (!open) return null;

  const handleTaskChange = (nextTaskId: string) => {
    setSelectedTaskId(nextTaskId);
    const nextTask = tasks.find((t) => t.id === nextTaskId);
    if (nextTask) {
      setFrameCount(String(Math.max(1, nextTask.image_count || 1)));
      if (nextTask.unassigned_count > 0) {
        setQuantity(String(Math.min(5, nextTask.unassigned_count)));
      }
    }
    setError(null);
    setCreatedSuccess(false);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    if (!resolvedTaskId) {
      setError('Please create or select a task first.');
      setCreatedSuccess(false);
      return;
    }

    const parsedQty = Number(quantity);
    if (!Number.isInteger(parsedQty) || parsedQty < 1 || parsedQty > 100) {
      setError('Quantity must be an integer between 1 and 100.');
      setCreatedSuccess(false);
      return;
    }

    const parsedFrameCount = Number(frameCount);
    if (!Number.isInteger(parsedFrameCount) || parsedFrameCount < 1) {
      setError('Frame count must be a positive integer.');
      setCreatedSuccess(false);
      return;
    }

    setError(null);
    setIsSubmitting(true);
    try {
      await onCreate({
        task_id: resolvedTaskId,
        quantity: parsedQty,
        jobType,
        frameSelectionMethod,
        frameCount: parsedFrameCount,
        seed: seed.trim() || undefined,
      });
      setCreatedSuccess(true);
      window.setTimeout(onClose, 700);
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to create job.'));
      setCreatedSuccess(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="job-modal-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) onClose();
      }}
    >
      <div
        className="add-job-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="add-job-title"
      >
        <h2 id="add-job-title" className="add-job-modal__heading">
          Add a new job
        </h2>

        <form className="add-job-card" onSubmit={(e) => void handleSubmit(e)} noValidate>
          {!defaultTaskId ? (
            <div className="add-job-field">
              <label htmlFor="job-select-task" className="add-job-label">
                <span className="add-job-required" aria-hidden="true">*</span> Task
              </label>
              <select
                id="job-select-task"
                className="add-job-control"
                value={resolvedTaskId}
                onChange={(event) => handleTaskChange(event.target.value)}
              >
                {tasks.map((task) => (
                  <option key={task.id} value={task.id}>
                    {task.name} ({task.unassigned_count} / {task.image_count} unassigned)
                  </option>
                ))}
              </select>
            </div>
          ) : selectedTask ? (
            <p className="add-job-task-info">
              Task: <strong>{selectedTask.name}</strong> · Unassigned images:{' '}
              <strong>{selectedTask.unassigned_count}</strong> / {selectedTask.image_count}
            </p>
          ) : null}

          <div className="add-job-field">
            <label htmlFor="job-type" className="add-job-label">
              <span className="add-job-required" aria-hidden="true">*</span> Job type
            </label>
            <select
              id="job-type"
              className="add-job-control"
              value={jobType}
              onChange={(event) => {
                setJobType(event.target.value as JobType);
                setError(null);
                setCreatedSuccess(false);
              }}
            >
              <option value="ground_truth">Ground truth</option>
            </select>
          </div>

          <div className="add-job-field">
            <label htmlFor="job-frame-method" className="add-job-label">
              <span className="add-job-required" aria-hidden="true">*</span> Frame selection method
            </label>
            <select
              id="job-frame-method"
              className="add-job-control"
              value={frameSelectionMethod}
              onChange={(event) => {
                setFrameSelectionMethod(event.target.value as FrameSelectionMethod);
                setError(null);
                setCreatedSuccess(false);
              }}
            >
              <option value="random">Random</option>
              <option value="random_per_job">Random per job</option>
              <option value="manual">Manual</option>
            </select>
          </div>

          <div className="add-job-row-3">
            <div className="add-job-field">
              <label htmlFor="job-quantity" className="add-job-label">
                <span className="add-job-required" aria-hidden="true">*</span> Quantity
                <span
                  className="add-job-help"
                  title="Number of unassigned images to include in this job (1–100)"
                >
                  <HelpCircle size={14} aria-hidden="true" />
                </span>
              </label>
              <input
                id="job-quantity"
                type="number"
                min={1}
                max={100}
                required
                className="add-job-control"
                value={quantity}
                onChange={(event) => {
                  setQuantity(event.target.value);
                  if (error) setError(null);
                  setCreatedSuccess(false);
                }}
              />
            </div>

            <div className="add-job-field">
              <label htmlFor="job-frame-count" className="add-job-label">
                <span className="add-job-required" aria-hidden="true">*</span> Frame count
                <span
                  className="add-job-help"
                  title="Number of frames selected from the task"
                >
                  <HelpCircle size={14} aria-hidden="true" />
                </span>
              </label>
              <input
                id="job-frame-count"
                type="number"
                min={1}
                required
                className="add-job-control"
                value={frameCount}
                onChange={(event) => {
                  setFrameCount(event.target.value);
                  if (error) setError(null);
                  setCreatedSuccess(false);
                }}
              />
            </div>

            <div className="add-job-field">
              <label htmlFor="job-seed" className="add-job-label">
                Seed
              </label>
              <input
                id="job-seed"
                type="text"
                className="add-job-control"
                value={seed}
                onChange={(event) => {
                  setSeed(event.target.value);
                  setCreatedSuccess(false);
                }}
              />
            </div>
          </div>

          <div className="add-job-footer">
            {error ? (
              <p className="create-job-modal__error" role="alert">
                {error}
              </p>
            ) : createdSuccess ? (
              <p className="create-job-modal__success" role="status">
                Created successfully
              </p>
            ) : (
              <span />
            )}

            <div className="add-job-actions">
              <button
                type="button"
                className="create-job-modal__cancel"
                disabled={isSubmitting}
                onClick={onClose}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="add-job-submit"
                disabled={isSubmitting}
              >
                {isSubmitting ? 'Submitting...' : 'Submit'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
