import { useEffect } from "react";
import CoreView from "./CoreView";
import Composer from "./Composer";
import Sidebar from "./Sidebar";
import ProjectsView from "./projects";
import ProposalsView from "./ProposalsView";
import SettingsView from "./SettingsView";
import SkillsView from "./SkillsView";
import { KiboProvider, useKibo, type View } from "./store";
import TeamView from "./TeamView";
import TopBar from "./TopBar";
import UpdateBanner from "./UpdateBanner";
import "./layout.css";

const VIEWS: Partial<Record<View, () => React.JSX.Element>> = { projects: ProjectsView, team: TeamView, skills: SkillsView, proposals: ProposalsView, settings: SettingsView };

function Main() {
  const View = VIEWS[useKibo().state.view];
  return View ? <View /> : <Composer><CoreView /></Composer>;
}

function Restarted() {
  return useKibo().state.authLost ? <div className="banner" role="alert">Kibo se ha reiniciado. Vuelve a abrirlo.</div> : null;
}

export default function App() {
  // Cancel the browser default on every view, so a stray drop never navigates away from the app.
  useEffect(() => {
    const stopNav = (e: Event) => e.preventDefault();
    window.addEventListener("dragover", stopNav);
    window.addEventListener("drop", stopNav);
    return () => { window.removeEventListener("dragover", stopNav); window.removeEventListener("drop", stopNav); };
  }, []);
  return (
    <KiboProvider>
      <div className="app">
        <Sidebar />
        <div className="main">
          <Restarted />
          <UpdateBanner />
          <TopBar />
          <Main />
        </div>
      </div>
    </KiboProvider>
  );
}
