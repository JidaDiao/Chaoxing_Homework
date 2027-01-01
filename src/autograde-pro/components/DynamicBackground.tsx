import React from 'react';

export const DynamicBackground: React.FC = () => {
  return (
    <div className="fixed inset-0 z-0 pointer-events-none bg-background">
      <div className="absolute inset-0 bg-grid-static opacity-70"></div>
    </div>
  );
};
