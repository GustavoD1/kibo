import CoreView from "./CoreView";
import Composer from "./Composer";
import Sidebar from "./Sidebar";
import PlansView from "./PlansView";
import ProposalsView from "./ProposalsView";
import SettingsView from "./SettingsView";
import SkillsView from "./SkillsView";
import { KiboProvider, useKibo, type View } from "./store";
import TopBar from "./TopBar";
import "./layout.css";

const VIEWS: Partial<Record<View, () => React.JSX.Element>> = { skills: SkillsView, plans: PlansView, proposals: ProposalsView, settings: SettingsView };

function Main() {
  const View = VIEWS[useKibo().state.view];
  return View ? <View /> : <Composer><CoreView /></Composer>;
}

export default function App() {
  return (
    <KiboProvider>
      <div className="app">
        <Sidebar />
        <div className="main">
          <TopBar />
          <Main />
        </div>
      </div>
    </KiboProvider>
  );
}
