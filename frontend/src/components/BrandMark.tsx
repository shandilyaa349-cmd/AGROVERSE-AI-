/** Field Meridian, the working AGROVERSE brand symbol. */
export function BrandMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <rect width="64" height="64" rx="14" fill="#254B35" />
      <path d="M31 38C20 37 14 30 14 21c9 0 16 6 18 15M33 30c2-10 8-16 18-17-1 11-7 18-18 20" fill="#F7F6F1" />
      <path d="M32 29v13M13 44q19-11 38 0M18 50q14-8 28 0" fill="none" stroke="#F7F6F1" strokeWidth="3.2" strokeLinecap="round" />
      <circle cx="47" cy="11" r="3" fill="#D8A655" />
    </svg>
  );
}
