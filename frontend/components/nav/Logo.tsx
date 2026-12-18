export function Logo({ className = "" }: { className?: string }) {
  // Three contour lines of a summit over a waterline: mountains → water → power.
  return (
    <svg viewBox="0 0 28 28" className={className} aria-hidden fill="none" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 20.5 L10.5 9 L14 13.5 L17.5 7 L25 20.5" stroke="currentColor" strokeWidth="1.3" />
      <path d="M7 20.5 L10.7 14.6 L13.4 18 L17.6 11.6 L21.4 20.5" stroke="currentColor" strokeOpacity="0.55" strokeWidth="1" />
      <path d="M3 23.5 H25" stroke="#38bdf8" strokeWidth="1.3" />
    </svg>
  );
}
