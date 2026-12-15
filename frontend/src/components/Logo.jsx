// Três livros numa prateleira, o último inclinado em dourado.
export default function Logo({ size = 22, className }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
    >
      <rect x="3" y="5" width="4.2" height="14.5" rx="0.8" fill="currentColor" />
      <rect x="8.4" y="2.8" width="4.2" height="16.7" rx="0.8" fill="currentColor" opacity="0.72" />
      <rect
        x="14.6"
        y="6"
        width="4.2"
        height="13.5"
        rx="0.8"
        fill="var(--gold)"
        transform="rotate(16 18.8 19.5)"
      />
      <rect x="1.5" y="19.8" width="21" height="1.7" rx="0.85" fill="currentColor" />
    </svg>
  );
}
