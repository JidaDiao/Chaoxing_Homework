import React from 'react';
import { Dashboard } from './components/Dashboard';
import { DynamicBackground } from './components/DynamicBackground';

const App: React.FC = () => {
  return (
    <div className="min-h-screen text-slate-900 font-sans selection:bg-amber-200/70 bg-background relative antialiased">
      <DynamicBackground />

      <div className="relative z-10 h-screen flex flex-col">
        <Dashboard />
      </div>
    </div>
  );
};

export default App;
