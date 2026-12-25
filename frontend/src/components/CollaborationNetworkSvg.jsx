import AgentLogo from "./AgentLogo";
import { useState } from "react";

const HERO_NODES = [
  { id: "u1", label: "User 1", detail: "Architect · works in ChatGPT", group: "user" },
  { id: "u2", label: "User 2", detail: "Backend Engineer · works in Claude", group: "user" },
  { id: "u3", label: "User 3", detail: "Frontend Engineer · works in Antigravity", group: "user" },
  { id: "u4", label: "User 4", detail: "Researcher · Gemini (Planned / API)", group: "user" },
  { id: "gpt", label: "ChatGPT", detail: "MCP Supported · OAuth 2.1 + PKCE", group: "model", color: "#35D49A" },
  { id: "claude", label: "Claude", detail: "MCP Supported · OAuth 2.1 & Stdio", group: "model", color: "#F5B642" },
  { id: "ag", label: "Antigravity", detail: "MCP Supported · Stdio / HTTP", group: "model", color: "#D95B96" },
  { id: "gem", label: "Gemini", detail: "Planned / Custom API integration", group: "model", color: "#60A5FA" },
  { id: "cur", label: "Cursor", detail: "MCP Supported · Stdio / HTTP", group: "model", color: "#F3ADC9" },
  { id: "ds", label: "DeepSeek", detail: "Planned / Custom API integration", group: "model", color: "#E2E8F0" },
  { id: "cust", label: "Custom Agents", detail: "Supported · REST API & Python SDK", group: "model", color: "#D95B96" },
  { id: "core", label: "TeamBrain Core", detail: "Central collective memory layer — RBAC, attribution, history & conflict detection", group: "core", color: "#F3ADC9" },
];

const HERO_PATHS = [
  { id: "u1-gpt", from: "u1", to: "gpt", d: "M 92 108 C 148 108, 162 118, 206 118", color: "#35D49A", dur: "3.4s", delay: "0s" },
  { id: "u2-claude", from: "u2", to: "claude", d: "M 92 216 C 148 216, 162 206, 206 206", color: "#F5B642", dur: "3.9s", delay: "0.4s" },
  { id: "u3-ag", from: "u3", to: "ag", d: "M 548 108 C 492 108, 478 118, 434 118", color: "#D95B96", dur: "3.6s", delay: "0.2s" },
  { id: "u4-gem", from: "u4", to: "gem", d: "M 548 216 C 492 216, 478 206, 434 206", color: "#60A5FA", dur: "4.1s", delay: "0.6s" },
  { id: "gpt-core", from: "gpt", to: "core", d: "M 244 134 C 276 156, 286 184, 320 202", color: "#35D49A", dur: "2.8s", delay: "0.1s", rev: true },
  { id: "claude-core", from: "claude", to: "core", d: "M 244 212 C 274 214, 290 218, 320 218", color: "#F5B642", dur: "3.1s", delay: "0.5s", rev: true },
  { id: "ag-core", from: "ag", to: "core", d: "M 396 134 C 364 156, 354 184, 320 202", color: "#D95B96", dur: "2.9s", delay: "0.3s", rev: true },
  { id: "gem-core", from: "gem", to: "core", d: "M 396 212 C 366 214, 350 218, 320 218", color: "#60A5FA", dur: "3.3s", delay: "0.7s", rev: true },
  { id: "cur-core", from: "cur", to: "core", d: "M 188 332 C 232 304, 274 274, 320 248", color: "#F3ADC9", dur: "3.8s", delay: "0.9s" },
  { id: "ds-core", from: "ds", to: "core", d: "M 320 356 L 320 264", color: "#E2E8F0", dur: "4.2s", delay: "1.1s" },
  { id: "cust-core", from: "cust", to: "core", d: "M 452 332 C 408 304, 366 274, 320 248", color: "#D95B96", dur: "3.7s", delay: "0.8s" },
];

