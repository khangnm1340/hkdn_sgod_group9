import { Outlet } from 'react-router-dom';
import './AuthLayout.css';

const HORIZON_Y_LINES = [2, 8, 16, 26, 38, 53, 71, 93, 119, 149, 183, 219];
const VANISHING_X = 720;
const VANISHING_Y = -72;
const GRID_HEIGHT = 220;
const GRID_TOP_Y = 2;

const PERSPECTIVE_RAYS = Array.from({ length: 29 }, (_, index) => {
  const offset = index - 14;
  const bottomX = VANISHING_X + offset * 98;
  const topX =
    VANISHING_X +
    ((bottomX - VANISHING_X) * (GRID_TOP_Y - VANISHING_Y)) /
      (GRID_HEIGHT - VANISHING_Y);
  return { id: offset, topX, bottomX };
});

function CornerAxis({
  className,
  flipX = false,
  showUnderline = false,
}: {
  className: string;
  flipX?: boolean;
  showUnderline?: boolean;
}) {
  return (
    <svg
      className={className}
      viewBox="0 0 120 100"
      fill="none"
      aria-hidden="true"
    >
      <g transform={flipX ? 'translate(120 0) scale(-1 1)' : undefined}>
        {/* Vertical axis + arrow */}
        <line
          x1="14"
          y1="72"
          x2="14"
          y2="14"
          stroke="#e07b15"
          strokeWidth="2"
          strokeLinecap="round"
        />
        <polyline
          points="10,20 14,12 18,20"
          stroke="#e07b15"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Vertical ticks */}
        <line x1="10" y1="28" x2="17" y2="28" stroke="#e07b15" strokeWidth="1.4" />
        <line x1="10" y1="43" x2="17" y2="43" stroke="#e07b15" strokeWidth="1.4" />
        <line x1="10" y1="58" x2="17" y2="58" stroke="#e07b15" strokeWidth="1.4" />

        {/* Horizontal axis + arrow */}
        <line
          x1="14"
          y1="72"
          x2="104"
          y2="72"
          stroke="#e07b15"
          strokeWidth="2"
          strokeLinecap="round"
        />
        <polyline
          points="98,68 106,72 98,76"
          stroke="#e07b15"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Horizontal ticks */}
        <line x1="32" y1="68" x2="32" y2="76" stroke="#e07b15" strokeWidth="1.4" />
        <line x1="50" y1="68" x2="50" y2="76" stroke="#e07b15" strokeWidth="1.4" />
        <line x1="68" y1="68" x2="68" y2="76" stroke="#e07b15" strokeWidth="1.4" />
        <line x1="86" y1="68" x2="86" y2="76" stroke="#e07b15" strokeWidth="1.4" />

        {showUnderline && (
          <line
            x1="14"
            y1="89"
            x2="54"
            y2="89"
            stroke="#c96b14"
            strokeWidth="2"
            strokeLinecap="round"
          />
        )}
      </g>
    </svg>
  );
}

