import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { Layout } from "./components/Layout";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { BatchScoringPage } from "./pages/BatchScoringPage";
import { DealInspectorPage } from "./pages/DealInspectorPage";
import { ExecutiveOverviewPage } from "./pages/ExecutiveOverviewPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<ExecutiveOverviewPage />} />
          <Route path="/deals" element={<DealInspectorPage />} />
          <Route path="/deals/:dealId" element={<DealInspectorPage />} />
          <Route path="/batch" element={<BatchScoringPage />} />
          <Route path="/logs" element={<AuditLogsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
