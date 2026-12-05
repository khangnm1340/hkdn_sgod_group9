import { Lock, LockOpen, Trash2 } from 'lucide-react';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type SyntheticEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  MIN_BOX_SIZE,
  clamp,
  clampBox,
  moveBox,
  normalizeDrawnBox,
  resizeBox,
  resolveEditorMode,
  type BoundingBox,
  type EditorMode,
  type ResizeHandle,
} from '../../lib/editor-utils';
import { getJobsSnapshot } from '../jobs/jobs-data';
import './AnnotatorEditorPage.css';

export type AnnotationStatus = 'in-progress' | 'completed';

export interface AnnotationItem extends BoundingBox {
  id: string;
  index: number;
  status: AnnotationStatus;
  locked: boolean;
  version: number;
}

export interface EditorImageMeta {
  id: string;
  url: string;
  fileName: string;
  width: number;
  height: number;
}

type DragInteraction =
  | {
      kind: 'move';
      id: string;
      startX: number;
      startY: number;
      origin: BoundingBox;
    }
  | {
      kind: 'resize';
      id: string;
      handle: ResizeHandle;
      origin: BoundingBox;
    }
  | {
      kind: 'draw';
      startX: number;
      startY: number;
      current: BoundingBox;
    };

const EMPTY_STAGE_WIDTH = 860;
const EMPTY_STAGE_HEIGHT = 540;
const ZOOM_STEP = 25;
const MIN_ZOOM = 50;
const MAX_ZOOM = 250;

function toPercentStyle(box: BoundingBox, imageWidth: number, imageHeight: number) {
  return {
    left: `${(box.x1 / imageWidth) * 100}%`,
    top: `${(box.y1 / imageHeight) * 100}%`,
    width: `${((box.x2 - box.x1) / imageWidth) * 100}%`,
    height: `${((box.y2 - box.y1) / imageHeight) * 100}%`,
  };
}

export function AnnotatorEditorPage() {
  const { taskId = '', jobId = '', imageId = '' } = useParams();
  const [searchParams] = useSearchParams();

  // Resolve editor domain from the current job first; URL query param serves as fallback
  const job = getJobsSnapshot().find((item) => item.id === jobId);
  const mode = resolveEditorMode(
    job?.labelType ?? job?.title,
    searchParams.get('mode') ?? searchParams.get('type'),
  );

  return (
    <AnnotatorEditorWorkspace
      key={`${taskId}-${jobId}-${imageId}-${mode}`}
      mode={mode}
      taskId={taskId}
      jobId={jobId}
      initialJobTitle={job?.title ?? null}
      imageId={imageId}
    />
  );
}

interface AnnotatorEditorWorkspaceProps {
  mode: EditorMode;
  taskId: string;
  jobId: string;
  initialJobTitle: string | null;
  imageId: string;
}

