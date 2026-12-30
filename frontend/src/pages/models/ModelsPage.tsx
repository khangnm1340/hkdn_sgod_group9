import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Search, Trash2, Upload, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent } from 'react';
import {
  BROWSER_AI_MODELS,
  runBrowserAiModel,
  type BrowserAiModel,
  type OnnxPipelineResponse,
} from '@onnx/pipelines';
import {
  createNativeFunctionApi,
  deleteNativeFunctionApi,
  getLambdaFunctionApi,
  getNativeFunctionApi,
  getNativeFunctionPreviewUrl,
  invokeLambdaFunctionApi,
  invokeNativeFunctionApi,
  listLambdaFunctionsApi,
  listNativeFunctionsApi,
  type LambdaFunction,
  type LambdaInvokeResponse,
  type NativeFunction,
} from '../../api/ai';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { getApiErrorMessage } from '../../lib/api-client';
import '../tasks/TasksPage.css';

type DetailTarget =
  | { source: 'lambda'; id: string }
  | { source: 'native'; id: string };

export function ModelsPage() {
  const queryClient = useQueryClient();
  const [searchQuery, setSearchQuery] = useState('');
  const [sourceFilter, setSourceFilter] = useState<'all' | 'nuclio' | 'onnx' | 'native'>('all');
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [detailTarget, setDetailTarget] = useState<DetailTarget | null>(null);
  const [browserTestModel, setBrowserTestModel] = useState<BrowserAiModel | null>(null);
  const [browserTestFile, setBrowserTestFile] = useState<File | null>(null);
  const [browserTestResult, setBrowserTestResult] = useState<OnnxPipelineResponse | null>(null);
  const [browserTestRunning, setBrowserTestRunning] = useState(false);
  const [browserTestError, setBrowserTestError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);

  const {
    data: lambdaModels = [],
    isLoading: loadingLambda,
    error: lambdaError,
  } = useQuery({
    queryKey: ['lambda-functions'],
    queryFn: listLambdaFunctionsApi,
  });

  const {
    data: nativeFunctions = [],
    isLoading: loadingNative,
    error: nativeError,
  } = useQuery({
    queryKey: ['native-functions'],
    queryFn: listNativeFunctionsApi,
  });

  const filteredLambda = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return lambdaModels;
    return lambdaModels.filter(
      (m) =>
        m.id.toLowerCase().includes(q) ||
        (m.name || '').toLowerCase().includes(q) ||
        (m.description || '').toLowerCase().includes(q),
    );
  }, [lambdaModels, searchQuery]);

  const filteredNative = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return nativeFunctions;
    return nativeFunctions.filter(
      (fn) =>
        fn.name.toLowerCase().includes(q) ||
        fn.provider.toLowerCase().includes(q) ||
        fn.description.toLowerCase().includes(q),
    );
  }, [nativeFunctions, searchQuery]);

  const [deleteTargetNative, setDeleteTargetNative] = useState<NativeFunction | null>(null);
  const [isDeletingNative, setIsDeletingNative] = useState(false);

  const handleConfirmDeleteNative = async () => {
    if (!deleteTargetNative || isDeletingNative) return;
    const target = deleteTargetNative;
    setIsDeletingNative(true);
    setFeedback(null);
    try {
      await deleteNativeFunctionApi(target.id);
      await queryClient.invalidateQueries({ queryKey: ['native-functions'] });
      setDeleteTargetNative(null);
      setFeedback({ tone: 'info', text: `Deleted function "${target.name}".` });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to delete function.') });
    } finally {
      setIsDeletingNative(false);
    }
  };

  return (
    <section className="tasks-page">
      <div className="tasks-page__toolbar">
        <div className="tasks-page__search">
          <Search size={16} className="tasks-page__search-icon" aria-hidden="true" />
          <input
            type="search"
            className="tasks-page__search-input"
            placeholder="Search models or functions..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            aria-label="Search models or functions"
          />
        </div>
        <button
          type="button"
          className="tasks-page__create-btn"
          onClick={() => setIsCreateOpen(true)}
        >
          + Register Function
        </button>
      </div>

      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
        {(
          [
            { key: 'all', label: 'ALL' },
            { key: 'nuclio', label: 'NUCLIO' },
            { key: 'onnx', label: 'ONNX' },
            { key: 'native', label: 'NATIVE AI' },
          ] as const
        ).map((tab) => {
          const active = sourceFilter === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setSourceFilter(tab.key)}
              style={{
                padding: '6px 14px',
                borderRadius: '8px',
                border: 'none',
                fontSize: '12px',
                fontWeight: 700,
                cursor: 'pointer',
                backgroundColor: active ? '#d97706' : '#cbd5e1',
                color: active ? '#ffffff' : '#334155',
              }}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {feedback ? (
        <div className={`tasks-page__feedback tasks-page__feedback--${feedback.tone}`}>
          {feedback.text}
        </div>
      ) : null}

      <div className="tasks-page__list">
        {sourceFilter === 'all' || sourceFilter === 'nuclio' ? (
          <>
            <h2 className="task-card__title">Deployed Nuclio Models</h2>
        {loadingLambda ? (
          <div className="tasks-page__empty">Loading Nuclio models...</div>
        ) : lambdaError ? (
          <div className="tasks-page__feedback tasks-page__feedback--error">
            {getApiErrorMessage(lambdaError, 'Failed to load Nuclio models.')}
          </div>
        ) : filteredLambda.length === 0 ? (
          <div className="tasks-page__empty">No Nuclio models found.</div>
        ) : (
          filteredLambda.map((model) => (
            <article key={model.id} className="task-card">
              <div className="task-card__info">
                <h3 className="task-card__title">
                  {model.name || model.id}
                  <span
                    style={{
                      display: 'inline-block',
                      padding: '2px 8px',
                      borderRadius: '12px',
                      fontSize: '11px',
                      fontWeight: 600,
                      backgroundColor: '#fef3c7',
                      color: '#b45309',
                      marginLeft: '8px',
                      verticalAlign: 'middle',
                    }}
                  >
                    {(model.kind || model.type || 'ocr').toUpperCase()}
                  </span>
                  <span
                    style={{
                      display: 'inline-block',
                      padding: '2px 8px',
                      borderRadius: '12px',
                      fontSize: '11px',
                      fontWeight: 600,
                      backgroundColor: '#dcfce7',
                      color: '#15803d',
                      marginLeft: '6px',
                      verticalAlign: 'middle',
                    }}
                  >
                    {(model.status || 'ready').toUpperCase()}
                  </span>
                </h3>
                <p className="task-card__desc">
                  {model.description || 'Deployed Nuclio serverless AI model.'}
                </p>
                <div className="task-card__stats">
                  framework: {model.framework || 'nuclio'}
                  {model.labels && model.labels.length > 0
                    ? ` · labels: ${model.labels.map((l) => `${l.name} (${l.type})`).join(', ')}`
                    : ''}
                </div>
              </div>
              <div className="task-card__actions">
                <button
                  type="button"
                  className="task-card__btn task-card__btn--open"
                  onClick={() => setDetailTarget({ source: 'lambda', id: model.id })}
                >
                  Details / Test
                </button>
              </div>
            </article>
          ))
        )}
          </>
        ) : null}

        {sourceFilter === 'all' || sourceFilter === 'onnx' ? (
          <>
            <h2 className="task-card__title" style={{ marginTop: '8px' }}>
              Browser AI Models (ONNX / WASM)
            </h2>
        {BROWSER_AI_MODELS.filter(
          (m) =>
            !searchQuery.trim() ||
            m.name.toLowerCase().includes(searchQuery.trim().toLowerCase()) ||
            m.description.toLowerCase().includes(searchQuery.trim().toLowerCase()),
        ).map((model) => (
          <article key={model.id} className="task-card">
            <div className="task-card__main">
              <h3 className="task-card__title">
                {model.name}{' '}
                <span
                  style={{
                    display: 'inline-block',
                    padding: '2px 8px',
                    borderRadius: '12px',
                    fontSize: '11px',
                    fontWeight: 600,
                    backgroundColor: model.kind === 'face' ? '#dbeafe' : '#fef3c7',
                    color: model.kind === 'face' ? '#1d4ed8' : '#b45309',
                    marginLeft: '6px',
                    verticalAlign: 'middle',
                  }}
                >
                  {model.kind.toUpperCase()}
                </span>
                <span
                  style={{
                    display: 'inline-block',
                    padding: '2px 8px',
                    borderRadius: '12px',
                    fontSize: '11px',
                    fontWeight: 600,
                    backgroundColor: '#dcfce7',
                    color: '#15803d',
                    marginLeft: '6px',
                    verticalAlign: 'middle',
                  }}
                >
                  BROWSER
                </span>
              </h3>
              <p className="task-card__desc">{model.description}</p>
              <div className="task-card__stats">framework: {model.framework}</div>
            </div>
            <div className="task-card__actions">
              <button
                type="button"
                className="task-card__btn task-card__btn--open"
                onClick={() => {
                  setBrowserTestModel(model);
                  setBrowserTestFile(null);
                  setBrowserTestResult(null);
                  setBrowserTestError(null);
                }}
              >
                Test
              </button>
            </div>
          </article>
        ))}
          </>
        ) : null}

        {sourceFilter === 'all' || sourceFilter === 'native' ? (
          <>
            <h2 className="task-card__title" style={{ marginTop: '8px' }}>
              Native AI Functions
            </h2>
        {loadingNative ? (
          <div className="tasks-page__empty">Loading native functions...</div>
        ) : nativeError ? (
          <div className="tasks-page__feedback tasks-page__feedback--error">
            {getApiErrorMessage(nativeError, 'Failed to load native functions.')}
          </div>
        ) : filteredNative.length === 0 ? (
          <div className="tasks-page__empty">No native AI functions registered.</div>
        ) : (
          filteredNative.map((fn) => (
            <article key={fn.id} className="task-card">
              <div style={{ display: 'flex', gap: '16px', minWidth: 0, flex: 1 }}>
                <img
                  src={getNativeFunctionPreviewUrl(fn.id)}
                  alt={fn.name}
                  style={{
                    width: '72px',
                    height: '72px',
                    objectFit: 'cover',
                    borderRadius: '8px',
                    border: '1px solid #e2e8f0',
                    backgroundColor: '#f8fafc',
                    flexShrink: 0,
                  }}
                />
                <div className="task-card__info">
                  <h3 className="task-card__title">
                    {fn.name}
                    <span
                      style={{
                        display: 'inline-block',
                        padding: '2px 8px',
                        borderRadius: '12px',
                        fontSize: '11px',
                        fontWeight: 600,
                        backgroundColor: '#dbeafe',
                        color: '#1d4ed8',
                        marginLeft: '8px',
                        verticalAlign: 'middle',
                      }}
                    >
                      {fn.kind.toUpperCase()}
                    </span>
                  </h3>
                  <p className="task-card__desc">{fn.description || 'No description provided.'}</p>
                  <div className="task-card__stats">
                    provider: {fn.provider}
                    {fn.url ? ` · ${fn.url}` : ''}
                  </div>
                </div>
              </div>
              <div className="task-card__actions">
                <button
                  type="button"
                  aria-label={`Delete ${fn.name}`}
                  className="task-card__delete-btn"
                  onClick={() => setDeleteTargetNative(fn)}
                >
                  <Trash2 size={20} strokeWidth={1.8} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="task-card__btn task-card__btn--export"
                  onClick={() => setDetailTarget({ source: 'native', id: fn.id })}
                >
                  Details
                </button>
              </div>
            </article>
          ))
        )}
          </>
        ) : null}
      </div>

      {browserTestModel ? (
        <div className="task-modal-backdrop" onClick={() => setBrowserTestModel(null)}>
          <div className="task-modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h2 className="task-modal__title" style={{ margin: 0 }}>
                Test {browserTestModel.name}
              </h2>
              <button
                type="button"
                className="task-card__delete-btn"
                onClick={() => setBrowserTestModel(null)}
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>
            <div className="task-modal__form" style={{ marginTop: '12px' }}>
              <input
                type="file"
                accept="image/*"
                onChange={(e) => {
                  setBrowserTestFile(e.target.files?.[0] ?? null);
                  setBrowserTestResult(null);
                  setBrowserTestError(null);
                }}
              />
              {browserTestError ? <p className="task-modal__error">{browserTestError}</p> : null}
              {browserTestResult ? (
                <div className="task-modal__file-summary" style={{ maxHeight: '240px', overflow: 'auto' }}>
                  <div>
                    <strong>{browserTestResult.annotations.length}</strong> detections (
                    {browserTestResult.metrics.inference_ms} ms)
                  </div>
                  <pre style={{ fontSize: '12px', marginTop: '8px', whiteSpace: 'pre-wrap' }}>
                    {JSON.stringify(browserTestResult.annotations, null, 2)}
                  </pre>
                </div>
              ) : null}
              <div className="task-modal__footer">
                <div className="task-modal__footer-actions" style={{ marginLeft: 'auto' }}>
                  <button
                    type="button"
                    className="task-modal__cancel-btn"
                    onClick={() => setBrowserTestModel(null)}
                  >
                    Close
                  </button>
                  <button
                    type="button"
                    className="task-modal__submit-btn"
                    disabled={!browserTestFile || browserTestRunning}
                    onClick={async () => {
                      if (!browserTestFile) return;
                      setBrowserTestRunning(true);
                      setBrowserTestError(null);
                      try {
                        const res = await runBrowserAiModel(browserTestModel.id, browserTestFile);
                        setBrowserTestResult(res);
                      } catch (err) {
                        setBrowserTestError(
                          err instanceof Error ? err.message : 'Failed to run browser AI model.',
                        );
                      } finally {
                        setBrowserTestRunning(false);
                      }
                    }}
                  >
                    {browserTestRunning ? 'Running...' : 'Run Test'}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      ) : null}

      {isCreateOpen ? (
        <CreateFunctionModal
          onClose={() => setIsCreateOpen(false)}
          onCreated={async () => {
            setIsCreateOpen(false);
            await queryClient.invalidateQueries({ queryKey: ['native-functions'] });
            setFeedback({ tone: 'info', text: 'Registered native AI function.' });
          }}
        />
      ) : null}

      {detailTarget ? (
        <ModelDetailModal target={detailTarget} onClose={() => setDetailTarget(null)} />
      ) : null}
      <ConfirmDialog
        open={Boolean(deleteTargetNative)}
        title="Delete Function"
        message={
          deleteTargetNative ? (
            <>
              Are you sure you want to delete{' '}
              <strong style={{ color: '#0f172a' }}>{deleteTargetNative.name}</strong>?
            </>
          ) : null
        }
        isLoading={isDeletingNative}
        onCancel={() => setDeleteTargetNative(null)}
        onConfirm={() => void handleConfirmDeleteNative()}
      />
    </section>
  );
}

function CreateFunctionModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: () => Promise<void>;
}) {
  const [name, setName] = useState('');
  const [provider, setProvider] = useState('nuclio');
  const [isDraggingPreview, setIsDraggingPreview] = useState(false);
  const previewInputRef = useRef<HTMLInputElement | null>(null);
  const [kind, setKind] = useState('ocr');
  const [url, setUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [description, setDescription] = useState('');
  const [previewFile, setPreviewFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Function name is required.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await createNativeFunctionApi({
        name: name.trim(),
        provider: provider.trim() || 'nuclio',
        kind,
        url: url.trim() || undefined,
        apiKey: apiKey.trim() || undefined,
        description: description.trim() || undefined,
        previewImage: previewFile,
      });
      await onCreated();
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to register function.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="task-modal-backdrop" onClick={onClose}>
      <div className="task-modal" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 className="task-modal__title" style={{ margin: 0 }}>
            Register Native AI Function
          </h2>
          <button type="button" className="task-card__delete-btn" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <form className="task-modal__form" onSubmit={(e) => void handleSubmit(e)}>
          <div className="task-modal__field">
            <label className="task-modal__label">
              Name <span className="task-modal__required">*</span>
            </label>
            <input
              type="text"
              className="task-modal__input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. vietocr-service"
              required
            />
          </div>

          <div className="task-modal__label-row">
            <div className="task-modal__label-col">
              <label className="task-modal__label">Provider</label>
              <input
                type="text"
                className="task-modal__input"
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                placeholder="nuclio"
              />
            </div>
            <div className="task-modal__label-col">
              <label className="task-modal__label">Kind</label>
              <select
                className="task-modal__shape-select"
                value={kind}
                onChange={(e) => setKind(e.target.value)}
              >
                <option value="ocr">ocr</option>
                <option value="detector">detector</option>
                <option value="interactor">interactor</option>
                <option value="tracker">tracker</option>
              </select>
            </div>
          </div>

          <div className="task-modal__field">
            <label className="task-modal__label">Endpoint URL</label>
            <input
              type="url"
              className="task-modal__input"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://router.huggingface.co/hf-inference/models/..."
            />
          </div>

          <div className="task-modal__field">
            <label className="task-modal__label">API Token (optional, e.g. Hugging Face hf_...)</label>
            <input
              type="password"
              className="task-modal__input"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="hf_..."
            />
          </div>

          <div className="task-modal__field">
            <label className="task-modal__label">Description</label>
            <textarea
              className="task-modal__textarea"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Short description..."
            />
          </div>

          <div className="task-modal__field">
            <label className="task-modal__label">Preview Image (optional)</label>
            <div
              role="button"
              tabIndex={0}
              className={`task-modal__dropzone${
                isDraggingPreview ? ' task-modal__dropzone--active' : ''
              }`}
              onClick={() => previewInputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  previewInputRef.current?.click();
                }
              }}
              onDragOver={(event) => {
                event.preventDefault();
                setIsDraggingPreview(true);
              }}
              onDragLeave={() => setIsDraggingPreview(false)}
              onDrop={(event: DragEvent<HTMLDivElement>) => {
                event.preventDefault();
                setIsDraggingPreview(false);
                const file = event.dataTransfer.files?.[0] ?? null;
                if (file) {
                  setPreviewFile(file);
                }
              }}
            >
              <input
                ref={previewInputRef}
                type="file"
                accept="image/*"
                hidden
                onChange={(e) => setPreviewFile(e.target.files?.[0] ?? null)}
              />
              <Upload size={22} aria-hidden="true" />
              <span className="task-modal__dropzone-title">
                Click or drag an image to this area
              </span>
              <span className="task-modal__dropzone-hint">
                Upload an optional preview image for this function
              </span>
              {previewFile ? (
                <span className="task-modal__file-summary">{previewFile.name}</span>
              ) : null}
            </div>
          </div>

          {error ? <p className="task-modal__error">{error}</p> : null}

          <div className="task-modal__footer">
            <div className="task-modal__footer-actions" style={{ marginLeft: 'auto' }}>
              <button type="button" className="task-modal__cancel-btn" onClick={onClose}>
                Cancel
              </button>
              <button type="submit" className="task-modal__submit-btn" disabled={submitting}>
                {submitting ? 'Registering...' : 'Register'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

function ModelDetailModal({
  target,
  onClose,
}: {
  target: DetailTarget;
  onClose: () => void;
}) {
  const [testFile, setTestFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [imgSize, setImgSize] = useState<{ width: number; height: number } | null>(null);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<LambdaInvokeResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  useEffect(() => {
    if (!testFile) {
      setPreviewUrl(null);
      setImgSize(null);
      return;
    }
    const url = URL.createObjectURL(testFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [testFile]);

  const { data, isLoading, error } = useQuery<LambdaFunction | NativeFunction>({
    queryKey: ['model-detail', target.source, target.id],
    queryFn: () =>
      target.source === 'lambda'
        ? getLambdaFunctionApi(target.id)
        : getNativeFunctionApi(target.id),
  });

  const handleTestImage = async () => {
    if (!testFile) return;
    setTesting(true);
    setTestError(null);
    setTestResult(null);
    try {
      const res =
        target.source === 'lambda'
          ? await invokeLambdaFunctionApi(target.id, { file: testFile })
          : await invokeNativeFunctionApi(target.id, { file: testFile });
      setTestResult(res);
    } catch (err) {
      setTestError(getApiErrorMessage(err, 'Failed to run test inference.'));
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="task-modal-backdrop" onClick={onClose}>
      <div className="task-modal" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 className="task-modal__title" style={{ margin: 0 }}>
            {target.source === 'lambda' ? 'Nuclio Model Details' : 'Native Function Details'}
          </h2>
          <button type="button" className="task-card__delete-btn" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="task-modal__form" style={{ marginTop: '14px' }}>
          {isLoading ? (
            <p>Loading details...</p>
          ) : error ? (
            <p className="task-modal__error">{getApiErrorMessage(error, 'Failed to load details.')}</p>
          ) : data ? (
            <>
              {target.source === 'native' ? (
                <img
                  src={getNativeFunctionPreviewUrl(target.id)}
                  alt={data.name}
                  style={{
                    width: '100%',
                    maxHeight: '160px',
                    objectFit: 'contain',
                    borderRadius: '8px',
                    border: '1px solid #e2e8f0',
                    backgroundColor: '#f8fafc',
                  }}
                />
              ) : null}
              <div className="task-card__stats">
                <strong>{data.name || data.id}</strong> · kind: {data.kind || 'ocr'}
                {'status' in data && data.status ? ` · status: ${data.status}` : ''}
                {'provider' in data && data.provider ? ` · provider: ${data.provider}` : ''}
              </div>
              <p className="task-card__desc" style={{ margin: '4px 0' }}>
                {data.description || 'No description provided.'}
              </p>
              {target.source === 'native' && 'url' in data && data.url ? (
                <div className="task-card__stats">URL: {data.url}</div>
              ) : null}

              <div
                style={{
                  borderTop: '1px solid #e2e8f0',
                  paddingTop: '12px',
                  marginTop: '8px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '10px',
                }}
              >
                <div
                  role="button"
                  tabIndex={0}
                  className={`task-modal__dropzone${
                    isDragging ? ' task-modal__dropzone--active' : ''
                  }`}
                  onClick={() => fileInputRef.current?.click()}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      fileInputRef.current?.click();
                    }
                  }}
                  onDragOver={(event) => {
                    event.preventDefault();
                    setIsDragging(true);
                  }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={(event: DragEvent<HTMLDivElement>) => {
                    event.preventDefault();
                    setIsDragging(false);
                    const file = event.dataTransfer.files?.[0] ?? null;
                    if (file) {
                      setTestFile(file);
                    }
                  }}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/*"
                    hidden
                    onChange={(e) => setTestFile(e.target.files?.[0] ?? null)}
                  />
                  <Upload size={22} aria-hidden="true" />
                  <span className="task-modal__dropzone-title">
                    Click or drag an image to this area
                  </span>
                  <span className="task-modal__dropzone-hint">
                    Select a single image to run model inference
                  </span>
                  {testFile ? (
                    <span className="task-modal__file-summary">{testFile.name}</span>
                  ) : null}
                </div>
                  {testError ? <p className="task-modal__error">{testError}</p> : null}
                  {testResult ? (
                    <>
                      <div className="task-modal__file-summary">
                        Detected {testResult.annotations.length} items ·{' '}
                        {Math.round(testResult.metrics?.inference_ms ?? 0)} ms · RAM{' '}
                        {Math.round(testResult.metrics?.ram_mb ?? 0)} MB
                      </div>
                      {previewUrl ? (
                        <div
                          style={{
                            position: 'relative',
                            width: '100%',
                            maxHeight: '360px',
                            overflow: 'auto',
                            borderRadius: '8px',
                            border: '1px solid #cbd5e1',
                            backgroundColor: '#0f172a',
                          }}
                        >
                          <div style={{ position: 'relative', display: 'inline-block', width: '100%' }}>
                            <img
                              src={previewUrl}
                              alt="Test preview"
                              style={{ display: 'block', width: '100%', height: 'auto' }}
                              onLoad={(e) => {
                                setImgSize({
                                  width: e.currentTarget.naturalWidth,
                                  height: e.currentTarget.naturalHeight,
                                });
                              }}
                            />
                            {imgSize ? (
                              <svg
                                viewBox={`0 0 ${imgSize.width} ${imgSize.height}`}
                                style={{
                                  position: 'absolute',
                                  inset: 0,
                                  width: '100%',
                                  height: '100%',
                                  pointerEvents: 'none',
                                }}
                              >
                                {testResult.annotations.map((ann, idx) => {
                                  let x = 0;
                                  let y = 0;
                                  let w = 0;
                                  let h = 0;
                                  if (Array.isArray(ann.bbox) && ann.bbox.length >= 4) {
                                    [x, y, w, h] = ann.bbox;
                                  } else if (
                                    Array.isArray(ann.points) &&
                                    ann.points.length >= 2 &&
                                    Array.isArray(ann.points[0])
                                  ) {
                                    const pts = ann.points as number[][];
                                    const xs = pts.map((p) => p[0]);
                                    const ys = pts.map((p) => p[1]);
                                    x = Math.min(...xs);
                                    y = Math.min(...ys);
                                    w = Math.max(...xs) - x;
                                    h = Math.max(...ys) - y;
                                  } else {
                                    return null;
                                  }
                                  const labelText = `#${idx + 1}${ann.transcription ? ` ${ann.transcription}` : ''}`;
                                  return (
                                    <g key={ann.id || idx}>
                                      <rect
                                        x={x}
                                        y={y}
                                        width={w}
                                        height={h}
                                        fill="rgba(30, 58, 138, 0.16)"
                                        stroke="#3b82f6"
                                        strokeWidth={Math.max(2, imgSize.width * 0.002)}
                                      />
                                      <text
                                        x={x}
                                        y={Math.max(14, y - 4)}
                                        fill="#f8fafc"
                                        stroke="#0f172a"
                                        strokeWidth={Math.max(2, imgSize.width * 0.003)}
                                        paintOrder="stroke"
                                        fontSize={Math.max(12, Math.round(imgSize.width * 0.016))}
                                        fontWeight="600"
                                      >
                                        {labelText}
                                      </text>
                                    </g>
                                  );
                                })}
                              </svg>
                            ) : null}
                          </div>
                        </div>
                      ) : null}
                    </>
                  ) : null}
              </div>
            </>
          ) : null}

          <div className="task-modal__footer">
            <div className="task-modal__footer-actions" style={{ marginLeft: 'auto' }}>
              <button type="button" className="task-modal__cancel-btn" onClick={onClose}>
                Close
              </button>
              <button
                type="button"
                className="task-modal__submit-btn"
                disabled={!testFile || testing}
                onClick={() => void handleTestImage()}
              >
                {testing ? 'Running...' : 'Run Test'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
