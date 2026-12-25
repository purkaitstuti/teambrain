import AgentLogo from "./AgentLogo";
import { useMemo, useState } from "react";
import { getPlatformAccent } from "./ProjectConnectionGraph";

export default function MemoryKnowledgeGraph({ memories = [], onSelectMemory }) {
  const [hoveredKey, setHoveredKey] = useState(null);

  const clusters = useMemo(() => {
    const map = new Map();
    memories.slice(0, 28).forEach((m) => {
      const cat = String(m.metadata?.category || m.kind || "general")
        .replace(/_/g, " ")
        .trim()
        .toLowerCase();
      const label = cat.charAt(0).toUpperCase() + cat.slice(1);
      if (!map.has(label)) map.set(label, []);
      if (map.get(label).length < 4) map.get(label).push(m);
    });
    return Array.from(map.entries()).slice(0, 6);
  }, [memories]);

  if (clusters.length === 0) return null;

  const hoveredMem = (() => {
    if (!hoveredKey) return null;
    for (const [, list] of clusters) {
      const found = list.find((m) => String(m.db_id ?? m.id) === hoveredKey);
      if (found) return found;
    }
    return null;
  })();

  return (
    <section className="tb-kg-panel">
      <div className="tb-panel-head">
        <div>
          <span className="tb-micro-label">KNOWLEDGE GRAPH</span>
          <h3>Connected Shared Memory</h3>
        </div>
        <span className="tb-pill-subtle">{memories.length} indexed</span>
      </div>

      <div className="tb-kg-grid">
        <div className="tb-kg-core">
          <div className="tb-kg-core-orb">
            <span>CORE</span>
          </div>
          <strong>Collective Memory</strong>
          <span className="muted-xs">{clusters.length} topic branch{clusters.length === 1 ? "" : "es"}</span>
        </div>

        <div className="tb-kg-branches">
          {clusters.map(([label, items]) => (
            <div key={label} className="tb-kg-branch">
              <div className="tb-kg-branch-head">
                <span className="tb-kg-branch-dot" />
                <strong>{label}</strong>
                <span className="muted-xs">{items.length}</span>
              </div>
              <div className="tb-kg-nodes">
                {items.map((m) => {
                  const id = String(m.db_id ?? m.id);
                  const accent = m.agent_platform ? getPlatformAccent(m.agent_platform) : "#F3ADC9";
                  const title = m.title || m.name || "Untitled Memory";
                  return (
                    <button
                      key={id}
                      type="button"
                      className={`tb-kg-node ${hoveredKey === id ? "hovered" : ""}`}
                      style={{ "--node-accent": accent }}
                      onMouseEnter={() => setHoveredKey(id)}
                      onMouseLeave={() => setHoveredKey(null)}
                      onClick={() => onSelectMemory && onSelectMemory(m)}
                    >
                      <span className="tb-kg-node-dot" style={{ background: accent }} />
                      <span className="tb-kg-node-title">
                        {title.length > 34 ? `${title.slice(0, 33)}…` : title}
                      </span>
                      <span className="tb-kg-node-src">
                        {m.agent_platform && <AgentLogo platform={m.agent_platform} size={13} />}{m.agent_platform || (m.human_name ? "human" : "memory")}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="tb-proj-graph-inspector" style={{ marginTop: "14px" }}>
        {hoveredMem ? (
          <>
            <strong>{hoveredMem.title || "Untitled Memory"}</strong>
            <span>· Source: {(hoveredMem.agent_id || hoveredMem.agent_platform) && <AgentLogo agentId={hoveredMem.agent_id} platform={hoveredMem.agent_platform} />}{hoveredMem.source_attribution || hoveredMem.agent_name || hoveredMem.human_name || "TeamBrain"}</span>
            <span>· Sync: {hoveredMem.sync_status || "stored"}</span>
            <span className="muted-xs">(Click to open details &amp; history)</span>
          </>
        ) : (
          <span className="muted-xs">Hover a memory node to see its source agent and click to open its version history.</span>
        )}
      </div>
    </section>
  );
}
