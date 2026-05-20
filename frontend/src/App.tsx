import { Route, Routes } from "react-router-dom";
import DashboardPage from "./routes/DashboardPage";
import ReportsPage from "./routes/ReportsPage";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<DashboardPage />} />
      <Route path="/reports" element={<ReportsPage />} />
    </Routes>
  );
}
