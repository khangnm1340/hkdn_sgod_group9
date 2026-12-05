import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveEditorMode } from '../src/lib/editor-utils.ts';
import {
  createJobRecord,
  formatAnnotationSummary,
  INITIAL_JOBS,
} from '../src/pages/jobs/jobs-data.ts';

test('formatAnnotationSummary formats zero and mixed OCR/Face counts', () => {
  assert.equal(formatAnnotationSummary({ ocrCount: 0, faceCount: 0 }), '0 annotations');
  assert.equal(formatAnnotationSummary({ ocrCount: 3, faceCount: 2 }), '3 OCR · 2 Face');
});

test('INITIAL_JOBS maps OCR job to ocr mode and Face job to face mode', () => {
  const ocrJob = INITIAL_JOBS.find((job) => job.id === '1');
  const faceJob = INITIAL_JOBS.find((job) => job.id === '2');
  assert.equal(resolveEditorMode(ocrJob?.labelType), 'ocr');
  assert.equal(resolveEditorMode(faceJob?.labelType), 'face');
});

test('createJobRecord assigns incremental ID, preserves domain labelType, and defaults blank assignee to alex', () => {
  const created = createJobRecord(INITIAL_JOBS, {
    taskId: '1',
    assignee: '   ',
    stage: 'Worker',
    status: 'Completed',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  });

  assert.equal(created.id, '3');
  assert.equal(created.assignee, 'alex');
  assert.equal(created.labelType, 'ocr');
  assert.equal(created.status, 'Completed');
  assert.equal(created.quantity, 20);

  const createdFace = createJobRecord([...INITIAL_JOBS, created], {
    taskId: '99',
    taskName: 'Driver Face Anonymization',
    labelType: 'face',
    assignee: 'minh',
    stage: 'Worker',
    status: 'In Progress',
    quantity: 10,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  });

  assert.equal(createdFace.id, '4');
  assert.equal(createdFace.labelType, 'face');
  assert.equal(resolveEditorMode(createdFace.labelType), 'face');
});
