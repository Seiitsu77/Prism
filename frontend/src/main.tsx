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

const root = createRoot(document.getElementById('root')!);

const previewParam =
  import.meta.env.DEV && typeof window !== 'undefined'
    ? new URLSearchParams(window.location.search).get('preview')
    : null;

if (import.meta.env.DEV && previewParam === 'phase6a') {
  void import('./dev/phase6a/Phase6aPreview').then(({ Phase6aPreview }) => {
    root.render(
      <StrictMode>
        <Phase6aPreview />
      </StrictMode>,
    );
  });
} else if (import.meta.env.DEV && previewParam === 'phase6b') {
  void import('./dev/phase6b/Phase6bPreview').then(({ Phase6bPreview }) => {
    root.render(
      <StrictMode>
        <Phase6bPreview />
      </StrictMode>,
    );
  });
} else if (import.meta.env.DEV && previewParam === 'phase6c') {
  void import('./dev/phase6c/Phase6cPreview').then(({ Phase6cPreview }) => {
    root.render(
      <StrictMode>
        <Phase6cPreview />
      </StrictMode>,
    );
  });
} else {
  root.render(
    <StrictMode>
      <ThemeProvider>
        <I18nProvider>
          <App />
        </I18nProvider>
      </ThemeProvider>
    </StrictMode>,
  );
}
