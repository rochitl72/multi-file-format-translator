import { useEffect, useState, type FormEvent } from 'react';
import { Navigate } from 'react-router';
import { motion } from 'motion/react';
import { Button } from '../components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Label } from '../components/ui/label';
import logo from '../../imports/logo.png';
import { fetchAuthConfig, register, signIn } from '../lib/api';
import { useAuth } from '../lib/auth';

const inputClass =
  'block w-full rounded-md border border-blue-700/40 bg-slate-950/50 px-3 py-2 text-sm text-blue-50 ' +
  'placeholder:text-blue-300/40 focus:outline-none focus:ring-2 focus:ring-blue-500';

export default function LoginPage() {
  const { user, setUser } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [registrationOpen, setRegistrationOpen] = useState(false);
  const [minLen, setMinLen] = useState(10);
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetchAuthConfig()
      .then((c) => {
        setRegistrationOpen(c.registration_open);
        setMinLen(c.min_password_length);
      })
      .catch(() => undefined);
  }, []);

  if (user) return <Navigate to="/" replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const u = mode === 'login' ? await signIn(identifier, password) : await register(username, email, password, name);
      setUser(u);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh bg-gradient-to-br from-slate-900 via-blue-950 to-slate-900 flex flex-col">
      <header className="bg-black border-b border-gray-800 shadow-lg">
        <div className="container mx-auto px-6 py-4 flex items-center gap-4">
          <img src={logo} alt="CoERS IITM Logo" className="h-14 w-14 object-contain" />
          <h1 className="text-2xl text-white tracking-wide">Multi-File Format Translator</h1>
        </div>
      </header>
      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <motion.div
          className="w-full max-w-md"
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
        >
          <Card className="bg-slate-800/50 border-blue-700/40 backdrop-blur-sm shadow-2xl">
            <CardHeader className="border-b border-blue-700/30 bg-blue-900/20">
              <CardTitle className="text-white">{mode === 'login' ? 'Sign in' : 'Create account'}</CardTitle>
            </CardHeader>
            <CardContent className="p-6">
              <form onSubmit={onSubmit} className="space-y-4">
                {mode === 'register' && (
                  <>
                    <div className="space-y-1.5">
                      <Label htmlFor="username" className="text-xs text-blue-200">Username</Label>
                      <input id="username" required minLength={3} maxLength={32}
                        pattern="[A-Za-z0-9][A-Za-z0-9._\-]{1,30}[A-Za-z0-9_\-]"
                        className={inputClass} value={username} autoComplete="username"
                        onChange={(e) => setUsername(e.target.value)} />
                      <p className="text-[11px] text-blue-200/70">
                        3&ndash;32 letters, digits, dot, underscore or hyphen. Your files are kept in a folder with this name.
                      </p>
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="name" className="text-xs text-blue-200">Full name (optional)</Label>
                      <input id="name" className={inputClass} value={name} autoComplete="name"
                        onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="email" className="text-xs text-blue-200">E-mail</Label>
                      <input id="email" type="email" required className={inputClass} value={email}
                        autoComplete="email" onChange={(e) => setEmail(e.target.value)} />
                    </div>
                  </>
                )}
                {mode === 'login' && (
                  <div className="space-y-1.5">
                    <Label htmlFor="identifier" className="text-xs text-blue-200">Username or e-mail</Label>
                    <input id="identifier" required className={inputClass} value={identifier}
                      autoComplete="username" onChange={(e) => setIdentifier(e.target.value)} />
                  </div>
                )}
                <div className="space-y-1.5">
                  <Label htmlFor="password" className="text-xs text-blue-200">Password</Label>
                  <input id="password" type="password" required minLength={mode === 'register' ? minLen : undefined}
                    className={inputClass} value={password}
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    onChange={(e) => setPassword(e.target.value)} />
                  {mode === 'register' && (
                    <p className="text-[11px] text-blue-200/70">At least {minLen} characters.</p>
                  )}
                </div>
                {error && (
                  <p role="alert" className="text-sm text-red-400 break-words">{error}</p>
                )}
                <Button type="submit" size="lg" disabled={busy}
                  className="w-full bg-blue-600 hover:bg-blue-700 text-white">
                  {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
                </Button>
              </form>
              {registrationOpen && (
                <button type="button" className="mt-4 w-full text-center text-xs text-blue-300 hover:underline"
                  onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(null); }}>
                  {mode === 'login' ? 'No account? Create one' : 'Already have an account? Sign in'}
                </button>
              )}
            </CardContent>
          </Card>
        </motion.div>
      </main>
    </div>
  );
}
