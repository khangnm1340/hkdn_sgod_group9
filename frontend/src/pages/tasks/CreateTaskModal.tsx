import { Pipette, PlusCircle, Trash2, Upload, X } from 'lucide-react';
import {
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import { getApiErrorMessage } from '../../lib/api-client';
import type { EditorMode } from '../../lib/editor-utils';
import {
  hsvToRgb,
  parseAttributeValues,
  parseHexColor,
  rgbToHex,
  rgbToHsv,
  validateCreateTask,
  type AttributeInputType,
  type CreateTaskErrors,
  type LabelAttribute,
  type RgbColor,
} from '../../lib/task-utils';

export type LabelShape = 'any' | 'rectangle';

export interface NewTaskInput {
  name: string;
  description: string;
  labelType: EditorMode;
  imageQuality: number;
  overlapSize: number | null;
  segmentSize: number | null;
  labelName: string;
  labelShape: LabelShape;
  labelColor: string;
  attributes: LabelAttribute[];
  fileCount: number;
  files: File[];
}

interface CreateTaskModalProps {
  onClose: () => void;
  onCreate: (input: NewTaskInput) => Promise<void> | void;
}

const DEFAULT_COLOR = '#9CA3AF';
const INITIAL_PICKER_HEX = '22194D';

const PRESET_SWATCHES = [
  '#28D2EF', '#FB2852', '#31CBB5', '#FF0084', '#FF603F', '#DCFF1F', '#20B155', '#BE34EC',
  '#50F64E', '#2FB5F1', '#FFD136', '#7CE16A', '#F1F52A', '#5B88B4', '#937AF2', '#FF684E',
  '#E76DEB', '#2F7FCC', '#B54C50', '#CE2D64', '#CC9B2F', '#ACF0D6', '#F600CE', '#35EF23',
  '#F431B6', '#F77ABC', '#FF345F', '#F7942B', '#4939EF', '#753689',
];

export function CreateTaskModal({ onClose, onCreate }: CreateTaskModalProps) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [labelType, setLabelType] = useState<EditorMode>('ocr');
  const [imageQuality, setImageQuality] = useState('70');
  const [overlapSize, setOverlapSize] = useState('');
  const [segmentSize, setSegmentSize] = useState('');
  const [labelName, setLabelName] = useState('');
  const [labelShape, setLabelShape] = useState<LabelShape>('any');
  const [labelColor, setLabelColor] = useState(DEFAULT_COLOR);
  const [attributes, setAttributes] = useState<LabelAttribute[]>([]);
  const [attrDrafts, setAttrDrafts] = useState<Record<string, string>>({});
  const [files, setFiles] = useState<File[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [errors, setErrors] = useState<CreateTaskErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [createdMessage, setCreatedMessage] = useState(false);

  const [pickerOpen, setPickerOpen] = useState(false);
  const [hsv, setHsv] = useState(() => rgbToHsv(parseHexColor(INITIAL_PICKER_HEX)!));
  const [hexInput, setHexInput] = useState(INITIAL_PICKER_HEX);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const svBoxRef = useRef<HTMLDivElement>(null);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (pickerOpen) setPickerOpen(false);
        else onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      if (closeTimerRef.current !== null) window.clearTimeout(closeTimerRef.current);
    };
  }, [onClose, pickerOpen]);

  const draftRgb = hsvToRgb(hsv);
  const draftHex = `#${rgbToHex(draftRgb)}`;

  const syncFromRgb = (rgb: RgbColor) => {
    setHsv(rgbToHsv(rgb));
    setHexInput(rgbToHex(rgb));
  };

  const handleSvPointer = (event: ReactMouseEvent<HTMLDivElement>) => {
    const rect = svBoxRef.current?.getBoundingClientRect();
    if (!rect) return;
    const s = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    const v = Math.max(0, Math.min(1, 1 - (event.clientY - rect.top) / rect.height));
    const nextHsv = { h: hsv.h, s, v };
    setHsv(nextHsv);
    setHexInput(rgbToHex(hsvToRgb(nextHsv)));
  };

  const handleChannelChange = (channel: keyof RgbColor, raw: string) => {
    const num = Number.parseInt(raw || '0', 10);
    if (Number.isNaN(num)) return;
    syncFromRgb({ ...draftRgb, [channel]: Math.max(0, Math.min(255, num)) });
  };

  const applyFiles = (incoming: FileList | null) => {
    if (!incoming || incoming.length === 0) return;
    setFiles(Array.from(incoming));
    setErrors((prev) => ({ ...prev, files: undefined }));
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    applyFiles(event.dataTransfer.files);
  };

  const clearAttrError = (id: string, field: 'name' | 'values') => {
    setErrors((prev) => {
      const row = prev.attributes?.[id];
      if (!row || !row[field]) return prev;
      const nextRow = { ...row, [field]: undefined };
      const nextAttrs = { ...prev.attributes };
      if (!nextRow.name && !nextRow.values) delete nextAttrs[id];
      else nextAttrs[id] = nextRow;
      return {
        ...prev,
        attributes: Object.keys(nextAttrs).length > 0 ? nextAttrs : undefined,
      };
    });
  };

  const handleAddAttribute = () => {
    setAttributes((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        name: '',
        inputType: 'select',
        values: [],
        mutable: false,
      },
    ]);
  };

  const handleRemoveAttribute = (id: string) => {
    setAttributes((prev) => prev.filter((attr) => attr.id !== id));
    setAttrDrafts((prev) => {
      if (!(id in prev)) return prev;
      const next = { ...prev };
      delete next[id];
      return next;
    });
    setErrors((prev) => {
      if (!prev.attributes?.[id]) return prev;
      const nextAttrs = { ...prev.attributes };
      delete nextAttrs[id];
      return {
        ...prev,
        attributes: Object.keys(nextAttrs).length > 0 ? nextAttrs : undefined,
      };
    });
  };

  const updateAttribute = (id: string, patch: Partial<LabelAttribute>) => {
    setAttributes((prev) =>
      prev.map((attr) => (attr.id === id ? { ...attr, ...patch } : attr)),
    );
  };

  const handleAttrTypeChange = (attr: LabelAttribute, nextType: AttributeInputType) => {
    let nextValues = attr.values;
    if ((nextType === 'text' || nextType === 'number') && attr.values.length > 1) {
      nextValues = [attr.values[0]];
    }
    setAttrDrafts((prev) => ({ ...prev, [attr.id]: '' }));
    clearAttrError(attr.id, 'values');
    updateAttribute(attr.id, { inputType: nextType, values: nextValues });
  };

  const commitAttrDraftTokens = (attr: LabelAttribute) => {
    const raw = attrDrafts[attr.id] ?? '';
    const incoming = parseAttributeValues(raw);
    if (incoming.length === 0) {
      if (raw) setAttrDrafts((prev) => ({ ...prev, [attr.id]: '' }));
      return attr.values;
    }
    const merged = [...attr.values];
    for (const token of incoming) {
      if (!merged.includes(token)) merged.push(token);
    }
    updateAttribute(attr.id, { values: merged });
    setAttrDrafts((prev) => ({ ...prev, [attr.id]: '' }));
    clearAttrError(attr.id, 'values');
    return merged;
  };

  const removeAttrValueChip = (attr: LabelAttribute, valueToRemove: string) => {
    updateAttribute(attr.id, {
      values: attr.values.filter((v) => v !== valueToRemove),
    });
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    const flushedAttributes: LabelAttribute[] = attributes.map((attr) => {
      if (attr.inputType === 'select') {
        const extra = parseAttributeValues(attrDrafts[attr.id] ?? '');
        const merged = [...attr.values];
        for (const token of extra) {
          if (!merged.includes(token)) merged.push(token);
        }
        return { ...attr, name: attr.name.trim(), values: merged };
      }
      const single = (attr.values[0] ?? '').trim();
      return {
        ...attr,
        name: attr.name.trim(),
        values: single ? [single] : [],
      };
    });

    const nextErrors = validateCreateTask(
      name,
      labelName,
      files.length,
      flushedAttributes,
      { imageQuality, overlapSize, segmentSize },
    );
    if (Object.keys(nextErrors).length > 0) {
      setAttributes(flushedAttributes);
      setAttrDrafts({});
      setErrors(nextErrors);
      setSubmitError(null);
      setCreatedMessage(false);
      return;
    }

    setErrors({});
    setSubmitError(null);
    setAttributes(flushedAttributes);
    setAttrDrafts({});
    setIsSubmitting(true);
    try {
      await onCreate({
        name: name.trim(),
        description: description.trim(),
        labelType,
        imageQuality: Number.parseInt(imageQuality.trim(), 10),
        overlapSize: overlapSize.trim() ? Number.parseInt(overlapSize.trim(), 10) : null,
        segmentSize: segmentSize.trim() ? Number.parseInt(segmentSize.trim(), 10) : null,
        labelName: labelName.trim(),
        labelShape,
        labelColor,
        attributes: flushedAttributes,
        fileCount: files.length,
        files,
      });
      setCreatedMessage(true);
      closeTimerRef.current = window.setTimeout(onClose, 900);
    } catch (err) {
      setSubmitError(getApiErrorMessage(err, 'Failed to create task or upload files.'));
      setCreatedMessage(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="task-modal-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="task-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-task-title"
      >
        <h2 id="create-task-title" className="task-modal__title">
          Create New Task
        </h2>

        <form className="task-modal__form" onSubmit={handleSubmit} noValidate>
          <div className="task-modal__field">
            <label htmlFor="task-name" className="task-modal__label">
              Task Name <span className="task-modal__required">*</span>
            </label>
            <input
              id="task-name"
              type="text"
              placeholder="License Plate OCR v2"
              value={name}
              aria-invalid={Boolean(errors.name)}
              className={`task-modal__input${errors.name ? ' task-modal__input--error' : ''}`}
              onChange={(event) => {
                setName(event.target.value);
                if (errors.name) setErrors((prev) => ({ ...prev, name: undefined }));
              }}
            />
            {errors.name ? <span className="task-modal__error">{errors.name}</span> : null}
          </div>

          <div className="task-modal__field">
            <label htmlFor="task-description" className="task-modal__label">
              Description
            </label>
            <textarea
              id="task-description"
              rows={2}
              placeholder="Parking entrance images for OCR and driver face boxes."
              value={description}
              className="task-modal__textarea"
              onChange={(event) => setDescription(event.target.value)}
            />
          </div>

          <div className="task-modal__field">
            <label htmlFor="task-label-type" className="task-modal__label">
              Label Type <span className="task-modal__required">*</span>
            </label>
            <select
              id="task-label-type"
              className="task-modal__input"
              value={labelType}
              onChange={(event) => setLabelType(event.target.value as EditorMode)}
            >
              <option value="ocr">OCR</option>
              <option value="face">Face</option>
            </select>
          </div>

          <div className="task-modal__config-grid">
            <div className="task-modal__field">
              <label htmlFor="task-image-quality" className="task-modal__label">
                Image quality <span className="task-modal__required">*</span>
              </label>
              <div
                className={`task-modal__config-input-wrap${
                  errors.imageQuality ? ' task-modal__config-input-wrap--error' : ''
                }`}
              >
                <input
                  id="task-image-quality"
                  type="number"
                  min={1}
                  max={100}
                  step={1}
                  value={imageQuality}
                  aria-invalid={Boolean(errors.imageQuality)}
                  className="task-modal__config-input-inner"
                  onChange={(event) => {
                    setImageQuality(event.target.value);
                    if (errors.imageQuality) {
                      setErrors((prev) => ({ ...prev, imageQuality: undefined }));
                    }
                  }}
                />
                <span className="task-modal__input-suffix" aria-hidden="true">
                  %
                </span>
              </div>
              {errors.imageQuality ? (
                <span className="task-modal__error">{errors.imageQuality}</span>
              ) : null}
            </div>

            <div className="task-modal__field">
              <label htmlFor="task-overlap-size" className="task-modal__label">
                Overlap size
              </label>
              <input
                id="task-overlap-size"
                type="number"
                min={0}
                step={1}
                value={overlapSize}
                aria-invalid={Boolean(errors.overlapSize)}
                className={`task-modal__config-input${
                  errors.overlapSize ? ' task-modal__config-input--error' : ''
                }`}
                onChange={(event) => {
                  setOverlapSize(event.target.value);
                  if (errors.overlapSize) {
                    setErrors((prev) => ({ ...prev, overlapSize: undefined }));
                  }
                }}
              />
              {errors.overlapSize ? (
                <span className="task-modal__error">{errors.overlapSize}</span>
              ) : null}
            </div>

            <div className="task-modal__field">
              <label htmlFor="task-segment-size" className="task-modal__label">
                Segment size
              </label>
              <input
                id="task-segment-size"
                type="number"
                min={1}
                step={1}
                value={segmentSize}
                aria-invalid={Boolean(errors.segmentSize)}
                className={`task-modal__config-input${
                  errors.segmentSize ? ' task-modal__config-input--error' : ''
                }`}
                onChange={(event) => {
                  setSegmentSize(event.target.value);
                  if (errors.segmentSize || errors.overlapSize) {
                    setErrors((prev) => ({
                      ...prev,
                      segmentSize: undefined,
                      overlapSize: undefined,
                    }));
                  }
                }}
              />
              {errors.segmentSize ? (
                <span className="task-modal__error">{errors.segmentSize}</span>
              ) : null}
            </div>
          </div>

          <div className="task-modal__field">
            <label htmlFor="task-label-name" className="task-modal__label">
              Label <span className="task-modal__required">*</span>
            </label>

            <div className="task-modal__label-row">
              <div className="task-modal__label-col">
                <input
                  id="task-label-name"
                  type="text"
                  placeholder="Label Name"
                  value={labelName}
                  aria-invalid={Boolean(errors.labelName)}
                  aria-describedby={errors.labelName ? 'task-label-error' : undefined}
                  className={`task-modal__label-input${
                    errors.labelName ? ' task-modal__label-input--error' : ''
                  }`}
                  onChange={(event) => {
                    setLabelName(event.target.value);
                    if (errors.labelName) {
                      setErrors((prev) => ({ ...prev, labelName: undefined }));
                    }
                  }}
                />
                {errors.labelName ? (
                  <span id="task-label-error" className="task-modal__error">
                    {errors.labelName}
                  </span>
                ) : null}
              </div>

              <select
                aria-label="Label shape"
                className="task-modal__shape-select"
                value={labelShape}
                onChange={(event) => setLabelShape(event.target.value as LabelShape)}
              >
                <option value="any">Any</option>
                <option value="rectangle">Rectangle</option>
              </select>

              <div className="task-modal__color-anchor">
                <button
                  type="button"
                  aria-label="Select label color"
                  aria-expanded={pickerOpen}
                  className="task-modal__color-btn"
                  onClick={() => {
                    const current = parseHexColor(labelColor);
                    if (current) syncFromRgb(current);
                    setPickerOpen((open) => !open);
                  }}
                >
                  <span
                    className="task-modal__color-dot"
                    style={{ backgroundColor: labelColor }}
                  />
                  <Pipette size={15} aria-hidden="true" />
                </button>

                {pickerOpen ? (
                  <div className="color-popover" role="dialog" aria-label="Select color">
                    <div className="color-popover__header">
                      <span className="color-popover__title">Select color</span>
                      <button
                        type="button"
                        aria-label="Close color picker"
                        className="color-popover__close"
                        onClick={() => setPickerOpen(false)}
                      >
                        <X size={15} />
                      </button>
                    </div>

                    <div
                      ref={svBoxRef}
                      className="color-popover__sv"
                      style={{
                        backgroundImage: `linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, hsl(${hsv.h}, 100%, 50%))`,
                      }}
                      onMouseDown={handleSvPointer}
                      onMouseMove={(event) => {
                        if (event.buttons === 1) handleSvPointer(event);
                      }}
                    >
                      <span
                        className="color-popover__sv-cursor"
                        style={{
                          left: `${hsv.s * 100}%`,
                          top: `${(1 - hsv.v) * 100}%`,
                        }}
                      />
                    </div>

                    <div className="color-popover__hue-row">
                      <input
                        type="range"
                        min={0}
                        max={360}
                        aria-label="Hue"
                        value={hsv.h}
                        className="color-popover__hue"
                        onChange={(event) => {
                          const nextHsv = { ...hsv, h: Number(event.target.value) };
                          setHsv(nextHsv);
                          setHexInput(rgbToHex(hsvToRgb(nextHsv)));
                        }}
                      />
                      <span
                        className="color-popover__preview"
                        style={{ backgroundColor: draftHex }}
                      />
                    </div>

                    <div className="color-popover__fields">
                      <label className="color-popover__field">
                        <input
                          type="text"
                          maxLength={6}
                          value={hexInput}
                          className="color-popover__field-input"
                          onChange={(event) => {
                            const raw = event.target.value.replace(/[^0-9a-fA-F]/g, '').toUpperCase();
                            setHexInput(raw);
                            const parsed = parseHexColor(raw);
                            if (parsed) setHsv(rgbToHsv(parsed));
                          }}
                        />
                        <span className="color-popover__field-label">Hex</span>
                      </label>
                      {(['r', 'g', 'b'] as const).map((channel) => (
                        <label key={channel} className="color-popover__field">
                          <input
                            type="number"
                            min={0}
                            max={255}
                            value={draftRgb[channel]}
                            className="color-popover__field-input"
                            onChange={(event) => handleChannelChange(channel, event.target.value)}
                          />
                          <span className="color-popover__field-label">
                            {channel.toUpperCase()}
                          </span>
                        </label>
                      ))}
                    </div>

                    <div className="color-popover__swatches">
                      {PRESET_SWATCHES.map((swatch) => (
                        <button
                          key={swatch}
                          type="button"
                          aria-label={`Select ${swatch}`}
                          className="color-popover__swatch"
                          style={{ backgroundColor: swatch }}
                          onClick={() => {
                            const parsed = parseHexColor(swatch);
                            if (parsed) syncFromRgb(parsed);
                          }}
                        />
                      ))}
                    </div>

                    <div className="color-popover__actions">
                      <button
                        type="button"
                        className="color-popover__btn"
                        onClick={() => {
                          syncFromRgb(parseHexColor(DEFAULT_COLOR)!);
                          setLabelColor(DEFAULT_COLOR);
                        }}
                      >
                        Reset
                      </button>
                      <button
                        type="button"
                        className="color-popover__btn"
                        onClick={() => setPickerOpen(false)}
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        className="color-popover__btn color-popover__btn--ok"
                        onClick={() => {
                          setLabelColor(draftHex);
                          setPickerOpen(false);
                        }}
                      >
                        Ok
                      </button>
                    </div>
                  </div>
                ) : null}
              </div>

              <button
                type="button"
                className="task-modal__add-attr-btn"
                onClick={handleAddAttribute}
              >
                <span>Add an attribute</span>
                <PlusCircle size={15} aria-hidden="true" />
              </button>
            </div>

            {attributes.length > 0 ? (
              <div className="task-modal__attr-list" role="group" aria-label="Label attributes">
                {attributes.map((attr, idx) => {
                  const rowError = errors.attributes?.[attr.id];
                  const isMultiValue = attr.inputType === 'select';
                  const draftVal = attrDrafts[attr.id] ?? '';

                  return (
                    <div key={attr.id} className="task-modal__attr-row">
                      <div className="task-modal__label-col">
                        <input
                          type="text"
                          placeholder="Name"
                          aria-label={`Attribute ${idx + 1} name`}
                          aria-invalid={Boolean(rowError?.name)}
                          value={attr.name}
                          className={`task-modal__attr-name${
                            rowError?.name ? ' task-modal__label-input--error' : ''
                          }`}
                          onChange={(event) => {
                            updateAttribute(attr.id, { name: event.target.value });
                            clearAttrError(attr.id, 'name');
                          }}
                        />
                        {rowError?.name ? (
                          <span className="task-modal__error">{rowError.name}</span>
                        ) : null}
                      </div>

                      <select
                        aria-label={`Attribute ${idx + 1} type`}
                        className="task-modal__shape-select"
                        value={attr.inputType}
                        onChange={(event) =>
                          handleAttrTypeChange(
                            attr,
                            event.target.value as AttributeInputType,
                          )
                        }
                      >
                        <option value="select">Select</option>
                        <option value="text">Text</option>
                        <option value="number">Number</option>
                      </select>

                      <div className="task-modal__attr-values-col">
                        {isMultiValue ? (
                          <div
                            className={`task-modal__attr-tags-box${
                              rowError?.values ? ' task-modal__label-input--error' : ''
                            }`}
                          >
                            {attr.values.map((val) => (
                              <span key={val} className="task-modal__attr-chip">
                                <span>{val}</span>
                                <button
                                  type="button"
                                  className="task-modal__attr-chip-remove"
                                  aria-label={`Remove value ${val}`}
                                  onClick={() => removeAttrValueChip(attr, val)}
                                >
                                  <X size={12} aria-hidden="true" />
                                </button>
                              </span>
                            ))}
                            <input
                              type="text"
                              aria-label={`Attribute ${idx + 1} values`}
                              placeholder={
                                attr.values.length === 0
                                  ? 'Attribute values (press Enter)'
                                  : ''
                              }
                              value={draftVal}
                              className="task-modal__attr-tags-input"
                              onChange={(event) => {
                                const val = event.target.value;
                                if (val.includes(',')) {
                                  const parts = val.split(',');
                                  const remainder = parts.pop() ?? '';
                                  const tokens = parseAttributeValues(parts.join(','));
                                  if (tokens.length > 0) {
                                    const merged = [...attr.values];
                                    for (const token of tokens) {
                                      if (!merged.includes(token)) merged.push(token);
                                    }
                                    updateAttribute(attr.id, { values: merged });
                                    clearAttrError(attr.id, 'values');
                                  }
                                  setAttrDrafts((prev) => ({
                                    ...prev,
                                    [attr.id]: remainder,
                                  }));
                                } else {
                                  setAttrDrafts((prev) => ({
                                    ...prev,
                                    [attr.id]: val,
                                  }));
                                }
                              }}
                              onKeyDown={(event) => {
                                if (event.key === 'Enter') {
                                  event.preventDefault();
                                  commitAttrDraftTokens(attr);
                                } else if (
                                  event.key === 'Backspace' &&
                                  !draftVal &&
                                  attr.values.length > 0
                                ) {
                                  removeAttrValueChip(
                                    attr,
                                    attr.values[attr.values.length - 1],
                                  );
                                }
                              }}
                              onBlur={() => commitAttrDraftTokens(attr)}
                            />
                          </div>
                        ) : (
                          <input
                            type="text"
                            aria-label={`Attribute ${idx + 1} values`}
                            aria-invalid={Boolean(rowError?.values)}
                            placeholder={
                              attr.inputType === 'number'
                                ? 'min;max;step (e.g. 0;100;1)'
                                : 'Default value'
                            }
                            value={attr.values[0] ?? ''}
                            className={`task-modal__attr-single-input${
                              rowError?.values ? ' task-modal__label-input--error' : ''
                            }`}
                            onChange={(event) => {
                              updateAttribute(attr.id, {
                                values: event.target.value ? [event.target.value] : [],
                              });
                              clearAttrError(attr.id, 'values');
                            }}
                          />
                        )}
                        {rowError?.values ? (
                          <span className="task-modal__error">{rowError.values}</span>
                        ) : null}
                      </div>

                      <label className="task-modal__attr-mutable">
                        <input
                          type="checkbox"
                          checked={attr.mutable}
                          onChange={(event) =>
                            updateAttribute(attr.id, { mutable: event.target.checked })
                          }
                        />
                        <span>Mutable</span>
                      </label>

                      <button
                        type="button"
                        className="task-modal__attr-delete"
                        aria-label={`Delete attribute ${idx + 1}`}
                        title="Delete attribute"
                        onClick={() => handleRemoveAttribute(attr.id)}
                      >
                        <Trash2 size={16} aria-hidden="true" />
                      </button>
                    </div>
                  );
                })}
              </div>
            ) : null}
          </div>

          <div className="task-modal__field">
            <span className="task-modal__label">
              Import File <span className="task-modal__required">*</span>
            </span>

            <div
              role="button"
              tabIndex={0}
              className={`task-modal__dropzone${
                isDragging ? ' task-modal__dropzone--active' : ''
              }${errors.files ? ' task-modal__dropzone--error' : ''}`}
              onClick={() => fileInputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              onDragOver={(event) => {
                event.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={handleDrop}
            >
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".zip,.rar,.7z,.tar,.gz,.txt,image/*"
                hidden
                onChange={(event) => applyFiles(event.target.files)}
              />
              <Upload size={22} aria-hidden="true" />
              <span className="task-modal__dropzone-title">
                Click or drag files to this area
              </span>
              <span className="task-modal__dropzone-hint">
                You can upload an archive with images, a file text or multiple images
              </span>
              {files.length > 0 ? (
                <span className="task-modal__file-summary">
                  {files.length === 1 ? files[0].name : `${files.length} files selected`}
                </span>
              ) : null}
            </div>
            {errors.files ? <span className="task-modal__error">{errors.files}</span> : null}
          </div>

          <div className="task-modal__footer">
            {submitError ? (
              <div role="alert" className="task-modal__error">
                {submitError}
              </div>
            ) : (
              <div role="status" aria-live="polite" className="task-modal__success">
                {createdMessage ? 'Created successfully, turn back tasks page' : ''}
              </div>
            )}

            <div className="task-modal__footer-actions">
              <button
                type="button"
                className="task-modal__cancel-btn"
                disabled={isSubmitting}
                onClick={onClose}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="task-modal__submit-btn"
                disabled={isSubmitting}
              >
                {isSubmitting ? 'Uploading...' : 'Submit & Continue'}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
