import React, { useState } from "react";
import { motion } from "framer-motion";
import { AuthGateCard } from "../auth/AuthGateCard";
import { NeuralBackground } from "../common/NeuralBackground";
import { ApprovalModal } from "../governance/ApprovalModal";
import { Sidebar } from "./Sidebar";
import { TopHeader } from "./TopHeader";
import { useAgentOS } from "../../context/AgentOSContext";

interface AppShellProps {
  breadcrumb: string;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({ breadcrumb, children }) => {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const {
    authUser,
    authLoading,
    canOperate,
    reducedMotionOverride,
    activeApprovalModal,
    setActiveApprovalModal,
    submitApprovalDecision,
  } = useAgentOS();

  if (authLoading) {
    return (
      <div className="min-h-screen bg-[#080B16] text-slate-300 flex items-center justify-center p-4">
        <div className="flex items-center gap-3 rounded-xl border border-white/10 bg-[#111827]/80 px-5 py-3 text-sm">
          <span className="h-2.5 w-2.5 rounded-full bg-violet-500 animate-pulse" />
          <span>Verifying workspace session...</span>
        </div>
      </div>
    );
  }

  if (!authUser) {
    return <AuthGateCard />;
  }

  return (
    <div className={`relative min-h-screen bg-[#080B16] text-[#F8FAFC] flex ${reducedMotionOverride ? "reduced-motion" : ""}`}>
      <NeuralBackground />

      <Sidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <TopHeader breadcrumb={breadcrumb} onOpenMobileMenu={() => setMobileOpen(true)} />

        <motion.main
          key={breadcrumb}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25, ease: "easeOut" }}
          className="flex-1 px-4 sm:px-6 py-5 max-w-[1600px] w-full mx-auto"
        >
          {children}
        </motion.main>
      </div>

      {canOperate && (
        <ApprovalModal
          approval={activeApprovalModal}
          onClose={() => setActiveApprovalModal(null)}
          onDecide={submitApprovalDecision}
        />
      )}
    </div>
  );
};
