import { useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, X } from 'lucide-react';
import { useMemo, useState } from 'react';
import {
  cancelLambdaRequestApi,
  getLambdaRequestApi,
  listLambdaRequestsApi,
  type LambdaRequest,
} from '../../api/ai';
import { getApiErrorMessage } from '../../lib/api-client';
import '../tasks/TasksPage.css';

type StatusFilter = 'all' | LambdaRequest['status'];

export function RequestsPage() {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);

  const {
    data: requests = [],
    isLoading,
    error,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ['lambda-requests'],
    queryFn: listLambdaRequestsApi,
    refetchInterval: (query) => {
      const items = query.state.data ?? [];
      const hasActive = items.some((r) => r.status === 'queued' || r.status === 'started');
      return hasActive ? 1500 : false;
    },
  });

  const filtered = useMemo(() => {
    if (statusFilter === 'all') return requests;
    return requests.filter((r) => r.status === statusFilter);
  }, [requests, statusFilter]);

  const handleCancel = async (req: LambdaRequest) => {
    setFeedback(null);
    try {
      await cancelLambdaRequestApi(req.id);
      await queryClient.invalidateQueries({ queryKey: ['lambda-requests'] });
      setFeedback({ tone: 'info', text: `Cancelled request ${req.id.slice(0, 8)}...` });
    } catch (err) {
      setFeedback({ tone: 'error', text: getApiErrorMessage(err, 'Failed to cancel request.') });
    }
  };

  return (
    <section className="tasks-page">
      <div className="tasks-page__toolbar">
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {(['all', 'queued', 'started', 'finished', 'failed', 'cancelled'] as StatusFilter[]).map(
            (st) => (
              <button
                key={st}
                type="button"
                className={
                  statusFilter === st
                    ? 'tasks-page__create-btn'
                    : 'task-card__btn task-card__btn--export'
                }
                style={{ height: '38px' }}
                onClick={() => setStatusFilter(st)}
              >
                {st.toUpperCase()}
              </button>
            ),
          )}
        </div>

        <button
          type="button"
          className="task-card__btn task-card__btn--open"
          style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
          onClick={() => void refetch()}
          disabled={isFetching}
        >
          <RefreshCw size={15} />
          {isFetching ? 'Refreshing...' : 'Refresh'}
        </button>
      </div>

      {feedback ? (
        <div className={`tasks-page__feedback tasks-page__feedback--${feedback.tone}`}>
          {feedback.text}
        </div>
      ) : null}

      <div className="tasks-page__list">
        {isLoading ? (
          <div className="tasks-page__empty">Loading AI requests...</div>
        ) : error ? (
          <div className="tasks-page__feedback tasks-page__feedback--error">
            {getApiErrorMessage(error, 'Failed to load AI requests.')}
          </div>
        ) : filtered.length === 0 ? (
          <div className="tasks-page__empty">No auto-annotation requests found.</div>
        ) : (
          filtered.map((req) => {
            const pct = Math.round((req.progress ?? 0) * 100);
            const isActive = req.status === 'queued' || req.status === 'started';
            const badgeColors =
              req.status === 'finished'
                ? { bg: '#dcfce7', fg: '#15803d' }
                : req.status === 'failed'
                  ? { bg: '#fee2e2', fg: '#b91c1c' }
                  : req.status === 'cancelled'
                    ? { bg: '#f1f5f9', fg: '#475569' }
                    : { bg: '#fef3c7', fg: '#b45309' };

            return (
              <article key={req.id} className="task-card">
                <div className="task-card__info" style={{ flex: 1 }}>
                  <h3 className="task-card__title">
                    Auto-Annotation · {req.function_id}
                    <span
                      style={{
                        display: 'inline-block',
                        padding: '2px 8px',
                        borderRadius: '12px',
                        fontSize: '11px',
                        fontWeight: 600,
                        backgroundColor: badgeColors.bg,
                        color: badgeColors.fg,
                        marginLeft: '8px',
                        verticalAlign: 'middle',
                      }}
                    >
                      {req.status.toUpperCase()} · {pct}%
                    </span>
                  </h3>
                  <p className="task-card__desc" style={{ marginBottom: '12px' }}>
                    Task ID: {req.task_id} · Request ID: {req.id}
                  </p>
                  <div
                    style={{
                      width: '100%',
                      maxWidth: '420px',
                      height: '8px',
                      backgroundColor: '#e2e8f0',
                      borderRadius: '999px',
                      overflow: 'hidden',
                      marginBottom: '10px',
                    }}
                  >
                    <div
                      style={{
                        width: `${pct}%`,
                        height: '100%',
                        backgroundColor: req.status === 'failed' ? '#dc2626' : '#d97706',
                        transition: 'width 0.25s ease',
                      }}
                    />
                  </div>
                  <div className="task-card__stats">
                    {req.processed_images} / {req.total_images} images
                    {req.metrics?.inference_ms
                      ? ` · ${Math.round(Number(req.metrics.inference_ms))} ms`
                      : ''}
                    {req.error ? ` · Error: ${req.error}` : ''}
                  </div>
                </div>

                <div className="task-card__actions">
                  <button
                    type="button"
                    className="task-card__btn task-card__btn--open"
                    onClick={() => setSelectedId(req.id)}
                  >
                    Details
                  </button>
                  {isActive ? (
                    <button
                      type="button"
                      className="task-card__btn task-card__btn--export"
                      onClick={() => void handleCancel(req)}
                    >
                      Cancel
                    </button>
                  ) : null}
                </div>
              </article>
            );
          })
        )}
      </div>

      {selectedId ? (
        <RequestDetailModal requestId={selectedId} onClose={() => setSelectedId(null)} />
      ) : null}
    </section>
  );
}

function RequestDetailModal({
  requestId,
  onClose,
}: {
  requestId: string;
  onClose: () => void;
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['lambda-request-detail', requestId],
    queryFn: () => getLambdaRequestApi(requestId),
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st === 'queued' || st === 'started' ? 1500 : false;
    },
  });

  return (
    <div className="task-modal-backdrop" onClick={onClose}>
      <div className="task-modal" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h2 className="task-modal__title" style={{ margin: 0 }}>
            Request Details
          </h2>
          <button type="button" className="task-card__delete-btn" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="task-modal__form" style={{ marginTop: '14px' }}>
          {isLoading ? (
            <p>Loading request details...</p>
          ) : error ? (
            <p className="task-modal__error">{getApiErrorMessage(error, 'Failed to load request.')}</p>
          ) : data ? (
            <>
              <div className="task-card__stats">
                Model: {data.function_id} · Status: {data.status.toUpperCase()} (
                {Math.round(data.progress * 100)}%)
              </div>
              <div className="task-card__stats">
                Processed: {data.processed_images} / {data.total_images} images
              </div>
              {data.error ? <p className="task-modal__error">{data.error}</p> : null}
              <label className="task-modal__label">Metrics & Results</label>
              <pre
                style={{
                  maxHeight: '240px',
                  overflow: 'auto',
                  padding: '10px',
                  borderRadius: '8px',
                  backgroundColor: '#0f172a',
                  color: '#e2e8f0',
                  fontSize: '12px',
                }}
              >
                {JSON.stringify({ metrics: data.metrics, results: data.results ?? [] }, null, 2)}
              </pre>
            </>
          ) : null}

          <div className="task-modal__footer">
            <div className="task-modal__footer-actions" style={{ marginLeft: 'auto' }}>
              <button type="button" className="task-modal__cancel-btn" onClick={onClose}>
                Close
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