function AnnotatorEditorWorkspace({
  mode,
  taskId,
  jobId,
  initialJobTitle,
  imageId,
}: AnnotatorEditorWorkspaceProps) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const isFace = mode === 'face';
  const modeUpper = isFace ? 'FACE' : 'OCR';
  const modeTitle = isFace ? 'Face' : 'OCR';

  // Data slots to be hydrated from backend API
  const [jobTitle] = useState<string | null>(initialJobTitle);
  const [imageMeta, setImageMeta] = useState<EditorImageMeta | null>(null);
  const [imageIds] = useState<string[]>([]);
  const [annotations, setAnnotations] = useState<AnnotationItem[]>([]);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftCoords, setDraftCoords] = useState<BoundingBox | null>(null);
  const [isDrawMode, setIsDrawMode] = useState(false);
  const [activeFilter, setActiveFilter] = useState<'all' | 'label'>('label');
  const [zoom, setZoom] = useState(100);
  const [isSaved, setIsSaved] = useState(true);
  const [cursorPos, setCursorPos] = useState<{ x: number; y: number } | null>(null);
  const [interaction, setInteraction] = useState<DragInteraction | null>(null);
  const [fitSize, setFitSize] = useState({
    width: EMPTY_STAGE_WIDTH,
    height: EMPTY_STAGE_HEIGHT,
  });

  const viewportRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);

  const imageWidth = imageMeta?.width ?? 0;
  const imageHeight = imageMeta?.height ?? 0;
  const hasImage = Boolean(imageMeta?.url && imageWidth > 0 && imageHeight > 0);

  const currentImageIdx = imageIds.indexOf(imageId);
  const totalImages = imageIds.length;
  const displayIndex = currentImageIdx >= 0 ? currentImageIdx : 0;
  const prevImageId = currentImageIdx > 0 ? imageIds[currentImageIdx - 1] : null;
  const nextImageId =
    currentImageIdx >= 0 && currentImageIdx < totalImages - 1
      ? imageIds[currentImageIdx + 1]
      : null;

  // Keep the canvas fitted inside the fullscreen viewport without causing page scroll
  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;

    const targetW = imageWidth > 0 ? imageWidth : EMPTY_STAGE_WIDTH;
    const targetH = imageHeight > 0 ? imageHeight : EMPTY_STAGE_HEIGHT;

    const updateFit = () => {
      const rect = el.getBoundingClientRect();
      const availW = Math.max(280, rect.width - 96);
      const availH = Math.max(200, rect.height - 110);
      const scale = Math.min(availW / targetW, availH / targetH);
      setFitSize({
        width: Math.round(targetW * scale),
        height: Math.round(targetH * scale),
      });
    };

    updateFit();
    const observer = new ResizeObserver(updateFit);
    observer.observe(el);
    return () => observer.disconnect();
  }, [imageWidth, imageHeight]);

  const handleImageLoad = (event: SyntheticEvent<HTMLImageElement>) => {
    const { naturalWidth, naturalHeight } = event.currentTarget;
    if (
      naturalWidth > 0 &&
      naturalHeight > 0 &&
      (imageWidth !== naturalWidth || imageHeight !== naturalHeight)
    ) {
      setImageMeta((prev) =>
        prev ? { ...prev, width: naturalWidth, height: naturalHeight } : prev,
      );
    }
  };

  const selectedAnnotation = useMemo(
    () => annotations.find((item) => item.id === selectedId) ?? null,
    [annotations, selectedId],
  );

  const displayedCoords: BoundingBox | null = draftCoords ?? selectedAnnotation;

  const commitSave = useCallback(() => {
    if (hasImage && selectedAnnotation && !selectedAnnotation.locked && draftCoords) {
      const clamped = clampBox(draftCoords, imageWidth, imageHeight);
      setAnnotations((prev) =>
        prev.map((item) =>
          item.id === selectedAnnotation.id
            ? { ...item, ...clamped, version: item.version + 1 }
            : item,
        ),
      );
      setDraftCoords(null);
    }
    setIsSaved(true);
  }, [draftCoords, hasImage, imageHeight, imageWidth, selectedAnnotation]);

  const handleDeleteAnnotation = useCallback(
    (targetId: string) => {
      const target = annotations.find((item) => item.id === targetId);
      if (!target || target.locked) return;

      const remaining = annotations.filter((item) => item.id !== targetId);
      setAnnotations(remaining);
      if (selectedId === targetId) {
        setSelectedId(remaining[0]?.id ?? null);
        setDraftCoords(null);
      }
      setIsSaved(false);
    },
    [annotations, selectedId],
  );

  const handleToggleLock = (targetId: string) => {
    setAnnotations((prev) =>
      prev.map((item) => {
        if (item.id !== targetId) return item;
        const nextLocked = !item.locked;
        return {
          ...item,
          locked: nextLocked,
          status: nextLocked ? 'completed' : 'in-progress',
        };
      }),
    );
    if (selectedId === targetId) {
      setDraftCoords(null);
    }
    setIsSaved(false);
  };

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        commitSave();
        return;
      }

      const targetTag = (event.target as HTMLElement | null)?.tagName;
      if (targetTag === 'INPUT' || targetTag === 'TEXTAREA') return;

      const key = event.key.toLowerCase();
      if (key === 'r' && hasImage) {
        setIsDrawMode((prev) => !prev);
      } else if ((key === 'o' && !isFace) || (key === 'f' && isFace)) {
        setIsDrawMode(false);
      } else if (key === 'escape') {
        setIsDrawMode(false);
        setInteraction(null);
      } else if (
        (event.key === 'Delete' || event.key === 'Backspace') &&
        selectedAnnotation &&
        !selectedAnnotation.locked
      ) {
        event.preventDefault();
        handleDeleteAnnotation(selectedAnnotation.id);
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [commitSave, handleDeleteAnnotation, hasImage, isFace, selectedAnnotation]);

  const toImagePoint = (clientX: number, clientY: number) => {
    const rect = stageRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0 || rect.height === 0 || !hasImage) {
      return { x: 0, y: 0 };
    }
    const rawX = ((clientX - rect.left) / rect.width) * imageWidth;
    const rawY = ((clientY - rect.top) / rect.height) * imageHeight;
    return {
      x: clamp(Math.round(rawX), 0, imageWidth),
      y: clamp(Math.round(rawY), 0, imageHeight),
    };
  };

  const handleStagePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!hasImage || !isDrawMode || event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const pt = toImagePoint(event.clientX, event.clientY);
    setInteraction({
      kind: 'draw',
      startX: pt.x,
      startY: pt.y,
      current: { x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y },
    });
  };

  const handleBoxPointerDown = (
    event: ReactPointerEvent<HTMLDivElement>,
    item: AnnotationItem,
  ) => {
    if (!hasImage || isDrawMode) return;
    event.stopPropagation();
    setSelectedId(item.id);
    setDraftCoords(null);

    if (item.locked || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const pt = toImagePoint(event.clientX, event.clientY);
    setInteraction({
      kind: 'move',
      id: item.id,
      startX: pt.x,
      startY: pt.y,
      origin: { x1: item.x1, y1: item.y1, x2: item.x2, y2: item.y2 },
    });
  };

  const handleResizePointerDown = (
    event: ReactPointerEvent<HTMLButtonElement>,
    item: AnnotationItem,
    handle: ResizeHandle,
  ) => {
    event.stopPropagation();
    event.preventDefault();
    if (!hasImage || item.locked || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    setSelectedId(item.id);
    setDraftCoords(null);
    setInteraction({
      kind: 'resize',
      id: item.id,
      handle,
      origin: { x1: item.x1, y1: item.y1, x2: item.x2, y2: item.y2 },
    });
  };

  const handleStagePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!hasImage) return;
    const pt = toImagePoint(event.clientX, event.clientY);
    setCursorPos({
      x: clamp(pt.x, 0, imageWidth - 1),
      y: clamp(pt.y, 0, imageHeight - 1),
    });

    if (!interaction) return;

    if (interaction.kind === 'draw') {
      const nextBox = normalizeDrawnBox(
        interaction.startX,
        interaction.startY,
        pt.x,
        pt.y,
        imageWidth,
        imageHeight,
      );
      setInteraction({ ...interaction, current: nextBox });
      return;
    }

    if (interaction.kind === 'move') {
      const nextBox = moveBox(
        interaction.origin,
        pt.x - interaction.startX,
        pt.y - interaction.startY,
        imageWidth,
        imageHeight,
      );
      setAnnotations((prev) =>
        prev.map((item) => (item.id === interaction.id ? { ...item, ...nextBox } : item)),
      );
      setIsSaved(false);
      return;
    }

    if (interaction.kind === 'resize') {
      const nextBox = resizeBox(
        interaction.origin,
        interaction.handle,
        pt.x,
        pt.y,
        imageWidth,
        imageHeight,
      );
      setAnnotations((prev) =>
        prev.map((item) => (item.id === interaction.id ? { ...item, ...nextBox } : item)),
      );
      setIsSaved(false);
    }
  };

  const finishInteraction = () => {
    if (!interaction) return;

    if (interaction.kind === 'draw') {
      const { current } = interaction;
      if (
        current.x2 - current.x1 >= MIN_BOX_SIZE &&
        current.y2 - current.y1 >= MIN_BOX_SIZE
      ) {
        const nextIndex =
          annotations.reduce((max, item) => Math.max(max, item.index), 0) + 1;
        const newItem: AnnotationItem = {
          id: `${mode}-${crypto.randomUUID()}`,
          index: nextIndex,
          ...current,
          status: 'in-progress',
          locked: false,
          version: 1,
        };
        setAnnotations((prev) => [...prev, newItem]);
        setSelectedId(newItem.id);
        setDraftCoords(null);
        setIsDrawMode(false);
        setIsSaved(false);
      }
    }

    setInteraction(null);
  };

  const handleCoordInputChange = (field: keyof BoundingBox, rawValue: string) => {
    if (!selectedAnnotation || selectedAnnotation.locked) return;
    const parsed = Number.parseInt(rawValue, 10);
    const safeValue = Number.isNaN(parsed) ? 0 : parsed;
    const base = draftCoords ?? {
      x1: selectedAnnotation.x1,
      y1: selectedAnnotation.y1,
      x2: selectedAnnotation.x2,
      y2: selectedAnnotation.y2,
    };
    setDraftCoords({ ...base, [field]: safeValue });
    setIsSaved(false);
  };

  const navigateToImage = (targetImageId: string | null) => {
    if (!targetImageId) return;
    const suffix = searchParams.toString() ? `?${searchParams.toString()}` : '';
    navigate(`/tasks/${taskId}/jobs/${jobId}/images/${targetImageId}/annotate${suffix}`);
  };

  const stageStyle = {
    width: `${Math.round((fitSize.width * zoom) / 100)}px`,
    height: `${Math.round((fitSize.height * zoom) / 100)}px`,
  };

  const backLabel = jobTitle ?? (jobId ? `Job #${jobId}` : 'Back to Job');

  return (
    <div
      className={`annotator-editor annotator-editor--${mode}`}
      aria-label={`Annotator Editor — Annotator ${modeTitle}`}
    >
      {/* Topbar */}
      <header className="editor-topbar">
        <div className="editor-topbar__left">
          <Link
            to={`/tasks/${taskId}/jobs/${jobId}`}
            className="editor-btn editor-btn--back"
          >
            ← {backLabel}
          </Link>
          <span className="editor-topbar__filename">
            {imageMeta?.fileName ?? 'No image loaded'}
          </span>
          {hasImage ? (
            <span className="editor-topbar__dims">
              {imageWidth} × {imageHeight}
            </span>
          ) : null}
        </div>

        <div className="editor-topbar__center">
          <button
            type="button"
            className="editor-btn editor-btn--icon"
            title="Jump to first image"
            disabled={totalImages === 0}
            onClick={() => navigateToImage(imageIds[0] ?? null)}
          >
            {displayIndex}
          </button>
          <button
            type="button"
            className="editor-btn"
            disabled={!prevImageId}
            onClick={() => navigateToImage(prevImageId)}
          >
            ‹ Prev
          </button>
          <span className="editor-topbar__counter">
            {displayIndex} / {totalImages}
          </span>
          <button
            type="button"
            className="editor-btn"
            disabled={!nextImageId}
            onClick={() => navigateToImage(nextImageId)}
          >
            Next ›
          </button>

          <span className="editor-topbar__divider" aria-hidden="true">
            |
          </span>

          <button
            type="button"
            className="editor-btn editor-btn--icon"
            aria-label="Zoom out"
            disabled={zoom <= MIN_ZOOM}
            onClick={() => setZoom((z) => Math.max(MIN_ZOOM, z - ZOOM_STEP))}
          >
            −
          </button>
          <span className="editor-topbar__zoom-value">{zoom}%</span>
          <button
            type="button"
            className="editor-btn editor-btn--icon"
            aria-label="Zoom in"
            disabled={zoom >= MAX_ZOOM}
            onClick={() => setZoom((z) => Math.min(MAX_ZOOM, z + ZOOM_STEP))}
          >
            +
          </button>
          <button
            type="button"
            className="editor-btn"
            onClick={() => setZoom(100)}
          >
            Fit
          </button>
        </div>

        <div className="editor-topbar__right">
          <button
            type="button"
            className="editor-btn"
            title="Save annotations (Ctrl + S)"
            onClick={commitSave}
          >
            Ctrl + S
          </button>
          <span
            role="status"
            aria-live="polite"
            className={`editor-save-pill ${
              isSaved ? 'editor-save-pill--saved' : 'editor-save-pill--unsaved'
            }`}
          >
            {isSaved ? 'Saved' : 'Unsaved'}
          </span>
        </div>
      </header>

      {/* Main Workspace Body */}
      <div className="editor-body">
        {/* Left Toolbar — restricted strictly to the task/job's label type */}
        <aside className="editor-toolbar" aria-label="Annotation Tools">
          <button
            type="button"
            className={`editor-tool-btn editor-tool-btn--${mode}`}
            aria-pressed={!isDrawMode}
            title={`${modeTitle} select mode (${isFace ? 'F' : 'O'})`}
            onClick={() => setIsDrawMode(false)}
          >
            <span className="editor-tool-btn__key">{isFace ? 'F' : 'O'}</span>
            <span className="editor-tool-btn__label">{modeTitle}</span>
          </button>

          <button
            type="button"
            className={`editor-tool-btn${
              isDrawMode ? ' editor-tool-btn--active-draw' : ''
            }`}
            aria-pressed={isDrawMode}
            disabled={!hasImage}
            title={`Draw ${modeTitle} rectangle (R)`}
            onClick={() => setIsDrawMode((prev) => !prev)}
          >
            <span className="editor-tool-btn__rect-icon" aria-hidden="true" />
            <span className="editor-tool-btn__label">Rectangle</span>
          </button>
        </aside>

        {/* Dark Canvas Viewport */}
        <main className="editor-viewport" ref={viewportRef}>
          <div className="editor-stage-scroll">
            <div
              ref={stageRef}
              style={stageStyle}
              className={`editor-stage${isDrawMode ? ' editor-stage--drawing' : ''}`}
              onPointerDown={handleStagePointerDown}
              onPointerMove={handleStagePointerMove}
              onPointerUp={finishInteraction}
              onPointerCancel={finishInteraction}
              onPointerLeave={() => {
                if (!interaction) setCursorPos(null);
              }}
            >
              {imageMeta?.url ? (
                <img
                  src={imageMeta.url}
                  alt={imageMeta.fileName}
                  draggable={false}
                  className="editor-stage__img"
                  onLoad={handleImageLoad}
                />
              ) : (
                <div className="editor-stage__placeholder">No image loaded</div>
              )}

              {/* Annotation Bounding Boxes */}
              {hasImage
                ? annotations.map((item) => {
                    const isSelected = item.id === selectedId;
                    const boxToRender =
                      isSelected && draftCoords
                        ? clampBox(draftCoords, imageWidth, imageHeight)
                        : item;
                    const tagPrefix = isFace
                      ? item.locked
                        ? `FACE #${item.index}`
                        : `Face #${item.index}`
                      : `OCR #${item.index}`;
                    const tagStatus = item.locked ? 'Completed (Locked)' : 'In progress';

                    return (
                      <div
                        key={item.id}
                        style={toPercentStyle(boxToRender, imageWidth, imageHeight)}
                        className={[
                          'editor-bbox',
                          `editor-bbox--${mode}`,
                          isSelected ? 'editor-bbox--selected' : '',
                          item.locked ? 'editor-bbox--locked' : '',
                        ]
                          .filter(Boolean)
                          .join(' ')}
                        onPointerDown={(event) => handleBoxPointerDown(event, item)}
                        onPointerUp={finishInteraction}
                      >
                        <span className={`editor-bbox__tag editor-bbox__tag--${mode}`}>
                          {tagPrefix} · {tagStatus}
                        </span>

                        {isSelected && !item.locked
                          ? (['nw', 'ne', 'sw', 'se'] as const).map((handle) => (
                              <button
                                key={handle}
                                type="button"
                                aria-label={`Resize ${handle}`}
                                className={`editor-bbox__handle editor-bbox__handle--${handle}`}
                                onPointerDown={(event) =>
                                  handleResizePointerDown(event, item, handle)
                                }
                                onPointerUp={finishInteraction}
                              />
                            ))
                          : null}
                      </div>
                    );
                  })
                : null}

              {/* Rubber-band box while drawing */}
              {hasImage && interaction?.kind === 'draw' ? (
                <div
                  style={toPercentStyle(interaction.current, imageWidth, imageHeight)}
                  className={`editor-bbox editor-bbox--${mode} editor-bbox--selected editor-bbox--draft`}
                />
              ) : null}
            </div>
          </div>

          <div className="editor-coords-pill" aria-live="off">
            <span className="editor-coords-pill__cursor">
              Cursor:{' '}
              {cursorPos ? `(${cursorPos.x}, ${cursorPos.y}) px` : '(—, —) px'}
            </span>
            <span className="editor-coords-pill__bounds">
              {hasImage
                ? `Bounds: 0 ≤ x < ${imageWidth}, 0 ≤ y < ${imageHeight}`
                : 'Bounds: —'}
            </span>
          </div>
        </main>

        {/* Right Inspector Panel */}
        <aside className="editor-inspector" aria-label="Annotation Inspector">
          <div className="editor-filters">
            <button
              type="button"
              className={`editor-filter-pill editor-filter-pill--all${
                activeFilter === 'all' ? ' editor-filter-pill--active' : ''
              }`}
              onClick={() => setActiveFilter('all')}
            >
              All ({annotations.length})
            </button>
            <button
              type="button"
              className={`editor-filter-pill editor-filter-pill--${mode}${
                activeFilter === 'label' ? ' editor-filter-pill--active' : ''
              }`}
              onClick={() => setActiveFilter('label')}
            >
              <span className={`editor-dot editor-dot--${mode}`} aria-hidden="true" />
              {modeTitle} ({annotations.length})
            </button>
          </div>

          {/* Selected Annotation Card */}
          <div className="editor-selected-card">
            {selectedAnnotation && displayedCoords ? (
              <>
                <div className="editor-selected-card__header">
                  <h2 className="editor-selected-card__title">
                    Selected: {modeUpper} #{selectedAnnotation.index}
                  </h2>
                  <span
                    className={`editor-status-badge ${
                      selectedAnnotation.locked
                        ? 'editor-status-badge--completed'
                        : 'editor-status-badge--progress'
                    }`}
                  >
                    <span
                      className={`editor-dot ${
                        selectedAnnotation.locked
                          ? 'editor-dot--emerald'
                          : 'editor-dot--amber'
                      }`}
                      aria-hidden="true"
                    />
                    {selectedAnnotation.locked
                      ? 'Completed'
                      : `In Progress · v${selectedAnnotation.version}`}
                  </span>
                </div>

                <div className="editor-coords-grid">
                  {(['x1', 'y1', 'x2', 'y2'] as const).map((coord) => (
                    <label key={coord} className="editor-coord-field">
                      <span className="editor-coord-field__label">{coord}</span>
                      <input
                        type="number"
                        min={0}
                        max={coord.startsWith('x') ? imageWidth : imageHeight}
                        disabled={selectedAnnotation.locked}
                        value={displayedCoords[coord]}
                        className="editor-coord-field__input"
                        onChange={(event) =>
                          handleCoordInputChange(coord, event.target.value)
                        }
                      />
                    </label>
                  ))}
                </div>

                <div className="editor-selected-card__actions">
                  <button
                    type="button"
                    className="editor-save-btn"
                    disabled={selectedAnnotation.locked}
                    onClick={commitSave}
                  >
                    Save Changes
                  </button>
                  <button
                    type="button"
                    className="editor-delete-btn"
                    disabled={selectedAnnotation.locked}
                    onClick={() => handleDeleteAnnotation(selectedAnnotation.id)}
                  >
                    Delete
                  </button>
                </div>
              </>
            ) : (
              <p className="editor-selected-card__empty">
                No annotation selected.
              </p>
            )}
          </div>

          <h3 className="editor-list-heading">
            Annotations on Image ({annotations.length})
          </h3>

          <div className="editor-list">
            {annotations.length === 0 ? (
              <p className="editor-list__empty">No annotations on this image.</p>
            ) : (
              annotations.map((item) => {
                const isSelected = item.id === selectedId;
                const rowLabel = `#${item.index} · ${modeUpper}${
                  item.locked ? ' (Locked)' : ''
                }`;

                return (
                  <div
                    key={item.id}
                    role="button"
                    tabIndex={0}
                    className={`editor-list-item${
                      isSelected ? ' editor-list-item--selected' : ''
                    }`}
                    onClick={() => {
                      setSelectedId(item.id);
                      setDraftCoords(null);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        setSelectedId(item.id);
                        setDraftCoords(null);
                      }
                    }}
                  >
                    <span className="editor-list-item__label">{rowLabel}</span>

                    <div className="editor-list-item__controls">
                      <button
                        type="button"
                        className="editor-row-icon-btn"
                        aria-label={
                          item.locked
                            ? `Unlock ${modeUpper} #${item.index}`
                            : `Lock ${modeUpper} #${item.index}`
                        }
                        title={item.locked ? 'Unlock annotation' : 'Mark completed & lock'}
                        onClick={(event) => {
                          event.stopPropagation();
                          handleToggleLock(item.id);
                        }}
                      >
                        {item.locked ? (
                          <Lock size={14} aria-hidden="true" />
                        ) : (
                          <LockOpen size={14} aria-hidden="true" />
                        )}
                      </button>

                      <button
                        type="button"
                        className="editor-row-icon-btn editor-row-icon-btn--danger"
                        aria-label={`Delete ${modeUpper} #${item.index}`}
                        title={
                          item.locked
                            ? 'Unlock annotation before deleting'
                            : 'Delete annotation'
                        }
                        disabled={item.locked}
                        onClick={(event) => {
                          event.stopPropagation();
                          handleDeleteAnnotation(item.id);
                        }}
                      >
                        <Trash2 size={14} aria-hidden="true" />
                      </button>

                      <span
                        className={`editor-status-badge ${
                          item.locked
                            ? 'editor-status-badge--completed'
                            : 'editor-status-badge--progress'
                        }`}
                      >
                        {item.locked ? 'Completed' : 'In progress'}
                      </span>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
