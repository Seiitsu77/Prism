import { useEffect, useRef, type RefObject } from 'react';

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'textarea:not([disabled])',
  'select:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

/**
 * Shared accessible modal/drawer behavior:
 * - Saves previously focused element and restores focus on close.
 * - Moves focus into the dialog (preferred close button) when opened.
 * - Traps Tab / Shift+Tab navigation inside the dialog.
 * - Closes on Escape key.
 */
export function useDialogA11y(
  isOpen: boolean,
  onClose: () => void,
  containerRef: RefObject<HTMLElement | null>,
  initialFocusRef?: RefObject<HTMLElement | null>,
  fallbackFocusSelector?: string,
): void {
  const prevFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const fallbackRef = useRef(fallbackFocusSelector);
  if (fallbackFocusSelector) {
    fallbackRef.current = fallbackFocusSelector;
  }

  useEffect(() => {
    if (!isOpen) return;

    prevFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;

    const focusTarget = initialFocusRef?.current ?? containerRef.current;
    focusTarget?.focus();

    const handleKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.preventDefault();
        onCloseRef.current();
        return;
      }

      if (ev.key !== 'Tab' || !containerRef.current) return;
      const focusable = Array.from(
        containerRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      ).filter((el) => el.offsetParent !== null || el === document.activeElement);

      if (focusable.length === 0) {
        ev.preventDefault();
        containerRef.current.focus();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (ev.shiftKey) {
        if (active === first || !containerRef.current.contains(active)) {
          ev.preventDefault();
          last.focus();
        }
      } else if (active === last || !containerRef.current.contains(active)) {
        ev.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      const prev = prevFocusRef.current;
      if (
        prev &&
        prev.isConnected &&
        prev !== document.body &&
        prev !== document.documentElement
      ) {
        prev.focus();
      } else if (fallbackRef.current) {
        const fallbackEl = document.querySelector<HTMLElement>(fallbackRef.current);
        fallbackEl?.focus();
      }
      prevFocusRef.current = null;
    };
  }, [isOpen, containerRef, initialFocusRef]);
}
