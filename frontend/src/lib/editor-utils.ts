export type EditorMode = 'ocr' | 'face';
export type ResizeHandle = 'nw' | 'ne' | 'sw' | 'se';

export interface BoundingBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export const MIN_BOX_SIZE = 20;

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

const FACE_TOKEN_RE = /(?:^|[^a-z])face(?:$|[^a-z])/;

export function resolveEditorMode(
  apiLabelType?: string | null,
  queryMode?: string | null,
): EditorMode {
  const primary = apiLabelType?.trim().toLowerCase();
  if (primary) {
    return FACE_TOKEN_RE.test(primary) ? 'face' : 'ocr';
  }
  const fallback = queryMode?.trim().toLowerCase() ?? '';
  return FACE_TOKEN_RE.test(fallback) ? 'face' : 'ocr';
}

export function normalizeDrawnBox(
  startX: number,
  startY: number,
  endX: number,
  endY: number,
  maxW: number,
  maxH: number,
): BoundingBox {
  const x1 = clamp(Math.round(Math.min(startX, endX)), 0, maxW);
  const y1 = clamp(Math.round(Math.min(startY, endY)), 0, maxH);
  const x2 = clamp(Math.round(Math.max(startX, endX)), 0, maxW);
  const y2 = clamp(Math.round(Math.max(startY, endY)), 0, maxH);
  return { x1, y1, x2, y2 };
}

export function clampBox(
  box: BoundingBox,
  maxW: number,
  maxH: number,
  minSize = MIN_BOX_SIZE,
): BoundingBox {
  const effectiveMinW = Math.max(1, Math.min(minSize, maxW));
  const effectiveMinH = Math.max(1, Math.min(minSize, maxH));

  const rawX1 = Number.isFinite(box.x1) ? Math.round(box.x1) : 0;
  const rawY1 = Number.isFinite(box.y1) ? Math.round(box.y1) : 0;
  const rawX2 = Number.isFinite(box.x2) ? Math.round(box.x2) : effectiveMinW;
  const rawY2 = Number.isFinite(box.y2) ? Math.round(box.y2) : effectiveMinH;

  const x1 = clamp(Math.min(rawX1, rawX2 - effectiveMinW), 0, maxW - effectiveMinW);
  const y1 = clamp(Math.min(rawY1, rawY2 - effectiveMinH), 0, maxH - effectiveMinH);
  const x2 = clamp(Math.max(rawX2, x1 + effectiveMinW), x1 + effectiveMinW, maxW);
  const y2 = clamp(Math.max(rawY2, y1 + effectiveMinH), y1 + effectiveMinH, maxH);

  return { x1, y1, x2, y2 };
}

export function moveBox(
  origin: BoundingBox,
  dx: number,
  dy: number,
  maxW: number,
  maxH: number,
): BoundingBox {
  const width = Math.min(origin.x2 - origin.x1, maxW);
  const height = Math.min(origin.y2 - origin.y1, maxH);
  const x1 = clamp(Math.round(origin.x1 + dx), 0, maxW - width);
  const y1 = clamp(Math.round(origin.y1 + dy), 0, maxH - height);
  return { x1, y1, x2: x1 + width, y2: y1 + height };
}

export function resizeBox(
  origin: BoundingBox,
  handle: ResizeHandle,
  pointerX: number,
  pointerY: number,
  maxW: number,
  maxH: number,
  minSize = MIN_BOX_SIZE,
): BoundingBox {
  const effectiveMinW = Math.max(1, Math.min(minSize, maxW));
  const effectiveMinH = Math.max(1, Math.min(minSize, maxH));
  const px = clamp(Math.round(pointerX), 0, maxW);
  const py = clamp(Math.round(pointerY), 0, maxH);

  let { x1, y1, x2, y2 } = origin;

  if (handle === 'nw' || handle === 'sw') {
    x1 = Math.min(px, x2 - effectiveMinW);
  } else {
    x2 = Math.max(px, x1 + effectiveMinW);
  }

  if (handle === 'nw' || handle === 'ne') {
    y1 = Math.min(py, y2 - effectiveMinH);
  } else {
    y2 = Math.max(py, y1 + effectiveMinH);
  }

  return { x1, y1, x2, y2 };
}

export interface HistoryState<T> {
  past: T[];
  present: T;
  future: T[];
}

export function createHistory<T>(initial: T): HistoryState<T> {
  return { past: [], present: initial, future: [] };
}

export function pushHistory<T>(
  history: HistoryState<T>,
  next: T,
  maxDepth = 50,
): HistoryState<T> {
  if (Object.is(history.present, next)) return history;
  const nextPast = [...history.past, history.present];
  if (nextPast.length > maxDepth) {
    nextPast.splice(0, nextPast.length - maxDepth);
  }
  return {
    past: nextPast,
    present: next,
    future: [],
  };
}

export function undoHistory<T>(history: HistoryState<T>): HistoryState<T> {
  if (history.past.length === 0) return history;
  const previous = history.past[history.past.length - 1];
  return {
    past: history.past.slice(0, -1),
    present: previous,
    future: [history.present, ...history.future],
  };
}

export function redoHistory<T>(history: HistoryState<T>): HistoryState<T> {
  if (history.future.length === 0) return history;
  const [next, ...remainingFuture] = history.future;
  return {
    past: [...history.past, history.present],
    present: next,
    future: remainingFuture,
  };
}

export function normalizeAnnotationLabel(raw: string, fallback: string): string {
  const trimmed = raw.trim();
  return trimmed.length > 0 ? trimmed : fallback;
}

export function formatOcrTagPreview(text: string, maxWords = 3): string {
  const words = text.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return '';
  return words.length > maxWords ? `${words.slice(0, maxWords).join(' ')} ...` : words.join(' ');
}
