import { useQuery, useQueryClient } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  runOcrPipeline,
  runPaddleDetTesseractOcr,
  runTesseractOcr,
  runYoloFaceOnnx,
} from '@onnx/pipelines';
import {
  cancelLambdaRequestApi,
  createLambdaRequestApi,
  getLambdaRequestApi,
  listLambdaFunctionsApi,
  type LambdaRequest,
} from '../../api/ai';
import {
  getJobImageByOrdinalApi,
  importJobAnnotationsApi,
  listJobsApi,
} from '../../api/jobs';
import { getApiErrorMessage } from '../../lib/api-client';

const BROWSER_AUTO_MODELS = [
  { id: 'browser:yolo-face', name: 'YOLOv8n-face (Browser WebGPU/WASM)' },
  { id: 'browser:ocr-pipeline', name: 'OCR Pipeline (ONNX: PaddleOCR)' },
  { id: 'browser:paddle-tesseract', name: 'OCR Hybrid (PaddleDet ONNX + Tesseract)' },
  { id: 'browser:ocr-wasm', name: 'OCR vie+eng (Browser WASM)' },
] as const;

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
  const cancelledRef = useRef(false);

  useEffect(() => {
    if (!selectedModel) {
      if (models.length > 0) {
        setSelectedModel(models[0].id);
      } else {
        setSelectedModel(BROWSER_AUTO_MODELS[0].id);
      }
    }
  }, [models, selectedModel]);

  useEffect(() => {
    if (!activeRequest || activeRequest.id.startsWith('browser:')) return;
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

    if (selectedModel.startsWith('browser:')) {
      cancelledRef.current = false;
      try {
        const jobs = await listJobsApi(taskId);
        const totalImages = jobs.reduce((sum, j) => sum + (j.image_count || 0), 0);
        let processed = 0;

        setActiveRequest({
          id: selectedModel,
          function: selectedModel,
          task: taskId,
          status: 'started',
          progress: 0,
          total_images: totalImages,
          processed_images: 0,
        });

        for (const job of jobs) {
          const count = job.image_count || 0;
          for (let ordinal = 0; ordinal < count; ordinal++) {
            if (cancelledRef.current) {
              setActiveRequest((prev) => (prev ? { ...prev, status: 'cancelled' } : null));
              return;
            }
            const imgData = await getJobImageByOrdinalApi(job.id, ordinal);
            const imgUrl = imgData.image_url;
            if (imgUrl) {
              let res;
              if (selectedModel === 'browser:yolo-face') {
                res = await runYoloFaceOnnx(imgUrl);
              } else if (selectedModel === 'browser:ocr-pipeline') {
                res = await runOcrPipeline(imgUrl);
              } else if (selectedModel === 'browser:paddle-tesseract') {
                res = await runPaddleDetTesseractOcr(imgUrl);
              } else {
                res = await runTesseractOcr(imgUrl);
              }

              if (res.annotations.length > 0) {
                const payload = {
                  images: [
                    {
                      file_name: imgData.file_name || res.image_file_name,
                      annotations: res.annotations.map((ann) => ({
                        label: ann.label,
                        type: 'rectangle',
                        points: ann.points,
                        transcription: ann.transcription || '',
                        confidence: ann.confidence,
                      })),
                    },
                  ],
                };
                const file = new File([JSON.stringify(payload)], 'auto-label.json', {
                  type: 'application/json',
                });
                await importJobAnnotationsApi(job.id, file, 'merge');
              }
            }

            processed++;
            setActiveRequest({
              id: selectedModel,
              function: selectedModel,
              task: taskId,
              status: 'started',
              progress: totalImages > 0 ? processed / totalImages : 1,
              total_images: totalImages,
              processed_images: processed,
            });
          }
        }

        setActiveRequest({
          id: selectedModel,
          function: selectedModel,
          task: taskId,
          status: 'finished',
          progress: 1,
          total_images: totalImages,
          processed_images: processed,
        });
        onCompleted?.();
      } catch (err) {
        const msg = getApiErrorMessage(err, 'Failed to run browser auto-annotation.');
        setError(msg);
        setActiveRequest((prev) => (prev ? { ...prev, status: 'failed', error: msg } : null));
      } finally {
        setSubmitting(false);
      }
      return;
    }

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
    if (activeRequest.id.startsWith('browser:')) {
      cancelledRef.current = true;
      return;
    }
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
              disabled={isLoading || isRunning}
              required
            >
              {models.length > 0 ? (
                <optgroup label="Server / Nuclio Models">
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name || m.id} ({m.kind || m.type || 'ocr'})
                    </option>
                  ))}
                </optgroup>
              ) : null}
              <optgroup label="Browser AI Models (ONNX / WASM)">
                {BROWSER_AUTO_MODELS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </optgroup>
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
