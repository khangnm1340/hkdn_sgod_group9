import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Lock, LockOpen, Redo2, Trash2, Undo2, Wand2, X } from 'lucide-react';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type SyntheticEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { LatexPreview } from './LatexPreview';
import {
  getImageFileUrl,
  replaceImageAnnotationsApi,
  type BackendAnnotation,
  type SaveAnnotationInput,
} from '../../api/annotations';
import {
  invokeLambdaFunctionApi,
  invokeNativeFunctionApi,
  listLambdaFunctionsApi,
  listNativeFunctionsApi,
  type LambdaInferenceMetrics,
} from '../../api/ai';
import {
  getJobApi,
  getJobImageByOrdinalApi,
  getStoredJobStage,
  listImageQcEventsApi,
  listJobQcApi,
  setStoredJobStage,
  submitImageQcApi,
  updateJobApi,
  type BackendAILabelTag,
  type BackendJob,
} from '../../api/jobs';
import { getStoredTaskMode } from '../../api/tasks';
import { getApiErrorMessage } from '../../lib/api-client';
import { runOcrPipeline, runPaddleDetTesseractOcr, runTesseractOcr, runYoloFaceOnnx } from '@onnx/pipelines';
import { useAuth } from '../../lib/auth-context';
import {
  getJobOrgMeta,
  recordImageQc,
  saveJobOrgMeta,
  type JobOrgMeta,
} from '../../lib/org-store';
import {
  MIN_BOX_SIZE,
  clamp,
  clampBox,
  createHistory,
  moveBox,
  normalizeAnnotationLabel,
  normalizeDrawnBox,
  pushHistory,
  redoHistory,
  resizeBox,
  resolveEditorMode,
  undoHistory,
  type BoundingBox,
  type EditorMode,
  type HistoryState,
  type ResizeHandle,
} from '../../lib/editor-utils';
import './AnnotatorEditorPage.css';

export type AnnotationStatus = 'in-progress' | 'approved' | 'rejected';

const ANNOTATION_STATUS_META: Record<
  AnnotationStatus,
  { label: string; badgeClass: string; dotClass: string }
> = {
  'in-progress': {
    label: 'In progress',
    badgeClass: 'editor-status-badge--progress',
    dotClass: 'editor-dot--amber',
  },
  approved: {
    label: 'Approved',
    badgeClass: 'editor-status-badge--approved',
    dotClass: 'editor-dot--emerald',
  },
  rejected: {
    label: 'Rejected',
    badgeClass: 'editor-status-badge--rejected',
    dotClass: 'editor-dot--rose',
  },
};

export interface AnnotationItem extends BoundingBox {
  id: string;
  index: number;
  label: string;
  text: string;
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
    snapshotBefore: AnnotationItem[];
  }
  | {
    kind: 'resize';
    id: string;
    handle: ResizeHandle;
    origin: BoundingBox;
    snapshotBefore: AnnotationItem[];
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

function mapBackendAnnotations(
  rows: BackendAnnotation[],
  mode: EditorMode,
): AnnotationItem[] {
  const defaultLabel = mode === 'face' ? 'Face' : 'OCR';
  return rows.map((row, idx) => {
    const [x, y, w, h] = row.bbox;
    const x1 = Math.round(x);
    const y1 = Math.round(y);
    const x2 = Math.round(x + w);
    const y2 = Math.round(y + h);
    return {
      id: row.id,
      index: idx + 1,
      x1,
      y1,
      x2,
      y2,
      label: defaultLabel,
      text: mode === 'ocr' ? (row.text_value ?? row.transcription ?? '') : '',
      status: 'in-progress',
      locked: false,
      version: 1,
    };
  });
}

function toPercentStyle(box: BoundingBox, imageWidth: number, imageHeight: number) {
  return {
    left: `${(box.x1 / imageWidth) * 100}%`,
    top: `${(box.y1 / imageHeight) * 100}%`,
    width: `${((box.x2 - box.x1) / imageWidth) * 100}%`,
    height: `${((box.y2 - box.y1) / imageHeight) * 100}%`,
  };
}

export function AnnotatorEditorPage() {
  const { taskId = '', jobId = '' } = useParams();
  const [searchParams] = useSearchParams();

  const {
    data: jobData,
    isLoading: isJobLoading,
    error: jobError,
  } = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => getJobApi(jobId),
    enabled: Boolean(jobId),
  });

  const rawOrdinal = searchParams.get('ordinal');
  const parsedOrdinal = rawOrdinal !== null ? Number.parseInt(rawOrdinal, 10) : Number.NaN;
  const activeOrdinal =
    Number.isInteger(parsedOrdinal) && parsedOrdinal >= 0
      ? parsedOrdinal
      : (jobData?.resume_ordinal ?? 0);

  const rawPrioritizeTag = searchParams.get('prioritize_tag');
  const prioritizeTag: BackendAILabelTag | undefined =
    rawPrioritizeTag === 'return' || rawPrioritizeTag === 'correct'
      ? rawPrioritizeTag
      : undefined;

  const hasJobImages = (jobData?.image_count ?? 0) > 0;

  const {
    data: ordinalData,
    isLoading: isImageLoading,
    error: imageError,
  } = useQuery({
    queryKey: ['job-image-ordinal', jobId, activeOrdinal, prioritizeTag ?? 'default'],
    queryFn: () => getJobImageByOrdinalApi(jobId, activeOrdinal, prioritizeTag),
    enabled: Boolean(jobId) && Boolean(jobData) && hasJobImages,
  });

  const resolvedTaskId = taskId || jobData?.task.id || ordinalData?.task_id || '';
  const taskName = jobData?.task.name;
  const mode = resolveEditorMode(
    searchParams.get('mode') ?? searchParams.get('type'),
    getStoredTaskMode(resolvedTaskId, taskName),
  );

  // Persist last opened image for backend resume_ordinal support
  useEffect(() => {
    const openedImageId = ordinalData?.image.id;
    if (!jobId || !openedImageId || jobData?.last_image_id === openedImageId) return;
    void updateJobApi(jobId, { last_image_id: openedImageId }).catch(() => {
      // non-fatal if resume position update fails
    });
  }, [jobId, jobData?.last_image_id, ordinalData?.image.id]);

  if (isJobLoading || (hasJobImages && isImageLoading)) {
    return (
      <div className="annotator-editor" style={{ padding: '32px', color: '#e2e8f0' }}>
        Loading job images...
      </div>
    );
  }

  const loadError = jobError ?? imageError;
  if (loadError) {
    return (
      <div className="annotator-editor" style={{ padding: '32px', color: '#fca5a5' }}>
        <p>{getApiErrorMessage(loadError, 'Failed to load job images.')}</p>
        <Link to={resolvedTaskId ? `/tasks/${resolvedTaskId}/jobs` : '/jobs'} className="editor-btn">
          ← Back to Jobs
        </Link>
      </div>
    );
  }

  const activeImage = ordinalData?.image ?? null;
  const initialImageMeta: EditorImageMeta | null = activeImage
    ? {
        id: activeImage.id,
        fileName: activeImage.filename,
        width: activeImage.width,
        height: activeImage.height,
        url: getImageFileUrl(activeImage.id),
      }
    : null;

  const initialAnnotations = ordinalData
    ? mapBackendAnnotations(ordinalData.annotations, mode)
    : [];

  const jobTitle = jobData
    ? `${jobData.task.name} — Job #${jobData.seq}`
    : null;

  const workspaceKey = `${resolvedTaskId}-${jobId}-${activeImage?.id ?? 'none'}-${activeOrdinal}-${prioritizeTag ?? 'default'}-${mode}`;

  return (
    <AnnotatorEditorWorkspace
      key={workspaceKey}
      mode={mode}
      taskId={resolvedTaskId}
      jobId={jobId}
      jobData={jobData ?? null}
      initialJobTitle={jobTitle}
      ordinal={ordinalData?.ordinal ?? 0}
      totalImages={ordinalData?.total_images ?? 0}
      previousOrdinal={ordinalData?.previous_ordinal ?? null}
      nextOrdinal={ordinalData?.next_ordinal ?? null}
      prioritizeTag={prioritizeTag}
      aiTag={activeImage?.ai_tag ?? null}
      initialImageMeta={initialImageMeta}
      initialAnnotations={initialAnnotations}
    />
  );
}

