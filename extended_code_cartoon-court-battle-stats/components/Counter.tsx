import React, { useEffect, useState } from 'react';
import { motion, useSpring, useTransform } from 'framer-motion';

interface CounterProps {
  value: number;
  color: string;
}

export const Counter: React.FC<CounterProps> = ({ value, color }) => {
  const spring = useSpring(0, { mass: 0.8, stiffness: 75, damping: 15 });
  const displayValue = useTransform(spring, (current) => Math.round(current));
  const [displayNumber, setDisplayNumber] = useState(0);

  useEffect(() => {
    spring.set(value);
  }, [value, spring]);

  useEffect(() => {
    const unsubscribe = displayValue.on("change", (latest) => {
      setDisplayNumber(latest);
    });
    return () => unsubscribe();
  }, [displayValue]);

  return (
    <span style={{ color }} className="tabular-nums">
      {displayNumber}%
    </span>
  );
};