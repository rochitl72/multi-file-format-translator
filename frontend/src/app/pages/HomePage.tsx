import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router';
import { Download, Activity, Clock } from 'lucide-react';
import { motion } from 'motion/react';
import { Button } from '../components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import logo from '../../imports/logo.png';
import { apiBaseUrl, translateFile } from '../lib/api';
import type { TranslateProgress } from '../lib/api';
import { translationProgressPercent, type ProgressPhase } from '../lib/translationProgress';
import { TranslationProgressRing } from '../components/TranslationProgressRing';
import type { ViewLocationState } from './ViewPage';

export default function HomePage() {
  const navigate = useNavigate();
  /** Wall-clock job duration from API (`t_ms`) after success; cleared on new run. */
  const [lastRunDurationMs, setLastRunDurationMs] = useState<number | null>(null);
  const [progressPhase, setProgressPhase] = useState<ProgressPhase>('idle');
  const [pollMeta, setPollMeta] = useState<{
    status?: string;
    queue_position?: number | null;
    elapsed_ms?: number;
  }>({});
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fromLang, setFromLang] = useState('en');
  const [toLang, setToLang] = useState('ta');
  /** PDF-only: passed to `/api/jobs` (server ignores for other formats). */
  const [pdfFit, setPdfFit] = useState<'standard' | 'gentle'>('standard');
  /** PDF-only: OCR pages with no extractable text (scanned PDFs). */
  const [ocr, setOcr] = useState(false);
  /** PDF-only: use OCR trained data for all 22 supported languages. */
  const [ocrAll, setOcrAll] = useState(false);
  /** PDF-only: always OCR even if the PDF has digital text (legacy non-Unicode fonts). */
  const [forceOcr, setForceOcr] = useState(false);
  const [languages, setLanguages] = useState<Array<{ iso: string; name: string }>>([]);
  const [languagesError, setLanguagesError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [lastError, setLastError] = useState<string | null>(null);
  const [completedView, setCompletedView] = useState<{
    downloadUrl: string;
    originalFile: File;
    translatedFilename: string;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        setLanguagesError(null);
        const resp = await fetch(`${apiBaseUrl()}/api/languages`);
        if (!resp.ok) {
          if (!cancelled) {
            setLanguages([]);
            setLanguagesError(`Could not load languages (HTTP ${resp.status}). Is the API running?`);
          }
          return;
        }
        const data = (await resp.json()) as { languages: Array<{ iso: string; name: string }> };
        if (!cancelled) setLanguages(data.languages ?? []);
      } catch {
        if (!cancelled) {
          setLanguages([]);
          setLanguagesError('Could not load languages (network error). Is the API running on port 8001?');
        }
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const accept = useMemo(
    () => '.txt,.md,.csv,.tsv,.html,.htm,.xhtml,.jsx,.tsx,.js,.ts,.tex,.pdf,.json',
    [],
  );

  const isPdf = selectedFile?.name?.toLowerCase().endsWith('.pdf') ?? false;

  const progressPercent = translationProgressPercent(progressPhase, pollMeta);
  const showRingBusy = isBusy || (progressPhase !== 'idle' && progressPhase !== 'done' && progressPhase !== 'error');

  function fmtElapsed(ms?: number) {
    if (ms == null || ms < 0) return '—';
    if (ms < 1000) return `${Math.round(ms)} ms`;
    const totalSec = Math.round(ms / 1000);
    const mm = Math.floor(totalSec / 60);
    const ss = totalSec % 60;
    if (mm > 0) return `${mm}m ${ss}s`;
    return `${ss}s`;
  }

  const timeDisplay = useMemo(() => {
    if (progressPhase === 'idle') return '—';
    if (progressPhase === 'error') return '—';
    if (progressPhase === 'done' && lastRunDurationMs != null) {
      return fmtElapsed(lastRunDurationMs);
    }
    if (pollMeta.elapsed_ms != null && progressPhase !== 'done') {
      return fmtElapsed(pollMeta.elapsed_ms);
    }
    if (isBusy || progressPhase === 'uploading' || progressPhase === 'created') {
      return '…';
    }
    return '—';
  }, [progressPhase, lastRunDurationMs, pollMeta.elapsed_ms, isBusy]);

  function onTranslateProgress(p: TranslateProgress) {
    if (p.phase === 'created') {
      setProgressPhase('created');
      setPollMeta({});
    }
    if (p.phase === 'poll') {
      setProgressPhase('poll');
      setPollMeta({
        status: p.status,
        queue_position: p.queue_position,
        elapsed_ms: p.elapsed_ms,
      });
    }
  }

  async function run() {
    if (!selectedFile) {
      setProgressPhase('error');
      return;
    }

    setIsBusy(true);
    setCompletedView(null);
    setLastRunDurationMs(null);
    setLastError(null);
    setProgressPhase('uploading');
    setPollMeta({});
    try {
      const resp = await translateFile(
        {
          file: selectedFile,
          to: toLang,
          from: fromLang,
          modelSize: 'onemtbig',
          pdfOptions: isPdf ? { pdfFit } : undefined,
          ocr: isPdf ? ocr : undefined,
          ocrAll: isPdf ? ocrAll : undefined,
          forceOcr: isPdf ? forceOcr : undefined,
        },
        onTranslateProgress,
      );
      setLastRunDurationMs(resp.t_ms);
      setProgressPhase('done');
      setCompletedView({
        downloadUrl: resp.download_url,
        originalFile: selectedFile,
        translatedFilename: selectedFile.name,
      });
    } catch (e) {
      setLastRunDurationMs(null);
      setProgressPhase('error');
      const msg = e instanceof Error ? e.message : 'Translation failed';
      setLastError(msg);
    } finally {
      setIsBusy(false);
    }
  }

  function openView() {
    if (!completedView) return;
    const payload: ViewLocationState = {
      downloadUrl: completedView.downloadUrl,
      originalFile: completedView.originalFile,
      translatedFilename: completedView.translatedFilename,
    };
    navigate('/view', { state: payload });
  }

  return (
    <div className="h-dvh max-h-dvh overflow-hidden bg-gradient-to-br from-slate-900 via-blue-950 to-slate-900 flex flex-col">
      <header className="shrink-0 bg-black border-b border-gray-800 z-50 shadow-lg">
        <div className="container mx-auto px-6 py-4 flex items-center gap-4">
          <motion.img
            src={logo}
            alt="CoERS IITM Logo"
            className="h-14 w-14 object-contain"
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.5 }}
          />
          <motion.h1
            className="text-2xl text-white tracking-wide"
            initial={{ opacity: 0, x: -20 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.5, delay: 0.2 }}
          >
            Bhashini Translator - CoERS IITM
          </motion.h1>
        </div>
      </header>

      <main className="container mx-auto flex flex-1 min-h-0 flex-col gap-4 px-4 py-4 sm:px-6 lg:grid lg:grid-cols-2 lg:grid-rows-[minmax(0,1fr)] lg:gap-6 lg:items-stretch">
        {/* Panel: input — scrolls independently on small screens / when content is tall */}
        <aside className="flex min-h-0 flex-1 flex-col overflow-y-auto rounded-xl border border-blue-700/30 bg-slate-900/30 backdrop-blur-sm p-4 lg:h-full lg:min-h-0">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-blue-300 mb-3">Input</h2>
          <div className="flex flex-col gap-3">
            <input
              type="file"
              accept={accept}
              onChange={(e) => {
                setSelectedFile(e.target.files?.[0] ?? null);
                setCompletedView(null);
                setLastRunDurationMs(null);
                setProgressPhase('idle');
              }}
              className="block w-full max-w-full text-sm text-blue-100 file:mr-4 file:rounded-md file:border-0 file:bg-blue-600 file:px-4 file:py-2 file:text-sm file:font-medium file:text-white hover:file:bg-blue-700"
            />
            <div className="text-xs text-blue-200/80">
              {selectedFile ? (
                <span>
                  Selected: <span className="text-blue-100 break-all">{selectedFile.name}</span>
                </span>
              ) : (
                <span>Select a file to translate</span>
              )}
            </div>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
              <label className="text-sm text-blue-200 shrink-0">From</label>
              <div className="w-full sm:w-56">
                <Select
                  value={languages.length ? fromLang : undefined}
                  onValueChange={setFromLang}
                  disabled={languages.length === 0}
                >
                  <SelectTrigger className="h-9 border-blue-700/30 bg-slate-950/40 text-blue-50">
                    <SelectValue
                      placeholder={
                        languagesError
                          ? 'Languages unavailable'
                          : languages.length === 0
                            ? 'Loading languages…'
                            : 'Select language'
                      }
                    />
                  </SelectTrigger>
                  <SelectContent>
                    {languages.map((l) => (
                      <SelectItem key={l.iso} value={l.iso}>
                        {l.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {languages.length > 0 && (
                <span className="text-xs text-blue-200/70 tabular-nums">{fromLang}</span>
              )}
            </div>

            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
              <label className="text-sm text-blue-200 shrink-0">Target</label>
              <div className="w-full sm:w-56">
                <Select
                  value={languages.length ? toLang : undefined}
                  onValueChange={setToLang}
                  disabled={languages.length === 0}
                >
                  <SelectTrigger className="h-9 border-blue-700/30 bg-slate-950/40 text-blue-50">
                    <SelectValue
                      placeholder={
                        languagesError
                          ? 'Languages unavailable'
                          : languages.length === 0
                            ? 'Loading languages…'
                            : 'Select language'
                      }
                    />
                  </SelectTrigger>
                  <SelectContent>
                    {languages.map((l) => (
                      <SelectItem key={l.iso} value={l.iso}>
                        {l.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {languages.length > 0 && (
                <span className="text-xs text-blue-200/70 tabular-nums">{toLang}</span>
              )}
            </div>
            {languagesError && (
              <p className="text-xs text-amber-300/90 leading-snug">{languagesError}</p>
            )}

            {isPdf && (
              <div className="mt-2 space-y-3 rounded-lg border border-amber-600/30 bg-amber-950/20 p-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-amber-200/90">
                  PDF output (layout-preserving)
                </p>
                <p className="text-[11px] leading-snug text-blue-200/75">
                  Tamil uses your system&apos;s Latha / Tamil Sangam MN (Unicode). Text size matches the
                  original PDF; use Gentler only if a line overflows after translation.
                </p>
                <div className="space-y-1.5">
                  <Label className="text-xs text-blue-200">Text fitting in original boxes</Label>
                  <Select value={pdfFit} onValueChange={(v) => setPdfFit(v as 'standard' | 'gentle')}>
                    <SelectTrigger className="h-9 border-blue-700/30 bg-slate-950/40 text-blue-50">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="standard">Standard — shrink only if text overflows</SelectItem>
                      <SelectItem value="gentle">
                        Gentler — keep size even closer (may clip on very dense lines)
                      </SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1.5 mt-4">
                  <Label className="text-xs text-blue-200">OCR for scanned PDFs</Label>
                  <div className="flex items-start gap-3 text-xs text-blue-200/90">
                    <input
                      type="checkbox"
                      checked={ocr}
                      onChange={(e) => setOcr(e.target.checked)}
                      className="mt-0.5"
                    />
                    <div>
                      <div className="text-sm text-blue-50/90 font-medium">Enable OCR fallback</div>
                      <div className="text-[11px] leading-snug">
                        Runs Tesseract when the PDF has no extractable text, or when the
                        extracted text is not in the chosen source script (legacy non-Unicode fonts).
                      </div>
                    </div>
                  </div>

                  {(ocr || forceOcr) && (
                    <div className="flex items-start gap-3 text-xs text-blue-200/90">
                      <input
                        type="checkbox"
                        checked={ocrAll}
                        onChange={(e) => setOcrAll(e.target.checked)}
                        className="mt-0.5"
                      />
                      <div>
                        <div className="text-sm text-blue-50/90 font-medium">OCR all 22 languages</div>
                        <div className="text-[11px] leading-snug">More robust, usually slower.</div>
                      </div>
                    </div>
                  )}

                  <div className="flex items-start gap-3 text-xs text-blue-200/90">
                    <input
                      type="checkbox"
                      checked={forceOcr}
                      onChange={(e) => setForceOcr(e.target.checked)}
                      className="mt-0.5"
                    />
                    <div>
                      <div className="text-sm text-blue-50/90 font-medium">Force OCR (always)</div>
                      <div className="text-[11px] leading-snug">
                        Ignore digital text in the PDF. Use this for scans, or for legacy
                        Indic PDFs whose embedded text looks garbled.
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </aside>

        {/* Panel: translate + progress — own scroll */}
        <section className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:h-full lg:min-h-0">
          <motion.div
            className="w-full max-w-xl mx-auto lg:max-w-none lg:mx-0 flex-1 flex flex-col min-h-0"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.1 }}
          >
            <Card className="bg-slate-800/50 border-blue-700/40 backdrop-blur-sm shadow-2xl flex flex-col min-h-0">
              <CardHeader className="shrink-0 border-b border-blue-700/30 bg-blue-900/20">
                <CardTitle className="text-white flex items-center gap-2">
                  <Activity className="h-5 w-5 text-blue-400" />
                  IIITH onemtbig
                </CardTitle>
              </CardHeader>
              <CardContent className="p-6 space-y-4 flex-1 min-h-0 overflow-y-auto">
                <Button
                  className="w-full bg-blue-600 hover:bg-blue-700 text-white"
                  size="lg"
                  onClick={() => run()}
                  disabled={isBusy}
                >
                  <Download className="mr-2 h-4 w-4" />
                  {isBusy ? 'Translating…' : 'Translate'}
                </Button>

                <div className="bg-slate-900/50 rounded-lg p-4 border border-blue-700/30">
                  <div className="flex items-center justify-between gap-3 mb-2">
                    <span className="text-blue-200 flex items-center gap-2 text-sm font-medium">
                      <Clock className="h-4 w-4 shrink-0" />
                      Elapsed time
                    </span>
                    <motion.span
                      className="text-white text-xl tabular-nums shrink-0"
                      key={timeDisplay}
                      initial={{ scale: 1.05, color: '#60a5fa' }}
                      animate={{ scale: 1, color: '#ffffff' }}
                      transition={{ duration: 0.3 }}
                    >
                      {timeDisplay}
                    </motion.span>
                  </div>
                  <div className="h-2 bg-slate-800 rounded-full overflow-hidden">
                    <motion.div
                      className="h-full bg-gradient-to-r from-blue-500 to-blue-400"
                      initial={false}
                      animate={{ width: `${progressPercent}%` }}
                      transition={{ type: 'spring', stiffness: 120, damping: 20 }}
                    />
                  </div>
                </div>

                <TranslationProgressRing percent={progressPercent} active={showRingBusy} />

                <div className="grid grid-cols-1 gap-3 mt-2">
                  <div className="bg-blue-900/20 rounded-lg p-3 border border-blue-700/30">
                    <div className="text-blue-300 text-xs mb-1">Model</div>
                    <div className="text-white text-sm">onemtbig (CT2)</div>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full border-blue-600/50 bg-blue-950/50 text-blue-50 hover:bg-blue-900/60"
                    disabled={!completedView || isBusy}
                    onClick={openView}
                  >
                    View
                  </Button>
                </div>
                {progressPhase === 'error' && (
                  <div className="text-sm text-red-400 text-center space-y-1">
                    <p>Translation failed.</p>
                    {lastError && (
                      <p className="text-xs text-red-300/90 break-words max-w-md mx-auto">{lastError}</p>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </motion.div>
        </section>
      </main>

      <footer className="shrink-0 bg-slate-900/60 border-t border-blue-800/30">
        <div className="container mx-auto px-6 py-3 text-center">
          <p className="text-blue-200 text-sm">
            Department of Road Safety | Translation Infrastructure | Powered by Bhashini
          </p>
        </div>
      </footer>
    </div>
  );
}
