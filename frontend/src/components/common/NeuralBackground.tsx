import React, { useEffect, useRef } from "react";
import { useReducedMotion } from "framer-motion";
import { useAgentOS } from "../../context/AgentOSContext";

interface NodePoint {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  color: string;
}

interface AmbientSpark {
  x: number;
  y: number;
  vy: number;
  r: number;
  alpha: number;
}

export const NeuralBackground: React.FC<{ className?: string }> = ({ className = "" }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const prefersReduced = useReducedMotion();
  const { reducedMotionOverride } = useAgentOS();
  const disableAnimation = Boolean(prefersReduced || reducedMotionOverride);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animId = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    const resize = () => {
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      canvas.style.width = `${window.innerWidth}px`;
      canvas.style.height = `${window.innerHeight}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    resize();
    window.addEventListener("resize", resize);

    const palette = ["rgba(139, 92, 246, 0.55)", "rgba(56, 189, 248, 0.5)", "rgba(168, 85, 247, 0.45)"];
    const count = Math.min(42, Math.max(20, Math.floor(window.innerWidth / 44)));
    const nodes: NodePoint[] = Array.from({ length: count }, (_, idx) => ({
      x: Math.random() * window.innerWidth,
      y: Math.random() * window.innerHeight,
      vx: (Math.random() - 0.5) * 0.24,
      vy: (Math.random() - 0.5) * 0.24,
      r: 1.2 + Math.random() * 1.5,
      color: palette[idx % palette.length],
    }));

    const sparks: AmbientSpark[] = Array.from({ length: 24 }, () => ({
      x: Math.random() * window.innerWidth,
      y: Math.random() * window.innerHeight,
      vy: -(0.12 + Math.random() * 0.22),
      r: 0.7 + Math.random() * 1.1,
      alpha: 0.15 + Math.random() * 0.35,
    }));

    const drawFrame = () => {
      const w = window.innerWidth;
      const h = window.innerHeight;
      ctx.clearRect(0, 0, w, h);

      // Subtle rising background particles
      for (let s = 0; s < sparks.length; s += 1) {
        const sp = sparks[s];
        if (!disableAnimation) {
          sp.y += sp.vy;
          if (sp.y < -8) {
            sp.y = h + 8;
            sp.x = Math.random() * w;
          }
        }
        ctx.beginPath();
        ctx.arc(sp.x, sp.y, sp.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(196, 181, 253, ${sp.alpha.toFixed(2)})`;
        ctx.fill();
      }

      // Neural nodes & synaptic links
      for (let i = 0; i < nodes.length; i += 1) {
        const n = nodes[i];
        if (!disableAnimation) {
          n.x += n.vx;
          n.y += n.vy;
          if (n.x < 0 || n.x > w) n.vx *= -1;
          if (n.y < 0 || n.y > h) n.vy *= -1;
        }

        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
        ctx.fillStyle = n.color;
        ctx.fill();

        for (let j = i + 1; j < nodes.length; j += 1) {
          const m = nodes[j];
          const dx = n.x - m.x;
          const dy = n.y - m.y;
          const dist = Math.hypot(dx, dy);
          if (dist < 165) {
            const alpha = (1 - dist / 165) * 0.17;
            ctx.beginPath();
            ctx.moveTo(n.x, n.y);
            ctx.lineTo(m.x, m.y);
            ctx.strokeStyle = `rgba(99, 102, 241, ${alpha.toFixed(3)})`;
            ctx.lineWidth = 0.85;
            ctx.stroke();
          }
        }
      }

      if (!disableAnimation) {
        animId = window.requestAnimationFrame(drawFrame);
      }
    };

    drawFrame();

    return () => {
      window.removeEventListener("resize", resize);
      if (animId) window.cancelAnimationFrame(animId);
    };
  }, [disableAnimation]);

  return (
    <div className={`pointer-events-none fixed inset-0 overflow-hidden ${className}`} aria-hidden="true">
      {/* Subtle architectural grid overlay */}
      <div
        className="absolute inset-0 opacity-[0.04]"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(148,163,184,0.35) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.35) 1px, transparent 1px)",
          backgroundSize: "56px 56px",
        }}
      />
      {/* Deep ambient radial nebulas */}
      <div className="absolute -top-40 right-[-8%] h-[560px] w-[560px] rounded-full bg-violet-600/20 blur-[140px]" />
      <div className="absolute top-[22%] left-[28%] h-[340px] w-[340px] rounded-full bg-indigo-500/10 blur-[120px]" />
      <div className="absolute -bottom-44 -left-24 h-[480px] w-[480px] rounded-full bg-sky-500/15 blur-[140px]" />
      <canvas ref={canvasRef} className="absolute inset-0 opacity-75" />
    </div>
  );
};
