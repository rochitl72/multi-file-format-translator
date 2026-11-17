import { useEffect, useState } from 'react';
import { Download, RefreshCw } from 'lucide-react';
import { jobDownloadHref, listJobs, UnauthorizedError, type JobSummary } from '../lib/api';

type Props = {
  /** Change this value to reload the list (e.g. after a job finishes). */
  refreshKey: number;
  languageName: (iso: string) => string;
  onUnauthorized: () => void;
};

const STATUS_STYLE: Record<JobSummary['status'], string> = {
  queued: 'text-amber-300',
  running: 'text-sky-300',
  succeeded: 'text-emerald-300',
  failed: 'text-red-400',
};

function fmtDuration(ms?: number | null) {
  if (ms == null) return '';
  const s = Math.round(ms / 1000);
  return s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
}

function fmtWhen(epochSeconds: number) {
  return new Date(epochSeconds * 1000).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function RecentJobs({ refreshKey, languageName, onUnauthorized }: Props) {
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    listJobs(15)
      .then((j) => {
        if (!cancelled) {
          setJobs(j);
          setError(null);
        }
      })
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof UnauthorizedError) onUnauthorized();
        else setError(e instanceof Error ? e.message : 'Could not load history');
      });
    return () => {
      cancelled = true;
    };
  }, [refreshKey, tick, onUnauthorized]);

  return (
    <div className="rounded-lg border border-blue-700/30 bg-slate-900/40 p-3">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-blue-300">Recent translations</h3>
        <button
          type="button"
          aria-label="Refresh list"
          className="text-blue-300 hover:text-white"
          onClick={() => setTick((t) => t + 1)}
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </button>
      </div>
      {error && <p className="text-xs text-amber-300">{error}</p>}
      {jobs === null && !error && <p className="text-xs text-blue-200/70">Loading…</p>}
      {jobs !== null && jobs.length === 0 && (
        <p className="text-xs text-blue-200/70">Nothing yet. Your translated files will appear here.</p>
      )}
      <ul className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
        {(jobs ?? []).map((j) => {
          const href = jobDownloadHref(j);
          return (
            <li
              key={j.job_id}
              className="flex items-center justify-between gap-3 rounded-md bg-slate-950/40 px-2.5 py-1.5"
            >
              <div className="min-w-0">
                <div className="truncate text-sm text-blue-50" title={j.orig_filename}>
                  {j.orig_filename}
                </div>
                <div className="text-[11px] text-blue-200/70">
                  {languageName(j.src_lang)} → {languageName(j.tgt_lang)} · {fmtWhen(j.created_at)}
                  {j.status === 'succeeded' && j.t_ms != null ? ` · ${fmtDuration(j.t_ms)}` : ''}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <span className={`text-[11px] ${STATUS_STYLE[j.status]}`} title={j.error ?? undefined}>
                  {j.status === 'running' ? `${Math.round(j.progress_pct ?? 0)}%` : j.status}
                </span>
                {href && (
                  <a
                    href={href}
                    download
                    aria-label={`Download translated ${j.orig_filename}`}
                    className="rounded p-1 text-blue-300 hover:bg-blue-900/50 hover:text-white"
                  >
                    <Download className="h-4 w-4" />
                  </a>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
