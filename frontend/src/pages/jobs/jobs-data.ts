// shortcut: in-memory mock data until backend /api/projects & /api/jobs endpoints exist, replace with TanStack Query API calls
export type JobStatus = 'In Progress' | 'Rejected' | 'Completed';

export const JOB_STATUS_OPTIONS: readonly JobStatus[] = [
  'In Progress',
  'Rejected',
  'Completed',
];

export interface JobItem {
  id: string;
  projectId: string;
  projectName: string;
  title: string;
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

export const INITIAL_JOBS: JobItem[] = [
  {
    id: '1',
    projectId: '1',
    projectName: 'Street Sign OCR',
    title: 'Street Sign OCR',
    assignee: 'alex',
    stage: 'Worker',
    status: 'In Progress',
    quantity: 20,
    createdAt: '25/11/2026 9:47',
    updatedAt: '26/11/2026 23:59',
  },
  {
    id: '2',
    projectId: '1',
    projectName: 'Street Sign OCR',
    title: 'Street Sign Face',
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

let jobsStore: JobItem[] = [...INITIAL_JOBS];
let imagesStore: JobImageItem[] = [...INITIAL_JOB_IMAGES];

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
    projectId: string;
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
  return {
    id: nextId,
    projectId: input.projectId,
    projectName: 'Street Sign OCR',
    title: `Street Sign Job #${nextId}`,
    assignee: input.assignee.trim() || 'alex',
    stage: input.stage,
    status: input.status,
    quantity: input.quantity,
    createdAt: input.createdAt,
    updatedAt: input.updatedAt,
  };
}