export function AuthLayout() {
  return (
    <div className="auth-shell">
      <div className="auth-bg" aria-hidden="true">
        {/* Main geometric bounding-box & dashed circuit layer */}
        <svg
          className="auth-bg__scene"
          viewBox="0 0 1440 900"
          preserveAspectRatio="xMidYMid slice"
          fill="none"
        >
          <defs>
            <pattern
              id="auth-dot-cyan"
              width="12"
              height="12"
              patternUnits="userSpaceOnUse"
            >
              <circle cx="6" cy="6" r="1.2" fill="#14b8d4" fillOpacity="0.5" />
            </pattern>
            <pattern
              id="auth-dot-orange"
              width="12"
              height="12"
              patternUnits="userSpaceOnUse"
            >
              <circle cx="6" cy="6" r="1.2" fill="#d97706" fillOpacity="0.55" />
            </pattern>
          </defs>

          {/* Left side dashed connector lines */}
          <path
            d="M 0 284 H 104 V 256 H 322 V 338"
            stroke="#14b8d4"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />
          <path
            d="M 314 584 V 632 H 184 V 710"
            stroke="#14b8d4"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />
          <path
            d="M 0 606 H 96 V 554 H 124"
            stroke="#d97706"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />

          {/* Left side overlapping dotted bounding boxes */}
          <rect
            x="40"
            y="340"
            width="238"
            height="194"
            fill="#14b8d4"
            fillOpacity="0.08"
          />
          <rect
            x="40"
            y="340"
            width="238"
            height="194"
            fill="url(#auth-dot-cyan)"
            stroke="#14b8d4"
            strokeWidth="1.8"
          />
          <rect
            x="124"
            y="428"
            width="244"
            height="164"
            fill="#d97706"
            fillOpacity="0.06"
          />
          <rect
            x="124"
            y="428"
            width="244"
            height="164"
            fill="url(#auth-dot-orange)"
            stroke="#d97706"
            strokeWidth="1.8"
          />

          {/* Right side dashed connector lines */}
          <path
            d="M 1440 314 H 1312 V 350 H 1172 V 378"
            stroke="#14b8d4"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />
          <path
            d="M 1266 640 V 710"
            stroke="#14b8d4"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />
          <path
            d="M 1112 604 H 1084 V 662 H 1266"
            stroke="#14b8d4"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />
          <path
            d="M 1344 558 H 1412 V 622 H 1440"
            stroke="#d97706"
            strokeOpacity="0.62"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />

          {/* Right side overlapping dotted bounding boxes */}
          <rect
            x="1158"
            y="378"
            width="244"
            height="164"
            fill="#d97706"
            fillOpacity="0.06"
          />
          <rect
            x="1158"
            y="378"
            width="244"
            height="164"
            fill="url(#auth-dot-orange)"
            stroke="#d97706"
            strokeWidth="1.8"
          />
          <rect
            x="1112"
            y="456"
            width="234"
            height="184"
            fill="#14b8d4"
            fillOpacity="0.08"
          />
          <rect
            x="1112"
            y="456"
            width="234"
            height="184"
            fill="url(#auth-dot-cyan)"
            stroke="#14b8d4"
            strokeWidth="1.8"
          />

          {/* Small orange crosshair "+" accents */}
          <g stroke="#e07b15" strokeWidth="2" strokeLinecap="round">
            <line x1="406" y1="120" x2="406" y2="134" />
            <line x1="399" y1="127" x2="413" y2="127" />

            <line x1="1028" y1="240" x2="1028" y2="254" />
            <line x1="1021" y1="247" x2="1035" y2="247" />
          </g>
        </svg>

        {/* Bottom 3D cyan perspective horizon grid */}
        <svg
          className="auth-bg__horizon"
          viewBox="0 0 1440 220"
          preserveAspectRatio="none"
          fill="none"
        >
          <defs>
            <linearGradient
              id="auth-horizon-fade"
              gradientUnits="userSpaceOnUse"
              x1="0"
              y1="0"
              x2="0"
              y2="220"
            >
              <stop offset="0%" stopColor="#08b8d8" stopOpacity="0.65" />
              <stop offset="35%" stopColor="#0ec4e4" stopOpacity="0.9" />
              <stop offset="100%" stopColor="#12d0f0" stopOpacity="1" />
            </linearGradient>
          </defs>

          {HORIZON_Y_LINES.map((y) => (
            <line
              key={y}
              x1="0"
              y1={y}
              x2="1440"
              y2={y}
              stroke="url(#auth-horizon-fade)"
              strokeWidth="1.25"
              vectorEffect="non-scaling-stroke"
            />
          ))}

          {PERSPECTIVE_RAYS.map(({ id, topX, bottomX }) => (
            <line
              key={id}
              x1={topX}
              y1={GRID_TOP_Y}
              x2={bottomX}
              y2={GRID_HEIGHT}
              stroke="url(#auth-horizon-fade)"
              strokeWidth="1.25"
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </svg>

        {/* 4 corner orange coordinate axes */}
        <CornerAxis className="auth-bg__corner auth-bg__corner--tl" showUnderline />
        <CornerAxis
          className="auth-bg__corner auth-bg__corner--tr"
          flipX
          showUnderline
        />
        <CornerAxis className="auth-bg__corner auth-bg__corner--bl" />
        <CornerAxis className="auth-bg__corner auth-bg__corner--br" flipX />
      </div>

      <main className="auth-content">
        <Outlet />
      </main>
    </div>
  );
}
