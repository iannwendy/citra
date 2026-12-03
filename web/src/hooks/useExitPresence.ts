import { useEffect, useState } from 'react';

function shouldSkipExitMotion(): boolean {
  if (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    Boolean(window.matchMedia('(prefers-reduced-motion: reduce)')?.matches)
  ) {
    return true;
  }
  if (
    typeof import.meta !== 'undefined' &&
    import.meta.env?.MODE === 'test' &&
    !(globalThis as { __CITRA_ENABLE_TEST_MOTION__?: boolean })
      .__CITRA_ENABLE_TEST_MOTION__
  ) {
    return true;
  }
  return false;
}

export type ExitPresencePhase = 'open' | 'closing' | 'closed';

export interface ExitPresenceState {
  mounted: boolean;
  phase: ExitPresencePhase;
}

/**
 * Reusable asymmetric exit-presence hook ([MOTION-02]).
 * Retains `mounted = true` with `phase = 'closing'` for `closeDurationMs`
 * (default 150ms — ~40% faster than 250ms entry) so CSS exit animations play
 * to completion before unmounting custom modals, sheets, and alert dialogs.
 * Respects `prefers-reduced-motion: reduce` for instant unmount.
 */
export function useExitPresence(
  open: boolean,
  closeDurationMs = 150,
): ExitPresenceState {
  const [mounted, setMounted] = useState(open);
  const [phase, setPhase] = useState<ExitPresencePhase>(
    open ? 'open' : 'closed',
  );

  if (open && (!mounted || phase !== 'open')) {
    setMounted(true);
    setPhase('open');
  }

  useEffect(() => {
    if (open) {
      setMounted(true);
      setPhase('open');
      return;
    }
    if (!mounted) return;
    if (shouldSkipExitMotion()) {
      setMounted(false);
      setPhase('closed');
      return;
    }
    setPhase('closing');
    const timer = setTimeout(() => {
      setMounted(false);
      setPhase('closed');
    }, closeDurationMs);
    return () => clearTimeout(timer);
  }, [open, mounted, closeDurationMs]);

  if (open) {
    return { mounted: true, phase: 'open' };
  }
  if (shouldSkipExitMotion() || !mounted) {
    return { mounted: false, phase: 'closed' };
  }
  return {
    mounted: true,
    phase: phase === 'open' ? 'closing' : phase,
  };
}

export default useExitPresence;
