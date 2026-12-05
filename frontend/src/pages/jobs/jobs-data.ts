// shortcut: in-memory mock data until backend /api/tasks & /api/jobs endpoints exist, replace with TanStack Query API calls
import { resolveEditorMode, type EditorMode } from '../../lib/editor-utils.ts';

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
    description: 'Urban street signs and pedestrian face anonymization boxes.',
    labelType: 'ocr',
    imageCount: 128,
    annotationCount: 412,
    updatedAt: 'Updated 4h ago',
  },
  {
    id: '2',
    name: 'License Plate OCR v2',
    description: 'Parking entrance images for OCR and driver face boxes.',
    labelType: 'ocr',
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
    title: 'Street Sign OCR',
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
    title: 'Street Sign Face',
    labelType: 'face',
    assignee: 'alex',
    stage: 'Worker',
    status: 'Completed',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  },
];

export const INITIAL_JOB_IMAGES: JobImageItem[] = [
  {
    id: '1',
    filename: 'street-001.jpg',
    status: 'Pending',
    dimensions: '1920 × 1080',
    sizeLabel: '276 KB',
    ocrCount: 3,
    faceCount: 2,
  },
  {
    id: '2',
    filename: 'street-002.jpg',
    status: 'Approved',
    dimensions: '1920 × 1080',
    sizeLabel: '312 KB',
    ocrCount: 4,
    faceCount: 1,
  },
  {
    id: '3',
    filename: 'crosswalk-09.png',
    status: 'Rejected',
    dimensions: '1280 × 720',
    sizeLabel: '498 KB',
    ocrCount: 2,
    faceCount: 3,
  },
  {
    id: '4',
    filename: 'signboard-14.jpg',
    status: 'Unlabeled',
    dimensions: '1600 × 900',
    sizeLabel: '215 KB',
    ocrCount: 0,
    faceCount: 0,
  },
];

let tasksStore: TaskItem[] = [...INITIAL_TASKS];
let jobsStore: JobItem[] = [...INITIAL_JOBS];
let imagesStore: JobImageItem[] = [...INITIAL_JOB_IMAGES];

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

export function getJobImagesSnapshot(): JobImageItem[] {
  return imagesStore;
}

export function setJobImagesSnapshot(next: JobImageItem[]): void {
  imagesStore = next;
}

export function formatAnnotationSummary(image: Pick<JobImageItem, 'ocrCount' | 'faceCount'>): string {
  const total = image.ocrCount + image.faceCount;
  if (total === 0) return '0 annotations';
  return `${image.ocrCount} OCR · ${image.faceCount} Face`;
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
    title: `${taskName} Job #${nextId}`,
    labelType,
    assignee: input.assignee.trim() || 'alex',
    stage: input.stage,
    status: input.status,
    quantity: input.quantity,
    createdAt: input.createdAt,
    updatedAt: input.updatedAt,
  };
}
