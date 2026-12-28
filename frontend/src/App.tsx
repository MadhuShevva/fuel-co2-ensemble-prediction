import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { Layout } from "./components/Layout";
import { useAuth } from "./auth/AuthProvider";
import { Loading } from "./components/ui";
import { Landing } from "./pages/Landing";
import { SignIn } from "./pages/SignIn";
import { Vehicles } from "./pages/Vehicles";
import { VehicleDetail } from "./pages/VehicleDetail";
import { Upload } from "./pages/Upload";
import { ReportPage } from "./pages/ReportPage";
import { Compare } from "./pages/Compare";
import { Account } from "./pages/Account";

function Protected({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <main id="main"><Loading what="your session" /></main>;
  if (!user) return <Navigate to="/sign-in" replace state={{ from: loc.pathname }} />;
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Landing />} />
        <Route path="sample" element={<ReportPage sample />} />
        <Route path="sign-in" element={<SignIn />} />
        <Route path="vehicles" element={<Protected><Vehicles /></Protected>} />
        <Route path="vehicles/:vid" element={<Protected><VehicleDetail /></Protected>} />
        <Route path="vehicles/:vid/upload" element={<Protected><Upload /></Protected>} />
        <Route path="vehicles/:vid/compare" element={<Protected><Compare /></Protected>} />
        <Route path="account" element={<Protected><Account /></Protected>} />
        <Route path="reports/:rid" element={<Protected><ReportPage /></Protected>} />
        <Route path="*" element={<main id="main"><h1>Page not found</h1><p>That address does not exist.</p></main>} />
      </Route>
    </Routes>
  );
}
