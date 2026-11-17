/** Map job signals to a 0–100 % UI progress.
 *
 * While the job is running the percentage is the server's own (`progress_pct`,
 * one tick per model input — see backend/bhashini_translate/progress.py), not a
 * guess from elapsed time. Only the short upload/queue phases are fixed values.
 */

export type ProgressPhase = 'idle' | 'uploading' | 'created' | 'poll' | 'done' | 'error';

export const STAGE_LABELS: Record<string, string> = {
  extract: 'Reading document',
  translate: 'Translating text',
  rebuild: 'Building output file',
  done: 'Finished',
};

export function translationProgressPercent(
  phase: ProgressPhase,
  opts?: {
    status?: string;
    queue_position?: number | null;
    progress_pct?: number;
  },
): number {
  if (phase === 'idle' || phase === 'error') return 0;
  if (phase === 'done') return 100;
  if (phase === 'uploading') return 2;
  if (phase === 'created') return 3;
  if (opts?.status === 'running') {
    return Math.max(3, Math.min(99, opts.progress_pct ?? 3));
  }
  return 3; // queued
}

export function progressLabel(
  phase: ProgressPhase,
  opts?: { status?: string; queue_position?: number | null; stage?: string | null },
): string {
  if (phase === 'idle') return 'Ready';
  if (phase === 'error') return 'Failed';
  if (phase === 'done') return 'Finished';
  if (phase === 'uploading') return 'Uploading…';
  if (phase === 'created') return 'Queued…';
  if (opts?.status === 'queued') {
    const q = opts.queue_position ?? 1;
    return q > 1 ? `Waiting in queue (${q - 1} ahead)…` : 'Waiting for the translator…';
  }
  return (opts?.stage && STAGE_LABELS[opts.stage]) || 'Working…';
}
