import { useEffect, useRef, useState } from "react";

/**
 * Motion primitives with no animation library.
 *
 * The project deliberately ships CSS-only motion, so every effect here is
 * either a CSS animation (see index.css utilities) or a single short
 * requestAnimationFrame tween. Nothing runs forever and nothing stays on an
 * interval after the component unmounts.
 */

const easeOutExpo = (t: number) => (t >= 1 ? 1 : 1 - 2 ** (-10 * t));

/** True when the OS asks for reduced motion; updates if the setting changes. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(query.matches);
    const onChange = (event: MediaQueryListEvent) => setReduced(event.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  return reduced;
}

/**
 * Counts a number up once on mount. The final value is also printed in a
 * screen-reader-only span so assistive tech never reads a partial number.
 */
export function CountUp({
  value,
  format = (next: number) => String(Math.round(next)),
  duration = 850,
  delay = 0,
}: {
  value: number;
  format?: (value: number) => string;
  duration?: number;
  delay?: number;
}) {
  const reduced = useReducedMotion();
  const [display, setDisplay] = useState(0);
  const frame = useRef(0);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    if (reduced || !Number.isFinite(value)) {
      setDisplay(value);
      return;
    }

    let start: number | null = null;
    const step = (now: number) => {
      if (start === null) start = now;
      const progress = Math.min(1, (now - start) / duration);
      setDisplay(value * easeOutExpo(progress));
      if (progress < 1) frame.current = requestAnimationFrame(step);
    };

    timer.current = window.setTimeout(() => {
      frame.current = requestAnimationFrame(step);
    }, delay);

    return () => {
      window.clearTimeout(timer.current);
      cancelAnimationFrame(frame.current);
    };
  }, [value, duration, delay, reduced]);

  return (
    <>
      <span aria-hidden="true">{format(display)}</span>
      <span className="sr-only">{format(value)}</span>
    </>
  );
}
