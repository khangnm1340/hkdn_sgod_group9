import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createJobRecord,
  formatAnnotationSummary,
  INITIAL_JOBS,
} from '../src/pages/jobs/jobs-data.ts';

test('formatAnnotationSummary formats zero and mixed OCR/Face counts', () => {
  assert.equal(formatAnnotationSummary({ ocrCount: 0, faceCount: 0 }), '0 annotations');
  assert.equal(formatAnnotationSummary({ ocrCount: 3, faceCount: 2 }), '3 OCR · 2 Face');
});

test('createJobRecord assigns incremental ID and defaults blank assignee to alex', () => {
  const created = createJobRecord(INITIAL_JOBS, {
    projectId: '1',
    assignee: '   ',
    stage: 'Worker',
    status: 'Completed',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  });

  assert.equal(created.id, '3');
  assert.equal(created.assignee, 'alex');
  assert.equal(created.status, 'Completed');
  assert.equal(created.quantity, 20);
});
