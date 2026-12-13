import React, { Component, Suspense, useEffect, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { useReducedMotion } from "framer-motion";
import type { Group, Mesh } from "three";
import { useAgentOS } from "../../context/AgentOSContext";

interface MascotProps {
  size?: "sm" | "lg";
  active?: boolean;
}

function canCreateWebGLContext(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
    );
  } catch {
    return false;
  }
}

class WebGLErrorBoundary extends Component<
  { fallback: React.ReactNode; children: React.ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}

const RoundedFuturisticRobot: React.FC<{ animate: boolean; active: boolean }> = ({
  animate,
  active,
}) => {
  const rootRef = useRef<Group | null>(null);
  const outerRingRef = useRef<Mesh | null>(null);
  const innerRingRef = useRef<Mesh | null>(null);
  const rightArmRef = useRef<Group | null>(null);
  const leftEyeRef = useRef<Mesh | null>(null);
  const rightEyeRef = useRef<Mesh | null>(null);

  useFrame((state) => {
    const t = state.clock.getElapsedTime();
    if (rootRef.current && animate) {
      rootRef.current.position.y = Math.sin(t * 1.9) * 0.08;
      rootRef.current.rotation.y = Math.sin(t * 0.75) * 0.22;
      rootRef.current.rotation.x = Math.cos(t * 1.1) * 0.035;
    }
    if (outerRingRef.current && animate) {
      outerRingRef.current.rotation.z = t * 0.55;
    }
    if (innerRingRef.current && animate) {
      innerRingRef.current.rotation.z = -t * 0.85;
    }
    if (rightArmRef.current && animate) {
      rightArmRef.current.rotation.z = 0.55 + Math.sin(t * 3.2) * 0.16;
    }
    if (leftEyeRef.current && rightEyeRef.current && animate) {
      // Subtle expressive blink every ~4.5s
      const blinkWave = Math.sin(t * 1.4);
      const scaleY = blinkWave > 0.985 ? 0.18 : 1;
      leftEyeRef.current.scale.y = scaleY;
      rightEyeRef.current.scale.y = scaleY;
    }
  });

  const accentGlow = active ? "#38BDF8" : "#A78BFA";
  const secondaryGlow = active ? "#8B5CF6" : "#38BDF8";

  return (
    <group>
      <group ref={rootRef} scale={1.04} position={[0, 0.05, 0]}>
        {/* Rounded Helmet / Head (glossy white metallic shell) */}
        <mesh position={[0, 0.56, 0]} scale={[1.18, 0.94, 0.98]}>
          <sphereGeometry args={[0.56, 36, 36]} />
          <meshPhysicalMaterial
            color="#F8FAFC"
            metalness={0.22}
            roughness={0.14}
            clearcoat={1}
            clearcoatRoughness={0.1}
          />
        </mesh>

        {/* Helmet Top Crest */}
        <mesh position={[0, 1.05, -0.02]} rotation={[Math.PI / 2, 0, 0]}>
          <capsuleGeometry args={[0.07, 0.24, 12, 20]} />
          <meshStandardMaterial color="#8B5CF6" emissive="#6D28D9" emissiveIntensity={0.85} roughness={0.25} />
        </mesh>

        {/* Curved Black Glass Face Visor */}
        <mesh position={[0, 0.56, 0.16]} scale={[1.02, 0.72, 0.88]}>
          <sphereGeometry args={[0.52, 36, 36]} />
          <meshPhysicalMaterial
            color="#050814"
            metalness={0.35}
            roughness={0.05}
            clearcoat={1}
            clearcoatRoughness={0.04}
          />
        </mesh>

        {/* Visor Illuminated Rim */}
        <mesh position={[0, 0.56, 0.44]} scale={[1.18, 0.82, 1]}>
          <torusGeometry args={[0.37, 0.014, 14, 48]} />
          <meshStandardMaterial color={accentGlow} emissive={accentGlow} emissiveIntensity={1.6} />
        </mesh>

        {/* Expressive Glowing Eyes */}
        <mesh ref={leftEyeRef} position={[-0.17, 0.61, 0.58]} rotation={[0, 0, 0.12]}>
          <capsuleGeometry args={[0.048, 0.05, 12, 16]} />
          <meshStandardMaterial color="#E0F2FE" emissive={accentGlow} emissiveIntensity={2.8} />
        </mesh>
        <mesh ref={rightEyeRef} position={[0.17, 0.61, 0.58]} rotation={[0, 0, -0.12]}>
          <capsuleGeometry args={[0.048, 0.05, 12, 16]} />
          <meshStandardMaterial color="#E0F2FE" emissive={accentGlow} emissiveIntensity={2.8} />
        </mesh>

        {/* Friendly Glowing Smile Arc */}
        <mesh position={[0, 0.48, 0.58]} rotation={[0.1, 0, Math.PI]}>
          <torusGeometry args={[0.085, 0.015, 10, 24, Math.PI * 0.72]} />
          <meshStandardMaterial color="#38BDF8" emissive="#38BDF8" emissiveIntensity={2.2} />
        </mesh>

        {/* Illuminated Headset Ear Cups */}
        <group position={[-0.66, 0.56, 0]} rotation={[0, 0, Math.PI / 2]}>
          <mesh>
            <cylinderGeometry args={[0.19, 0.19, 0.14, 28]} />
            <meshPhysicalMaterial color="#1E1B4B" metalness={0.5} roughness={0.2} clearcoat={0.8} />
          </mesh>
          <mesh position={[0, 0.08, 0]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.14, 0.022, 12, 32]} />
            <meshStandardMaterial color="#8B5CF6" emissive="#A855F7" emissiveIntensity={2.2} />
          </mesh>
        </group>

        <group position={[0.66, 0.56, 0]} rotation={[0, 0, Math.PI / 2]}>
          <mesh>
            <cylinderGeometry args={[0.19, 0.19, 0.14, 28]} />
            <meshPhysicalMaterial color="#1E1B4B" metalness={0.5} roughness={0.2} clearcoat={0.8} />
          </mesh>
          <mesh position={[0, -0.08, 0]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.14, 0.022, 12, 32]} />
            <meshStandardMaterial color="#38BDF8" emissive="#38BDF8" emissiveIntensity={2.2} />
          </mesh>
        </group>

        {/* Headband Arc */}
        <mesh position={[0, 0.58, 0]} rotation={[0, 0, 0]}>
          <torusGeometry args={[0.67, 0.032, 14, 48, Math.PI]} />
          <meshStandardMaterial color="#6D28D9" metalness={0.45} roughness={0.25} />
        </mesh>

        {/* Sleek Neck Collar */}
        <mesh position={[0, 0.04, 0]}>
          <cylinderGeometry args={[0.19, 0.24, 0.14, 24]} />
          <meshStandardMaterial color="#1E293B" metalness={0.6} roughness={0.25} />
        </mesh>

        {/* Rounded Glossy Torso */}
        <mesh position={[0, -0.34, 0]} scale={[1.05, 1.12, 0.88]}>
          <sphereGeometry args={[0.42, 32, 32]} />
          <meshPhysicalMaterial
            color="#F1F5F9"
            metalness={0.24}
            roughness={0.16}
            clearcoat={1}
            clearcoatRoughness={0.12}
          />
        </mesh>

        {/* Chest Core Housing & Glowing Energy Ring */}
        <mesh position={[0, -0.28, 0.34]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.16, 0.18, 0.07, 24]} />
          <meshStandardMaterial color="#0F172A" metalness={0.6} roughness={0.2} />
        </mesh>
        <mesh position={[0, -0.28, 0.38]}>
          <torusGeometry args={[0.12, 0.02, 12, 32]} />
          <meshStandardMaterial color={secondaryGlow} emissive={secondaryGlow} emissiveIntensity={2.4} />
        </mesh>
        <mesh position={[0, -0.28, 0.38]}>
          <sphereGeometry args={[0.065, 18, 18]} />
          <meshStandardMaterial color="#C4B5FD" emissive="#8B5CF6" emissiveIntensity={2.6} />
        </mesh>

        {/* Left Rounded Arm */}
        <group position={[-0.5, -0.28, 0.02]} rotation={[0, 0, 0.32]}>
          <mesh>
            <capsuleGeometry args={[0.095, 0.26, 12, 20]} />
            <meshPhysicalMaterial color="#E2E8F0" metalness={0.25} roughness={0.18} clearcoat={0.9} />
          </mesh>
          <mesh position={[0, -0.18, 0]}>
            <sphereGeometry args={[0.1, 18, 18]} />
            <meshStandardMaterial color="#8B5CF6" emissive="#7C3AED" emissiveIntensity={1.1} />
          </mesh>
        </group>

        {/* Right Waving Arm */}
        <group ref={rightArmRef} position={[0.5, -0.22, 0.06]} rotation={[0, 0, 0.65]}>
          <mesh position={[0.08, 0.1, 0]}>
            <capsuleGeometry args={[0.095, 0.26, 12, 20]} />
            <meshPhysicalMaterial color="#E2E8F0" metalness={0.25} roughness={0.18} clearcoat={0.9} />
          </mesh>
          <mesh position={[0.13, 0.28, 0]}>
            <sphereGeometry args={[0.105, 18, 18]} />
            <meshStandardMaterial color="#38BDF8" emissive="#38BDF8" emissiveIntensity={1.4} />
          </mesh>
        </group>

        {/* Hover Thruster Ring */}
        <mesh position={[0, -0.78, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.22, 0.03, 12, 32]} />
          <meshStandardMaterial color="#38BDF8" emissive="#38BDF8" emissiveIntensity={2.2} />
        </mesh>
      </group>

      {/* Dual Animated Orbital Rings */}
      <mesh ref={outerRingRef} position={[0, -0.72, 0]} rotation={[Math.PI / 2.25, 0.2, 0]}>
        <torusGeometry args={[0.92, 0.018, 12, 64]} />
        <meshStandardMaterial color="#8B5CF6" emissive="#8B5CF6" emissiveIntensity={1.6} />
      </mesh>
      <mesh ref={innerRingRef} position={[0, -0.66, 0]} rotation={[Math.PI / 2.4, -0.22, 0]}>
        <torusGeometry args={[0.7, 0.014, 12, 56]} />
        <meshStandardMaterial color="#38BDF8" emissive="#38BDF8" emissiveIntensity={1.7} />
      </mesh>

      {/* Soft Under-Glow Shadow Disc */}
      <mesh position={[0, -1.04, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[0.72, 32]} />
        <meshBasicMaterial color="#4C1D95" transparent opacity={0.28} />
      </mesh>
    </group>
  );
};

