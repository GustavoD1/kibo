import Sidebar from "./Sidebar";
import { KiboProvider } from "./store";
import TopBar from "./TopBar";
import "./layout.css";

export default function App() {
  return (
    <KiboProvider>
      <div className="app">
        <Sidebar />
        <div className="main">
          <TopBar />
          <main className="thread" />
        </div>
      </div>
    </KiboProvider>
  );
}
