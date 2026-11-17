import { Navigate, Routes, Route } from 'react-router';
import type { ReactElement } from 'react';
import HomePage from './pages/HomePage';
import LoginPage from './pages/LoginPage';
import ViewPage from './pages/ViewPage';
import { AuthProvider, useAuth } from './lib/auth';

function RequireAuth({ children }: { children: ReactElement }) {
  const { user } = useAuth();
  if (user === undefined) {
    return (
      <div className="min-h-dvh flex items-center justify-center bg-slate-900 text-blue-200 text-sm">
        Loading…
      </div>
    );
  }
  if (user === null) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/" element={<RequireAuth><HomePage /></RequireAuth>} />
        <Route path="/view" element={<RequireAuth><ViewPage /></RequireAuth>} />
      </Routes>
    </AuthProvider>
  );
}
