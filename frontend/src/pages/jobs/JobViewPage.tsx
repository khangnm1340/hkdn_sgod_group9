import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { resolveEditorMode } from '../../lib/editor-utils';
import {
  formatAnnotationSummary,
  getJobImagesSnapshot,
  getJobsSnapshot,
  INITIAL_JOB_IMAGES,
  setJobImagesSnapshot,
  type ImageReviewStatus,
  type JobImageItem,
} from './jobs-data';
import './Jobs.css';

function badgeModifier(status: ImageReviewStatus): string {
  switch (status) {
    case 'Pending':
      return 'image-badge--pending';
    case 'Approved':
      return 'image-badge--approved';
    case 'Rejected':
      return 'image-badge--rejected';
    case 'Unlabeled':
      return 'image-badge--unlabeled';
  }
}

export function JobViewPage() {
  const { taskId = '1', jobId = '1' } = useParams();
  const [images, setImages] = useState<JobImageItem[]>(() => getJobImagesSnapshot());
  const [pendingDelete, setPendingDelete] = useState<JobImageItem | null>(null);

  const job = getJobsSnapshot().find((item) => item.id === jobId);
  const jobTitle = job?.title ?? 'Street Sign OCR';
  const editorMode = resolveEditorMode(job?.labelType ?? job?.title);
  // Preserve Figma's "Images (20)" total badge while reflecting deletions from the initial 4 preview cards
  const displayedTotal = Math.max(
    images.length,
    20 - (INITIAL_JOB_IMAGES.length - images.length),
  );

  useEffect(() => {
    if (!pendingDelete) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPendingDelete(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [pendingDelete]);

  const confirmDelete = () => {
    if (!pendingDelete) return;
    const next = images.filter((item) => item.id !== pendingDelete.id);
    setJobImagesSnapshot(next);
    setImages(next);
    setPendingDelete(null);
  };

  const handleExportZip = () => {
    // shortcut: exports JSON manifest until GET /api/datasets/:id/export/ ZIP endpoint is implemented
    const payload = JSON.stringify(
      { job_id: jobId, title: jobTitle, images },
      null,
      2,
    );
    const blob = new Blob([payload], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `job-${jobId}-export.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="job-view" aria-label={`Job #${jobId} Images`}>
      <div className="job-view__header">
        <div>
          <p className="job-view__code">Job #{jobId}</p>
          <h1 className="job-view__title">{jobTitle} — Images</h1>
        </div>

        <button
          type="button"
          className="jobs-primary-btn"
          onClick={handleExportZip}
        >
          Export ZIP
        </button>
      </div>

      <div className="job-view__tabs">
        <span className="job-view__tab-pill">Images ({displayedTotal})</span>
      </div>

      <div className="job-images-grid">
        {images.map((image) => (
          <article key={image.id} className="image-card">
            <div className="image-card__preview">{image.filename}</div>

            <div className="image-card__header">
              <p className="image-card__filename" title={image.filename}>
                {image.filename}
              </p>
              <span className={`image-badge ${badgeModifier(image.status)}`}>
                <span className="image-badge__dot" aria-hidden="true" />
                {image.status}
              </span>
            </div>

            <p className="image-card__meta">
              {image.dimensions} · {image.sizeLabel}
            </p>
            <p className="image-card__counts">{formatAnnotationSummary(image)}</p>

            <div className="image-card__actions">
              <Link
                to={`/tasks/${taskId}/jobs/${jobId}/images/${image.id}/annotate?mode=${editorMode}`}
                className="image-card__editor-btn"
              >
                Open Editor
              </Link>
              <button
                type="button"
                className="image-card__delete-btn"
                onClick={() => setPendingDelete(image)}
              >
                Delete
              </button>
            </div>
          </article>
        ))}
      </div>

      {pendingDelete && (
        <div
          className="job-modal-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) setPendingDelete(null);
          }}
        >
          <div
            className="delete-confirm-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-image-title"
          >
            <h2 id="delete-image-title" className="delete-confirm-card__title">
              Delete Image?
            </h2>
            <p className="delete-confirm-card__desc">
              Bạn có chắc chắn muốn xóa ảnh &quot;{pendingDelete.filename}&quot;? Hành động này sẽ
              xóa vĩnh viễn tệp gốc và toàn bộ{' '}
              {pendingDelete.ocrCount + pendingDelete.faceCount} annotations liên quan, không thể
              hoàn tác.
            </p>
            <div className="delete-confirm-card__actions">
              <button
                type="button"
                className="delete-confirm-card__cancel"
                onClick={() => setPendingDelete(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="delete-confirm-card__confirm"
                onClick={confirmDelete}
              >
                Delete Image
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
