import { Routes, Route } from 'react-router';
import HomePage from './pages/HomePage';
import ViewPage from './pages/ViewPage';

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route path="/view" element={<ViewPage />} />
    </Routes>
  );
}
