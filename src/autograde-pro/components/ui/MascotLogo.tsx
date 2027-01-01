import React from 'react';

export const MascotLogo: React.FC<{ className?: string }> = ({ className }) => (
  <svg viewBox="0 0 40 40" className={className} xmlns="http://www.w3.org/2000/svg">
    <rect x="8" y="8" width="24" height="24" rx="6" fill="currentColor" opacity="0.12" />
    <path d="M20 16 L24 20 L20 24" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" fill="none"/>
    <path d="M16 26 L12 26" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
  </svg>
);
