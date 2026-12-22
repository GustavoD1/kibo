import { useEffect, useState } from "react";
import CoreView from "./CoreView";
import Composer from "./Composer";
import Find from "./Find";
import NoteView from "./NoteView";
import Sidebar from "./Sidebar";
import ProjectsView from "./projects";
import ProposalsView from "./ProposalsView";
import SettingsView from "./SettingsView";
import SkillsView from "./SkillsView";
import { KiboProvider, useKibo, type View } from "./store";
import TeamView from "./TeamView";
import Thread from "./Thread";
import TopBar from "./TopBar";
import UpdateBanner from "./UpdateBanner";
import "./layout.css";

const VIEWS: Partial<Record<View, () => React.JSX.Element>> = { projects: ProjectsView, team: TeamView, skills: SkillsView, proposals: ProposalsView, settings: SettingsView, note: NoteView };

function Main() {
  const View = VIEWS[useKibo().state.view];
  return View ? <View /> : <CoreView><Composer><TopBar /><Thread /></Composer></CoreView>;
}

function Restarted() {
  return useKibo().state.authLost ? <div className="banner" role="alert">Kibo se ha reiniciado. Vuelve a abrirlo.</div> : null;
}

export default function App() {
  const [find, setFind] = useState(false);
  useEffect(() => { // ⌘K from anywhere
    const key = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && !e.repeat && e.key.toLowerCase() === "k") { e.preventDefault(); if (!document.querySelector(".dlg")) setFind((f) => !f); } };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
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
        <Sidebar onFind={() => setFind(true)} />
        <div className="main">
          <Restarted />
          <UpdateBanner />
          <Main />
        </div>
        {find && <Find onClose={() => setFind(false)} />}
      </div>
    </KiboProvider>
  );
}