const FallbackRobotSVG: React.FC<{ active: boolean; animate: boolean }> = ({ active, animate }) => (
  <div className={`relative flex items-center justify-center w-full h-full ${animate ? "animate-float-slow" : ""}`}>
    <div className="absolute inset-3 rounded-full bg-gradient-to-tr from-violet-600/35 to-sky-400/25 blur-xl" />
    <svg viewBox="0 0 160 160" className="relative h-full w-full drop-shadow-[0_0_22px_rgba(139,92,246,0.45)]">
      <defs>
        <radialGradient id="whiteShell" cx="35%" cy="30%" r="70%">
          <stop offset="0%" stopColor="#FFFFFF" />
          <stop offset="65%" stopColor="#E2E8F0" />
          <stop offset="100%" stopColor="#94A3B8" />
        </radialGradient>
        <linearGradient id="orbitGrad" x1="15" y1="115" x2="145" y2="128" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#8B5CF6" />
          <stop offset="100%" stopColor="#38BDF8" />
        </linearGradient>
      </defs>
      <ellipse cx="80" cy="130" rx="54" ry="12" fill="none" stroke="url(#orbitGrad)" strokeWidth="2.5" opacity="0.9" />
      <ellipse cx="80" cy="130" rx="38" ry="8" fill="none" stroke="#38BDF8" strokeWidth="1.5" opacity="0.65" />
      <circle cx="30" cy="56" r="11" fill="#4C1D95" stroke="#8B5CF6" strokeWidth="2.5" />
      <circle cx="130" cy="56" r="11" fill="#0F172A" stroke="#38BDF8" strokeWidth="2.5" />
      <rect x="36" y="22" width="88" height="68" rx="32" fill="url(#whiteShell)" />
      <rect x="46" y="34" width="68" height="44" rx="20" fill="#050814" stroke="#8B5CF6" strokeWidth="1.4" />
      <rect x="57" y="47" width="11" height="14" rx="5.5" fill={active ? "#38BDF8" : "#A78BFA"} />
      <rect x="92" y="47" width="11" height="14" rx="5.5" fill={active ? "#38BDF8" : "#A78BFA"} />
      <path d="M68 67 Q80 74 92 67" stroke="#38BDF8" strokeWidth="2.5" fill="none" strokeLinecap="round" />
      <ellipse cx="80" cy="108" rx="28" ry="24" fill="url(#whiteShell)" />
      <circle cx="80" cy="106" r="11" fill="#0F172A" stroke="#8B5CF6" strokeWidth="2" />
      <circle cx="80" cy="106" r="5" fill="#38BDF8" />
    </svg>
  </div>
);