interface AnnotatorEditorWorkspaceProps {
  mode: EditorMode;
  taskId: string;
  jobId: string;
  jobData: BackendJob | null;
  initialJobTitle: string | null;
  ordinal: number;
  totalImages: number;
  previousOrdinal: number | null;
  nextOrdinal: number | null;
  prioritizeTag?: BackendAILabelTag;
  aiTag: BackendAILabelTag | null;
  initialImageMeta: EditorImageMeta | null;
  initialAnnotations: AnnotationItem[];
}

function AnnotatorEditorWorkspace({
  mode,
  taskId,
  jobId,
  jobData,
  initialJobTitle,
  ordinal,
  totalImages,
  previousOrdinal,
  nextOrdinal,
  prioritizeTag,
  aiTag,
  initialImageMeta,
  initialAnnotations,
}: AnnotatorEditorWorkspaceProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const { user } = useAuth();

  const isOrgJob = Boolean(jobData?.organization_id);
  const isAiJob = isOrgJob && jobData?.mode === 'ai_label';
  const showAiTagControls = isAiJob || aiTag !== null || Boolean(prioritizeTag);
  const [localJobStage, setLocalJobStage] = useState(() =>
    jobId ? getStoredJobStage(jobId) : 'annotation',
  );
  const jobStage = isOrgJob ? (jobData?.stage ?? 'annotation') : localJobStage;

  const jobQcQuery = useQuery({
    queryKey: ['job-qc', jobId],
    queryFn: () => listJobQcApi(jobId),
    enabled: isOrgJob && !isAiJob && Boolean(jobId),
  });
  const imageQcEventsQuery = useQuery({
    queryKey: ['image-qc-events', jobId, initialImageMeta?.id],
    queryFn: () => listImageQcEventsApi(jobId, initialImageMeta!.id),
    enabled: isOrgJob && !isAiJob && Boolean(jobId) && Boolean(initialImageMeta?.id),
  });

  const [jobOrgMeta, setJobOrgMeta] = useState<JobOrgMeta>(() => getJobOrgMeta(jobId));
  const localCurrentQc = initialImageMeta
    ? jobOrgMeta.qcByImage[initialImageMeta.id] ?? null
    : null;
  const backendQcImage = initialImageMeta
    ? jobQcQuery.data?.find((img) => img.id === initialImageMeta.id) ?? null
    : null;
  const latestBackendQcEvent =
    imageQcEventsQuery.data && imageQcEventsQuery.data.length > 0
      ? imageQcEventsQuery.data[imageQcEventsQuery.data.length - 1]
      : null;

  const currentQcStatus = isOrgJob
    ? (backendQcImage?.qc_status ?? 'pending')
    : (localCurrentQc?.status ?? 'pending');
  const currentQcComment = isOrgJob
    ? (latestBackendQcEvent?.comment ?? '')
    : (localCurrentQc?.comment ?? '');

  const [qcComment, setQcComment] = useState(localCurrentQc?.comment ?? '');
  const [qcError, setQcError] = useState<string | null>(null);
  const [isQcBusy, setIsQcBusy] = useState(false);

  const handleImageQc = async (decision: 'accepted' | 'rejected' | 'resubmitted') => {
    if (!imageMeta) return;
    setQcError(null);
    if (isOrgJob) {
      if (decision === 'rejected' && !qcComment.trim()) {
        setQcError('QC comment is required when rejecting an image.');
        return;
      }
      setIsQcBusy(true);
      try {
        await submitImageQcApi(jobId, imageMeta.id, {
          decision,
          comment: decision === 'rejected' ? qcComment.trim() : '',
        });
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['job-qc', jobId] }),
          queryClient.invalidateQueries({ queryKey: ['image-qc-events', jobId, imageMeta.id] }),
          queryClient.invalidateQueries({ queryKey: ['job', jobId] }),
          queryClient.invalidateQueries({ queryKey: ['jobs'] }),
        ]);
      } catch (err) {
        setQcError(getApiErrorMessage(err, 'Failed to save QC decision.'));
      } finally {
        setIsQcBusy(false);
      }
      return;
    }

    if (decision === 'resubmitted') return;
    try {
      const updated = recordImageQc(jobOrgMeta, {
        imageId: imageMeta.id,
        ordinal,
        status: decision,
        comment: qcComment,
        reviewer: user?.email ?? 'reviewer',
      });
      saveJobOrgMeta(jobId, updated);
      setJobOrgMeta(updated);
      if (decision === 'rejected' && jobStage === 'validation') {
        setStoredJobStage(jobId, 'annotation');
        setLocalJobStage('annotation');
      }
    } catch (err) {
      setQcError(err instanceof Error ? err.message : 'Failed to save QC decision.');
    }
  };

  const isFace = mode === 'face';
  const modeTitle = isFace ? 'Face' : 'OCR';
  const labelPresets = isFace
    ? ['Face', 'Profile Face', 'Blurred Face']
    : ['OCR', 'Sign Text', 'License Plate'];

  const [jobTitle] = useState<string | null>(initialJobTitle);
  const [imageMeta, setImageMeta] = useState<EditorImageMeta | null>(initialImageMeta);
  const [history, setHistory] = useState<HistoryState<AnnotationItem[]>>(() =>
    createHistory(initialAnnotations),
  );
  const annotations = history.present;
  const canUndo = history.past.length > 0;
  const canRedo = history.future.length > 0;

  const [selectedId, setSelectedId] = useState<string | null>(
    initialAnnotations[0]?.id ?? null,
  );
  const [draftCoords, setDraftCoords] = useState<BoundingBox | null>(null);
  const [draftLabel, setDraftLabel] = useState<string | null>(null);
  const [draftText, setDraftText] = useState<string | null>(null);
  const [isDrawMode, setIsDrawMode] = useState(false);
  const [activeFilter, setActiveFilter] = useState<string>('all');
  const [zoom, setZoom] = useState(100);
  const [isSaved, setIsSaved] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [isAiPopoverOpen, setIsAiPopoverOpen] = useState(false);
  const [isRunningAi, setIsRunningAi] = useState(false);
  const [aiModelId, setAiModelId] = useState('');
  const [saveAiToDb, setSaveAiToDb] = useState(false);
  const [aiMetrics, setAiMetrics] = useState<LambdaInferenceMetrics | null>(null);

  const { data: lambdaModels = [] } = useQuery({
    queryKey: ['lambda-functions'],
    queryFn: listLambdaFunctionsApi,
  });

  const { data: nativeFunctions = [] } = useQuery({
    queryKey: ['native-functions'],
    queryFn: listNativeFunctionsApi,
  });

  useEffect(() => {
    if (!aiModelId) {
      if (lambdaModels.length > 0) {
        setAiModelId(`lambda:${lambdaModels[0].id}`);
      } else if (nativeFunctions.length > 0) {
        setAiModelId(`native:${nativeFunctions[0].id}`);
      }
    }
  }, [lambdaModels, nativeFunctions, aiModelId]);
  const [cursorPos, setCursorPos] = useState<{ x: number; y: number } | null>(null);
  const [interaction, setInteraction] = useState<DragInteraction | null>(null);
  const [fitSize, setFitSize] = useState({
    width: EMPTY_STAGE_WIDTH,
    height: EMPTY_STAGE_HEIGHT,
  });

  const viewportRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const ocrTextRef = useRef<HTMLTextAreaElement>(null);

  const imageWidth = imageMeta?.width ?? 0;
  const imageHeight = imageMeta?.height ?? 0;
  const hasImage = Boolean(imageMeta?.url && imageWidth > 0 && imageHeight > 0);

  const [draftJump, setDraftJump] = useState<string | null>(null);
  const displayIndex = totalImages > 0 ? ordinal + 1 : 0;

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
  const displayedLabel = draftLabel ?? selectedAnnotation?.label ?? modeTitle;
  const displayedText = draftText ?? selectedAnnotation?.text ?? '';

  const distinctLabels = useMemo(() => {
    const set = new Set<string>([modeTitle]);
    for (const item of annotations) set.add(item.label);
    return [...set];
  }, [annotations, modeTitle]);

  const filteredAnnotations = useMemo(
    () =>
      activeFilter === 'all'
        ? annotations
        : annotations.filter((item) => item.label === activeFilter),
    [activeFilter, annotations],
  );

  const applyAnnotationsChange = useCallback((next: AnnotationItem[]) => {
    setHistory((prev) => pushHistory(prev, next));
    setIsSaved(false);
  }, []);

  const handleUndo = useCallback(() => {
    setHistory((prev) => {
      if (prev.past.length === 0) return prev;
      const nextState = undoHistory(prev);
      setSelectedId((curr) =>
        curr && nextState.present.some((item) => item.id === curr)
          ? curr
          : (nextState.present[nextState.present.length - 1]?.id ?? null),
      );
      return nextState;
    });
    setDraftCoords(null);
    setDraftLabel(null);
    setDraftText(null);
    setInteraction(null);
    setIsSaved(false);
  }, []);

  const handleRedo = useCallback(() => {
    setHistory((prev) => {
      if (prev.future.length === 0) return prev;
      const nextState = redoHistory(prev);
      setSelectedId((curr) =>
        curr && nextState.present.some((item) => item.id === curr)
          ? curr
          : (nextState.present[nextState.present.length - 1]?.id ?? null),
      );
      return nextState;
    });
    setDraftCoords(null);
    setDraftLabel(null);
    setDraftText(null);
    setInteraction(null);
    setIsSaved(false);
  }, []);

  const commitRelabel = useCallback(
    (rawLabel?: string) => {
      if (!selectedAnnotation || selectedAnnotation.locked) return;
      const candidate = rawLabel ?? draftLabel;
      if (candidate === null || candidate === undefined) return;
      const nextLabel = normalizeAnnotationLabel(candidate, selectedAnnotation.label);
      setDraftLabel(null);
      if (nextLabel === selectedAnnotation.label) return;
      applyAnnotationsChange(
        annotations.map((item) =>
          item.id === selectedAnnotation.id
            ? { ...item, label: nextLabel, version: item.version + 1 }
            : item,
        ),
      );
    },
    [annotations, applyAnnotationsChange, draftLabel, selectedAnnotation],
  );

  const commitText = useCallback(
    (rawText?: string): AnnotationItem[] => {
      if (!selectedAnnotation || selectedAnnotation.locked) return annotations;
      const candidate = rawText ?? draftText;
      if (candidate === null || candidate === undefined) return annotations;
      setDraftText(null);
      if (candidate === selectedAnnotation.text) return annotations;
      const next = annotations.map((item) =>
        item.id === selectedAnnotation.id
          ? { ...item, text: candidate, version: item.version + 1 }
          : item,
      );
      applyAnnotationsChange(next);
      return next;
    },
    [annotations, applyAnnotationsChange, draftText, selectedAnnotation],
  );

  const handleRunAiOnImage = useCallback(async () => {
    if (!imageMeta?.id || !aiModelId) return;
    setIsRunningAi(true);
    setSaveError(null);
    try {
      const isBrowser = aiModelId.startsWith('browser:');
      const isNative = aiModelId.startsWith('native:');
      const rawId = aiModelId.replace(/^(lambda|native|browser):/, '');
      const res = isBrowser
        ? rawId === 'ocr'
          ? await runOcrPipeline(imageMeta.url)
          : rawId === 'paddle-tesseract'
            ? await runPaddleDetTesseractOcr(imageMeta.url)
            : rawId === 'tesseract'
              ? await runTesseractOcr(imageMeta.url)
              : await runYoloFaceOnnx(imageMeta.url)
        : isNative
          ? await invokeNativeFunctionApi(rawId, {
              imageId: imageMeta.id,
              saveToDb: saveAiToDb,
            })
          : await invokeLambdaFunctionApi(rawId, {
              imageId: imageMeta.id,
              saveToDb: saveAiToDb,
            });
      setAiMetrics(res.metrics ?? null);

      const newItems: AnnotationItem[] = [];
      res.annotations.forEach((d, idx) => {
        let x1 = 0;
        let y1 = 0;
        let x2 = 0;
        let y2 = 0;

        if (Array.isArray(d.bbox) && d.bbox.length >= 4) {
          x1 = d.bbox[0];
          y1 = d.bbox[1];
          x2 = d.bbox[0] + d.bbox[2];
          y2 = d.bbox[1] + d.bbox[3];
        } else if (Array.isArray(d.points) && d.points.length >= 2 && Array.isArray(d.points[0])) {
          const pts = d.points as number[][];
          const xs = pts.map((p) => p[0]);
          const ys = pts.map((p) => p[1]);
          x1 = Math.min(...xs);
          y1 = Math.min(...ys);
          x2 = Math.max(...xs);
          y2 = Math.max(...ys);
        } else {
          return;
        }

        const w = Math.max(MIN_BOX_SIZE, x2 - x1);
        const h = Math.max(MIN_BOX_SIZE, y2 - y1);
        const text = d.transcription ?? ('text' in d ? d.text : undefined) ?? '';
        const itemKind = 'kind' in d && d.kind === 'face' ? 'face' : 'ocr';

        newItems.push({
          id: d.id || `ai-${Date.now()}-${idx}`,
          index: (saveAiToDb ? 0 : annotations.length) + newItems.length + 1,
          label: d.label || itemKind,
          text,
          status: 'in-progress',
          version: 1,
          x1,
          y1,
          x2: x1 + w,
          y2: y1 + h,
          locked: false,
        });
      });

      if (saveAiToDb) {
        applyAnnotationsChange(newItems);
        setIsSaved(true);
        await queryClient.invalidateQueries({ queryKey: ['job-image'] });
      } else if (newItems.length > 0) {
        applyAnnotationsChange([...annotations, ...newItems]);
      }

      if (newItems.length > 0) {
        setSelectedId(newItems[0].id);
      }
    } catch (err) {
      setSaveError(getApiErrorMessage(err, 'AI auto-annotate failed.'));
    } finally {
      setIsRunningAi(false);
    }
  }, [aiModelId, annotations, applyAnnotationsChange, imageMeta?.id, queryClient, saveAiToDb]);

  const commitSave = useCallback(async () => {
    let toPersist = annotations;
    if (hasImage && selectedAnnotation && !selectedAnnotation.locked) {
      const nextCoords = draftCoords
        ? clampBox(draftCoords, imageWidth, imageHeight)
        : null;
      const nextLabel =
        draftLabel !== null
          ? normalizeAnnotationLabel(draftLabel, selectedAnnotation.label)
          : selectedAnnotation.label;
      const nextText = draftText !== null ? draftText : selectedAnnotation.text;
      const coordsChanged =
        nextCoords !== null &&
        (nextCoords.x1 !== selectedAnnotation.x1 ||
          nextCoords.y1 !== selectedAnnotation.y1 ||
          nextCoords.x2 !== selectedAnnotation.x2 ||
          nextCoords.y2 !== selectedAnnotation.y2);
      const labelChanged = nextLabel !== selectedAnnotation.label;
      const textChanged = nextText !== selectedAnnotation.text;

      if (coordsChanged || labelChanged || textChanged) {
        toPersist = annotations.map((item) =>
          item.id === selectedAnnotation.id
            ? {
                ...item,
                ...(nextCoords ?? {}),
                label: nextLabel,
                text: nextText,
                version: item.version + 1,
              }
            : item,
        );
        applyAnnotationsChange(toPersist);
      }
      setDraftCoords(null);
      setDraftLabel(null);
      setDraftText(null);
    }

    if (!imageMeta?.id) {
      setIsSaved(true);
      return;
    }

    setSaveError(null);
    setIsSaving(true);
    try {
      const payload: SaveAnnotationInput[] = toPersist.map((item) => {
        const clamped = clampBox(item, imageWidth, imageHeight);
        return {
          kind: mode,
          shape_type: 'rectangle',
          bbox: [
            clamped.x1,
            clamped.y1,
            Math.max(1, clamped.x2 - clamped.x1),
            Math.max(1, clamped.y2 - clamped.y1),
          ],
          text_value: mode === 'ocr' ? item.text : null,
        };
      });
      await replaceImageAnnotationsApi(imageMeta.id, payload);
      setIsSaved(true);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['job-image-ordinal', jobId] }),
        queryClient.invalidateQueries({ queryKey: ['job', jobId] }),
        queryClient.invalidateQueries({ queryKey: ['jobs'] }),
        queryClient.invalidateQueries({ queryKey: ['tasks'] }),
      ]);
    } catch (err) {
      setSaveError(getApiErrorMessage(err, 'Failed to save annotations.'));
      setIsSaved(false);
    } finally {
      setIsSaving(false);
    }
  }, [
    annotations,
    applyAnnotationsChange,
    draftCoords,
    draftLabel,
    draftText,
    hasImage,
    imageHeight,
    imageMeta,
    imageWidth,
    jobId,
    mode,
    queryClient,
    selectedAnnotation,
  ]);

  const handleDeleteAnnotation = useCallback(
    (targetId: string) => {
      const target = annotations.find((item) => item.id === targetId);
      if (!target || target.locked) return;

      const remaining = annotations.filter((item) => item.id !== targetId);
      applyAnnotationsChange(remaining);
      if (selectedId === targetId) {
        setSelectedId(remaining[0]?.id ?? null);
        setDraftCoords(null);
        setDraftLabel(null);
        setDraftText(null);
      }
    },
    [annotations, applyAnnotationsChange, selectedId],
  );

  const handleStatusChange = (targetId: string, nextStatus: AnnotationStatus) => {
    const nextLocked = nextStatus === 'approved';
    applyAnnotationsChange(
      annotations.map((item) =>
        item.id === targetId
          ? { ...item, status: nextStatus, locked: nextLocked }
          : item,
      ),
    );
    if (selectedId === targetId) {
      setDraftCoords(null);
      setDraftLabel(null);
      setDraftText(null);
    }
  };

  const handleToggleLock = (targetId: string) => {
    const target = annotations.find((item) => item.id === targetId);
    if (!target) return;
    handleStatusChange(targetId, target.locked ? 'in-progress' : 'approved');
  };

  const navigateToOrdinal = useCallback((targetOrdinal: number | null) => {
    if (targetOrdinal === null || targetOrdinal < 0) return;
    const nextParams = new URLSearchParams(searchParams);
    nextParams.set('ordinal', String(targetOrdinal));
    navigate(`/tasks/${taskId}/jobs/${jobId}?${nextParams.toString()}`);
  }, [jobId, navigate, searchParams, taskId]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase();
      const hasModifier = event.ctrlKey || event.metaKey;

      if (hasModifier && key === 's') {
        event.preventDefault();
        void commitSave();
        return;
      }

      const target = event.target instanceof Element ? event.target : null;
      if (
        target?.closest('input, textarea, select, [role="textbox"], [role="slider"]') ||
        (target instanceof HTMLElement && target.isContentEditable)
      ) {
        return;
      }

      if (key === 'arrowleft' || key === 'arrowright') {
        if (
          event.defaultPrevented || event.isComposing || event.repeat ||
          hasModifier || event.altKey || event.shiftKey ||
          isSaving || interaction || isAiPopoverOpen ||
          target?.closest('dialog[open], [role="dialog"]')
        ) return;

        const targetOrdinal = key === 'arrowleft' ? previousOrdinal : nextOrdinal;
        if (targetOrdinal !== null) {
          event.preventDefault();
          navigateToOrdinal(targetOrdinal);
        }
        return;
      }

      if (hasModifier && key === 'z') {
        event.preventDefault();
        if (event.shiftKey) handleRedo();
        else handleUndo();
        return;
      }
      if (hasModifier && key === 'y') {
        event.preventDefault();
        handleRedo();
        return;
      }

      if (key === 'r' && hasImage) {
        setIsDrawMode((prev) => !prev);
      } else if ((key === 'o' && !isFace) || (key === 'f' && isFace)) {
        setIsDrawMode(false);
      } else if (key === 'escape') {
        setIsDrawMode(false);
        setInteraction((curr) => {
          if (curr && (curr.kind === 'move' || curr.kind === 'resize')) {
            setHistory((prev) => ({ ...prev, present: curr.snapshotBefore }));
          }
          return null;
        });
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
  }, [
    commitSave,
    handleDeleteAnnotation,
    handleRedo,
    handleUndo,
    hasImage,
    isFace,
    interaction,
    isAiPopoverOpen,
    isSaving,
    navigateToOrdinal,
    nextOrdinal,
    previousOrdinal,
    selectedAnnotation,
  ]);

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
    if (!hasImage || event.button !== 0) return;
    commitText();
    if (!isDrawMode) {
      setSelectedId(null);
      setDraftCoords(null);
      setDraftLabel(null);
      return;
    }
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
    const latestAnnotations = commitText();
    setSelectedId(item.id);
    setDraftCoords(null);
    setDraftLabel(null);

    if (item.locked || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const pt = toImagePoint(event.clientX, event.clientY);
    setInteraction({
      kind: 'move',
      id: item.id,
      startX: pt.x,
      startY: pt.y,
      origin: { x1: item.x1, y1: item.y1, x2: item.x2, y2: item.y2 },
      snapshotBefore: latestAnnotations,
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
    const latestAnnotations = commitText();
    event.currentTarget.setPointerCapture(event.pointerId);
    setSelectedId(item.id);
    setDraftCoords(null);
    setDraftLabel(null);
    setInteraction({
      kind: 'resize',
      id: item.id,
      handle,
      origin: { x1: item.x1, y1: item.y1, x2: item.x2, y2: item.y2 },
      snapshotBefore: latestAnnotations,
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
      setHistory((prev) => ({
        ...prev,
        present: prev.present.map((item) =>
          item.id === interaction.id ? { ...item, ...nextBox } : item,
        ),
      }));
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
      setHistory((prev) => ({
        ...prev,
        present: prev.present.map((item) =>
          item.id === interaction.id ? { ...item, ...nextBox } : item,
        ),
      }));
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
          label: modeTitle,
          text: '',
          ...current,
          status: 'in-progress',
          locked: false,
          version: 1,
        };
        applyAnnotationsChange([...annotations, newItem]);
        setSelectedId(newItem.id);
        setDraftCoords(null);
        setDraftLabel(null);
        setDraftText(null);
        setIsDrawMode(false);
        if (!isFace) {
          requestAnimationFrame(() => ocrTextRef.current?.focus());
        }
      }
    } else if (interaction.kind === 'move' || interaction.kind === 'resize') {
      const updated = annotations.find((item) => item.id === interaction.id);
      const changed =
        updated &&
        (updated.x1 !== interaction.origin.x1 ||
          updated.y1 !== interaction.origin.y1 ||
          updated.x2 !== interaction.origin.x2 ||
          updated.y2 !== interaction.origin.y2);
      if (changed) {
        const bumped = annotations.map((item) =>
          item.id === interaction.id ? { ...item, version: item.version + 1 } : item,
        );
        setHistory((prev) =>
          pushHistory({ ...prev, present: interaction.snapshotBefore }, bumped),
        );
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

  const handlePrioritizeTagChange = (value: string) => {
    const nextParams = new URLSearchParams(searchParams);
    if (value === 'return' || value === 'correct') {
      nextParams.set('prioritize_tag', value);
    } else {
      nextParams.delete('prioritize_tag');
    }
    nextParams.set('ordinal', '0');
    navigate(`/tasks/${taskId}/jobs/${jobId}?${nextParams.toString()}`);
  };

  const commitJump = () => {
    if (draftJump === null) return;
    const raw = draftJump.trim();
    setDraftJump(null);
    if (!raw || totalImages <= 0) return;
    const parsed = Number.parseInt(raw, 10);
    if (!Number.isInteger(parsed)) return;
    const targetOrdinal = clamp(parsed, 1, totalImages) - 1;
    if (targetOrdinal !== ordinal) {
      navigateToOrdinal(targetOrdinal);
    }
  };

  const stageStyle: CSSProperties & { '--annotation-frame-color'?: string } = {
    width: `${Math.round((fitSize.width * zoom) / 100)}px`,
    height: `${Math.round((fitSize.height * zoom) / 100)}px`,
    '--annotation-frame-color': jobData?.task.annotation_color ?? undefined,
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
            to={taskId ? `/tasks/${taskId}/jobs` : '/jobs'}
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
          {showAiTagControls ? (
            <span
              className="editor-topbar__dims"
              style={{
                color:
                  aiTag === 'correct'
                    ? '#86efac'
                    : aiTag === 'return'
                      ? '#fca5a5'
                      : '#cbd5e1',
                fontWeight: 600,
              }}
            >
              AI: {aiTag ?? 'pending'}
            </span>
          ) : null}
        </div>

        <div className="editor-topbar__center">
          <input
            type="text"
            inputMode="numeric"
            aria-label="Jump to image number"
            title={
              totalImages > 0
                ? `Enter image number (1–${totalImages}) and press Enter`
                : 'No images'
            }
            className="editor-jump-input"
            disabled={totalImages === 0}
            value={draftJump ?? String(displayIndex)}
            onFocus={(event) => {
              setDraftJump(String(displayIndex));
              event.currentTarget.select();
            }}
            onChange={(event) => {
              setDraftJump(event.target.value.replace(/[^0-9]/g, ''));
            }}
            onBlur={commitJump}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                commitJump();
                event.currentTarget.blur();
              } else if (event.key === 'Escape') {
                setDraftJump(null);
                event.currentTarget.blur();
              }
            }}
          />
          <button
            type="button"
            className="editor-btn"
            title="Previous image (←)"
            aria-keyshortcuts="ArrowLeft"
            disabled={previousOrdinal === null}
            onClick={() => navigateToOrdinal(previousOrdinal)}
          >
            ‹ Prev
          </button>
          <span className="editor-topbar__counter">
            {displayIndex} / {totalImages}
          </span>
          <button
            type="button"
            className="editor-btn"
            title="Next image (→)"
            aria-keyshortcuts="ArrowRight"
            disabled={nextOrdinal === null}
            onClick={() => navigateToOrdinal(nextOrdinal)}
          >
            Next ›
          </button>

          {showAiTagControls ? (
            <select
              aria-label="Prioritize AI Label tag"
              className="editor-btn"
              value={prioritizeTag ?? ''}
              onChange={(event) => handlePrioritizeTagChange(event.target.value)}
            >
              <option value="">Tag: Default</option>
              <option value="return">Tag: Return first</option>
              <option value="correct">Tag: Correct first</option>
            </select>
          ) : null}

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

          <span className="editor-topbar__divider" aria-hidden="true">
            |
          </span>

          <button
            type="button"
            className="editor-btn editor-btn--icon"
            aria-label="Undo"
            title="Undo (Ctrl + Z)"
            disabled={!canUndo}
            onClick={handleUndo}
          >
            <Undo2 size={14} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="editor-btn editor-btn--icon"
            aria-label="Redo"
            title="Redo (Ctrl + Y / Ctrl + Shift + Z)"
            disabled={!canRedo}
            onClick={handleRedo}
          >
            <Redo2 size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="editor-topbar__right">
          {saveError ? (
            <span
              role="alert"
              style={{ color: '#fca5a5', fontSize: '12px', maxWidth: '240px' }}
              title={saveError}
            >
              {saveError}
            </span>
          ) : null}
          <button
            type="button"
            className="editor-btn"
            title="Save annotations (Ctrl + S)"
            disabled={isSaving || !hasImage}
            onClick={() => void commitSave()}
          >
            {isSaving ? 'Saving...' : 'Ctrl + S'}
          </button>
          <span
            role="status"
            aria-live="polite"
            className={`editor-save-pill ${isSaved ? 'editor-save-pill--saved' : 'editor-save-pill--unsaved'
              }`}
          >
            {isSaving ? 'Saving...' : isSaved ? 'Saved' : 'Unsaved'}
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
            className={`editor-tool-btn${isDrawMode ? ' editor-tool-btn--active-draw' : ''
              }`}
            aria-pressed={isDrawMode}
            disabled={!hasImage}
            title={`Draw ${modeTitle} rectangle (R)`}
            onClick={() => setIsDrawMode((prev) => !prev)}
          >
            <span className="editor-tool-btn__rect-icon" aria-hidden="true" />
            <span className="editor-tool-btn__label">Rectangle</span>
          </button>

          <button
            type="button"
            className={`editor-tool-btn${isAiPopoverOpen ? ' editor-tool-btn--active-draw' : ''}`}
            aria-pressed={isAiPopoverOpen}
            disabled={!hasImage}
            title="AI Auto-Annotate current image"
            onClick={() => setIsAiPopoverOpen((prev) => !prev)}
          >
            <Wand2 size={16} aria-hidden="true" />
            <span className="editor-tool-btn__label">AI</span>
          </button>
        </aside>

        {isAiPopoverOpen ? (
          <div
            style={{
              position: 'fixed',
              left: '84px',
              top: '132px',
              zIndex: 40,
              width: '300px',
              padding: '14px',
              borderRadius: '10px',
              backgroundColor: '#181b22',
              border: '1px solid #2a2f3a',
              boxShadow: '0 12px 32px rgba(0, 0, 0, 0.45)',
              color: '#f1f5f9',
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong style={{ fontSize: '13px' }}>AI Auto-Annotate</strong>
              <button
                type="button"
                className="editor-btn editor-btn--icon"
                style={{ height: '26px', minWidth: '26px', padding: 0 }}
                onClick={() => setIsAiPopoverOpen(false)}
                aria-label="Close AI panel"
              >
                <X size={14} />
              </button>
            </div>

            <label style={{ fontSize: '12px', color: '#cbd5e1', display: 'flex', flexDirection: 'column', gap: '4px' }}>
              Model
              <select
                className="editor-btn"
                style={{ width: '100%', justifyContent: 'flex-start' }}
                value={aiModelId}
                onChange={(e) => setAiModelId(e.target.value)}
                disabled={isRunningAi || (lambdaModels.length === 0 && nativeFunctions.length === 0)}
              >
                {lambdaModels.length === 0 && nativeFunctions.length === 0 ? (
                  <option value="">No AI models</option>
                ) : null}
                <option value="browser:yolov8n-face">
                  YOLOv8n-face (Browser WebGPU/WASM)
                </option>
                <option value="browser:ocr">
                  OCR Pipeline (ONNX: PaddleOCR)
                </option>
                <option value="browser:paddle-tesseract">
                  OCR Hybrid (PaddleDet ONNX + Tesseract)
                </option>
                <option value="browser:tesseract">
                  OCR vie+eng (Browser WASM)
                </option>
                {lambdaModels.map((m) => (
                  <option key={`lambda:${m.id}`} value={`lambda:${m.id}`}>
                    {m.name || m.id} (Nuclio)
                  </option>
                ))}
                {nativeFunctions.map((fn) => (
                  <option key={`native:${fn.id}`} value={`native:${fn.id}`}>
                    {fn.name} ({fn.provider || 'Native'})
                  </option>
                ))}
              </select>
            </label>

            <label style={{ fontSize: '12px', color: '#cbd5e1', display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={saveAiToDb}
                onChange={(e) => setSaveAiToDb(e.target.checked)}
                disabled={isRunningAi}
              />
              Lưu thẳng vào DB (save_to_db)
            </label>

            <button
              type="button"
              className="editor-btn"
              style={{
                backgroundColor: '#d97706',
                borderColor: '#d97706',
                color: '#ffffff',
                width: '100%',
              }}
              disabled={isRunningAi || !hasImage || !aiModelId}
              onClick={() => void handleRunAiOnImage()}
            >
              {isRunningAi ? 'Running AI...' : 'Run on This Image'}
            </button>

            {aiMetrics ? (
              <div style={{ fontSize: '11px', color: '#94a3b8', fontFamily: 'var(--font-mono)' }}>
                {Math.round(aiMetrics.inference_ms ?? 0)} ms · RAM{' '}
                {Math.round(aiMetrics.ram_mb ?? 0)} MB · VRAM {Math.round(aiMetrics.vram_mb ?? 0)} MB
              </div>
            ) : null}
          </div>
        ) : null}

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
                  const liveText = isSelected && draftText !== null ? draftText : item.text;
                  const fullDetail = liveText ? `${item.label}: ${liveText}` : item.label;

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
                        <span className="editor-bbox__tag-index">
                          #{item.index}
                          {item.locked ? ' 🔒' : ''}
                        </span>
                        <span className="editor-bbox__tag-detail"> · {fullDetail}</span>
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
          {!isAiJob && jobStage === 'validation' ? (
            <section className="editor-qc-bar" aria-label="Image Quality Control">
              <div className="editor-qc-bar__head">
                <span>Validation QC</span>
                <span className="editor-qc-bar__state">{currentQcStatus}</span>
              </div>
              {qcError ? (
                <p className="editor-qc-bar__err" role="alert">
                  {qcError}
                </p>
              ) : null}
              <textarea
                rows={2}
                className="editor-relabel-field__input editor-ocr-textarea"
                placeholder="Comment (required if rejecting)..."
                aria-label="QC comment"
                value={qcComment}
                onChange={(event) => setQcComment(event.target.value)}
              />
              <div className="editor-qc-bar__actions">
                <button
                  type="button"
                  className="editor-qc-bar__btn editor-qc-bar__btn--accept"
                  disabled={!hasImage || isQcBusy}
                  onClick={() => void handleImageQc('accepted')}
                >
                  Accept
                </button>
                <button
                  type="button"
                  className="editor-qc-bar__btn editor-qc-bar__btn--reject"
                  disabled={!hasImage || isQcBusy}
                  onClick={() => void handleImageQc('rejected')}
                >
                  Reject
                </button>
              </div>
            </section>
          ) : !isAiJob && currentQcStatus === 'rejected' ? (
            <div className="editor-qc-bar editor-qc-bar--rejected" role="alert">
              <strong>Rejected in QC</strong>
              <p>{currentQcComment || 'Please fix annotations and resubmit.'}</p>
              {qcError ? <p className="editor-qc-bar__err">{qcError}</p> : null}
              {isOrgJob ? (
                <button
                  type="button"
                  className="editor-qc-bar__btn editor-qc-bar__btn--accept"
                  disabled={!hasImage || isQcBusy}
                  onClick={() => void handleImageQc('resubmitted')}
                >
                  Mark Resubmitted
                </button>
              ) : null}
            </div>
          ) : null}

          <div className="editor-filters">
            <button
              type="button"
              className={`editor-filter-pill editor-filter-pill--all${activeFilter === 'all' ? ' editor-filter-pill--active' : ''
                }`}
              onClick={() => setActiveFilter('all')}
            >
              All ({annotations.length})
            </button>
            {distinctLabels.map((lbl) => {
              const count = annotations.filter((item) => item.label === lbl).length;
              return (
                <button
                  key={lbl}
                  type="button"
                  className={`editor-filter-pill editor-filter-pill--${mode}${activeFilter === lbl ? ' editor-filter-pill--active' : ''
                    }`}
                  onClick={() => setActiveFilter(lbl)}
                >
                  <span className={`editor-dot editor-dot--${mode}`} aria-hidden="true" />
                  {lbl} ({count})
                </button>
              );
            })}
          </div>

          {/* Selected Annotation Card */}
          <div className="editor-selected-card">
            {selectedAnnotation && displayedCoords ? (
              <>
                <div className="editor-selected-card__header">
                  <h2 className="editor-selected-card__title">
                    Selected: {selectedAnnotation.label} #{selectedAnnotation.index}
                  </h2>
                  <span
                    className={`editor-status-badge ${ANNOTATION_STATUS_META[selectedAnnotation.status].badgeClass}`}
                  >
                    <span
                      className={`editor-dot ${ANNOTATION_STATUS_META[selectedAnnotation.status].dotClass}`}
                      aria-hidden="true"
                    />
                    {selectedAnnotation.status === 'in-progress'
                      ? `In progress · v${selectedAnnotation.version}`
                      : ANNOTATION_STATUS_META[selectedAnnotation.status].label}
                  </span>
                </div>

                <label className="editor-relabel-field">
                  <span className="editor-coord-field__label">Label</span>
                  <input
                    type="text"
                    list="editor-label-presets"
                    disabled={selectedAnnotation.locked}
                    value={displayedLabel}
                    placeholder={modeTitle}
                    aria-label="Annotation label"
                    className="editor-relabel-field__input"
                    onChange={(event) => {
                      setDraftLabel(event.target.value);
                      setIsSaved(false);
                    }}
                    onBlur={() => commitRelabel()}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        event.preventDefault();
                        commitRelabel();
                      } else if (event.key === 'Escape') {
                        setDraftLabel(null);
                      }
                    }}
                  />
                  <datalist id="editor-label-presets">
                    {labelPresets.map((preset) => (
                      <option key={preset} value={preset} />
                    ))}
                  </datalist>
                </label>

                {!isFace ? (
                  <>
                    <label className="editor-relabel-field">
                      <span className="editor-coord-field__label">OCR Text</span>
                      <textarea
                        ref={ocrTextRef}
                        rows={3}
                        disabled={selectedAnnotation.locked}
                        value={displayedText}
                        placeholder="Nhập nội dung chữ trong khung..."
                        aria-label="OCR text"
                        className="editor-relabel-field__input editor-ocr-textarea"
                        onChange={(event) => {
                          setDraftText(event.target.value);
                          setIsSaved(false);
                        }}
                        onBlur={() => commitText()}
                        onKeyDown={(event) => {
                          if (event.key === 'Escape') {
                            setDraftText(null);
                          }
                        }}
                      />
                    </label>
                    <LatexPreview text={displayedText} />
                  </>
                ) : null}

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
            Annotations on Image ({filteredAnnotations.length})
          </h3>

          <div className="editor-list">
            {filteredAnnotations.length === 0 ? (
              <p className="editor-list__empty">No annotations on this image.</p>
            ) : (
              filteredAnnotations.map((item) => {
                const isSelected = item.id === selectedId;
                const previewText = !isFace && item.text.trim() ? `: ${item.text.trim()}` : '';
                const rowLabel = `#${item.index} · ${item.label}${previewText}${item.locked ? ' (Locked)' : ''
                  }`;

                return (
                  <div
                    key={item.id}
                    role="button"
                    tabIndex={0}
                    className={`editor-list-item${isSelected ? ' editor-list-item--selected' : ''
                      }`}
                    onClick={() => {
                      commitText();
                      setSelectedId(item.id);
                      setDraftCoords(null);
                      setDraftLabel(null);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        commitText();
                        setSelectedId(item.id);
                        setDraftCoords(null);
                        setDraftLabel(null);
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
                            ? `Unlock ${item.label} #${item.index}`
                            : `Lock ${item.label} #${item.index}`
                        }
                        title={item.locked ? 'Unlock annotation' : 'Approve & lock'}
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
                        aria-label={`Delete ${item.label} #${item.index}`}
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

                      <select
                        aria-label={`Status for ${item.label} #${item.index}`}
                        className={`editor-status-badge editor-status-select ${ANNOTATION_STATUS_META[item.status].badgeClass}`}
                        value={item.status}
                        onClick={(event) => event.stopPropagation()}
                        onKeyDown={(event) => event.stopPropagation()}
                        onChange={(event) =>
                          handleStatusChange(item.id, event.target.value as AnnotationStatus)
                        }
                      >
                        <option value="in-progress">In progress</option>
                        <option value="approved">Approved</option>
                        <option value="rejected">Rejected</option>
                      </select>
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
