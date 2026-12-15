import { Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ComparePage } from "./pages/ComparePage";
import { DashboardPage } from "./pages/DashboardPage";
import { ExperimentDetailPage } from "./pages/ExperimentDetailPage";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { LiveMonitoringPage } from "./pages/LiveMonitoringPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RndbExplorerPage } from "./pages/RndbExplorerPage";

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="live" element={<LiveMonitoringPage />} />
        <Route path="live/:experimentId" element={<LiveMonitoringPage />} />
        <Route path="experiments" element={<ExperimentsPage />} />
        <Route path="experiments/:experimentId" element={<ExperimentDetailPage />} />
        <Route path="compare" element={<ComparePage />} />
        <Route path="rndb" element={<RndbExplorerPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
