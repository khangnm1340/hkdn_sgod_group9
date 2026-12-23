import type { BackendTask } from '../../api/tasks';
import type { EditorMode } from '../../lib/editor-utils';

export interface Scatter3DPoint {
  id: string;
  /** Normalized 0..1 coordinates inside the 3D volume */
  x: number;
  y: number;
  z: number;
  xDisplay: string;
  yDisplay: string;
  zLabel: string;
  zIndex: number;
  color: string;
  sampleName: string;
}

export interface Histogram3DDataset {
  mode: EditorMode;
  title: string;
  subtitle: string;
  xAxisTitle: string;
  zAxisTitle: string;
  yAxisTitle: string;
  xLabels: string[];
  zLabels: string[];
  zColors: string[];
  /** Matrix indexed as values[zIndex][xIndex] */
  values: number[][];
  scatterAxes: {
    xTitle: string;
    yTitle: string;
    zTitle: string;
  };
  scatterPoints: Scatter3DPoint[];
  totalAnnotations: number;
  aiLabeledPercent: number;
  avgConfidence: number;
  lowConfidenceCount: number;
  isFallbackDemo: boolean;
}

function hashSeed(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function createPrng(seed: number): () => number {
  let state = seed || 1;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const OCR_TEMPLATE = {
  title: 'OCR Label Distribution (3D Histogram)',
  subtitle: 'Text length buckets across manual labels and simulated AI confidence tiers',
  xAxisTitle: 'Text Length (chars)',
  zAxisTitle: 'Label Source / Confidence',
  yAxisTitle: 'Annotations',
  xLabels: ['1–3', '4–8', '9–15', '16–30', '30+'],
  zLabels: ['Manual', 'AI ≥90%', 'AI 70–89%', 'AI <70%'],
  zColors: ['#f97316', '#38bdf8', '#a855f7', '#ef4444'],
  weights: [
    [0.18, 0.34, 0.28, 0.14, 0.06],
    [0.24, 0.38, 0.24, 0.10, 0.04],
    [0.14, 0.26, 0.30, 0.20, 0.10],
    [0.08, 0.16, 0.24, 0.28, 0.24],
  ],
  zShares: [0.34, 0.36, 0.20, 0.10],
};

const FACE_TEMPLATE = {
  title: 'Face Label Distribution (3D Histogram)',
  subtitle: 'Bounding-box scale buckets across face pose & occlusion groups (simulated)',
  xAxisTitle: 'Face BBox Size',
  zAxisTitle: 'Pose / Quality Group',
  yAxisTitle: 'Face Boxes',
  xLabels: ['Tiny', 'Small', 'Medium', 'Large', 'Close-up'],
  zLabels: ['Frontal', 'Profile', 'Occluded', 'Blurry'],
  zColors: ['#2563eb', '#14b8a6', '#f59e0b', '#ef4444'],
  weights: [
    [0.08, 0.22, 0.36, 0.24, 0.10],
    [0.12, 0.28, 0.32, 0.20, 0.08],
    [0.22, 0.32, 0.26, 0.14, 0.06],
    [0.34, 0.30, 0.20, 0.12, 0.04],
  ],
  zShares: [0.46, 0.24, 0.18, 0.12],
};

// shortcut: mock deterministic histogram data on the frontend until backend analytics + AI inference endpoints exist
export function getTaskHistogramData(
  task: Pick<BackendTask, 'id' | 'annotation_count' | 'image_count'>,
  mode: EditorMode,
): Histogram3DDataset {
  const rand = createPrng(hashSeed(`${task.id}:${mode}`));
  const template = mode === 'ocr' ? OCR_TEMPLATE : FACE_TEMPLATE;
  const isFallbackDemo = task.annotation_count <= 0;
  const targetTotal = isFallbackDemo
    ? Math.max(180, Math.round(220 + rand() * 140))
    : Math.max(task.annotation_count, 24);

  const values: number[][] = template.zShares.map((zShare, zIdx) =>
    template.weights[zIdx].map((xWeight) => {
      const jitter = 0.78 + rand() * 0.44;
      return Math.max(1, Math.round(targetTotal * zShare * xWeight * jitter));
    }),
  );

  const rowSums = values.map((row) => row.reduce((sum, v) => sum + v, 0));
  const totalAnnotations = rowSums.reduce((sum, v) => sum + v, 0);

  // Last Z row represents the risk/review tier (AI <70% for OCR, Blurry for Face)
  const lowConfidenceCount = rowSums[rowSums.length - 1] ?? 0;
  const aiLabeledPercent =
    mode === 'ocr'
      ? Math.round(((totalAnnotations - (rowSums[0] ?? 0)) / Math.max(1, totalAnnotations)) * 100)
      : Math.round(58 + rand() * 24);
  const avgConfidence = Math.round((81 + rand() * 13) * 10) / 10;

  // Deterministic 3D scatter samples aligned with the 4 Z tiers
  const scatterCount = Math.min(110, Math.max(64, Math.round(totalAnnotations * 0.45)));
  const scatterPoints: Scatter3DPoint[] = [];
  const totalImages = Math.max(1, task.image_count || 24);
  for (let i = 0; i < scatterCount; i += 1) {
    const r = rand();
    let zIndex = 0;
    let acc = 0;
    for (let t = 0; t < template.zShares.length; t += 1) {
      acc += template.zShares[t];
      if (r <= acc) {
        zIndex = t;
        break;
      }
    }
    const zBand = (zIndex + 0.15 + rand() * 0.7) / template.zLabels.length;
    const xNorm = Math.min(0.98, Math.max(0.02, rand() * 0.85 + (zIndex === 3 ? 0.12 : 0.04)));
    // Confidence Y (0..1 = 0..100%): higher tiers float above 60% plane, low-conf tier sits below
    const baseConf =
      zIndex === 0 ? 0.92 : zIndex === 1 ? 0.87 : zIndex === 2 ? 0.68 : 0.34;
    const spread = zIndex === 3 ? 0.34 : 0.18;
    const yNorm = Math.min(0.98, Math.max(0.08, baseConf + (rand() - 0.5) * spread));
    const confPct = Math.round(yNorm * 1000) / 10;
    const imgNum = Math.floor(rand() * totalImages) + 1;

    const xDisplay =
      mode === 'ocr'
        ? `${Math.max(1, Math.round(1 + xNorm * 36))} chars`
        : `${Math.round(28 + xNorm * 240)} px`;

    scatterPoints.push({
      id: `${mode}-pt-${i + 1}`,
      x: xNorm,
      y: yNorm,
      z: zBand,
      xDisplay,
      yDisplay: `${confPct}%`,
      zLabel: template.zLabels[zIndex] ?? 'Tier',
      zIndex,
      color: template.zColors[zIndex] ?? '#38bdf8',
      sampleName: `img_${String(imgNum).padStart(3, '0')}.png`,
    });
  }

  return {
    mode,
    title: template.title,
    subtitle: template.subtitle,
    xAxisTitle: template.xAxisTitle,
    zAxisTitle: template.zAxisTitle,
    yAxisTitle: template.yAxisTitle,
    xLabels: template.xLabels,
    zLabels: template.zLabels,
    zColors: template.zColors,
    values,
    scatterAxes: {
      xTitle: template.xAxisTitle,
      yTitle: 'Confidence',
      zTitle: template.zAxisTitle,
    },
    scatterPoints,
    totalAnnotations,
    aiLabeledPercent,
    avgConfidence,
    lowConfidenceCount,
    isFallbackDemo,
  };
}