export function LandingHeroNetwork() {
  const [hovered, setHovered] = useState(null);
  const hoveredInfo = HERO_NODES.find((n) => n.id === hovered) || null;

  const isEdgeHighlighted = (p) => {
    if (!hovered || hovered === "core") return true;
    return p.from === hovered || p.to === hovered;
  };

  return (
    <div
      className="hero-network-card"
      aria-label="Conceptual collaboration network showing users and AI models connected through TeamBrain"
    >
      <div className="hero-network-top">
        <span className="hero-network-pill">
          <span className="status-dot-live" /> Living Ecosystem Preview
        </span>
        <span className="mono muted-xs">CONCEPTUAL · BIDIRECTIONAL</span>
      </div>

      <svg
        viewBox="0 0 640 412"
        className="hero-network-svg"
        role="img"
        aria-label="Users connected to ChatGPT, Claude, Antigravity, Gemini, Cursor, DeepSeek, and Custom Agents around a central TeamBrain memory core"
      >
        <defs>
          <radialGradient id="coreGlow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#D95B96" stopOpacity="0.46" />
            <stop offset="52%" stopColor="#7B2857" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#270D20" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="coreRing" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#D95B96" />
            <stop offset="100%" stopColor="#F3ADC9" />
          </linearGradient>
        </defs>

        <circle cx="320" cy="218" r="172" fill="none" stroke="#5A2344" strokeDasharray="3 7" strokeWidth="1.2" />
        <circle cx="320" cy="218" r="120" fill="none" stroke="#7B2857" strokeWidth="1.1" />
        <circle cx="320" cy="218" r="102" fill="url(#coreGlow)" className="hero-core-pulse" />

        {HERO_PATHS.map((p) => {
          const lit = isEdgeHighlighted(p);
          return (
            <g key={p.id} style={{ opacity: lit ? 1 : 0.18, transition: "opacity 0.22s ease" }}>
              <path d={p.d} fill="none" stroke={p.color} strokeOpacity={hovered && lit ? "0.85" : "0.36"} strokeWidth={hovered && lit ? "2.1" : "1.6"} />
              <path
                d={p.d}
                fill="none"
                stroke={p.color}
                strokeOpacity="0.68"
                strokeWidth="1.25"
                strokeDasharray="6 14"
                className="network-flow-dash"
              />
              <circle r="3" fill={p.color} className="network-particle">
                <animateMotion dur={p.dur} repeatCount="indefinite" begin={p.delay} path={p.d} />
              </circle>
              {p.rev && (
                <circle r="2.4" fill="#F3ADC9" className="network-particle" opacity="0.92">
                  <animateMotion
                    dur={p.dur}
                    repeatCount="indefinite"
                    begin={p.delay}
                    path={p.d}
                    keyPoints="1;0"
                    keyTimes="0;1"
                    calcMode="linear"
                  />
                </circle>
              )}
            </g>
          );
        })}

        {[
          { id: "u1", x: 56, y: 108, label: "User 1", sub: "Architect", tone: "#35D49A", initials: "U1" },
          { id: "u2", x: 56, y: 216, label: "User 2", sub: "Backend", tone: "#F5B642", initials: "U2" },
          { id: "u3", x: 584, y: 108, label: "User 3", sub: "Frontend", tone: "#D95B96", initials: "U3" },
          { id: "u4", x: 584, y: 216, label: "User 4", sub: "Research", tone: "#F3ADC9", initials: "U4" },
        ].map((u) => (
          <g
            key={u.id}
            transform={`translate(${u.x}, ${u.y})`}
            style={{ cursor: "pointer" }}
            onMouseEnter={() => setHovered(u.id)}
            onMouseLeave={() => setHovered(null)}
          >
            <circle r={hovered === u.id ? "24" : "22"} fill="#3C1430" stroke={u.tone} strokeWidth={hovered === u.id ? "2" : "1.4"} strokeOpacity={hovered === u.id ? "1" : "0.78"} />
            <circle r="15" fill={u.tone} fillOpacity="0.16" />
            <text y="4" textAnchor="middle" fill="#FFFFFF" fontSize="11" fontWeight="600">{u.initials}</text>
            <text y="38" textAnchor="middle" fill="#FFFFFF" fontSize="10.5" fontWeight="600">{u.label}</text>
            <text y="50" textAnchor="middle" fill="#F3ADC9" fontSize="9">{u.sub}</text>
          </g>
        ))}

        {[
          { id: "gpt", x: 206, y: 118, w: 94, name: "ChatGPT", tag: "MCP · OAuth", color: "#35D49A" },
          { id: "claude", x: 206, y: 206, w: 94, name: "Claude", tag: "MCP · OAuth", color: "#F5B642" },
          { id: "ag", x: 434, y: 118, w: 104, name: "Antigravity", tag: "MCP · Stdio", color: "#D95B96" },
          { id: "gem", x: 434, y: 206, w: 94, name: "Gemini", tag: "Planned / API", color: "#60A5FA" },
        ].map((m) => (
          <g
            key={m.id}
            transform={`translate(${m.x}, ${m.y})`}
            style={{ cursor: "pointer" }}
            onMouseEnter={() => setHovered(m.id)}
            onMouseLeave={() => setHovered(null)}
          >
            <rect
              x={-m.w / 2}
              y="-24"
              width={m.w}
              height="48"
              rx="12"
              fill={hovered === m.id ? "#7B2857" : "#3E1532"}
              stroke={m.color}
              strokeOpacity={hovered === m.id ? "1" : "0.68"}
              strokeWidth={hovered === m.id ? "1.8" : "1.25"}
            />
            <AgentLogo platform={m.name} size={14} x={-m.w / 2 + 5} y={-14} />
            <text x="8" y="-3" textAnchor="middle" fill="#FFFFFF" fontSize="11.5" fontWeight="600">{m.name}</text>
            <text x="0" y="13" textAnchor="middle" fill="#F3ADC9" fontSize="9">{m.tag}</text>
          </g>
        ))}

        {[
          { id: "cur", x: 188, y: 342, name: "Cursor", sub: "MCP · Stdio", color: "#F3ADC9" },
          { id: "ds", x: 320, y: 364, name: "DeepSeek", sub: "Planned / API", color: "#E2E8F0" },
          { id: "cust", x: 452, y: 342, name: "Custom Agents", sub: "SDK · HTTP", color: "#D95B96" },
        ].map((m) => (
          <g
            key={m.id}
            transform={`translate(${m.x}, ${m.y})`}
            style={{ cursor: "pointer" }}
            onMouseEnter={() => setHovered(m.id)}
            onMouseLeave={() => setHovered(null)}
          >
            <rect
              x="-56"
              y="-22"
              width="112"
              height="44"
              rx="11"
              fill={hovered === m.id ? "#7B2857" : "#3E1532"}
              stroke={m.color}
              strokeOpacity={hovered === m.id ? "0.95" : "0.6"}
              strokeWidth={hovered === m.id ? "1.6" : "1.1"}
            />
            <AgentLogo platform={m.name} size={14} x={-52} y={-13} />
            <text x="8" y="-2" textAnchor="middle" fill="#FFFFFF" fontSize="11" fontWeight="600">{m.name}</text>
            <text y="12" textAnchor="middle" fill="#F3ADC9" fontSize="8.8">{m.sub}</text>
          </g>
        ))}

        <g
          transform="translate(320, 218)"
          style={{ cursor: "pointer" }}
          onMouseEnter={() => setHovered("core")}
          onMouseLeave={() => setHovered(null)}
        >
          <circle r="49" fill="#270D20" stroke="url(#coreRing)" strokeWidth="2.1" />
          <circle r="39" fill="#7B2857" stroke="#D95B96" strokeWidth="1" />
          <text y="-5" textAnchor="middle" fill="#FFFFFF" fontSize="12.5" fontWeight="700" letterSpacing="0.2">TeamBrain</text>
          <text y="11" textAnchor="middle" fill="#F3ADC9" fontSize="8.5" fontWeight="600" letterSpacing="0.8">SHARED MEMORY</text>
        </g>
      </svg>

      <div className="hero-network-inspector">
        {hoveredInfo ? (
          <>
            <strong style={{ color: hoveredInfo.color || "#FFFFFF" }}>{hoveredInfo.group === "model" && <AgentLogo platform={hoveredInfo.label} />}{hoveredInfo.label}</strong>
            <span>— {hoveredInfo.detail}</span>
          </>
        ) : (
          <span>Hover any user or AI node to illuminate knowledge paths.</span>
        )}
      </div>

      <div className="hero-network-legend">
        <span><AgentLogo platform="ChatGPT" size={15} />ChatGPT</span>
        <span><AgentLogo platform="Claude" size={15} />Claude</span>
        <span><AgentLogo platform="Antigravity" size={15} />Antigravity</span>
        <span><i style={{ background: "#F3ADC9" }} /> Retrieval Flow</span>
      </div>
    </div>
  );
}

