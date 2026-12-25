import AgentLogo from "./AgentLogo";
import { useMemo, useState } from "react";

const PLATFORM_ACCENTS = {
  chatgpt: "#35D49A",
  claude: "#F5B642",
  gemini: "#6E8BFF",
  antigravity: "#8B75FF",
  cursor: "#42D9F5",
  deepseek: "#94A3B8",
  custom: "#A78BFA",
};

export function getPlatformAccent(platform) {
  const key = String(platform || "custom").toLowerCase();
  return PLATFORM_ACCENTS[key] || "#8B75FF";
}

export default function ProjectConnectionGraph({
  workspace,
  agents = [],
  onSelectAgent = null,
}) {
  const [hoveredId, setHoveredId] = useState(null);

  const layout = useMemo(() => {
    const cx = 340;
    const cy = 175;
    const count = agents.length;
    if (count === 0) return { cx, cy, nodes: [] };
    const rx = count <= 2 ? 190 : 225;
    const ry = count <= 2 ? 60 : 112;
    const nodes = agents.map((agent, idx) => {
      const startAngle = count === 1 ? 0 : count === 2 ? Math.PI : -Math.PI / 2;
      const angle = startAngle + (2 * Math.PI * idx) / Math.max(count, 1);
      const x = cx + rx * Math.cos(angle);
      const y = cy + ry * Math.sin(angle);
      const accent = getPlatformAccent(agent.platform);
      const mx = (cx + x) / 2;
      const my = (cy + y) / 2 - (y < cy ? 14 : -14);
      const d = `M ${x.toFixed(1)} ${y.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)}, ${cx} ${cy}`;
      return { agent, x, y, accent, d, dur: `${(2.8 + (idx % 3) * 0.6).toFixed(1)}s`, delay: `${(idx * 0.25).toFixed(2)}s` };
    });
    return { cx, cy, nodes };
  }, [agents]);

  const hoveredNode = layout.nodes.find((n) => n.agent.agent_id === hoveredId) || null;

  if (!workspace || agents.length === 0) return null;

  return (
    <div className="tb-proj-graph-wrap">
      <div className="tb-proj-graph-head">
        <div>
          <span className="tb-micro-label">LIVE TOPOLOGY</span>
          <h4>{workspace.name} — Connected Intelligence</h4>
        </div>
        <span className="tb-pill-subtle">
          <span className="status-dot-live" /> {agents.length} agent{agents.length === 1 ? "" : "s"} linked
        </span>
      </div>

      <svg
        viewBox="0 0 680 350"
        className="tb-proj-graph-svg"
        role="img"
        aria-label={`Interactive connection map for ${workspace.name}`}
      >
        <defs>
          <radialGradient id={`pg-glow-${workspace.id}`} cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#8B75FF" stopOpacity="0.34" />
            <stop offset="60%" stopColor="#42D9F5" stopOpacity="0.1" />
            <stop offset="100%" stopColor="#080B14" stopOpacity="0" />
          </radialGradient>
        </defs>

        <circle cx={layout.cx} cy={layout.cy} r="130" fill={`url(#pg-glow-${workspace.id})`} />
        <circle cx={layout.cx} cy={layout.cy} r="118" fill="none" stroke="#222E47" strokeDasharray="4 7" strokeWidth="1" />

        {layout.nodes.map(({ agent, d, accent, dur, delay }) => {
          const active = hoveredId === null || hoveredId === agent.agent_id;
          const isError = agent.integration_level === "sync_error";
          const strokeColor = isError ? "#F87171" : accent;
          return (
            <g key={`edge-${agent.agent_id}`} style={{ opacity: active ? 1 : 0.22, transition: "opacity 0.2s ease" }}>
              <path d={d} fill="none" stroke={strokeColor} strokeOpacity={hoveredId === agent.agent_id ? "0.78" : "0.28"} strokeWidth={hoveredId === agent.agent_id ? "2.2" : "1.5"} />
              <path d={d} fill="none" stroke={strokeColor} strokeOpacity="0.65" strokeWidth="1.2" strokeDasharray="5 12" className="network-flow-dash" />
              <circle r="2.8" fill={strokeColor} className="network-particle">
                <animateMotion dur={dur} repeatCount="indefinite" begin={delay} path={d} />
              </circle>
              <circle r="2.2" fill="#42D9F5" className="network-particle" opacity="0.85">
                <animateMotion dur={dur} repeatCount="indefinite" begin={delay} path={d} keyPoints="1;0" keyTimes="0;1" calcMode="linear" />
              </circle>
            </g>
          );
        })}

        {/* Central Project Node */}
        <g transform={`translate(${layout.cx}, ${layout.cy})`}>
          <circle r="52" fill="#0D1320" stroke="#8B75FF" strokeOpacity="0.65" strokeWidth="1.8" />
          <circle r="43" fill="#141C2D" stroke="#253252" strokeWidth="1" />
          <text y="-4" textAnchor="middle" fill="#F5F6FA" fontSize="11.5" fontWeight="700">
            {workspace.name.length > 14 ? `${workspace.name.slice(0, 13)}…` : workspace.name}
          </text>
          <text y="12" textAnchor="middle" fill="#42D9F5" fontSize="8.5" fontWeight="600" letterSpacing="0.7">
            PROJECT CORE
          </text>
        </g>

        {/* Agent Nodes */}
        {layout.nodes.map(({ agent, x, y, accent }) => {
          const isHovered = hoveredId === agent.agent_id;
          const isError = agent.integration_level === "sync_error";
          const color = isError ? "#F87171" : accent;
          return (
            <g
              key={agent.agent_id}
              transform={`translate(${x}, ${y})`}
              style={{ cursor: onSelectAgent ? "pointer" : "default" }}
              onMouseEnter={() => setHoveredId(agent.agent_id)}
              onMouseLeave={() => setHoveredId(null)}
              onClick={() => onSelectAgent && onSelectAgent(agent)}
            >
              <rect
                x="-68"
                y="-26"
                width="136"
                height="52"
                rx="13"
                fill={isHovered ? "#1E2942" : "#141C2D"}
                stroke={color}
                strokeOpacity={isHovered ? "0.95" : "0.5"}
                strokeWidth={isHovered ? "1.8" : "1.2"}
              />
              <AgentLogo platform={agent.platform} x={-62} y={-15} size={16} />
              <text x="-42" y="-3" fill="#F5F6FA" fontSize="11" fontWeight="600">
                {agent.name.length > 14 ? `${agent.name.slice(0, 13)}…` : agent.name}
              </text>
              <text x="0" y="13" textAnchor="middle" fill="#929DB3" fontSize="8.8">
                {(agent.platform_info?.label || agent.platform)} · {agent.integration_label || "Launch only"}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="tb-proj-graph-inspector">
        {hoveredNode ? (
          <>
            <strong style={{ color: hoveredNode.accent }}><AgentLogo platform={hoveredNode.agent.platform} />{hoveredNode.agent.name}</strong>
            <span>{hoveredNode.agent.platform_info?.label || hoveredNode.agent.platform}</span>
            <span>· {hoveredNode.agent.integration_label}</span>
            <span>· Contributed: <strong>{hoveredNode.agent.memories_contributed ?? 0}</strong></span>
            <span>· Retrieved: <strong>{hoveredNode.agent.memories_retrieved ?? 0}</strong></span>
            <span className="muted-xs">(Click to open handoff)</span>
          </>
        ) : (
          <span className="muted-xs">Hover or click any AI node to inspect its connection and open project context.</span>
        )}
      </div>
    </div>
  );
}
