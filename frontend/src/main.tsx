import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './styles/tokens.css';
import './styles/layout.css';
import './styles/components.css';
import './styles/phase2.css';
import './styles/phase23c.css';
import './styles/phase23d.css';
import './styles/phase24b.css';
import './styles/phase25b.css';
import './styles/lab.css';
import App from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
