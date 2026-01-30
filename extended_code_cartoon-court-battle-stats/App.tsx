import React, { useState } from 'react';
import { CourtCard } from './components/CourtCard';

export default function App() {
  // Simulating state to show animation capabilities
  const [stats, setStats] = useState({
    round: 1,
    bluePercentage: 50,
    pinkPercentage: 50
  });

  const randomize = () => {
    const newBlue = Math.floor(Math.random() * 100);
    setStats(prev => ({
      round: prev.round + 1,
      bluePercentage: newBlue,
      pinkPercentage: 100 - newBlue
    }));
  };

  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-[#f0f4f8] gap-12 font-sans">
      
      {/* Title */}
      <div className="text-center space-y-2">
        <h1 className="text-3xl font-black text-slate-700">Court Session Visualization</h1>
        <p className="text-slate-400 font-medium">Cartoon Soft Style</p>
      </div>

      {/* The Component */}
      <CourtCard 
        round={stats.round} 
        bluePercentage={stats.bluePercentage} 
        pinkPercentage={stats.pinkPercentage} 
      />

      {/* Controls for demo purposes */}
      <button 
        onClick={randomize}
        className="px-6 py-3 bg-white text-slate-700 font-bold rounded-2xl shadow-[0_4px_0_#cbd5e1] active:shadow-none active:translate-y-[4px] border-2 border-slate-200 transition-all"
      >
        Next Round (Randomize)
      </button>

    </div>
  );
}
