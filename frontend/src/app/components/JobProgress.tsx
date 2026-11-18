import { Check, Circle, Loader2, Minus, X, Info } from 'lucide-react';
import type { ProgressPhase } from '../lib/translationProgress';

export type StageState = 'pending' | 'active' | 'done' | 'skipped' | 'failed';

export type StageInfo = {
  key: string;
  label: string;
  state: StageState;
  done: number;
  total: number;
  detail: string;
  reason: string;
  t_ms?: number | null;
  weight: number;
  rate?: number;
};

export type JobProgressSnapshot = {
  stages: StageInfo[];
  pages: { total: number; stage: string | null; done: number };
  notices: string[];
  pct: number;
  eta_s: number | null;
  error: string | null;
};

/** Same order and labels as backend/bhashini_translate/progress.py (used before a job exists). */
const PLAN: Array<[string, string, number]> = [
  ['queued', 'Queued', 3],
  ['analyse', 'Analyse file', 5],
  ['language', 'Language check', 3],
  ['ocr', 'OCR', 25],
  ['extract', 'Extract text', 8],
  ['translate', 'Translate', 40],
  ['rebuild', 'Rebuild layout', 14],
  ['save', 'Optimise and save', 2],
];

const NOW_LABEL: Record<string, string> = {
  queued: 'Waiting in queue',
  analyse: 'Analysing the file',
  language: 'Checking the language',
  ocr: 'Reading pages with OCR',
  extract: 'Extracting text',
  translate: 'Translating text',
  rebuild: 'Rebuilding the layout',
  save: 'Optimising and saving',
};

export function emptySnapshot(): JobProgressSnapshot {
  return {
    stages: PLAN.map(([key, label, weight]) => ({
      key, label, weight, state: 'pending', done: 0, total: 0, detail: '', reason: '',
    })),
    pages: { total: 0, stage: null, done: 0 },
    notices: [],
    pct: 0,
    eta_s: null,
    error: null,
  };
}

export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null) return '';
  const s = ms / 1000;
  if (s < 10) return `${s.toFixed(1)} s`;
  if (s < 60) return `${Math.round(s)} s`;
  const m = Math.floor(s / 60);
  return `${m} m ${String(Math.round(s - m * 60)).padStart(2, '0')} s`;
}

function fmtEta(sec: number): string {
  if (sec < 5) return 'a few seconds left';
  if (sec < 60) return `about ${Math.round(sec / 5) * 5} s left`;
  const m = Math.floor(sec / 60);
  return `about ${m} min ${Math.round(sec - m * 60)} s left`;
}

export function stageDetail(s: StageInfo): string {
  if (s.state === 'skipped') return s.reason ? `skipped: ${s.reason}` : 'skipped';
  if (s.state === 'failed') return s.detail;
  const pages = s.key === 'ocr' || s.key === 'rebuild';
  const unit = pages ? 'pages' : s.key === 'translate' ? '' : '';
  if (s.state === 'active' && s.total > 0) {
    const base = `${s.done.toLocaleString()} / ${s.total.toLocaleString()}${unit ? ` ${unit}` : ''}`;
    return s.key === 'translate' && s.rate ? `${base} · ${s.rate} per s` : base;
  }
  if (s.detail) return s.detail;
  if (s.state === 'done' && s.total > 0 && pages) return `${s.total} pages`;
  return '';
}

function headline(snap: JobProgressSnapshot, phase: ProgressPhase): string {
  if (phase === 'idle') return 'Ready';
  if (phase === 'uploading') return 'Uploading…';
  const failed = snap.stages.find((s) => s.state === 'failed');
  if (failed) return `Failed at: ${failed.label.toLowerCase()}`;
  if (phase === 'done') return 'Finished';
  const active = snap.stages.find((s) => s.state === 'active');
  return active ? NOW_LABEL[active.key] ?? active.label : phase === 'created' ? 'Queued…' : 'Working…';
}

function Icon({ state }: { state: StageState }) {
  const cls = 'h-3.5 w-3.5 shrink-0';
  if (state === 'done') return <Check className={`${cls} text-emerald-400`} aria-hidden />;
  if (state === 'active') return <Loader2 className={`${cls} text-sky-400 animate-spin`} aria-hidden />;
  if (state === 'failed') return <X className={`${cls} text-red-400`} aria-hidden />;
  if (state === 'skipped') return <Minus className={`${cls} text-slate-500`} aria-hidden />;
  return <Circle className={`${cls} text-slate-600`} aria-hidden />;
}

