import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, BarChart3, Sparkles } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { listJobsApi } from '../../api/jobs';
import { getStoredTaskMode, getTaskApi } from '../../api/tasks';
import {
  Histogram3D,
  type Chart3DType,
  type SelectedHistogramCell,
} from '../../components/Histogram3D';
import { getApiErrorMessage } from '../../lib/api-client';
import type { EditorMode } from '../../lib/editor-utils';
import { getTaskHistogramData } from './dashboard-mock';
import './TaskDashboardPage.css';

export function TaskDashboardPage() {
  const { taskId = '' } = useParams<{ taskId: string }>();
  const [chartType, setChartType] = useState<Chart3DType>('histogram');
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

  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs', taskId],
    queryFn: () => listJobsApi(taskId),
    enabled: Boolean(taskId),
  });

  const activeMode: EditorMode = task ? getStoredTaskMode(task.id, task.name) : 'ocr';

  const dataset = useMemo(() => {
    if (!task) return null;
    return getTaskHistogramData(task, activeMode);
  }, [task, activeMode]);

  const completedJobs = jobs.filter((job) => job.status === 'completed').length;
  const completionPct =
    jobs.length > 0 ? Math.round((completedJobs / jobs.length) * 100) : 0;

  const handleChartTypeChange = (nextType: Chart3DType) => {
    setChartType(nextType);
    setSelectedCell(null);
  };

  if (isTaskLoading) {
    return (
      <section className="task-dashboard">
        <div className="task-dashboard__state">Loading task dashboard...</div>
      </section>
    );
  }

  if (taskError || !task || !dataset) {
    return (
      <section className="task-dashboard">
        <div className="task-dashboard__state" role="alert">
          {getApiErrorMessage(taskError, 'Could not load task dashboard.')}
        </div>
        <Link to="/tasks" className="task-dashboard__back-link">
          <ArrowLeft size={16} aria-hidden="true" />
          Back to Tasks
        </Link>
      </section>
    );
  }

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
            <span className="task-dashboard__demo-badge">
              <Sparkles size={13} aria-hidden="true" />
              Demo · Simulated {activeMode.toUpperCase()} AI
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
              `Interactive 3D ${activeMode.toUpperCase()} label distribution preview.`}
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
          <strong className="kpi-card__value">{task.image_count}</strong>
          <span className="kpi-card__meta">
            {task.job_count} {task.job_count === 1 ? 'job' : 'jobs'}
            {task.unassigned_count > 0 ? ` · ${task.unassigned_count} unassigned` : ''}
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Annotations</span>
          <strong className="kpi-card__value">{task.annotation_count}</strong>
          <span className="kpi-card__meta">
            {dataset.isFallbackDemo
              ? `Chart uses ${dataset.totalAnnotations} mock samples`
              : `Distributed across ${dataset.xLabels.length * dataset.zLabels.length} buckets`}
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-card__label">Job Completion</span>
          <strong className="kpi-card__value">{completionPct}%</strong>
          <span className="kpi-card__meta">
            {completedJobs} / {jobs.length} jobs completed
          </span>
        </article>

        <article className="kpi-card kpi-card--accent">
          <span className="kpi-card__label">AI Pre-labeled (Mock)</span>
          <strong className="kpi-card__value">{dataset.aiLabeledPercent}%</strong>
          <span className="kpi-card__meta">
            Avg conf {dataset.avgConfidence}% · {dataset.lowConfidenceCount} to review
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
                  ? `Individual ${activeMode.toUpperCase()} samples plotted by ${dataset.scatterAxes.xTitle}, ${dataset.scatterAxes.yTitle}, and ${dataset.scatterAxes.zTitle}`
                  : dataset.subtitle}
              </p>
            </div>

            <span className={`task-dashboard__mode-pill task-dashboard__mode-pill--${activeMode}`}>
              {activeMode.toUpperCase()}
            </span>
          </div>

          <Histogram3D
            dataset={dataset}
            chartType={chartType}
            selectedCell={selectedCell}
            onSelectCell={setSelectedCell}
          />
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
                    High-priority review tier. Recommend verifying these samples in the editor.
                  </p>
                ) : null}
              </div>
            ) : (
              <p className="inspector-card__empty">
                {chartType === 'scatter'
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
                const pct = Math.round((rowSum / Math.max(1, dataset.totalAnnotations)) * 100);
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
    </section>
  );
}
