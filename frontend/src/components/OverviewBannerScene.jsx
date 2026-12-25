import AgentLogo from "./AgentLogo";
import sceneImg from "../assets/overview-collab-scene.jpg";

export default function OverviewBannerScene({
  agentCount = 0,
  memoryCount = 0,
}) {
  return (
    <div
      className="tb-scene-wrap"
      aria-label="Illustration of a developer collaborating with ChatGPT, Claude, Antigravity, and Gemini connected through TeamBrain shared memory"
    >
      <div className="tb-scene-stage">
        <img
          src={sceneImg}
          alt="Developer working at a laptop surrounded by floating AI assistant holograms connected to a central TeamBrain memory core"
          className="tb-scene-img"
        />

        {/* Subtle animated particles drifting toward the central crystalline core */}
        <svg
          className="tb-scene-particles"
          viewBox="0 0 400 300"
          preserveAspectRatio="xMidYMid slice"
          aria-hidden="true"
        >
          <path id="sp1" d="M 118 82 Q 165 118 200 154" fill="none" />
          <path id="sp2" d="M 278 78 Q 238 118 200 154" fill="none" />
          <path id="sp3" d="M 78 148 Q 140 152 200 154" fill="none" />
          <path id="sp4" d="M 326 146 Q 262 150 200 154" fill="none" />
          <circle r="2.6" fill="#35D49A" className="network-particle">
            <animateMotion dur="3.2s" repeatCount="indefinite" path="M 118 82 Q 165 118 200 154" />
          </circle>
          <circle r="2.6" fill="#F5B642" className="network-particle">
            <animateMotion dur="3.7s" repeatCount="indefinite" begin="0.4s" path="M 278 78 Q 238 118 200 154" />
          </circle>
          <circle r="2.5" fill="#8B75FF" className="network-particle">
            <animateMotion dur="3.0s" repeatCount="indefinite" begin="0.8s" path="M 78 148 Q 140 152 200 154" />
          </circle>
          <circle r="2.5" fill="#42D9F5" className="network-particle">
            <animateMotion dur="3.5s" repeatCount="indefinite" begin="1.1s" path="M 326 146 Q 262 150 200 154" />
          </circle>
        </svg>

        {/* Subtle typing glow pulse at the laptop screen */}
        <span className="tb-laptop-pulse" aria-hidden="true" />

        {/* Platform labels floating cleanly over the 4 holographic assistant panels */}
        <span className="tb-holo-tag tb-tag-gpt">
          <AgentLogo platform="ChatGPT" size={15} />ChatGPT
        </span>
        <span className="tb-holo-tag tb-tag-claude">
          <AgentLogo platform="Claude" size={15} />Claude
        </span>
        <span className="tb-holo-tag tb-tag-ag">
          <AgentLogo platform="Antigravity" size={15} />Antigravity
        </span>
        <span className="tb-holo-tag tb-tag-gemini">
          <AgentLogo platform="Gemini" size={15} />Gemini
        </span>

        {/* Floating glass status chips (real counts + decorative progress indicator) */}
        <div className="tb-float-card tb-float-top">
          <span className="tb-float-dot" />
          <span>Context sync: <strong>Active</strong></span>
        </div>

        <div className="tb-float-card tb-float-left">
          <span className="tb-float-k">Shared knowledge</span>
          <span className="tb-float-v">
            {memoryCount > 0 ? `${memoryCount} saved · Updated` : "Ready to sync"}
          </span>
        </div>

        <div className="tb-float-card tb-float-right">
          <div className="tb-float-row">
            <span className="tb-float-k">Understanding</span>
            <span className="tb-float-pct">85%</span>
          </div>
          <div className="tb-float-bar">
            <span className="tb-float-bar-fill" />
          </div>
          <span className="tb-float-sub">
            {agentCount > 0 ? `${agentCount} AI agent${agentCount === 1 ? "" : "s"} connected` : "Illustrative preview"}
          </span>
        </div>
      </div>
    </div>
  );
}