export const RobotMascot3D: React.FC<MascotProps> = ({ size = "sm", active = false }) => {
  const prefersReduced = useReducedMotion();
  const { reducedMotionOverride } = useAgentOS();
  const animate = !(prefersReduced || reducedMotionOverride);
  const [webglReady, setWebglReady] = useState(false);

  useEffect(() => {
    setWebglReady(canCreateWebGLContext());
  }, []);

  const dimensions = size === "lg" ? "h-60 w-60 sm:h-72 sm:w-72" : "h-32 w-32 sm:h-36 sm:w-36";

  return (
    <div className={`relative ${dimensions} select-none`} aria-label="AgentOS Futuristic 3D AI Mascot">
      <div className="pointer-events-none absolute inset-3 rounded-full bg-gradient-to-tr from-violet-600/35 via-indigo-500/20 to-sky-400/30 blur-2xl" />
      {webglReady ? (
        <WebGLErrorBoundary fallback={<FallbackRobotSVG active={active} animate={animate} />}>
          <Suspense fallback={<FallbackRobotSVG active={active} animate={animate} />}>
            <Canvas camera={{ position: [0, 0.15, 3.55], fov: 38 }} dpr={[1, 2]}>
              <ambientLight intensity={0.75} />
              <directionalLight position={[3.5, 5, 4]} intensity={2.1} color="#FFFFFF" />
              <pointLight position={[-3.5, 1.5, 3]} intensity={1.8} color="#8B5CF6" />
              <pointLight position={[3, -1.5, 2.5]} intensity={1.6} color="#38BDF8" />
              <RoundedFuturisticRobot animate={animate} active={active} />
            </Canvas>
          </Suspense>
        </WebGLErrorBoundary>
      ) : (
        <FallbackRobotSVG active={active} animate={animate} />
      )}
    </div>
  );
};
