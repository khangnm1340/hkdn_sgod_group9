import { useEffect, useState, type FormEvent } from 'react';
import { useAuth } from '../../lib/auth-context';
import { JOB_STATUS_OPTIONS, type JobStatus } from './jobs-data';
import './Jobs.css';

interface CreateJobModalProps {
  open: boolean;
  nextJobNumber: number;
  onClose: () => void;
  onCreate: (input: {
    assignee: string;
    stage: string;
    status: JobStatus;
    quantity: number;
    createdAt: string;
    updatedAt: string;
  }) => void;
}

const CREATED_SAMPLE = '25/11/2026  9:47';
const UPDATED_SAMPLE = '26/11/2026  23:59';

function statusClassName(status: JobStatus, selected: JobStatus): string {
  const tone =
    status === 'In Progress'
      ? 'job-status-option--in-progress'
      : status === 'Rejected'
        ? 'job-status-option--rejected'
        : 'job-status-option--completed';
  return `job-status-option ${tone}${status === selected ? ' job-status-option--selected' : ''}`;
}

export function CreateJobModal({
  open,
  nextJobNumber,
  onClose,
  onCreate,
}: CreateJobModalProps) {
  const { user } = useAuth();
  const defaultAssignee = user?.first_name?.toLowerCase() || 'alex';

  const [assignee, setAssignee] = useState(defaultAssignee);
  const [stage, setStage] = useState('Worker');
  const [status, setStatus] = useState<JobStatus>('In Progress');
  const [quantity, setQuantity] = useState('20');
  const [createdSuccess, setCreatedSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const parsedQty = Number(quantity);
    if (!Number.isInteger(parsedQty) || parsedQty < 1) {
      setError('Quantity must be a positive integer.');
      setCreatedSuccess(false);
      return;
    }

    setError(null);
    onCreate({
      assignee,
      stage,
      status,
      quantity: parsedQty,
      createdAt: CREATED_SAMPLE,
      updatedAt: UPDATED_SAMPLE,
    });
    setCreatedSuccess(true);
  };

  return (
    <div
      className="job-modal-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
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

        <div className="create-job-modal__timestamps">
          <p>Created: &nbsp;{CREATED_SAMPLE}</p>
          <p>Updated: &nbsp;{UPDATED_SAMPLE}</p>
        </div>

        <form onSubmit={handleSubmit} noValidate>
          <div className="create-job-modal__grid">
            <div className="create-job-modal__field">
              <label htmlFor="job-select-user" className="create-job-modal__label">
                Select User:
              </label>
              <input
                id="job-select-user"
                type="text"
                className="create-job-modal__input"
                value={assignee}
                onChange={(event) => {
                  setAssignee(event.target.value);
                  setCreatedSuccess(false);
                }}
              />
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
                  setStage(event.target.value);
                  setCreatedSuccess(false);
                }}
              >
                <option value="Worker">Worker</option>
              </select>
            </div>

            <div className="job-status-group">
              <span className="job-status-label">Status:</span>
              <div className="job-status-box" role="radiogroup" aria-label="Job status">
                {JOB_STATUS_OPTIONS.map((option, index) => (
                  <button
                    key={option}
                    type="button"
                    role="radio"
                    aria-checked={status === option}
                    className={statusClassName(option, status)}
                    onClick={() => {
                      setStatus(option);
                      setCreatedSuccess(false);
                    }}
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

            <div className="create-job-modal__field">
              <label htmlFor="job-quantity" className="create-job-modal__label">
                Quantity:
              </label>
              <div className="create-job-modal__input-wrap">
                <input
                  id="job-quantity"
                  type="number"
                  min={1}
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
                onClick={onClose}
              >
                Cancel
              </button>
              <button type="submit" className="create-job-modal__submit">
                Submit
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