export function MultiUserProjectDiagram() {
  const lanes = [
    { user: "User A", role: "System Design", ai: "ChatGPT", status: "MCP Supported", color: "#35D49A" },
    { user: "User B", role: "API & Auth", ai: "Claude", status: "MCP Supported", color: "#F5B642" },
    { user: "User C", role: "Implementation", ai: "Antigravity", status: "MCP Supported", color: "#D95B96" },
    { user: "User D", role: "Research", ai: "Gemini", status: "Planned / API", color: "#F3ADC9" },
  ];

  return (
    <div className="multi-user-diagram">
      <div className="multi-user-lanes">
        {lanes.map((lane) => (
          <div key={lane.user} className="multi-user-lane">
            <div className="lane-node lane-user">
              <span className="lane-avatar" style={{ borderColor: lane.color, color: lane.color }}>
                {lane.user.split(" ")[1]}
              </span>
              <div>
                <strong>{lane.user}</strong>
                <span>{lane.role}</span>
              </div>
            </div>
            <div className="lane-connector" style={{ "--lane-color": lane.color }} aria-hidden="true">
              <span className="lane-pulse" />
            </div>
            <div className="lane-node lane-ai" style={{ borderColor: `${lane.color}55` }}>
              <strong><AgentLogo platform={lane.ai} />{lane.ai}</strong>
              <span className="muted-xs">{lane.status}</span>
            </div>
            <div className="lane-connector" style={{ "--lane-color": lane.color }} aria-hidden="true">
              <span className="lane-pulse" />
            </div>
          </div>
        ))}
      </div>

      <div className="multi-user-core">
        <div className="core-badge">COLLECTIVE LAYER</div>
        <h3>One Shared Project Memory</h3>
        <p>
          Architectural decisions, bug fixes, failed approaches, and task progress stay synchronized across every authorized collaborator and AI agent.
        </p>
        <div className="core-chips">
          <span>Workspace RBAC</span>
          <span>Source Attribution</span>
          <span>Version History</span>
          <span>Conflict Flags</span>
        </div>
      </div>
    </div>
  );
}
