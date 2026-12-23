import {
  ArrowRight,
  Check,
  CheckCircle2,
  Download,
  RefreshCw,
  ScanFace,
  ScanText,
  ShieldCheck,
  Sparkles,
  Upload,
  UserCheck,
  Users,
} from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../../lib/auth-context';
import './OverviewPage.css';

type DemoMode = 'ocr' | 'face' | 'ai';
type BoxStatus = 'correct' | 'return';

interface DemoBox {
  id: string;
  label: string;
  text: string;
  confidence: number;
  coords: string;
  status: BoxStatus;
  style: { top: string; left: string; width: string; height: string };
}

const DEMO_BOXES: Record<DemoMode, DemoBox[]> = {
  ocr: [
    {
      id: 'ocr-vendor',
      label: 'vendor',
      text: 'LABEL SPACE LABS',
      confidence: 0.99,
      coords: 'x:54 y:42 w:196 h:34',
      status: 'correct',
      style: { top: '12%', left: '9%', width: '40%', height: '14%' },
    },
    {
      id: 'ocr-inv',
      label: 'invoice_no',
      text: 'INV-2026-0841',
      confidence: 0.96,
      coords: 'x:312 y:46 w:130 h:28',
      status: 'correct',
      style: { top: '12%', left: '65%', width: '25%', height: '11%' },
    },
    {
      id: 'ocr-total',
      label: 'total_amount',
      text: '$1,480.00',
      confidence: 0.98,
      coords: 'x:320 y:228 w:122 h:32',
      status: 'correct',
      style: { top: '76%', left: '68%', width: '22%', height: '12%' },
    },
  ],
  face: [
    {
      id: 'face-1',
      label: 'face_front',
      text: 'ID #01 · Neutral',
      confidence: 0.97,
      coords: 'x:82 y:64 w:112 h:134',
      status: 'correct',
      style: { top: '20%', left: '14%', width: '24%', height: '48%' },
    },
    {
      id: 'face-2',
      label: 'face_front',
      text: 'ID #02 · Glasses',
      confidence: 0.95,
      coords: 'x:236 y:52 w:118 h:142',
      status: 'correct',
      style: { top: '16%', left: '42%', width: '25%', height: '52%' },
    },
    {
      id: 'face-3',
      label: 'face_profile',
      text: 'ID #03 · Occluded',
      confidence: 0.89,
      coords: 'x:388 y:86 w:98 h:118',
      status: 'correct',
      style: { top: '28%', left: '72%', width: '20%', height: '42%' },
    },
  ],
  ai: [
    {
      id: 'ai-1',
      label: 'ai_ocr_title',
      text: 'LABEL SPACE LABS',
      confidence: 0.98,
      coords: 'x:54 y:42 w:196 h:34',
      status: 'correct',
      style: { top: '12%', left: '9%', width: '40%', height: '14%' },
    },
    {
      id: 'ai-2',
      label: 'ai_line_item',
      text: 'OCR Batch · 2,400 imgs',
      confidence: 0.61,
      coords: 'x:54 y:126 w:268 h:34',
      status: 'return',
      style: { top: '42%', left: '9%', width: '46%', height: '11%' },
    },
    {
      id: 'ai-3',
      label: 'ai_total',
      text: '$1,480.00',
      confidence: 0.94,
      coords: 'x:320 y:228 w:122 h:32',
      status: 'correct',
      style: { top: '76%', left: '68%', width: '22%', height: '12%' },
    },
  ],
};

const WORKFLOW_STEPS = [
  {
    num: '01',
    title: 'Upload & Segment',
    body: 'Import raw image batches or dataset archives and split tasks into manageable jobs automatically.',
    Icon: Upload,
  },
  {
    num: '02',
    title: 'AI Auto-Label',
    body: 'Pre-label OCR & Face frames with AI, then triage Correct and Return predictions in seconds.',
    Icon: Sparkles,
  },
  {
    num: '03',
    title: 'Multi-Stage QC',
    body: 'Move every job from Annotation to Validation and Acceptance with per-image review comments.',
    Icon: ShieldCheck,
  },
  {
    num: '04',
    title: 'Export Dataset',
    body: 'Download verified annotations as JSON or full Label Space 1.0 ZIP bundles with images.',
    Icon: Download,
  },
] as const;

