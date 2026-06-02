/** Map async job signals to a 0–100 % UI progress (approximate, not byte-accurate). */

export type ProgressPhase = 'idle' | 'uploading' | 'created' | 'poll' | 'done' | 'error';

export function translationProgressPercent(
  phase: ProgressPhase,
  opts?: {
    status?: string;
    queue_position?: number | null;
    elapsed_ms?: number;
  },
): number {
  if (phase === 'idle') return 0;
  if (phase === 'error') return 0;
  if (phase === 'done') return 100;
  if (phase === 'uploading') return 6;
  if (phase === 'created') return 14;
  const st = opts?.status;
  if (st === 'queued') {
    const q = opts?.queue_position ?? 2;
    return Math.min(46, 18 + 42 / Math.max(1, q));
  }
  if (st === 'running') {
    const sec = (opts?.elapsed_ms ?? 0) / 1000;
    return Math.min(94, 50 + Math.min(44, sec * 1.2));
  }
  return 20;
}
