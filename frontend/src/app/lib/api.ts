import type { JobProgressSnapshot } from '../components/JobProgress';
export type ModelSize = "onemtbig";

/** PDF-only job options (ignored for other formats on the server). */
export type PdfJobOptions = {
  pdfFit?: "standard" | "gentle";
};

export type TranslateFileArgs = {
  file: File;
  to: string;
  modelSize: ModelSize;
  from?: string;
  pdfOptions?: PdfJobOptions;
  /** PDF-only: OCR pages with no extractable text (scanned PDFs). */
  ocr?: boolean;
  /** PDF-only: use all 22 supported languages for OCR (slower, more robust). */
  ocrAll?: boolean;
  /** PDF-only: always OCR, ignoring any digital text. Use for legacy non-Unicode Indic fonts. */
  forceOcr?: boolean;
};

/** Thrown when the server answers 401 so the UI can send the user to the login page. */
export class UnauthorizedError extends Error {
  constructor() {
    super('Your session has expired. Please sign in again.');
    this.name = 'UnauthorizedError';
  }
}

export type AuthUser = {
  id: string;
  email: string;
  username: string;
  display_name: string;
  role: 'user' | 'admin';
};

async function authFetch(path: string, init: RequestInit = {}) {
  return fetch(`${apiBaseUrl()}${path}`, { credentials: 'include', ...init });
}

async function readError(resp: Response): Promise<string> {
  try {
    const body = await resp.json();
    if (typeof body?.detail === 'string') return body.detail;
  } catch {
    /* not JSON */
  }
  return `HTTP ${resp.status}`;
}

export async function fetchMe(): Promise<AuthUser | null> {
  const r = await authFetch('/api/auth/me');
  if (r.status === 401) return null;
  if (!r.ok) throw new Error(await readError(r));
  return (await r.json()) as AuthUser;
}

export async function fetchAuthConfig(): Promise<{ registration_open: boolean; min_password_length: number }> {
  const r = await authFetch('/api/auth/config');
  if (!r.ok) throw new Error(await readError(r));
  return r.json();
}

export async function signIn(identifier: string, password: string): Promise<AuthUser> {
  const r = await authFetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ identifier, password }),
  });
  if (!r.ok) throw new Error(await readError(r));
  return r.json();
}

export async function register(username: string, email: string, password: string, displayName: string): Promise<AuthUser> {
  const r = await authFetch('/api/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, email, password, display_name: displayName }),
  });
  if (!r.ok) throw new Error(await readError(r));
  return r.json();
}

export type JobSummary = {
  job_id: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  created_at: number;
  src_lang: string;
  tgt_lang: string;
  orig_filename: string;
  t_ms?: number | null;
  progress_pct?: number;
  download_url?: string | null;
  error?: string | null;
  notice?: string | null;
  progress?: JobProgressSnapshot | null;
};

/** The signed-in user's own jobs, newest first. */
export async function listJobs(limit = 20): Promise<JobSummary[]> {
  const r = await authFetch(`/api/jobs?limit=${limit}`);
  if (r.status === 401) throw new UnauthorizedError();
  if (!r.ok) throw new Error(await readError(r));
  return ((await r.json()) as { jobs: JobSummary[] }).jobs;
}

export function jobDownloadHref(job: JobSummary): string | null {
  return job.download_url ? `${apiBaseUrl()}${job.download_url}` : null;
}

export async function signOut(): Promise<void> {
  await authFetch('/api/auth/logout', { method: 'POST' });
}

export type TranslateFileResponse = {
  t_ms: number;
  out_path: string;
  download_url: string;
};

export type TranslateProgress =
  | { phase: "created"; job_id: string }
  | {
      phase: "poll";
      job_id: string;
      status: string;
      elapsed_ms?: number;
      queue_position?: number | null;
      /** Real server-side progress, 0–100 (see backend progress.py). */
      progress_pct?: number;
      stage?: string | null;
      /** e.g. "source language corrected to Tamil" */
      notice?: string | null;
      /** Stage-by-stage state (see backend progress.Tracker). */
      progress?: JobProgressSnapshot | null;
    };

function trimTrailingSlashes(s: string) {
  return s.replace(/\/+$/, "");
}

/**
 * Base URL for API requests (no trailing slash).
 * In Vite dev, default to same-origin (`""`) so `/api/...` is proxied (see `vite.config.ts`) — no CORS.
 * Production builds are also same-origin: the backend (or a reverse proxy) serves the UI and /api
 * from one address. Only set `VITE_API_BASE_URL` at build time if the API lives on another origin.
 */
export function apiBaseUrl() {
  const explicit = import.meta.env.VITE_API_BASE_URL;
  if (typeof explicit === "string" && explicit.trim() !== "") {
    return trimTrailingSlashes(explicit.trim());
  }
  // Same origin in dev (Vite proxy) and in production (backend or reverse proxy serves both).
  return "";
}

async function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

export async function translateFile(
  args: TranslateFileArgs,
  onProgress?: (p: TranslateProgress) => void,
): Promise<TranslateFileResponse> {
  const api = apiBaseUrl();

  const fd = new FormData();
  fd.append("file", args.file);
  fd.append("to", args.to);
  fd.append("src", args.from ?? "en");
  fd.append("model_size", args.modelSize);
  const po = args.pdfOptions;
  if (po?.pdfFit) {
    fd.append("pdf_fit", po.pdfFit);
  }
  if (args.ocr) {
    fd.append("ocr", "1");
  }
  if (args.ocrAll) {
    fd.append("ocr_all", "1");
  }
  if (args.forceOcr) {
    fd.append("force_ocr", "1");
  }

  const createResp = await fetch(`${api}/api/jobs`, {
    method: "POST",
    body: fd,
    credentials: "include",
  });
  if (createResp.status === 401) throw new UnauthorizedError();
  if (!createResp.ok) {
    throw new Error(`Create job failed: ${createResp.status} ${await createResp.text()}`);
  }
  const { job_id } = (await createResp.json()) as { job_id: string };
  onProgress?.({ phase: "created", job_id });

  const started = Date.now();
  const timeoutMs = 60 * 60 * 1000; // 60 minutes (large files on CPU can be slow)
  const pollEveryMs = 750;

  while (true) {
    const st = await fetch(`${api}/api/jobs/${job_id}`, { credentials: "include" });
    if (st.status === 401) throw new UnauthorizedError();
    if (!st.ok) {
      throw new Error(`Job status failed: ${st.status} ${await st.text()}`);
    }
    const s = (await st.json()) as any;
    onProgress?.({
      phase: "poll",
      job_id,
      status: s.status,
      elapsed_ms: s.elapsed_ms,
      queue_position: s.queue_position,
      progress_pct: s.progress_pct,
      stage: s.stage,
      notice: s.notice,
      progress: s.progress,
    });
    if (s.status === "failed") {
      throw new Error(s.error || "Job failed");
    }
    if (s.status === "succeeded") {
      const download = `${api}${s.download_url}`;
      return {
        t_ms: s.t_ms ?? 0,
        out_path: s.out_path ?? "",
        download_url: download,
      };
    }

    if (Date.now() - started > timeoutMs) {
      throw new Error("Timed out waiting for translation job to finish.");
    }
    await sleep(pollEveryMs);
  }
}