export function JobProgress({
  snapshot,
  phase,
}: {
  snapshot: JobProgressSnapshot | null;
  phase: ProgressPhase;
}) {
  const snap = snapshot ?? emptySnapshot();
  const pct = phase === 'done' ? 100 : phase === 'idle' ? 0 : phase === 'uploading' ? 2 : Math.max(3, Math.round(snap.pct));
  const label = headline(snap, phase);
  const failed = snap.stages.some((s) => s.state === 'failed');
  const bar = snap.stages.filter((s) => s.state !== 'skipped');
  const showEta = snap.eta_s != null && phase === 'poll';
  const pg = snap.pages;
  const pageLabel = pg.stage === 'ocr' ? 'OCR' : pg.stage === 'rebuild' ? 'Rebuilt' : 'Pages';

  return (
    <div
      className="bg-slate-900/50 rounded-lg p-4 border border-blue-700/30 space-y-3"
      role="progressbar"
      aria-label="Translation progress"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={pct}
      aria-valuetext={`${pct}% — ${label}`}
    >
      <div className="flex items-baseline justify-between gap-3">
        <span className={`text-sm font-medium ${failed ? 'text-red-300' : 'text-blue-200'}`}>{label}</span>
        <span className="text-white text-xl tabular-nums shrink-0">
          {phase === 'idle' ? '—' : `${pct}%`}
          {showEta && <span className="ml-2 text-xs text-blue-300/80 font-normal">{fmtEta(snap.eta_s as number)}</span>}
        </span>
      </div>

      <div className="flex gap-[3px] h-2.5" aria-hidden>
        {bar.map((s) => {
          const frac = s.state === 'done' ? 1 : s.state === 'active' && s.total > 0 ? Math.min(1, s.done / s.total) : 0;
          return (
            <div
              key={s.key}
              title={`${s.label}${stageDetail(s) ? ' · ' + stageDetail(s) : ''}`}
              style={{ flex: s.weight }}
              className="relative rounded-[3px] bg-slate-800 overflow-hidden"
            >
              <div
                className={
                  'absolute inset-y-0 left-0 transition-[width] duration-300 ' +
                  (s.state === 'failed' ? 'bg-red-500 w-full' : s.state === 'done' ? 'bg-emerald-500' : 'bg-sky-500')
                }
                style={s.state === 'failed' ? undefined : { width: `${frac * 100}%` }}
              />
              {s.state === 'active' && s.total === 0 && (
                <div className="absolute inset-0 bg-sky-500/60 animate-pulse" />
              )}
            </div>
          );
        })}
      </div>

      {snap.notices.map((n) => (
        <p
          key={n}
          role="status"
          className="flex gap-2 rounded-lg border border-amber-500/40 bg-amber-900/20 px-3 py-2 text-xs text-amber-200 break-words"
        >
          <Info className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden />
          <span>{n}</span>
        </p>
      ))}

      <ul className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-xs">
        {snap.stages.map((s) => {
          const detail = stageDetail(s);
          const muted = s.state === 'pending' || s.state === 'skipped';
          return (
            <li key={s.key} className={`flex items-start gap-2 min-w-0 ${muted ? 'text-slate-500' : 'text-blue-100'}`}>
              <span className="mt-0.5"><Icon state={s.state} /></span>
              <span className="min-w-0 flex-1">
                <span className={s.state === 'active' ? 'text-sky-300' : s.state === 'failed' ? 'text-red-300' : ''}>
                  {s.label}
                </span>
                {detail && (
                  <span className={`block break-words ${s.state === 'failed' ? 'text-red-300/90' : 'text-slate-400'}`}>
                    {detail}
                  </span>
                )}
              </span>
              {s.t_ms != null && (s.state === 'done' || s.state === 'failed') && (
                <span className="text-slate-500 tabular-nums shrink-0">{fmtDuration(s.t_ms)}</span>
              )}
            </li>
          );
        })}
      </ul>

      {pg.total > 0 && (
        <div>
          <div className="flex flex-wrap gap-1" aria-label={`${pageLabel}: ${pg.done} of ${pg.total} pages`}>
            {Array.from({ length: pg.total }, (_, i) => (
              <span
                key={i}
                className={
                  'h-3 w-3 rounded-[3px] ' +
                  (i < pg.done ? 'bg-emerald-500' : i === pg.done && pg.stage && pg.done < pg.total ? 'bg-sky-500 animate-pulse' : 'bg-slate-800')
                }
              />
            ))}
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            {pageLabel} · {pg.done} of {pg.total} pages
          </p>
        </div>
      )}
    </div>
  );
}
