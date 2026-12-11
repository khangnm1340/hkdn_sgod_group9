import assert from 'node:assert/strict';
import test from 'node:test';
import {
  clampBox,
  createHistory,
  formatOcrTagPreview,
  moveBox,
  normalizeAnnotationLabel,
  normalizeDrawnBox,
  pushHistory,
  redoHistory,
  resizeBox,
  resolveEditorMode,
  undoHistory,
} from '../src/lib/editor-utils.ts';

test('resolveEditorMode prioritizes API label type then query param and defaults to ocr', () => {
  assert.equal(resolveEditorMode(null, null), 'ocr');
  assert.equal(resolveEditorMode('FACE', null), 'face');
  assert.equal(resolveEditorMode('ocr', 'face'), 'ocr');
  assert.equal(resolveEditorMode(undefined, 'face'), 'face');
  assert.equal(resolveEditorMode('   ', 'face'), 'face');
  assert.equal(resolveEditorMode('Street Sign Face', null), 'face');
  assert.equal(resolveEditorMode('surface text', null), 'ocr');
});

test('clampBox and normalizeDrawnBox enforce dynamic image bounds and minimum dimensions', () => {
  assert.deepEqual(normalizeDrawnBox(500, 400, 120, 80, 1920, 1080), {
    x1: 120,
    y1: 80,
    x2: 500,
    y2: 400,
  });
  assert.deepEqual(clampBox({ x1: -40, y1: 1075, x2: 2500, y2: 1078 }, 1920, 1080), {
    x1: 0,
    y1: 1058,
    x2: 1920,
    y2: 1078,
  });
  assert.deepEqual(clampBox({ x1: -40, y1: 715, x2: 1600, y2: 750 }, 1280, 720), {
    x1: 0,
    y1: 700,
    x2: 1280,
    y2: 720,
  });
});

test('moveBox and resizeBox keep boxes inside dynamic image bounds', () => {
  const origin = { x1: 100, y1: 100, x2: 300, y2: 200 };
  assert.deepEqual(moveBox(origin, -250, 950, 1920, 1080), {
    x1: 0,
    y1: 980,
    x2: 200,
    y2: 1080,
  });
  assert.deepEqual(resizeBox(origin, 'nw', 400, 400, 1920, 1080), {
    x1: 280,
    y1: 180,
    x2: 300,
    y2: 200,
  });
});

test('undoHistory and redoHistory walk state transitions and branch cleanly on new push', () => {
  let h = createHistory<string[]>([]);
  assert.deepEqual(undoHistory(h), h);
  assert.deepEqual(redoHistory(h), h);

  h = pushHistory(h, ['OCR #1']);
  h = pushHistory(h, ['OCR #1', 'Sign Text #2']);
  assert.deepEqual(h.present, ['OCR #1', 'Sign Text #2']);

  h = undoHistory(h);
  assert.deepEqual(h.present, ['OCR #1']);
  assert.equal(h.future.length, 1);

  h = redoHistory(h);
  assert.deepEqual(h.present, ['OCR #1', 'Sign Text #2']);
  assert.equal(h.future.length, 0);

  // Branching after undo discards stale redo future
  h = undoHistory(h);
  h = pushHistory(h, ['License Plate #1']);
  assert.deepEqual(h.present, ['License Plate #1']);
  assert.equal(h.future.length, 0);
});

test('normalizeAnnotationLabel trims valid labels and preserves fallback when blank', () => {
  assert.equal(normalizeAnnotationLabel('  License Plate  ', 'OCR'), 'License Plate');
  assert.equal(normalizeAnnotationLabel('   ', 'Face'), 'Face');
});

test('formatOcrTagPreview truncates OCR text after 3 words with ellipsis', () => {
  assert.equal(formatOcrTagPreview('   '), '');
  assert.equal(formatOcrTagPreview('Ví dụ bạn'), 'Ví dụ bạn');
  assert.equal(
    formatOcrTagPreview('Ví dụ bạn cần chèn\nhình ảnh vào đầu văn bản'),
    'Ví dụ bạn ...',
  );
});
