import { Pipette, Upload, X } from 'lucide-react';
import {
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import {
  hsvToRgb,
  parseHexColor,
  rgbToHex,
  rgbToHsv,
  validateCreateProject,
  type CreateProjectErrors,
  type RgbColor,
} from '../../lib/project-utils';

export type LabelShape = 'any' | 'rectangle';

export interface NewProjectInput {
  name: string;
  description: string;
  labelName: string;
  labelShape: LabelShape;
  labelColor: string;
  fileCount: number;
}

interface CreateProjectModalProps {
  onClose: () => void;
  onCreate: (input: NewProjectInput) => void;
}

const DEFAULT_COLOR = '#9CA3AF';
const INITIAL_PICKER_HEX = '22194D';

const PRESET_SWATCHES = [
  '#28D2EF', '#FB2852', '#31CBB5', '#FF0084', '#FF603F', '#DCFF1F', '#20B155', '#BE34EC',
  '#50F64E', '#2FB5F1', '#FFD136', '#7CE16A', '#F1F52A', '#5B88B4', '#937AF2', '#FF684E',
  '#E76DEB', '#2F7FCC', '#B54C50', '#CE2D64', '#CC9B2F', '#ACF0D6', '#F600CE', '#35EF23',
  '#F431B6', '#F77ABC', '#FF345F', '#F7942B', '#4939EF', '#753689',
];

export function CreateProjectModal({ onClose, onCreate }: CreateProjectModalProps) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [labelName, setLabelName] = useState('');
  const [labelShape, setLabelShape] = useState<LabelShape>('any');
  const [labelColor, setLabelColor] = useState(DEFAULT_COLOR);
  const [files, setFiles] = useState<File[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [errors, setErrors] = useState<CreateProjectErrors>({});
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

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const nextErrors = validateCreateProject(name, labelName, files.length);
    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      setCreatedMessage(false);
      return;
    }

    setErrors({});
    onCreate({
      name: name.trim(),
      description: description.trim(),
      labelName: labelName.trim(),
      labelShape,
      labelColor,
      fileCount: files.length,
    });
    setCreatedMessage(true);
    closeTimerRef.current = window.setTimeout(onClose, 900);
  };

  return (
    <div
      className="project-modal-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="project-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-project-title"
      >
        <h2 id="create-project-title" className="project-modal__title">
          Create New Project
        </h2>

        <form className="project-modal__form" onSubmit={handleSubmit} noValidate>
          <div className="project-modal__field">
            <label htmlFor="project-name" className="project-modal__label">
              Project Name <span className="project-modal__required">*</span>
            </label>
            <input
              id="project-name"
              type="text"
              placeholder="License Plate OCR v2"
              value={name}
              aria-invalid={Boolean(errors.name)}
              className={`project-modal__input${errors.name ? ' project-modal__input--error' : ''}`}
              onChange={(event) => {
                setName(event.target.value);
                if (errors.name) setErrors((prev) => ({ ...prev, name: undefined }));
              }}
            />
            {errors.name ? <span className="project-modal__error">{errors.name}</span> : null}
          </div>

          <div className="project-modal__field">
            <label htmlFor="project-description" className="project-modal__label">
              Description
            </label>
            <textarea
              id="project-description"
              rows={2}
              placeholder="Parking entrance images for OCR and driver face boxes."
              value={description}
              className="project-modal__textarea"
              onChange={(event) => setDescription(event.target.value)}
            />
          </div>

          <div className="project-modal__field">
            <label htmlFor="project-label-name" className="project-modal__label">
              Label <span className="project-modal__required">*</span>
            </label>

            <div className="project-modal__label-row">
              <div className="project-modal__label-col">
                <input
                  id="project-label-name"
                  type="text"
                  placeholder="Label Name"
                  value={labelName}
                  aria-invalid={Boolean(errors.labelName)}
                  aria-describedby={errors.labelName ? 'project-label-error' : undefined}
                  className={`project-modal__label-input${
                    errors.labelName ? ' project-modal__label-input--error' : ''
                  }`}
                  onChange={(event) => {
                    setLabelName(event.target.value);
                    if (errors.labelName) {
                      setErrors((prev) => ({ ...prev, labelName: undefined }));
                    }
                  }}
                />
                {errors.labelName ? (
                  <span id="project-label-error" className="project-modal__error">
                    {errors.labelName}
                  </span>
                ) : null}
              </div>

              <select
                aria-label="Label shape"
                className="project-modal__shape-select"
                value={labelShape}
                onChange={(event) => setLabelShape(event.target.value as LabelShape)}
              >
                <option value="any">Any</option>
                <option value="rectangle">Rectangle</option>
              </select>

              <div className="project-modal__color-anchor">
                <button
                  type="button"
                  aria-label="Select label color"
                  aria-expanded={pickerOpen}
                  className="project-modal__color-btn"
                  onClick={() => {
                    const current = parseHexColor(labelColor);
                    if (current) syncFromRgb(current);
                    setPickerOpen((open) => !open);
                  }}
                >
                  <span
                    className="project-modal__color-dot"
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
            </div>
          </div>

          <div className="project-modal__field">
            <span className="project-modal__label">
              Import File <span className="project-modal__required">*</span>
            </span>

            <div
              role="button"
              tabIndex={0}
              className={`project-modal__dropzone${
                isDragging ? ' project-modal__dropzone--active' : ''
              }${errors.files ? ' project-modal__dropzone--error' : ''}`}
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
              <span className="project-modal__dropzone-title">
                Click or drag files to this area
              </span>
              <span className="project-modal__dropzone-hint">
                You can upload an archive with images, a file text or multiple images
              </span>
              {files.length > 0 ? (
                <span className="project-modal__file-summary">
                  {files.length === 1 ? files[0].name : `${files.length} files selected`}
                </span>
              ) : null}
            </div>
            {errors.files ? <span className="project-modal__error">{errors.files}</span> : null}
          </div>

          <div className="project-modal__footer">
            <div role="status" aria-live="polite" className="project-modal__success">
              {createdMessage ? 'Created successfully, turn back projects page' : ''}
            </div>

            <div className="project-modal__footer-actions">
              <button
                type="button"
                className="project-modal__cancel-btn"
                onClick={onClose}
              >
                Cancel
              </button>
              <button type="submit" className="project-modal__submit-btn">
                Submit &amp; Continue
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