const ROLE_CARDS = [
  {
    role: 'Owner',
    badgeClass: 'ov-role-card__badge--owner',
    featured: false,
    title: 'Workspace Governance',
    desc: 'Set up organizations, invite collaborators, and keep task datasets structured across teams.',
    points: [
      'Create organizations and switch workspaces',
      'Invite members and manage role permissions',
      'Oversee all tasks, jobs, and exports',
    ],
  },
  {
    role: 'Supervisor',
    badgeClass: 'ov-role-card__badge--supervisor',
    featured: true,
    title: 'Assignment & Quality Control',
    desc: 'Balance annotation workloads and enforce accuracy before datasets reach training.',
    points: [
      'Assign jobs to annotators and reviewers',
      'Accept or reject images with targeted QC comments',
      'Promote jobs through Validation & Acceptance',
    ],
  },
  {
    role: 'Worker',
    badgeClass: 'ov-role-card__badge--worker',
    featured: false,
    title: 'Focused Labeling Flow',
    desc: 'Jump straight into the canvas editor with zero clutter and resume from your exact frame.',
    points: [
      'Annotate OCR & Face boxes with keyboard shortcuts',
      'Review AI auto-label predictions (Correct / Return)',
      'Fix rejected images and resubmit cleanly',
    ],
  },
] as const;

