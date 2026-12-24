import React from 'react';

interface CopilotIconProps {
  size?: number;
  className?: string;
}

/**
 * Custom AIRZA Copilot emblem: an atmospheric orbital ring with a 4-point AI star.
 */
export const CopilotIcon: React.FC<CopilotIconProps> = ({ size = 20, className }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
    aria-hidden="true"
  >
    <ellipse
      cx="12"
      cy="12"
      rx="9.5"
      ry="4.5"
      transform="rotate(-28 12 12)"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
    />
    <path
      d="M12 4.5L13.6 9.4L18.5 11L13.6 12.6L12 17.5L10.4 12.6L5.5 11L10.4 9.4L12 4.5Z"
      fill="currentColor"
    />
    <circle cx="18.2" cy="5.8" r="1.4" fill="currentColor" />
  </svg>
);
