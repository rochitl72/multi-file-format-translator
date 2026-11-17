import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import { ArrowLeft, Download } from 'lucide-react';
import { Button } from '../components/ui/button';

export type ViewLocationState = {
  downloadUrl: string;
  originalFile: File;
  translatedFilename: string;
};

const TEXT_EXT = new Set([
  'txt',
  'md',
  'json',
  'csv',
  'tsv',
  'html',
  'htm',
  'xhtml',
  'tex',
  'js',
  'ts',
  'jsx',
  'tsx',
]);

function extOf(name: string) {
  const i = name.lastIndexOf('.');
  return i >= 0 ? name.slice(i + 1).toLowerCase() : '';
}

export default function ViewPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const state = location.state as ViewLocationState | null;

  const [origUrl, setOrigUrl] = useState<string | null>(null);
  const [origText, setOrigText] = useState<string | null>(null);
  const [transText, setTransText] = useState<string | null>(null);
  const [transBlobUrl, setTransBlobUrl] = useState<string | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const ext = state ? extOf(state.originalFile.name) : '';
  const isPdf = ext === 'pdf';
  const isTextLike = TEXT_EXT.has(ext);

  useEffect(() => {
    if (!state?.originalFile || !state.downloadUrl) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    let origObjectUrl: string | null = null;
    let transObjectUrl: string | null = null;
    const file = state.originalFile;

    if (isPdf) {
      origObjectUrl = URL.createObjectURL(file);
      setOrigUrl(origObjectUrl);
      setOrigText(null);
    } else if (isTextLike) {
      setOrigUrl(null);
      file
        .text()
        .then((t) => {
          if (!cancelled) setOrigText(t);
        })
        .catch(() => {
          if (!cancelled) setOrigText('(Could not read original file as text.)');
        });
    } else {
      setOrigUrl(null);
      setOrigText('(Binary format: original preview not available. Use Download.)');
    }

    setLoading(true);
    setLoadErr(null);
    setTransText(null);
    setTransBlobUrl(null);

    const ac = new AbortController();
    fetch(state.downloadUrl, { signal: ac.signal, credentials: 'include' })
      .then(async (r) => {
        if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
        const buf = await r.arrayBuffer();
        const ct = (r.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
        // Backend used to send PDF as octet-stream; force PDF so <iframe>/<object> can render.
        const mime =
          isPdf && ct !== 'application/pdf'
            ? 'application/pdf'
            : ct || (isPdf ? 'application/pdf' : 'application/octet-stream');
        return new Blob([buf], { type: mime });
      })
      .then((blob) => {
        if (cancelled) return;
        if (isPdf) {
          const b =
            blob.type === 'application/pdf'
              ? blob
              : new Blob([blob], { type: 'application/pdf' });
          transObjectUrl = URL.createObjectURL(b);
          setTransBlobUrl(transObjectUrl);
        } else if (isTextLike) {
          blob.text().then((t) => {
            if (!cancelled) setTransText(t);
          });
        } else {
          transObjectUrl = URL.createObjectURL(blob);
          setTransBlobUrl(transObjectUrl);
        }
      })
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof DOMException && e.name === 'AbortError') return;
        if (!cancelled) setLoadErr(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      ac.abort();
      if (origObjectUrl) URL.revokeObjectURL(origObjectUrl);
      if (transObjectUrl) URL.revokeObjectURL(transObjectUrl);
    };
  }, [state, isPdf, isTextLike]);

  const downloadName = useMemo(
    () => state?.translatedFilename ?? 'translated',
    [state?.translatedFilename],
  );

  if (!state?.originalFile || !state.downloadUrl) {
    return (
      <div className="h-dvh max-h-dvh overflow-hidden bg-slate-950 text-blue-100 flex flex-col items-center justify-center gap-4 p-8">
        <p className="text-center text-lg">No document loaded. Start from the home page and run a translation.</p>
        <Button asChild variant="secondary">
          <Link to="/">Back home</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="h-dvh max-h-dvh overflow-hidden bg-gradient-to-br from-slate-900 via-blue-950 to-slate-900 flex flex-col">
      <header className="shrink-0 border-b border-blue-800/40 bg-slate-950/80 backdrop-blur px-4 py-3 flex flex-wrap items-center gap-3">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-blue-200 hover:text-white"
          onClick={() => navigate(-1)}
        >
          <ArrowLeft className="h-4 w-4 mr-1" />
          Back
        </Button>
        <div className="flex-1 min-w-[120px]" />
        <a
          href={state.downloadUrl}
          download={downloadName}
          className="inline-flex"
        >
          <Button type="button" className="bg-blue-600 hover:bg-blue-700 text-white gap-2">
            <Download className="h-4 w-4" />
            Download translated
          </Button>
        </a>
      </header>

      {/* Each column is its own scroll container; grid fills viewport below header (`min-h-0` is required). */}
      <div className="flex-1 min-h-0 grid grid-cols-1 grid-rows-[minmax(0,1fr)_minmax(0,1fr)] lg:grid-rows-1 lg:grid-cols-2 gap-px bg-blue-900/30">
        <section className="flex min-h-0 flex-col overflow-hidden bg-slate-900/40 lg:border-r border-blue-800/30">
          <div className="shrink-0 px-3 py-2 border-b border-blue-800/30 text-xs font-semibold uppercase tracking-wider text-blue-300">
            Original — {state.originalFile.name}
          </div>
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden p-2">
            {isPdf && origUrl ? (
              <div className="relative min-h-0 flex-1">
                <object
                  title="Original PDF"
                  data={origUrl}
                  type="application/pdf"
                  className="absolute inset-0 h-full w-full rounded-md border border-blue-800/40 bg-white"
                >
                  <iframe
                    title="Original PDF fallback"
                    src={origUrl}
                    className="absolute inset-0 h-full w-full rounded-md border-0 bg-white"
                  />
                </object>
              </div>
            ) : origText != null ? (
              <div className="min-h-0 flex-1 overflow-y-auto rounded-md border border-blue-800/40 bg-slate-950/80">
                <pre className="p-3 text-sm text-blue-50/95 whitespace-pre-wrap font-mono">{origText}</pre>
              </div>
            ) : !isPdf && isTextLike ? (
              <div className="flex min-h-0 flex-1 items-center justify-center text-sm text-blue-300/80">
                Loading original…
              </div>
            ) : null}
          </div>
        </section>

        <section className="flex min-h-0 flex-col overflow-hidden bg-slate-900/40">
          <div className="shrink-0 px-3 py-2 border-b border-blue-800/30 text-xs font-semibold uppercase tracking-wider text-blue-300">
            Translated — editor
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-hidden p-2">
            {loadErr && <p className="shrink-0 text-sm text-red-400 px-1">{loadErr}</p>}
            {loading && !loadErr && (
              <div className="flex flex-1 items-center justify-center text-sm text-blue-300/80">
                Loading translated file…
              </div>
            )}
            {!loading && isTextLike && transText != null && (
              <textarea
                className="min-h-0 w-full flex-1 resize-none overflow-y-auto rounded-md border border-blue-700/50 bg-slate-950/90 p-3 text-sm text-blue-50 font-mono focus:outline-none focus:ring-2 focus:ring-blue-500/60"
                defaultValue={transText}
                spellCheck={false}
              />
            )}
            {!loading && isPdf && transBlobUrl && (
              <div className="relative min-h-0 flex-1">
                <object
                  title="Translated PDF"
                  data={transBlobUrl}
                  type="application/pdf"
                  className="absolute inset-0 h-full w-full rounded-md border border-blue-800/40 bg-white"
                >
                  <iframe
                    title="Translated PDF fallback"
                    src={transBlobUrl}
                    className="absolute inset-0 h-full w-full rounded-md border-0 bg-white"
                  />
                </object>
              </div>
            )}
            {!loading && !isTextLike && !isPdf && transBlobUrl && (
              <iframe
                title="Translated file"
                src={transBlobUrl}
                className="min-h-0 w-full flex-1 rounded-md border border-blue-800/40 bg-slate-950"
              />
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
