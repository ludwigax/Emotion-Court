import React from 'react';
import { motion } from 'framer-motion';
import { CourtStatsProps } from '../types';
import { Counter } from './Counter';

export const CourtCard: React.FC<CourtStatsProps> = ({ round, pinkPercentage, bluePercentage }) => {
  
  // Calculate degrees for the conic gradient based on percentages
  const blueDegrees = (bluePercentage / 100) * 360;

  return (
    <div className="relative flex flex-col items-center justify-center">
      
      {/* Main Card Container */}
      <motion.div 
        initial={{ scale: 0.9, opacity: 0, y: 20 }}
        animate={{ scale: 1, opacity: 1, y: 0 }}
        transition={{ type: "spring", duration: 0.6, bounce: 0.4 }}
        className="relative w-80 bg-toon-cream rounded-[2.5rem] border-[6px] border-toon-border shadow-toon pt-10 pb-6 px-4 bg-dot-pattern overflow-visible"
      >
        
        {/* Floating Header Pill */}
        <div className="absolute -top-7 left-1/2 -translate-x-1/2 z-20 w-full flex justify-center">
            <motion.div 
              initial={{ y: -20, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              transition={{ delay: 0.2, type: "spring" }}
              className="bg-toon-brown text-white px-8 py-3 rounded-full shadow-[0_4px_0_#5D3A2D] border-[3px] border-white/20 flex items-center gap-3 whitespace-nowrap transform hover:scale-105 transition-transform cursor-default"
            >
              <span className="text-xs font-black tracking-[0.2em] text-[#D6BCA0] uppercase">Round</span>
              <span className="text-2xl font-black leading-none pb-1">{round}</span>
            </motion.div>
        </div>

        {/* Content Wrapper */}
        <div className="mt-4 flex flex-col items-center w-full">
          
          {/* Donut Chart / Visualizer */}
          <div className="relative w-56 h-56 mb-2">
            {/* The Outer Ring Container */}
            <motion.div 
               initial={{ rotate: -180, scale: 0 }}
               animate={{ rotate: 0, scale: 1 }}
               transition={{ delay: 0.3, type: "spring", stiffness: 200, damping: 20 }}
               className="w-full h-full rounded-full bg-white p-3 shadow-inner-soft filter drop-shadow-md"
            >
               {/* The Conic Gradient Circle */}
               <div 
                  className="w-full h-full rounded-full relative"
                  style={{
                    background: `conic-gradient(
                      #8BE0FF 0deg ${blueDegrees}deg, 
                      #FF8FAB ${blueDegrees}deg 360deg
                    )`
                  }}
               >
                 {/* Gloss Effect */}
                 <div className="absolute inset-0 rounded-full bg-gradient-to-tr from-black/5 to-white/20 pointer-events-none" />
               </div>
            </motion.div>

            {/* Inner White Circle (Donut Hole) with VS Badge */}
            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
              <motion.div 
                initial={{ scale: 0 }}
                animate={{ scale: 1 }}
                transition={{ delay: 0.5, type: "spring", bounce: 0.5 }}
                className="w-24 h-24 bg-white rounded-full flex flex-col items-center justify-center shadow-[inset_0_2px_4px_rgba(0,0,0,0.1)] border-4 border-white z-10"
              >
                  <span className="font-black text-gray-300 text-3xl italic leading-none pr-1 pt-1">VS</span>
              </motion.div>
            </div>
          </div>

          {/* Stats Row */}
          <div className="flex w-full justify-between items-end px-2">
             
             {/* Blue Stats (Left) */}
             <div className="flex flex-col items-start relative pl-2">
                {/* Decorative blob behind number */}
                <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-20 h-20 bg-toon-blue/10 rounded-full blur-xl -z-10"></div>
                
                <span className="text-sm font-bold text-toon-blue-dark/60 uppercase tracking-wider ml-1 mb-[-4px]">Blue</span>
                <span className="text-5xl font-black text-toon-blue-dark drop-shadow-sm tracking-tight">
                   <Counter value={bluePercentage} color="#3AA8D6" />
                </span>
             </div>

             {/* Pink Stats (Right) */}
             <div className="flex flex-col items-end relative pr-2">
                {/* Decorative blob behind number */}
                <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-20 h-20 bg-toon-pink/10 rounded-full blur-xl -z-10"></div>

                <span className="text-sm font-bold text-toon-pink-dark/60 uppercase tracking-wider mr-1 mb-[-4px]">Pink</span>
                <span className="text-5xl font-black text-toon-pink-dark drop-shadow-sm tracking-tight">
                  <Counter value={pinkPercentage} color="#FB6F92" />
                </span>
             </div>
          </div>

        </div>
      </motion.div>
      
      {/* Decorative floating elements */}
      <motion.div 
        animate={{ y: [0, -8, 0], rotate: [0, 10, 0] }}
        transition={{ repeat: Infinity, duration: 4, ease: "easeInOut" }}
        className="absolute -right-6 top-12 text-toon-blue text-5xl opacity-80"
      >
        ✦
      </motion.div>
      <motion.div 
        animate={{ y: [0, 8, 0], rotate: [0, -10, 0] }}
        transition={{ repeat: Infinity, duration: 5, ease: "easeInOut", delay: 1 }}
        className="absolute -left-4 bottom-20 text-toon-pink text-4xl opacity-80"
      >
        ★
      </motion.div>

    </div>
  );
};