import { useQuery, useQueryClient } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import {
  cancelLambdaRequestApi,
  createLambdaRequestApi,
  getLambdaRequestApi,
  listLambdaFunctionsApi,
  type LambdaRequest,
} from '../../api/ai';
import { getApiErrorMessage } from '../../lib/api-client';

interface AutoAnnotateModalProps {
  taskId: string;
  taskName: string;
  onClose: () => void;
  onCompleted?: () => void;
}

export function AutoAnnotateModal({
  taskId,
  taskName,
  onClose,
  onCompleted,
}: AutoAnnotateModalProps) {
  const queryClient = useQueryClient();
  const { data: models = [], isLoading } = useQuery({
    queryKey: ['lambda-functions'],
    queryFn: listLambdaFunctionsApi,
  });

  const [selectedModel, setSelectedModel] = useState('');
  const [activeRequest, setActiveRequest] = useState<LambdaRequest | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedModel && models.length > 0) {
      setSelectedModel(models[0].id);
    }
  }, [models, selectedModel]);

  useEffect(() => {
    if (!activeRequest) return;
    if (
      activeRequest.status === 'finished' ||
      activeRequest.status === 'failed' ||
      activeRequest.status === 'cancelled'
    ) {
      if (activeRequest.status === 'finished') {
        onCompleted?.();
      }
      return;
    }

    const timer = window.setInterval(async () => {
      try {
        const updated = await getLambdaRequestApi(activeRequest.id);
        setActiveRequest(updated);
        void queryClient.invalidateQueries({ queryKey: ['lambda-requests'] });
      } catch (err) {
        setError(getApiErrorMessage(err, 'Failed to poll auto-annotation status.'));
        window.clearInterval(timer);
      }
    }, 1500);

    return () => window.clearInterval(timer);
  }, [activeRequest, onCompleted, queryClient]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedModel) return;
    setSubmitting(true);
    setError(null);

    try {
      const req = await createLambdaRequestApi({
        function_id: selectedModel,
        task_id: taskId,
      });
      setActiveRequest(req);
      void queryClient.invalidateQueries({ queryKey: ['lambda-requests'] });
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to start auto-annotation.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async () => {
    if (!activeRequest) return;
    try {
      await cancelLambdaRequestApi(activeRequest.id);
      const updated = await getLambdaRequestApi(activeRequest.id);
      setActiveRequest(updated);
      void queryClient.invalidateQueries({ queryKey: ['lambda-requests'] });
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to cancel request.'));
    }
  };

  const isRunning =
    activeRequest !== null &&
    (activeRequest.status === 'queued' || activeRequest.status === 'started');

  return (
    <div className="task-modal-backdrop" onClick={onClose}>
      <div className="task-modal" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 className="task-modal__title" style={{ margin: 0 }}>
            Automatic Annotation: {taskName}
          </h2>
          <button type="button" className="task-card__delete-btn" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <form className="task-modal__form" onSubmit={(e) => void handleSubmit(e)}>
          <div className="task-modal__field">
            <label className="task-modal__label">
              Model <span className="task-modal__required">*</span>
            </label>
            <select
              className="task-modal__shape-select"
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
              disabled={isLoading || isRunning || models.length === 0}
              required
            >
              {models.length === 0 ? (
                <option value="">No Nuclio models</option>
              ) : (
                models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name || m.id} ({m.kind || m.type || 'ocr'})
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="task-card__stats">Task ID: {taskId}</div>

          {activeRequest ? (
            <div className="task-modal__file-summary">
              Status: <strong>{activeRequest.status.toUpperCase()}</strong> (
              {Math.round(activeRequest.progress * 100)}%) · {activeRequest.processed_images}/
              {activeRequest.total_images} images
              {activeRequest.error ? ` — ${activeRequest.error}` : ''}
            </div>
          ) : null}

          {error ? <p className="task-modal__error">{error}</p> : null}

          <div className="task-modal__footer">
            <div className="task-modal__footer-actions" style={{ marginLeft: 'auto' }}>
              <button type="button" className="task-modal__cancel-btn" onClick={onClose}>
                Close
              </button>
              {isRunning ? (
                <button
                  type="button"
                  className="task-modal__cancel-btn"
                  style={{ color: '#b91c1c', borderColor: '#fca5a5' }}
                  onClick={() => void handleCancel()}
                >
                  Cancel Job
                </button>
              ) : (
                <button
                  type="submit"
                  className="task-modal__submit-btn"
                  disabled={submitting || !selectedModel}
                >
                  {submitting ? 'Starting...' : 'Run Model'}
                </button>
              )}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
