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
import './styles/phase26b.css';
import './styles/phase27a.css';
import './styles/phase3a.css';
import './styles/phase3b.css';
import './styles/phase4.css';
import './styles/phase5.css';
import './styles/phase6.css';
import { I18nProvider } from './i18n/I18nContext';
import { ThemeProvider } from './theme/ThemeContext';
import App from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <I18nProvider>
        <App />
      </I18nProvider>
    </ThemeProvider>
  </StrictMode>,
);
