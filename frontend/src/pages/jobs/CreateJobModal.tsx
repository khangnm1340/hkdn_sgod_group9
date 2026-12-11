import { CheckCircle2, ChevronDown, Eye, PencilLine } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { BackendJobStage } from '../../api/jobs';
import type { BackendTask } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { useAuth } from '../../lib/auth-context';
import './Jobs.css';

const STAGE_OPTIONS: ReadonlyArray<{
  value: BackendJobStage;
  label: string;
}> = [
  { value: 'annotation', label: 'annotation' },
  { value: 'validation', label: 'validation' },
  { value: 'acceptance', label: 'acceptance' },
];

function StageIcon({ stage }: { stage: BackendJobStage }) {
  if (stage === 'validation') return <Eye size={16} strokeWidth={1.8} aria-hidden="true" />;
  if (stage === 'acceptance') return <CheckCircle2 size={16} strokeWidth={1.8} aria-hidden="true" />;
  return <PencilLine size={16} strokeWidth={1.8} aria-hidden="true" />;
}

interface CreateJobModalProps {
  open: boolean;
  nextJobNumber: number;
  tasks: BackendTask[];
  defaultTaskId?: string;
  onClose: () => void;
  onCreate: (input: {
    task_id: string;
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
  const [stage, setStage] = useState<BackendJobStage>('annotation');
  const [stageMenuOpen, setStageMenuOpen] = useState(false);
  const stageMenuRef = useRef<HTMLDivElement | null>(null);
  const [quantity, setQuantity] = useState('10');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [createdSuccess, setCreatedSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resolvedTaskId = selectedTaskId || defaultTaskId || tasks[0]?.id || '';
  const selectedTask = tasks.find((t) => t.id === resolvedTaskId);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (stageMenuOpen) setStageMenuOpen(false);
        else onClose();
      }
    };
    const onPointerDown = (event: MouseEvent) => {
      if (stageMenuRef.current && !stageMenuRef.current.contains(event.target as Node)) {
        setStageMenuOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('mousedown', onPointerDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('mousedown', onPointerDown);
    };
  }, [open, onClose, stageMenuOpen]);

  if (!open) return null;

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

    setError(null);
    setIsSubmitting(true);
    try {
      await onCreate({
        task_id: resolvedTaskId,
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

  const ownerLabel = user
    ? `${[user.first_name, user.last_name].filter(Boolean).join(' ') || user.email} (${user.email})`
    : 'Task Owner';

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
                Owner:
              </label>
              <input
                id="job-select-user"
                type="text"
                readOnly
                className="create-job-modal__input"
                value={ownerLabel}
              />
            </div>

            <div className="create-job-modal__field">
              <label id="job-stage-label" className="create-job-modal__label">
                Stage:
              </label>
              <div className="stage-select" ref={stageMenuRef}>
                <button
                  type="button"
                  aria-labelledby="job-stage-label"
                  aria-haspopup="listbox"
                  aria-expanded={stageMenuOpen}
                  className={`stage-select__trigger${stageMenuOpen ? ' stage-select__trigger--open' : ''}`}
                  onClick={() => setStageMenuOpen((prev) => !prev)}
                >
                  <span className="stage-select__value">
                    <StageIcon stage={stage} />
                    <span>{stage}</span>
                  </span>
                  <ChevronDown size={15} className="stage-select__caret" aria-hidden="true" />
                </button>

                {stageMenuOpen ? (
                  <ul
                    className="stage-select__menu"
                    role="listbox"
                    aria-labelledby="job-stage-label"
                  >
                    {STAGE_OPTIONS.map((opt) => (
                      <li key={opt.value} role="option" aria-selected={stage === opt.value}>
                        <button
                          type="button"
                          className={`stage-select__option${
                            stage === opt.value ? ' stage-select__option--selected' : ''
                          }`}
                          onClick={() => {
                            setStage(opt.value);
                            setStageMenuOpen(false);
                            setError(null);
                            setCreatedSuccess(false);
                          }}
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
