import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveEditorMode } from '../src/lib/editor-utils.ts';
import {
  createJobRecord,
  filterJobsForTask,
  getTasksSnapshot,
  INITIAL_JOBS,
  INITIAL_TASKS,
  setTasksSnapshot,
} from '../src/pages/jobs/jobs-data.ts';

test('filterJobsForTask returns only OCR jobs for OCR tasks and only Face jobs for Face tasks', () => {
  const ocrTaskJobs = filterJobsForTask(INITIAL_JOBS, INITIAL_TASKS, '1');
  assert.equal(ocrTaskJobs.length, 2);
  assert.ok(ocrTaskJobs.every((job) => job.taskId === '1' && job.labelType === 'ocr'));

  const faceTaskJobs = filterJobsForTask(INITIAL_JOBS, INITIAL_TASKS, '2');
  assert.equal(faceTaskJobs.length, 1);
  assert.ok(faceTaskJobs.every((job) => job.taskId === '2' && job.labelType === 'face'));

  const allJobs = filterJobsForTask(INITIAL_JOBS, INITIAL_TASKS);
  assert.equal(allJobs.length, INITIAL_JOBS.length);
});

test('createJobRecord assigns incremental ID, inherits labelType from parent task, and defaults blank assignee to alex', () => {
  const originalTasks = getTasksSnapshot();
  try {
    setTasksSnapshot([
      ...INITIAL_TASKS,
      {
        id: 'face-task-1',
        name: 'Pedestrian Dataset',
        description: 'Face detection task',
        labelType: 'face',
        imageCount: 50,
        annotationCount: 0,
        updatedAt: 'Updated just now',
      },
    ]);

    const createdOcr = createJobRecord(INITIAL_JOBS, {
      taskId: '1',
      assignee: '   ',
      stage: 'Worker',
      status: 'Completed',
      quantity: 20,
      createdAt: '25/11/2026 9:47',
      updatedAt: '26/11/2026 23:59',
    });

    assert.equal(createdOcr.id, '4');
    assert.equal(createdOcr.assignee, 'alex');
    assert.equal(createdOcr.labelType, 'ocr');
    assert.equal(createdOcr.title, 'Street Sign OCR — Job #4');
    assert.equal(createdOcr.status, 'Completed');
    assert.equal(createdOcr.quantity, 20);

    const createdFace = createJobRecord([...INITIAL_JOBS, createdOcr], {
      taskId: 'face-task-1',
      assignee: 'minh',
      stage: 'Worker',
      status: 'In Progress',
      quantity: 10,
      createdAt: '25/11/2026 9:47',
      updatedAt: '26/11/2026 23:59',
    });

    assert.equal(createdFace.id, '5');
    assert.equal(createdFace.labelType, 'face');
    assert.equal(createdFace.title, 'Pedestrian Dataset — Job #5');
    assert.equal(resolveEditorMode(createdFace.labelType), 'face');
  } finally {
    setTasksSnapshot(originalTasks);
  }
});
