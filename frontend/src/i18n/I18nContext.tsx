import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { selectLocale, type Locale } from '../presentation/bilingualTitles';
import { MESSAGES, type UiDictionary } from './messages';

const LOCALE_STORAGE_KEY = 'prism.locale.v1';

function readSavedLocale(): string | null {
  try {
    return window.localStorage.getItem(LOCALE_STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeSavedLocale(locale: Locale): void {
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

export interface I18nContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  toggleLocale: () => void;
  t: UiDictionary;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({
  children,
  initialLocale,
}: {
  children: ReactNode;
  initialLocale?: Locale;
}) {
  const [locale, setLocaleState] = useState<Locale>(() => {
    if (initialLocale) return initialLocale;
    const browserLang =
      typeof navigator !== 'undefined' ? navigator.language || '' : 'zh-CN';
    return selectLocale(readSavedLocale(), browserLang);
  });

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = MESSAGES[locale].pageTitle;
  }, [locale]);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    writeSavedLocale(next);
  }, []);

  const toggleLocale = useCallback(() => {
    setLocaleState((prev) => {
      const next: Locale = prev === 'zh-CN' ? 'en' : 'zh-CN';
      writeSavedLocale(next);
      return next;
    });
  }, []);

  const value = useMemo<I18nContextValue>(
    () => ({ locale, setLocale, toggleLocale, t: MESSAGES[locale] }),
    [locale, setLocale, toggleLocale],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

const FALLBACK_VALUE: I18nContextValue = {
  locale: 'zh-CN',
  setLocale: () => {},
  toggleLocale: () => {},
  t: MESSAGES['zh-CN'],
};

/**
 * Access global UI locale. Safe fallback to 'zh-CN' when a component is rendered
 * standalone in isolated unit tests without <I18nProvider>.
 */
export function useI18n(): I18nContextValue {
  return useContext(I18nContext) ?? FALLBACK_VALUE;
}
