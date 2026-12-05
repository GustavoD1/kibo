import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { applyTheme, getAppearance } from "./theme";
import "./theme.css";

applyTheme(getAppearance());
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
