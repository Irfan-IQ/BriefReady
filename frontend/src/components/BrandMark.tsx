interface Props {
  size?: number
  className?: string
}

export function BrandMark({ size = 28, className }: Props) {
  const gradientId = 'br-brandmark-gradient'
  return (
    <svg
      className={className}
      width={size}
      height={size * (110 / 120)}
      viewBox="0 0 120 110"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#a36bea" />
          <stop offset="1" stopColor="#6b12cf" />
        </linearGradient>
      </defs>
      <path d="M12 82 60 106 108 82" fill="none" stroke={`url(#${gradientId})`} strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" opacity=".65" />
      <path d="M12 58 60 82 108 58" fill="none" stroke={`url(#${gradientId})`} strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" opacity=".85" />
      <path d="M60 8 108 32 60 56 12 32z" fill={`url(#${gradientId})`} />
    </svg>
  )
}
