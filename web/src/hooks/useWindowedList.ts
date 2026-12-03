/**
 * useWindowedList — Lightweight, zero-dependency windowed list virtualizer.
 *
 * Cuts DOM node count on long theses (200+ citations) from 7,000+ nodes down to
 * a small fixed window (~14–22 items) using normal-flow spacer padding so
 * variable-height citation cards never collide or overlap.
 *
 * Determinism in jsdom / Vitest:
 * When `container.clientHeight === 0` (headless/jsdom), falls back cleanly to
 * `fallbackViewportHeight` so tests observe a bounded virtualized slice for
 * large lists while small lists (<= virtualizeThreshold) render every item.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react';

export interface UseWindowedListOptions {
  /** Total number of logical rows/items in the list. */
  count: number;
  /** Estimated height of each row in pixels (used for window math & spacers). */
  estimateItemHeight: number;
  /** Extra rows to render above and below the visible viewport (default: 4). */
  overscan?: number;
  /** Fallback container height in px when clientHeight === 0 (e.g. jsdom). */
  fallbackViewportHeight?: number;
  /** Lists with count <= threshold render all items without windowing (default: 24). */
  virtualizeThreshold?: number;
  /** Optional key that resets scrollTop to 0 when changed (e.g., filter or search query). */
  resetKey?: string | number;
}

export interface UseWindowedListResult<T extends HTMLElement = HTMLDivElement> {
  containerRef: RefObject<T>;
  startIndex: number;
  endIndex: number;
  visibleIndices: number[];
  topSpacerHeight: number;
  bottomSpacerHeight: number;
  totalHeight: number;
  isVirtualized: boolean;
  handleScroll: () => void;
  scrollToIndex: (index: number, behavior?: ScrollBehavior) => void;
}

export function useWindowedList<T extends HTMLElement = HTMLDivElement>({
  count,
  estimateItemHeight,
  overscan = 4,
  fallbackViewportHeight = 540,
  virtualizeThreshold = 24,
  resetKey,
}: UseWindowedListOptions): UseWindowedListResult<T> {
  const containerRef = useRef<T>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(fallbackViewportHeight);

  const safeRowHeight = Math.max(24, estimateItemHeight);
  const isVirtualized = count > virtualizeThreshold;

  // Reset scroll position when filter / search resetKey changes
  useEffect(() => {
    setScrollTop(0);
    const el = containerRef.current;
    if (el) {
      el.scrollTop = 0;
    }
  }, [resetKey]);

  // Clamp scrollTop when list shrinks
  useEffect(() => {
    const maxScroll = Math.max(0, count * safeRowHeight - viewportHeight);
    setScrollTop((prev) => (prev > maxScroll ? maxScroll : prev));
  }, [count, safeRowHeight, viewportHeight]);

  // Track real scroll container height in browsers via ResizeObserver
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const syncHeight = () => {
      const measured = el.clientHeight;
      if (measured > 0) {
        setViewportHeight(measured);
      } else {
        setViewportHeight(fallbackViewportHeight);
      }
    };

    syncHeight();

    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => {
      syncHeight();
    });
    observer.observe(el);
    return () => {
      observer.disconnect();
    };
  }, [fallbackViewportHeight, isVirtualized]);

  const handleScroll = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    setScrollTop(el.scrollTop);
  }, []);

  const scrollToIndex = useCallback(
    (index: number, behavior: ScrollBehavior = 'smooth') => {
      if (count <= 0) return;
      const clampedIdx = Math.max(0, Math.min(count - 1, index));
      const effectiveHeight =
        containerRef.current && containerRef.current.clientHeight > 0
          ? containerRef.current.clientHeight
          : viewportHeight;
      const maxScroll = Math.max(0, count * safeRowHeight - effectiveHeight);
      const centeredTop =
        clampedIdx * safeRowHeight - Math.max(0, (effectiveHeight - safeRowHeight) / 2);
      const targetTop = Math.max(0, Math.min(maxScroll, Math.round(centeredTop)));

      setScrollTop(targetTop);
      const el = containerRef.current;
      if (!el) return;
      if (typeof el.scrollTo === 'function') {
        try {
          el.scrollTo({ top: targetTop, behavior });
        } catch {
          el.scrollTop = targetTop;
        }
      } else {
        el.scrollTop = targetTop;
      }
    },
    [count, safeRowHeight, viewportHeight],
  );

  const range = useMemo(() => {
    if (count <= 0) {
      return {
        startIndex: 0,
        endIndex: -1,
        visibleIndices: [] as number[],
        topSpacerHeight: 0,
        bottomSpacerHeight: 0,
        totalHeight: 0,
      };
    }

    const totalHeight = count * safeRowHeight;

    if (!isVirtualized) {
      const visibleIndices = Array.from({ length: count }, (_, idx) => idx);
      return {
        startIndex: 0,
        endIndex: count - 1,
        visibleIndices,
        topSpacerHeight: 0,
        bottomSpacerHeight: 0,
        totalHeight,
      };
    }

    const effectiveHeight = Math.max(safeRowHeight, viewportHeight);
    const firstVisible = Math.floor(scrollTop / safeRowHeight);
    const visibleCount = Math.ceil(effectiveHeight / safeRowHeight);
    const startIndex = Math.max(0, firstVisible - overscan);
    const endIndex = Math.min(count - 1, firstVisible + visibleCount + overscan);

    const visibleIndices: number[] = [];
    for (let i = startIndex; i <= endIndex; i += 1) {
      visibleIndices.push(i);
    }

    return {
      startIndex,
      endIndex,
      visibleIndices,
      topSpacerHeight: startIndex * safeRowHeight,
      bottomSpacerHeight: Math.max(0, (count - 1 - endIndex) * safeRowHeight),
      totalHeight,
    };
  }, [count, isVirtualized, overscan, safeRowHeight, scrollTop, viewportHeight]);

  return {
    containerRef,
    ...range,
    isVirtualized,
    handleScroll,
    scrollToIndex,
  };
}
