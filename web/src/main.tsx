import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Router } from "wouter";
import App from "./App.tsx";
import "./index.css";
import { startAnalytics } from "./lib/analytics";
import { BASE } from "./lib/api";

void startAnalytics();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Router base={BASE}>
      <App />
    </Router>
  </StrictMode>,
);
