import { useState } from "react";
import {
  Brain, Database, GitBranch, History,
  Search, Plus, Activity, Bot
} from "lucide-react";

const initialMemories = [
  {
    title: "TeamBrain Architecture",
    category: "Decision",
    description: "Geniffy will serve as the central shared memory layer.",
    status: "Saved"
  },
  {
    title: "Cross-agent collaboration",
    category: "Project",
    description: "Multiple coding agents should retrieve common project context.",
    status: "Active"
  },
  {
    title: "Failed Fix Prevention",
    category: "Debugging",
    description: "Agents should check previous failed approaches before debugging.",
    status: "Important"
  }
];

function App() {
  const [memories, setMemories] = useState(initialMemories);
  const [search, setSearch] = useState("");

  function addMemory() {
    const title = window.prompt("Enter memory title:");
    if (!title) return;

    const description = window.prompt("Describe this memory:");
    if (!description) return;

    setMemories([
      { title, description, category: "General", status: "Local" },
      ...memories
    ]);
  }

  const filtered = memories.filter((memory) =>
    `${memory.title} ${memory.description} ${memory.category}`
      .toLowerCase()
      .includes(search.toLowerCase())
  );

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <Brain size={30} />
          <span>TeamBrain</span>
        </div>

        <p className="label">WORKSPACE</p>
        <div className="nav active"><Activity /> Overview</div>
        <div className="nav"><Database /> Shared Memory</div>
        <div className="nav"><History /> Failed Fixes</div>
        <div className="nav"><GitBranch /> Agent Activity</div>

        <div className="sidebar-bottom">
          <div className="connection">
            <span className="dot"></span>
            Memory integration pending
          </div>
          <p>TeamBrain v1.0</p>
        </div>
      </aside>

      <main className="main">
        <header>
          <div>
            <p className="muted">WORKSPACE / OVERVIEW</p>
            <h1>Project Intelligence</h1>
            <p className="subtitle">
              One project. Multiple agents. One collective memory.
            </p>
          </div>
          <button className="primary" onClick={addMemory}>
            <Plus size={18} /> Add Memory
          </button>
        </header>

        <section className="hero">
          <div>
            <span className="badge">AI COLLABORATION PLATFORM</span>
            <h2>Never lose your<br />project context again.</h2>
            <p>
              Give every developer and coding agent access
              to shared project knowledge.
            </p>
          </div>
          <Brain size={100} className="hero-icon" />
        </section>

        <section className="stats">
          <div className="stat">
            <Database />
            <p>Project Memories</p>
            <h2>{memories.length}</h2>
          </div>
          <div className="stat">
            <Bot />
            <p>Connected Agents</p>
            <h2>0</h2>
          </div>
          <div className="stat">
            <History />
            <p>Failed Fixes</p>
            <h2>0</h2>
          </div>
          <div className="stat">
            <Activity />
            <p>Memory Status</p>
            <h2>Demo</h2>
          </div>
        </section>

        <section className="memory-section">
          <div className="section-heading">
            <div>
              <h2>Shared Project Memory</h2>
              <p>Knowledge available to your coding agents.</p>
            </div>
            <div className="search">
              <Search size={17} />
              <input
                placeholder="Search memories..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          </div>

          <div className="memory-list">
            {filtered.map((memory, index) => (
              <article className="memory-card" key={index}>
                <div className="memory-icon"><Brain /></div>
                <div className="memory-content">
                  <h3>{memory.title}</h3>
                  <p>{memory.description}</p>
                  <span>{memory.category}</span>
                </div>
                <strong>{memory.status}</strong>
              </article>
            ))}
            {filtered.length === 0 && <p>No matching memories found.</p>}
          </div>
        </section>
      </main>
    </div>
  );
}

export default App;
