import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { MotionConfig } from "framer-motion";
import { AgentOSProvider } from "./context/AgentOSContext";

const LandingPage = lazy(() =>
  import("./pages/LandingPage").then((m) => ({ default: m.LandingPage }))
);
const MissionControlPage = lazy(() =>
  import("./pages/MissionControlPage").then((m) => ({ default: m.MissionControlPage }))
);
const NewTaskPage = lazy(() =>
  import("./pages/NewTaskPage").then((m) => ({ default: m.NewTaskPage }))
);
const AgentsPage = lazy(() =>
  import("./pages/AgentsPage").then((m) => ({ default: m.AgentsPage }))
);
const LiveWorkflowPage = lazy(() =>
  import("./pages/LiveWorkflowPage").then((m) => ({ default: m.LiveWorkflowPage }))
);
const HistoryPage = lazy(() =>
  import("./pages/HistoryPage").then((m) => ({ default: m.HistoryPage }))
);
const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage }))
);
const KnowledgeBasePage = lazy(() =>
  import("./pages/KnowledgeBasePage").then((m) => ({ default: m.KnowledgeBasePage }))
);
const ReportsPage = lazy(() =>
  import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const ApprovalsCenterPage = lazy(() =>
  import("./pages/ApprovalsCenterPage").then((m) => ({ default: m.ApprovalsCenterPage }))
);

function RouteLoadingFallback() {
  return (
    <div className="min-h-screen bg-[#080B16] flex items-center justify-center text-slate-400 text-sm">
      <div className="flex items-center gap-3 px-4 py-2.5 rounded-xl border border-white/10 bg-[#111827]/70 backdrop-blur">
        <span className="h-2.5 w-2.5 rounded-full bg-violet-500 animate-pulse" />
        <span>Loading AgentOS workspace...</span>
      </div>
    </div>
  );
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <AgentOSProvider>
        <BrowserRouter>
          <Suspense fallback={<RouteLoadingFallback />}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/dashboard" element={<MissionControlPage />} />
              <Route path="/new-task" element={<NewTaskPage />} />
              <Route path="/agents" element={<AgentsPage />} />
              <Route path="/workflow" element={<LiveWorkflowPage />} />
              <Route path="/approvals" element={<ApprovalsCenterPage />} />
              <Route path="/history" element={<HistoryPage />} />
              <Route path="/analytics" element={<AnalyticsPage />} />
              <Route path="/knowledge" element={<KnowledgeBasePage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AgentOSProvider>
    </MotionConfig>
  );
}

export default App;
