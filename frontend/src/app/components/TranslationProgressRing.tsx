import { motion } from 'motion/react';

type Props = {
  percent: number;
  active: boolean;
};

const R = 54;
const STROKE = 6;
const C = 2 * Math.PI * R;

export function TranslationProgressRing({ percent, active }: Props) {
  const p = Math.max(0, Math.min(100, percent));
  const dashOffset = C * (1 - p / 100);

  return (
    <div className="relative flex items-center justify-center py-2">
      <motion.div
        className="absolute inset-0 m-auto h-[148px] w-[148px] rounded-full"
        style={{
          background:
            'conic-gradient(from 0deg, rgba(59,130,246,0.35), rgba(56,189,248,0.65), rgba(99,102,241,0.4), rgba(59,130,246,0.35))',
        }}
        animate={active ? { rotate: 360 } : { rotate: 0 }}
        transition={
          active
            ? { duration: 2.8, repeat: Infinity, ease: 'linear' }
            : { duration: 0.3 }
        }
      />
      <div
        className="relative flex h-[132px] w-[132px] items-center justify-center rounded-full bg-slate-950/95 shadow-inner"
        style={{ boxShadow: 'inset 0 0 24px rgba(15,23,42,0.85)' }}
      >
        <svg
          width={140}
          height={140}
          className="-rotate-90 transform"
          aria-hidden
        >
          <circle
            cx={70}
            cy={70}
            r={R}
            fill="none"
            stroke="rgba(30,58,138,0.5)"
            strokeWidth={STROKE}
          />
          <motion.circle
            cx={70}
            cy={70}
            r={R}
            fill="none"
            stroke="url(#ringGrad)"
            strokeWidth={STROKE}
            strokeLinecap="round"
            strokeDasharray={C}
            initial={false}
            animate={{ strokeDashoffset: dashOffset }}
            transition={{ type: 'spring', stiffness: 80, damping: 22 }}
          />
          <defs>
            <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#60a5fa" />
              <stop offset="50%" stopColor="#38bdf8" />
              <stop offset="100%" stopColor="#818cf8" />
            </linearGradient>
          </defs>
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-semibold tabular-nums text-white">{Math.round(p)}</span>
          <span className="text-[10px] font-medium uppercase tracking-[0.2em] text-blue-300/90">
            {active ? 'Working' : p >= 100 ? 'Done' : 'Ready'}
          </span>
        </div>
      </div>
    </div>
  );
}
