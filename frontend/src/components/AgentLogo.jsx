import { createContext, useContext, useState } from "react";
import { Bot } from "lucide-react";

export const AgentDirectory = createContext([]);

// Match only platform fields and supported client identifiers, never display names.
const brands = [
  ["ChatGPT", "chatgpt.svg", "chatgptweb", "chatgptdesktop", "openai"],
  ["Claude", "claude.svg", "claudecode", "claudeweb", "claudedesktop", "claudewebdesktop", "anthropic"],
  ["Antigravity", "antigravity.svg", "antigravityide", "googleantigravity"],
  ["Cursor", "cursor.svg", "cursoreditor", "cursoride"],
  ["Gemini", "gemini.png", "geminicli", "geminiweb", "googlegemini"],
  ["DeepSeek", "deepseek.svg", "deepseekviaanmcphost"],
  ["Codex", "codex.png", "codexcli", "openaicodex"],
];

export default function AgentLogo({ platform, agentId, size = 16, x, y }) {
  const directory = useContext(AgentDirectory);
  const [failed, setFailed] = useState(null);
  const value = platform || (agentId && directory.find(a => a.agent_id === agentId)?.platform);
  const key = String(value || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const brand = brands.find(([name, , ...aliases]) => name.toLowerCase() === key || aliases.includes(key));
  const [label, file] = brand || ["Custom agent"];
  const src = file && "/agents/" + file;
  const inGraph = x != null;
  const props = { width: size, height: size, className: "agent-logo", style: { colorScheme: "dark" } };
  const fallback = <Bot size={size} className="agent-logo" aria-label={label} role="img" />;
  if (!src || failed === src) {
    return inGraph ? <g transform={`translate(${x} ${y})`} color="#F3ADC9">{fallback}</g> : fallback;
  }
  const onError = () => setFailed(src);
  return inGraph
    ? <image {...props} href={src} x={x} y={y} aria-label={label} onError={onError} />
    : <img {...props} src={src} alt={label} onError={onError} />;
}
