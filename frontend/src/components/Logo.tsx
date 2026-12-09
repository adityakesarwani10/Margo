export default function Logo() {
  return (
    <span className="logo" aria-hidden>
      <svg viewBox="0 0 32 32" width="22" height="22" fill="none">
        <path d="M9 4h10l6 6v16a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round" />
        <path d="M11 17h10" stroke="var(--hl)" strokeWidth="5" strokeLinecap="round" />
        <path d="M11 22h7" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
      </svg>
    </span>
  );
}
