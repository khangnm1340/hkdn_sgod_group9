export type AttributeInputType = 'select' | 'text' | 'number';

export interface LabelAttribute {
  id: string;
  name: string;
  inputType: AttributeInputType;
  values: string[];
  mutable: boolean;
}

export interface AttributeRowError {
  name?: string;
  values?: string;
}

export interface AdvancedTaskConfigInput {
  imageQuality: string;
  overlapSize: string;
  segmentSize: string;
}

export interface CreateTaskErrors {
  name?: string;
  labelName?: string;
  files?: string;
  imageQuality?: string;
  overlapSize?: string;
  segmentSize?: string;
  attributes?: Record<string, AttributeRowError>;
}

const INTEGER_RE = /^\d+$/;

function parseNonNegativeInt(raw: string): number | null {
  const trimmed = raw.trim();
  if (!INTEGER_RE.test(trimmed)) return null;
  const num = Number.parseInt(trimmed, 10);
  return Number.isSafeInteger(num) ? num : null;
}

export function parseAttributeValues(raw: string): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const part of raw.split(/[,\n]+/)) {
    const trimmed = part.trim();
    if (trimmed && !seen.has(trimmed)) {
      seen.add(trimmed);
      result.push(trimmed);
    }
  }
  return result;
}

export function validateCreateTask(
  name: string,
  labelName: string,
  fileCount: number,
  attributes: LabelAttribute[] = [],
  advanced?: AdvancedTaskConfigInput,
): CreateTaskErrors {
  const errors: CreateTaskErrors = {};
  if (!name.trim()) errors.name = 'Please specify a task name.';
  if (!labelName.trim()) errors.labelName = 'Please specify a name';
  if (fileCount <= 0) errors.files = 'Please upload at least one file.';

  if (advanced) {
    const qualityRaw = advanced.imageQuality.trim();
    const quality = parseNonNegativeInt(qualityRaw);
    if (!qualityRaw) {
      errors.imageQuality = 'Please specify image quality.';
    } else if (quality === null || quality < 1 || quality > 100) {
      errors.imageQuality = 'Image quality must be an integer between 1 and 100.';
    }

    const overlapRaw = advanced.overlapSize.trim();
    const overlap = overlapRaw ? parseNonNegativeInt(overlapRaw) : null;
    if (overlapRaw && overlap === null) {
      errors.overlapSize = 'Overlap size must be a non-negative integer.';
    }

    const segmentRaw = advanced.segmentSize.trim();
    const segment = segmentRaw ? parseNonNegativeInt(segmentRaw) : null;
    if (segmentRaw && (segment === null || segment < 1)) {
      errors.segmentSize = 'Segment size must be a positive integer.';
    }

    if (overlap !== null && segment !== null && segment >= 1 && overlap >= segment) {
      errors.overlapSize = 'Overlap size must be less than segment size.';
    }
  }

  if (attributes.length > 0) {
    const attrErrors: Record<string, AttributeRowError> = {};
    const seenNames = new Set<string>();

    for (const attr of attributes) {
      const rowErr: AttributeRowError = {};
      const trimmedName = attr.name.trim();
      const key = trimmedName.toLowerCase();

      if (!trimmedName) {
        rowErr.name = 'Please specify attribute name';
      } else if (seenNames.has(key)) {
        rowErr.name = 'Duplicate attribute name';
      } else {
        seenNames.add(key);
      }

      const requiresValues =
        attr.inputType === 'select' ||
        attr.inputType === 'number';
      if (requiresValues && attr.values.filter((v) => v.trim().length > 0).length === 0) {
        rowErr.values = 'Please specify attribute values';
      }

      if (rowErr.name || rowErr.values) {
        attrErrors[attr.id] = rowErr;
      }
    }

    if (Object.keys(attrErrors).length > 0) {
      errors.attributes = attrErrors;
    }
  }

  return errors;
}

export interface RgbColor {
  r: number;
  g: number;
  b: number;
}

export interface HsvColor {
  h: number;
  s: number;
  v: number;
}

const clampByte = (n: number) => Math.max(0, Math.min(255, Math.round(n)));

export function rgbToHex({ r, g, b }: RgbColor): string {
  return [r, g, b]
    .map((c) => clampByte(c).toString(16).padStart(2, '0'))
    .join('')
    .toUpperCase();
}

export function parseHexColor(raw: string): RgbColor | null {
  const cleaned = raw.trim().replace(/^#/, '');
  if (!/^[0-9a-fA-F]{6}$/.test(cleaned)) return null;
  return {
    r: Number.parseInt(cleaned.slice(0, 2), 16),
    g: Number.parseInt(cleaned.slice(2, 4), 16),
    b: Number.parseInt(cleaned.slice(4, 6), 16),
  };
}

export function hsvToRgb({ h, s, v }: HsvColor): RgbColor {
  const hue = ((h % 360) + 360) % 360;
  const c = v * s;
  const x = c * (1 - Math.abs(((hue / 60) % 2) - 1));
  const m = v - c;

  let r1 = 0;
  let g1 = 0;
  let b1 = 0;
  if (hue < 60) [r1, g1, b1] = [c, x, 0];
  else if (hue < 120) [r1, g1, b1] = [x, c, 0];
  else if (hue < 180) [r1, g1, b1] = [0, c, x];
  else if (hue < 240) [r1, g1, b1] = [0, x, c];
  else if (hue < 300) [r1, g1, b1] = [x, 0, c];
  else [r1, g1, b1] = [c, 0, x];

  return {
    r: clampByte((r1 + m) * 255),
    g: clampByte((g1 + m) * 255),
    b: clampByte((b1 + m) * 255),
  };
}

export function rgbToHsv({ r, g, b }: RgbColor): HsvColor {
  const rn = clampByte(r) / 255;
  const gn = clampByte(g) / 255;
  const bn = clampByte(b) / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const d = max - min;

  let h = 0;
  if (d !== 0) {
    if (max === rn) h = 60 * (((gn - bn) / d) % 6);
    else if (max === gn) h = 60 * ((bn - rn) / d + 2);
    else h = 60 * ((rn - gn) / d + 4);
  }
  if (h < 0) h += 360;

  return {
    h: Math.round(h),
    s: max === 0 ? 0 : d / max,
    v: max,
  };
}
