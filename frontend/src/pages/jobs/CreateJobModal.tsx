import { useQuery } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { listUsersApi, type BackendJobStage } from '../../api/jobs';
import type { BackendTask } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { useAuth } from '../../lib/auth-context';
import './Jobs.css';

interface CreateJobModalProps {
  open: boolean;
  nextJobNumber: number;
  tasks: BackendTask[];
  defaultTaskId?: string;
  onClose: () => void;
  onCreate: (input: {
    dataset: string;
    assignee: number;
    quantity: number;
    stage: BackendJobStage;
  }) => Promise<void>;
}

export function CreateJobModal({
  open,
  nextJobNumber,
  tasks,
  defaultTaskId,
  onClose,
  onCreate,
}: CreateJobModalProps) {
  const { user } = useAuth();
  const initialTaskId = defaultTaskId ?? tasks[0]?.id ?? '';
  const [selectedTaskId, setSelectedTaskId] = useState(initialTaskId);
  const [assigneeId, setAssigneeId] = useState(String(user?.id ?? ''));
  const [stage, setStage] = useState<BackendJobStage>('worker');
  const [quantity, setQuantity] = useState('10');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [createdSuccess, setCreatedSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { data: users = [] } = useQuery({
    queryKey: ['users'],
    queryFn: () => listUsersApi(),
    enabled: open,
  });

  const resolvedTaskId = selectedTaskId || defaultTaskId || tasks[0]?.id || '';
  const selectedTask = tasks.find((t) => t.id === resolvedTaskId);
  const resolvedAssigneeId = assigneeId || String(user?.id ?? users[0]?.id ?? '');

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    if (!resolvedTaskId) {
      setError('Please create or select a task first.');
      setCreatedSuccess(false);
      return;
    }

    const parsedAssignee = Number(resolvedAssigneeId);
    if (!Number.isInteger(parsedAssignee) || parsedAssignee < 1) {
      setError('Please select a valid user.');
      setCreatedSuccess(false);
      return;
    }

    const parsedQty = Number(quantity);
    if (!Number.isInteger(parsedQty) || parsedQty < 1 || parsedQty > 100) {
      setError('Quantity must be an integer between 1 and 100.');
      setCreatedSuccess(false);
      return;
    }

    setError(null);
    setIsSubmitting(true);
    try {
      await onCreate({
        dataset: resolvedTaskId,
        assignee: parsedAssignee,
        quantity: parsedQty,
        stage,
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
        className="create-job-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-job-title"
      >
        <h2 id="create-job-title" className="create-job-modal__heading">
          Create New Job
        </h2>

        <p className="create-job-modal__sub">Job #{nextJobNumber}</p>

        {selectedTask ? (
          <div className="create-job-modal__timestamps">
            <p>Task: &nbsp;{selectedTask.name}</p>
            <p>
              Unassigned images available: &nbsp;<strong>{selectedTask.unassigned_count}</strong> /{' '}
              {selectedTask.image_count}
            </p>
          </div>
        ) : null}

        <form onSubmit={(e) => void handleSubmit(e)} noValidate>
          <div className="create-job-modal__grid">
            {!defaultTaskId ? (
              <div className="create-job-modal__field">
                <label htmlFor="job-select-task" className="create-job-modal__label">
                  Task:
                </label>
                <select
                  id="job-select-task"
                  className="create-job-modal__input"
                  value={resolvedTaskId}
                  onChange={(event) => {
                    setSelectedTaskId(event.target.value);
                    setError(null);
                    setCreatedSuccess(false);
                  }}
                >
                  {tasks.map((task) => (
                    <option key={task.id} value={task.id}>
                      {task.name} ({task.unassigned_count} free)
                    </option>
                  ))}
                </select>
              </div>
            ) : null}

            <div className="create-job-modal__field">
              <label htmlFor="job-select-user" className="create-job-modal__label">
                Select User:
              </label>
              <select
                id="job-select-user"
                className="create-job-modal__input"
                value={resolvedAssigneeId}
                onChange={(event) => {
                  setAssigneeId(event.target.value);
                  setError(null);
                  setCreatedSuccess(false);
                }}
              >
                {users.length > 0 ? (
                  users.map((u) => (
                    <option key={u.id} value={String(u.id)}>
                      {u.name} ({u.email})
                    </option>
                  ))
                ) : user ? (
                  <option value={String(user.id)}>
                    {user.first_name || user.email} ({user.email})
                  </option>
                ) : (
                  <option value="">Loading users...</option>
                )}
              </select>
            </div>

            <div className="create-job-modal__field">
              <label htmlFor="job-stage" className="create-job-modal__label">
                Stage:
              </label>
              <select
                id="job-stage"
                className="create-job-modal__input"
                value={stage}
                onChange={(event) => {
                  setStage(event.target.value as BackendJobStage);
                  setError(null);
                  setCreatedSuccess(false);
                }}
              >
                <option value="worker">Worker</option>
                <option value="supervisor">Supervisor</option>
                <option value="reviewer">Reviewer</option>
              </select>
            </div>

            <div className="create-job-modal__field">
              <label htmlFor="job-quantity" className="create-job-modal__label">
                Quantity:
              </label>
              <div className="create-job-modal__input-wrap">
                <input
                  id="job-quantity"
                  type="number"
                  min={1}
                  max={100}
                  required
                  className="create-job-modal__input create-job-modal__input--qty"
                  value={quantity}
                  onChange={(event) => {
                    setQuantity(event.target.value);
                    if (error) setError(null);
                    setCreatedSuccess(false);
                  }}
                />
                <span className="create-job-modal__required" aria-hidden="true">
                  *
                </span>
              </div>
            </div>
          </div>

          <div className="create-job-modal__footer">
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

            <div className="create-job-modal__buttons">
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
                className="create-job-modal__submit"
                disabled={isSubmitting}
              >
                {isSubmitting ? 'Creating...' : 'Submit'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
