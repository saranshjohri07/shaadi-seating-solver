interface BrandMarkProps {
  size?: "sm" | "md";
  tone?: "dark" | "light";
  showTagline?: boolean;
}

export const BRAND_NAME = "The Perfect Seat";
export const BRAND_TAGLINE = "Every guest. The right seat.";

export function BrandMark({ size = "md", tone = "dark", showTagline = true }: BrandMarkProps) {
  const isLight = tone === "light";
  const isSmall = size === "sm";

  return (
    <span className="brand">
      <span
        className={`brand-mark${isSmall ? " brand-mark--sm" : ""}${isLight ? " brand-mark--light" : ""}`}
        aria-hidden="true"
      >
        <svg
          width={isSmall ? 18 : 22}
          height={isSmall ? 18 : 22}
          viewBox="0 0 24 24"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <circle cx="12" cy="12" r="5.5" stroke="#FAF7F0" strokeWidth="1.6" />
          <circle cx="12" cy="3.2" r="1.8" fill="#C3A572" />
          <circle cx="20.8" cy="12" r="1.8" fill="#C3A572" />
          <circle cx="12" cy="20.8" r="1.8" fill="#C3A572" />
          <circle cx="3.2" cy="12" r="1.8" fill="#C3A572" />
        </svg>
      </span>
      <span className="brand-text">
        <span className={`brand-name${isLight ? " brand-name--light" : ""}`}>{BRAND_NAME}</span>
        {showTagline ? (
          <span className={`brand-tagline${isLight ? " brand-tagline--light" : ""}`}>
            {BRAND_TAGLINE}
          </span>
        ) : null}
      </span>
    </span>
  );
}
