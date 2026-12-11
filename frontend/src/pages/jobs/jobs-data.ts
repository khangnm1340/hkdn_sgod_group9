// shortcut: in-memory mock data until backend /api/tasks & /api/jobs endpoints exist, replace with TanStack Query API calls
import { resolveEditorMode, type EditorMode } from '../../lib/editor-utils.ts';
import type { LabelAttribute } from '../../lib/task-utils.ts';

export type JobStatus = 'In Progress' | 'Rejected' | 'Completed';

export const JOB_STATUS_OPTIONS: readonly JobStatus[] = [
  'In Progress',
  'Rejected',
  'Completed',
];

export interface TaskItem {
  id: string;
  name: string;
  description: string;
  labelType: EditorMode;
  attributes?: LabelAttribute[];
  imageCount: number;
  annotationCount: number;
  updatedAt: string;
}

export interface JobItem {
  id: string;
  taskId: string;
  taskName: string;
  title: string;
  labelType: EditorMode;
  assignee: string;
  stage: string;
  status: JobStatus;
  quantity: number;
  createdAt: string;
  updatedAt: string;
}

export type ImageReviewStatus = 'Pending' | 'Approved' | 'Rejected' | 'Unlabeled';

export interface JobImageItem {
  id: string;
  filename: string;
  status: ImageReviewStatus;
  dimensions: string;
  sizeLabel: string;
  ocrCount: number;
  faceCount: number;
}

export const INITIAL_TASKS: TaskItem[] = [
  {
    id: '1',
    name: 'Street Sign OCR',
    description: 'Urban street signs and text detection boxes.',
    labelType: 'ocr',
    imageCount: 128,
    annotationCount: 412,
    updatedAt: 'Updated 4h ago',
  },
  {
    id: '2',
    name: 'Driver Face Detection',
    description: 'Parking entrance images for driver and pedestrian face boxes.',
    labelType: 'face',
    imageCount: 250,
    annotationCount: 101,
    updatedAt: 'Updated 2h ago',
  },
];

export const INITIAL_JOBS: JobItem[] = [
  {
    id: '1',
    taskId: '1',
    taskName: 'Street Sign OCR',
    title: 'Street Sign OCR — Job #1',
    labelType: 'ocr',
    assignee: 'alex',
    stage: 'Worker',
    status: 'In Progress',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  },
  {
    id: '2',
    taskId: '1',
    taskName: 'Street Sign OCR',
    title: 'Street Sign OCR — Job #2',
    labelType: 'ocr',
    assignee: 'alex',
    stage: 'Worker',
    status: 'Completed',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  },
  {
    id: '3',
    taskId: '2',
    taskName: 'Driver Face Detection',
    title: 'Driver Face Detection — Job #3',
    labelType: 'face',
    assignee: 'alex',
    stage: 'Worker',
    status: 'In Progress',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  },
];

let tasksStore: TaskItem[] = [...INITIAL_TASKS];
let jobsStore: JobItem[] = [...INITIAL_JOBS];

export function getTasksSnapshot(): TaskItem[] {
  return tasksStore;
}

export function setTasksSnapshot(next: TaskItem[]): void {
  tasksStore = next;
}

export function getJobsSnapshot(): JobItem[] {
  return jobsStore;
}

export function setJobsSnapshot(next: JobItem[]): void {
  jobsStore = next;
}

export function filterJobsForTask(
  jobs: JobItem[],
  tasks: TaskItem[],
  taskId?: string,
): JobItem[] {
  if (!taskId) return jobs;
  const task = tasks.find((item) => item.id === taskId);
  return jobs.filter(
    (job) => job.taskId === taskId && (!task || job.labelType === task.labelType),
  );
}

export function createJobRecord(
  existing: JobItem[],
  input: {
    taskId: string;
    taskName?: string;
    labelType?: EditorMode;
    assignee: string;
    stage: string;
    status: JobStatus;
    quantity: number;
    createdAt: string;
    updatedAt: string;
  },
): JobItem {
  const maxId = existing.reduce((max, item) => Math.max(max, Number(item.id) || 0), 0);
  const nextId = String(maxId + 1);
  const task = tasksStore.find((item) => item.id === input.taskId);
  const taskName = input.taskName ?? task?.name ?? 'Street Sign OCR';
  const labelType = input.labelType ?? task?.labelType ?? resolveEditorMode(taskName);
  return {
    id: nextId,
    taskId: input.taskId,
    taskName,
    title: `${taskName} — Job #${nextId}`,
    labelType,
    assignee: input.assignee.trim() || 'alex',
    stage: input.stage,
    status: input.status,
    quantity: input.quantity,
    createdAt: input.createdAt,
    updatedAt: input.updatedAt,
  };
}
