/**
 * Scroll progress of one story chapter, as GSAP ScrollTrigger computed it for `start: "top 85%", end: "bottom 15%"`.
 *
 * top, bottom: the chapter's edges relative to the viewport (getBoundingClientRect), in CSS px.
 * viewport: the viewport height, in CSS px.
 * Returns 0 while the chapter's top is below 85 % of the viewport, 1 once its bottom is above 15 %, and the
 * linear fraction of the scroll distance between those two positions in between (clamped to [0, 1]).
 */
export function chapterProgress(top: number, bottom: number, viewport: number): number {
  const span = bottom - top + 0.7 * viewport; // scroll distance from the start position to the end position
  if (!(span > 0)) return 0;
  return Math.min(1, Math.max(0, (0.85 * viewport - top) / span));
}