export function OverviewPage() {
  const { isAuthenticated } = useAuth();
  const [mode, setMode] = useState<DemoMode>('ai');
  const [selectedId, setSelectedId] = useState<string>('ai-2');
  const [statusOverrides, setStatusOverrides] = useState<Record<string, BoxStatus>>({});

  const boxes = DEMO_BOXES[mode];
  const activeBox = boxes.find((b) => b.id === selectedId) ?? boxes[0];
  const activeStatus: BoxStatus = statusOverrides[activeBox.id] ?? activeBox.status;

  const handleModeChange = (nextMode: DemoMode) => {
    setMode(nextMode);
    const defaultBox = nextMode === 'ai' ? DEMO_BOXES.ai[1] : DEMO_BOXES[nextMode][0];
    setSelectedId(defaultBox.id);
  };

  const toggleActiveStatus = () => {
    setStatusOverrides((prev) => ({
      ...prev,
      [activeBox.id]: activeStatus === 'correct' ? 'return' : 'correct',
    }));
  };

  return (
    <div className="ov-page">
      <header className="ov-header">
        <div className="ov-container ov-nav">
          <Link to="/" className="ov-brand">
            <span className="ov-brand__mark" aria-hidden="true">
              <ScanText size={18} strokeWidth={2.4} />
            </span>
            <span>LABEL SPACE</span>
          </Link>

          <nav className="ov-nav__links" aria-label="Overview sections">
            <a href="#about" className="ov-nav__link">
              About
            </a>
            <a href="#workflow" className="ov-nav__link">
              Workflow
            </a>
            <a href="#roles" className="ov-nav__link">
              Roles
            </a>
          </nav>

          <div className="ov-nav__actions">
            {isAuthenticated ? (
              <>
                <Link to="/jobs" className="ov-btn ov-btn--sm ov-btn--text-dark">
                  Jobs
                </Link>
                <Link to="/tasks" className="ov-btn ov-btn--sm ov-btn--primary">
                  Open Workspace
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </>
            ) : (
              <>
                <Link to="/login" className="ov-btn ov-btn--sm ov-btn--text-dark">
                  Sign In
                </Link>
                <Link to="/register" className="ov-btn ov-btn--sm ov-btn--primary">
                  Sign Up
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main>
        {/* ── Hero + Interactive Mock Canvas ── */}
        <section className="ov-hero" id="about">
          <div className="ov-container ov-hero__grid">
            <div>
              <div className="ov-eyebrow">
                <span className="ov-eyebrow__dot" aria-hidden="true" />
                OCR &amp; Face Annotation Studio
              </div>

              <h1 className="ov-hero__title">
                Label faster.
                <br />
                Ship <span className="ov-hero__highlight">cleaner datasets.</span>
              </h1>

              <p className="ov-hero__subtitle">
                Combine manual precision, AI pre-labeling, and three-stage QC review in one focused
                workspace built for OCR and Face vision teams.
              </p>

              <div className="ov-hero__cta">
                {isAuthenticated ? (
                  <>
                    <Link to="/tasks" className="ov-btn ov-btn--lg ov-btn--primary">
                      Open Tasks
                      <ArrowRight size={16} aria-hidden="true" />
                    </Link>
                    <Link to="/jobs" className="ov-btn ov-btn--lg ov-btn--ghost-dark">
                      View My Jobs
                    </Link>
                  </>
                ) : (
                  <>
                    <Link to="/register" className="ov-btn ov-btn--lg ov-btn--primary">
                      Start Labeling
                      <ArrowRight size={16} aria-hidden="true" />
                    </Link>
                    <Link to="/login" className="ov-btn ov-btn--lg ov-btn--ghost-dark">
                      Sign In
                    </Link>
                  </>
                )}
              </div>

              <div className="ov-hero__chips">
                <span className="ov-chip">
                  <ScanText size={15} aria-hidden="true" />
                  OCR &amp; Face modes
                </span>
                <span className="ov-chip">
                  <Sparkles size={15} aria-hidden="true" />
                  AI Auto-Label triage
                </span>
                <span className="ov-chip">
                  <CheckCircle2 size={15} aria-hidden="true" />
                  3-stage QC workflow
                </span>
              </div>
            </div>

            {/* Interactive Editor Preview */}
            <div className="ov-demo" aria-label="Interactive annotation canvas preview">
              <div className="ov-demo__bar">
                <div className="ov-demo__window-dots" aria-hidden="true">
                  <span className="ov-demo__dot ov-demo__dot--orange" />
                  <span className="ov-demo__dot ov-demo__dot--yellow" />
                  <span className="ov-demo__dot" />
                </div>

                <div className="ov-demo__tabs" role="tablist" aria-label="Annotation preview mode">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mode === 'ocr'}
                    className={`ov-demo__tab${mode === 'ocr' ? ' ov-demo__tab--active' : ''}`}
                    onClick={() => handleModeChange('ocr')}
                  >
                    <ScanText size={13} aria-hidden="true" />
                    OCR
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mode === 'face'}
                    className={`ov-demo__tab${mode === 'face' ? ' ov-demo__tab--active' : ''}`}
                    onClick={() => handleModeChange('face')}
                  >
                    <ScanFace size={13} aria-hidden="true" />
                    Face
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mode === 'ai'}
                    className={`ov-demo__tab${mode === 'ai' ? ' ov-demo__tab--active' : ''}`}
                    onClick={() => handleModeChange('ai')}
                  >
                    <Sparkles size={13} aria-hidden="true" />
                    AI Auto-Label
                  </button>
                </div>
              </div>

              <div className="ov-demo__canvas">
                <div className="ov-scene">
                  <div className="ov-scene__grid" aria-hidden="true" />

                  {mode === 'face' ? (
                    <svg
                      className="ov-mock-faces"
                      viewBox="0 0 500 294"
                      preserveAspectRatio="none"
                      aria-hidden="true"
                    >
                      {/* Stylized geometric silhouettes for Face detection preview */}
                      <g fill="none" stroke="rgba(255,255,255,0.22)" strokeWidth="1.5">
                        <ellipse cx="130" cy="120" rx="44" ry="56" fill="rgba(255,255,255,0.04)" />
                        <path d="M72 250 C84 202, 176 202, 188 250" />
                        <circle cx="114" cy="112" r="3" fill="#f5c438" stroke="none" />
                        <circle cx="146" cy="112" r="3" fill="#f5c438" stroke="none" />
                        <path d="M118 142 Q130 150 142 142" stroke="#de8218" />

                        <ellipse cx="272" cy="112" rx="48" ry="60" fill="rgba(255,255,255,0.05)" />
                        <path d="M208 254 C222 198, 322 198, 336 254" />
                        <rect x="242" y="98" width="24" height="14" rx="4" stroke="#f5c438" />
                        <rect x="278" y="98" width="24" height="14" rx="4" stroke="#f5c438" />
                        <line x1="266" y1="105" x2="278" y2="105" stroke="#f5c438" />

                        <ellipse cx="410" cy="136" rx="38" ry="48" fill="rgba(255,255,255,0.03)" />
                        <path d="M360 250 C372 210, 448 210, 460 250" />
                        <circle cx="398" cy="128" r="2.8" fill="#de8218" stroke="none" />
                      </g>
                    </svg>
                  ) : (
                    <div className="ov-mock-doc" aria-hidden="true">
                      <div className="ov-mock-doc__top">
                        <div>
                          <div className="ov-mock-doc__brand">LABEL SPACE LABS</div>
                          <div className="ov-mock-doc__meta">VISION DATASET RECEIPT</div>
                        </div>
                        <div className="ov-mock-doc__meta">INV-2026-0841</div>
                      </div>

                      <div className="ov-mock-doc__rows">
                        <div className="ov-mock-doc__line">
                          <span>OCR Batch · 2,400 imgs</span>
                          <span>$960.00</span>
                        </div>
                        <div className="ov-mock-doc__bar" style={{ width: '74%' }} />
                        <div className="ov-mock-doc__line">
                          <span>QC Acceptance Pass</span>
                          <span>$520.00</span>
                        </div>
                      </div>

                      <div className="ov-mock-doc__total">
                        <span>TOTAL DUE</span>
                        <span>$1,480.00</span>
                      </div>
                    </div>
                  )}

                  {boxes.map((box) => {
                    const boxStatus = statusOverrides[box.id] ?? box.status;
                    const isSelected = box.id === activeBox.id;
                    return (
                      <button
                        key={box.id}
                        type="button"
                        className={`ov-bbox${isSelected ? ' ov-bbox--selected' : ''}${
                          boxStatus === 'return' ? ' ov-bbox--return' : ''
                        }`}
                        style={box.style}
                        onClick={() => setSelectedId(box.id)}
                        onMouseEnter={() => setSelectedId(box.id)}
                        aria-label={`Select ${box.label}: ${box.text} (${Math.round(
                          box.confidence * 100,
                        )}% confidence)`}
                      >
                        <span className="ov-bbox__tag">
                          <span>{box.label}</span>
                          <span>{Math.round(box.confidence * 100)}%</span>
                        </span>
                        <span className="ov-bbox__handle ov-bbox__handle--tl" aria-hidden="true" />
                        <span className="ov-bbox__handle ov-bbox__handle--br" aria-hidden="true" />
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="ov-demo__inspector">
                <div className="ov-inspector__meta">
                  <div className="ov-inspector__item">
                    <span className="ov-inspector__label">Selected Box</span>
                    <span className="ov-inspector__value">{activeBox.text}</span>
                  </div>
                  <div className="ov-inspector__item">
                    <span className="ov-inspector__label">Bounds</span>
                    <span className="ov-inspector__value">{activeBox.coords}</span>
                  </div>
                  <span
                    className={`ov-status-pill ${
                      activeStatus === 'correct'
                        ? 'ov-status-pill--correct'
                        : 'ov-status-pill--return'
                    }`}
                  >
                    {activeStatus === 'correct' ? 'Correct' : 'Return'}
                  </span>
                </div>

                <button type="button" className="ov-toggle-btn" onClick={toggleActiveStatus}>
                  <RefreshCw size={12} aria-hidden="true" />
                  Mark {activeStatus === 'correct' ? 'Return' : 'Correct'}
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* ── 4-Step Pipeline Strip ── */}
        <section className="ov-section ov-section--white" id="workflow">
          <div className="ov-container">
            <div className="ov-section__head">
              <span className="ov-section__kicker">Workflow</span>
              <h2 className="ov-section__title">From raw images to verified dataset</h2>
              <p className="ov-section__desc">
                Every stage of the annotation lifecycle lives in one pipeline—no spreadsheets or
                scattered export scripts.
              </p>
            </div>

            <div className="ov-steps">
              {WORKFLOW_STEPS.map(({ num, title, body, Icon }) => (
                <article key={num} className="ov-step-card">
                  <div className="ov-step-card__top">
                    <span className="ov-step-card__icon" aria-hidden="true">
                      <Icon size={19} />
                    </span>
                    <span className="ov-step-card__num">{num}</span>
                  </div>
                  <h3 className="ov-step-card__title">{title}</h3>
                  <p className="ov-step-card__body">{body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* ── Workspace Roles ── */}
        <section className="ov-section ov-section--paper" id="roles">
          <div className="ov-container">
            <div className="ov-section__head">
              <span className="ov-section__kicker">Organization Workspaces</span>
              <h2 className="ov-section__title">Clear permissions for every team member</h2>
              <p className="ov-section__desc">
                Run solo in your personal workspace or organize multi-role labeling teams with
                built-in job assignment and QC sign-off.
              </p>
            </div>

            <div className="ov-roles">
              {ROLE_CARDS.map((card) => (
                <article
                  key={card.role}
                  className={`ov-role-card${card.featured ? ' ov-role-card--featured' : ''}`}
                >
                  <span className={`ov-role-card__badge ${card.badgeClass}`}>
                    {card.role === 'Owner' ? (
                      <Users size={13} aria-hidden="true" />
                    ) : card.role === 'Supervisor' ? (
                      <ShieldCheck size={13} aria-hidden="true" />
                    ) : (
                      <UserCheck size={13} aria-hidden="true" />
                    )}
                    {card.role}
                  </span>
                  <h3 className="ov-role-card__title">{card.title}</h3>
                  <p className="ov-role-card__desc">{card.desc}</p>
                  <ul className="ov-role-card__list">
                    {card.points.map((point) => (
                      <li key={point}>
                        <Check size={15} aria-hidden="true" />
                        <span>{point}</span>
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* ── Bottom CTA Banner ── */}
        <section className="ov-cta-band">
          <div className="ov-container">
            <div className="ov-cta-box">
              <div>
                <h2 className="ov-cta-box__title">Ready to label your next vision dataset?</h2>
                <p className="ov-cta-box__desc">
                  Create an account in seconds or jump right back into your active tasks.
                </p>
              </div>
              <div className="ov-cta-box__actions">
                {isAuthenticated ? (
                  <Link to="/tasks" className="ov-btn ov-btn--lg ov-btn--primary">
                    Go to Tasks
                    <ArrowRight size={16} aria-hidden="true" />
                  </Link>
                ) : (
                  <>
                    <Link to="/register" className="ov-btn ov-btn--lg ov-btn--primary">
                      Create Account
                      <ArrowRight size={16} aria-hidden="true" />
                    </Link>
                    <Link to="/login" className="ov-btn ov-btn--lg ov-btn--ghost-dark">
                      Sign In
                    </Link>
                  </>
                )}
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="ov-footer">
        <div className="ov-container ov-footer__inner">
          <span className="ov-footer__brand">
            LABEL<span>SPACE</span>
          </span>
          <span>OCR &amp; Face Annotation Platform · Manual · AI Auto-Label · QC</span>
        </div>
      </footer>
    </div>
  );
}
