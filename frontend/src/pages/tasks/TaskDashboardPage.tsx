import { useQuery } from '@tanstack/react-query';
import { Activity, ArrowLeft, BarChart3, ExternalLink } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { getTaskApi, getTaskDashboardApi } from '../../api/tasks';
import {
  Histogram3D,
  type Chart3DType,
  type SelectedHistogramCell,
} from '../../components/Histogram3D';
import { getApiErrorMessage } from '../../lib/api-client';
import type { EditorMode } from '../../lib/editor-utils';
import './TaskDashboardPage.css';

export function TaskDashboardPage() {
  const { taskId = '' } = useParams<{ taskId: string }>();
  const [chartType, setChartType] = useState<Chart3DType>('histogram');
  const [modeOverride, setModeOverride] = useState<EditorMode | undefined>(undefined);
  const [selectedCell, setSelectedCell] = useState<SelectedHistogramCell | null>(null);

  const {
    data: task,
    isLoading: isTaskLoading,
    error: taskError,
  } = useQuery({
    queryKey: ['task', taskId],
    queryFn: () => getTaskApi(taskId),
    enabled: Boolean(taskId),
  });

  const {
    data: dashboard,
    isLoading: isDashboardLoading,
    error: dashboardError,
  } = useQuery({
    queryKey: ['task-dashboard', taskId, modeOverride ?? 'auto'],
    queryFn: () => getTaskDashboardApi(taskId, modeOverride),
    enabled: Boolean(taskId),
  });

  const handleChartTypeChange = (nextType: Chart3DType) => {
    setChartType(nextType);
    setSelectedCell(null);
  };

  if (isTaskLoading || isDashboardLoading) {
    return (
      <section className="task-dashboard">
        <div className="task-dashboard__state">Loading task dashboard...</div>
      </section>
    );
  }

  if (taskError || dashboardError || !task || !dashboard) {
    return (
      <section className="task-dashboard">
        <div className="task-dashboard__state" role="alert">
          {getApiErrorMessage(taskError ?? dashboardError, 'Could not load task dashboard.')}
        </div>
        <Link to="/tasks" className="task-dashboard__back-link">
          <ArrowLeft size={16} aria-hidden="true" />
          Back to Tasks
        </Link>
      </section>
    );
  }

  const dataset = dashboard.histogram;
  const activeMode = dashboard.mode;
  const completionPct =
    dashboard.job_count > 0
      ? Math.round((dashboard.completed_job_count / dashboard.job_count) * 100)
      : 0;
  const avgPerImage =
    dashboard.image_count > 0
      ? (dashboard.annotation_count / dashboard.image_count).toFixed(1)
      : '0.0';
  const hasBothKinds = dashboard.kind_counts.ocr > 0 && dashboard.kind_counts.face > 0;

  return (
    <section className="task-dashboard" aria-label={`Dashboard for ${task.name}`}>
      <header className="task-dashboard__header">
        <div className="task-dashboard__title-group">
          <Link to="/tasks" className="task-dashboard__back-link">
            <ArrowLeft size={15} aria-hidden="true" />
            Tasks
          </Link>
          <div className="task-dashboard__heading-row">
            <h1 className="task-dashboard__title">
              <BarChart3 size={22} aria-hidden="true" />
              {task.name}
            </h1>
            <span className="task-dashboard__live-badge">
              <Activity size={13} aria-hidden="true" />
              Live Data
            </span>
            <div className="chart-type-tabs" role="tablist" aria-label="3D visualization type">
              <button
                type="button"
                role="tab"
                aria-selected={chartType === 'histogram'}
                className={`chart-type-tab ${
                  chartType === 'histogram' ? 'chart-type-tab--active' : ''
                }`}
                onClick={() => handleChartTypeChange('histogram')}
              >
                Histogram 3D
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={chartType === 'scatter'}
                className={`chart-type-tab ${
                  chartType === 'scatter' ? 'chart-type-tab--active' : ''
                }`}
                onClick={() => handleChartTypeChange('scatter')}
              >
                Scatter 3D
              </button>
            </div>
          </div>
          <p className="task-dashboard__desc">
            {task.description ||
              `Live ${activeMode.toUpperCase()} dataset analytics and AI quality metrics.`}
          </p>
        </div>

        <div className="task-dashboard__header-actions">
          <Link to={`/tasks/${task.id}/jobs`} className="task-dashboard__jobs-btn">
            Open Jobs
          </Link>
        </div>
      </header>

      <div className="task-dashboard__kpis">
        <article className="kpi-card">
          <span className="kpi-card__label">Images</span>
          <strong className="kpi-card__value">{dashboard.image_count}</strong>
          <span className="kpi-card__meta">
            {dashboard.job_count} {dashboard.job_count === 1 ? 'job' : 'jobs'}
            {' · '}
            {dashboard.empty_image_count} unlabeled
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Annotations</span>
          <strong className="kpi-card__value">{dashboard.annotation_count}</strong>
          <span className="kpi-card__meta">
            {avgPerImage} avg / image
            {dashboard.duplicate_image_count > 0
              ? ` · ${dashboard.duplicate_image_count} duplicate imgs`
              : ''}
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Job Completion</span>
          <strong className="kpi-card__value">{completionPct}%</strong>
          <span className="kpi-card__meta">
            {dashboard.completed_job_count} / {dashboard.job_count} jobs completed
          </span>
        </article>

        <article className="kpi-card kpi-card--accent">
          <span className="kpi-card__label">AI Pre-labeled</span>
          <strong className="kpi-card__value">{dashboard.ai_labeled_percent}%</strong>
          <span className="kpi-card__meta">
            {dashboard.avg_confidence !== null
              ? `Avg conf ${dashboard.avg_confidence}%`
              : 'No AI confidence yet'}
            {' · '}
            {dashboard.low_confidence_count} to review
          </span>
        </article>
      </div>

      <div className="task-dashboard__grid">
        <div className="task-dashboard__chart-card">
          <div className="task-dashboard__chart-header">
            <div>
              <h2 className="task-dashboard__chart-title">
                {chartType === 'scatter'
                  ? `${activeMode.toUpperCase()} Sample Distribution (3D Scatter)`
                  : dataset.title}
              </h2>
              <p className="task-dashboard__chart-subtitle">
                {chartType === 'scatter'
                  ? `Real ${activeMode.toUpperCase()} samples plotted by ${dataset.scatterAxes.xTitle}, ${dataset.scatterAxes.yTitle}, and ${dataset.scatterAxes.zTitle}`
                  : dataset.subtitle}
              </p>
            </div>

            {hasBothKinds ? (
              <div className="chart-type-tabs" role="group" aria-label="Annotation kind">
                {(['ocr', 'face'] as const).map((kind) => (
                  <button
                    key={kind}
                    type="button"
                    className={`chart-type-tab ${
                      activeMode === kind ? 'chart-type-tab--active' : ''
                    }`}
                    onClick={() => {
                      setModeOverride(kind);
                      setSelectedCell(null);
                    }}
                  >
                    {kind.toUpperCase()} ({dashboard.kind_counts[kind]})
                  </button>
                ))}
              </div>
            ) : (
              <span className={`task-dashboard__mode-pill task-dashboard__mode-pill--${activeMode}`}>
                {activeMode.toUpperCase()}
              </span>
            )}
          </div>

          {dataset.totalAnnotations === 0 ? (
            <div className="task-dashboard__empty-chart">
              No annotations in this task yet. Run Auto-Label or label images in a job to populate
              live 3D charts.
            </div>
          ) : (
            <Histogram3D
              dataset={dataset}
              chartType={chartType}
              selectedCell={selectedCell}
              onSelectCell={setSelectedCell}
            />
          )}
        </div>

        <aside className="task-dashboard__side">
          <div className="inspector-card">
            <h3 className="inspector-card__title">
              {chartType === 'scatter' ? 'Selected Sample' : 'Selected Bucket'}
            </h3>
            {selectedCell ? (
              <div className="inspector-card__body">
                <div className="inspector-card__badge">
                  <span
                    className="histogram3d__swatch"
                    style={{ backgroundColor: selectedCell.color }}
                  />
                  {selectedCell.zLabel}
                </div>
                <dl className="inspector-card__stats">
                  <div>
                    <dt>{dataset.xAxisTitle}</dt>
                    <dd>{selectedCell.xLabel}</dd>
                  </div>
                  <div>
                    <dt>
                      {chartType === 'scatter'
                        ? dataset.scatterAxes.yTitle
                        : dataset.yAxisTitle}
                    </dt>
                    <dd>{selectedCell.valueDisplay ?? selectedCell.value}</dd>
                  </div>
                  <div>
                    <dt>{selectedCell.sampleName ? 'Image' : 'Share'}</dt>
                    <dd>{selectedCell.sampleName ?? `${selectedCell.percent ?? 0}%`}</dd>
                  </div>
                </dl>
                {selectedCell.zIndex === dataset.zLabels.length - 1 ? (
                  <p className="inspector-card__alert">
                    Low-confidence AI tier (&lt;70%). Recommend verifying these boxes in the editor.
                  </p>
                ) : null}
              </div>
            ) : (
              <p className="inspector-card__empty">
                {dataset.totalAnnotations === 0
                  ? 'No annotation buckets available yet.'
                  : chartType === 'scatter'
                    ? 'Click any 3D point in the scatter plot to inspect its confidence and sample.'
                    : 'Click any 3D bar in the histogram to inspect exact counts and share.'}
              </p>
            )}
          </div>

          <div className="inspector-card">
            <h3 className="inspector-card__title">Breakdown by {dataset.zAxisTitle}</h3>
            <ul className="tier-list">
              {dataset.zLabels.map((label, zIdx) => {
                const rowSum = dataset.values[zIdx].reduce((sum, v) => sum + v, 0);
                const pct =
                  dataset.totalAnnotations > 0
                    ? Math.round((rowSum / dataset.totalAnnotations) * 100)
                    : 0;
                return (
                  <li key={label} className="tier-list__item">
                    <div className="tier-list__top">
                      <span className="tier-list__label">
                        <span
                          className="histogram3d__swatch"
                          style={{ backgroundColor: dataset.zColors[zIdx] }}
                        />
                        {label}
                      </span>
                      <span className="tier-list__value">
                        {rowSum} ({pct}%)
                      </span>
                    </div>
                    <div className="tier-list__bar">
                      <div
                        className="tier-list__fill"
                        style={{
                          width: `${pct}%`,
                          backgroundColor: dataset.zColors[zIdx],
                        }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </aside>
      </div>

      <article className="inspector-card">
        <h3 className="inspector-card__title">Dataset Health</h3>
        <dl className="metric-list">
          <div className="metric-list__row">
            <dt>Unlabeled images (0 boxes)</dt>
            <dd>{dashboard.empty_image_count}</dd>
          </div>
          <div className="metric-list__row">
            <dt>Duplicate images (SHA-256)</dt>
            <dd>{dashboard.duplicate_image_count}</dd>
          </div>
          {activeMode === 'ocr' || dashboard.kind_counts.ocr > 0 ? (
            <div className="metric-list__row">
              <dt>OCR boxes with empty text</dt>
              <dd>{dashboard.empty_ocr_count}</dd>
            </div>
          ) : null}
          <div className="metric-list__row">
            <dt>Label sources (AI / Manual / Import)</dt>
            <dd>
              {dashboard.source_counts.ai} / {dashboard.source_counts.manual} /{' '}
              {dashboard.source_counts.import}
            </dd>
          </div>
        </dl>
      </article>

      {dashboard.low_confidence_images.length > 0 ? (
        <article className="inspector-card">
          <h3 className="inspector-card__title">Low-Confidence Images (&lt;70%) to Review</h3>
          <div className="ai-runs-table-wrap">
            <table className="ai-runs-table">
              <thead>
                <tr>
                  <th>Image</th>
                  <th>Min Confidence</th>
                  <th>Boxes &lt;70%</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {dashboard.low_confidence_images.map((item) => (
                  <tr key={item.image_id}>
                    <td>{item.filename}</td>
                    <td>{item.min_confidence}%</td>
                    <td>{item.low_box_count}</td>
                    <td>
                      {item.job_id ? (
                        <Link
                          to={`/tasks/${task.id}/jobs/${item.job_id}/images/${item.image_id}/annotate`}
                          className="task-dashboard__review-link"
                        >
                          Open in Editor
                          <ExternalLink size={13} aria-hidden="true" />
                        </Link>
                      ) : (
                        'Unassigned'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
      ) : null}

      <article className="inspector-card">
        <h3 className="inspector-card__title">AI Batch Runs on This Task</h3>
        {dashboard.ai_runs.length === 0 ? (
          <p className="inspector-card__empty">
            No batch AI auto-label runs recorded for this task yet.
          </p>
        ) : (
          <div className="ai-runs-table-wrap">
            <table className="ai-runs-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Status</th>
                  <th>Images</th>
                  <th>Avg Time / img</th>
                  <th>Peak RAM</th>
                  <th>Peak VRAM</th>
                </tr>
              </thead>
              <tbody>
                {dashboard.ai_runs.map((run) => (
                  <tr key={run.id}>
                    <td>{run.function_id}</td>
                    <td>
                      <span className={`run-status run-status--${run.status}`}>{run.status}</span>
                    </td>
                    <td>
                      {run.processed_images}/{run.total_images}
                    </td>
                    <td>
                      {run.metrics.avg_time_per_image_sec !== undefined
                        ? `${run.metrics.avg_time_per_image_sec}s`
                        : '—'}
                    </td>
                    <td>
                      {run.metrics.peak_ram_mb !== undefined
                        ? `${run.metrics.peak_ram_mb} MB`
                        : '—'}
                    </td>
                    <td>
                      {run.metrics.peak_vram_mb !== undefined
                        ? `${run.metrics.peak_vram_mb} MB`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </section>
  );
}
