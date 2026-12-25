import AgentLogo from "./AgentLogo";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  Bot,
  Database,
  GitBranch,
  History,
  Layers,
  Lock,
  MessageSquare,
  Moon,
  Plug,
  RefreshCw,
  Search,
  Shield,
  Sun,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import GoogleLogin from "./GoogleLogin";
import TeamBrainLogo from "./TeamBrainLogo";
import { LandingHeroNetwork, MultiUserProjectDiagram } from "./CollaborationNetworkSvg";

const STEPS = [
  {
    num: "01",
    title: "Connect",
    icon: Plug,
    desc: "Link your AI tools via OAuth 2.1 or API keys and invite your team.",
    color: "#D95B96",
  },
  {
    num: "02",
    title: "Collaborate",
    icon: MessageSquare,
    desc: "Work across ChatGPT, Claude, Antigravity, or Cursor in your preferred model.",
    color: "#F3ADC9",
  },
  {
    num: "03",
    title: "Remember",
    icon: Database,
    desc: "Save knowledge once. Every authorized collaborator and agent retrieves it.",
    color: "#FFFFFF",
  },
];

const ECOSYSTEM = [
  {
    name: "ChatGPT",
    status: "MCP Supported",
    statusTone: "cyan",
    mode: "OAuth 2.1 + PKCE",
    desc: "Connect via custom MCP connector using your own ChatGPT account, or transfer prepared project context.",
  },
  {
    name: "Claude",
    status: "MCP Supported",
    statusTone: "cyan",
    mode: "OAuth 2.1 & Stdio",
    desc: "Save and retrieve attributed team knowledge directly inside Claude web or desktop sessions.",
  },
  {
    name: "Antigravity",
    status: "MCP Supported",
    statusTone: "green",
    mode: "Stdio / HTTP MCP",
    desc: "Feed live architectural context and capture task progress straight from your local coding agent.",
  },
  {
    name: "Cursor",
    status: "MCP Supported",
    statusTone: "green",
    mode: "Stdio / HTTP MCP",
    desc: "Bridge editor workflows with shared project memory, failed fixes, and team conventions.",
  },
  {
    name: "Custom Agents",
    status: "Supported",
    statusTone: "purple",
    mode: "REST API & Python SDK",
    desc: "Integrate any internal workflow or autonomous service via standardized endpoints and API keys.",
  },
  {
    name: "Gemini",
    status: "Planned / API",
    statusTone: "muted",
    mode: "Custom Integration",
    desc: "Ready for custom API / SDK connections today; native MCP connector configuration is planned.",
  },
  {
    name: "DeepSeek",
    status: "Planned / API",
    statusTone: "muted",
    mode: "Custom Integration",
    desc: "Connect through the standardized HTTP API or Python SDK; direct connector support is planned.",
  },
];

const FEATURES = [
  {
    icon: Database,
    title: "Unified AI Memory",
    desc: "One persistent intelligence layer backed by Geniffy semantic search and structured workspace storage.",
  },
  {
    icon: Bot,
    title: "Multi-Agent Collaboration",
    desc: "Coordinate handoffs, direct messages, and shared findings across independent AI tools.",
  },
  {
    icon: Users,
    title: "Multi-User Workspaces",
    desc: "Organize projects with owners, admins, members, and viewers—keeping teams aligned by default.",
  },
  {
    icon: Search,
    title: "Cross-Agent Retrieval",
    desc: "Decisions saved through ChatGPT become immediately searchable from Claude or Antigravity.",
  },
  {
    icon: Sparkles,
    title: "Project Intelligence",
    desc: "Automatic duplicate detection, conflict flagging, and concise task-ready context handoffs.",
  },
  {
    icon: RefreshCw,
    title: "Memory Synchronization",
    desc: "Reliable background sync tracking with honest outage status and one-click retry recovery.",
  },
  {
    icon: History,
    title: "Knowledge History",
    desc: "Versioned edits preserve prior revisions, failed approaches, and exact actor attribution.",
  },
  {
    icon: Shield,
    title: "Workspace Permissions",
    desc: "Role-based access, hashed agent API keys, OAuth token binding, and private memory isolation.",
  },
];

export default function LandingPage({ onLoggedIn, theme = "light", onToggleTheme }) {
  const [authModalOpen, setAuthModalOpen] = useState(false);

  const openLogin = () => setAuthModalOpen(true);

  useEffect(() => {
    const els = document.querySelectorAll(".lp-reveal");
    if (!els.length) return;
    if (typeof IntersectionObserver === "undefined") {
      els.forEach((el) => el.classList.add("is-visible"));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12 }
    );
    els.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  return (
    <div className="lp-root">
      {/* Subtle ambient background glows */}
      <div className="lp-bg-glow lp-glow-purple" aria-hidden="true" />
      <div className="lp-bg-glow lp-glow-cyan" aria-hidden="true" />

      {/* Top Navigation */}
      <header className="lp-header">
        <div className="lp-container lp-nav-inner">
          <a href="#top" className="lp-brand-link" aria-label="TeamBrain home">
            <TeamBrainLogo size={28} />
          </a>
          <nav className="lp-nav-links" aria-label="Landing navigation">
            <a href="#how-it-works">How It Works</a>
            <a href="#ecosystem">Ecosystem</a>
            <a href="#features">Features</a>
          </nav>
          <div className="lp-nav-actions">
            {onToggleTheme && (
              <button
                type="button"
                className="tb-theme-toggle"
                onClick={onToggleTheme}
                aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              >
                {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
                <span className="tb-theme-label">{theme === "dark" ? "Light" : "Dark"}</span>
              </button>
            )}
            <button type="button" className="lp-btn-ghost" onClick={openLogin}>
              Sign In
            </button>
            <button type="button" className="lp-btn-primary" onClick={openLogin}>
              Get Started <ArrowRight size={15} />
            </button>
          </div>
        </div>
      </header>

      <main id="top">
        {/* Hero */}
        <section className="lp-hero">
          <div className="lp-container lp-hero-grid">
            <div className="lp-hero-copy">
              <div className="lp-eyebrow">
                <Layers size={13} />
                <span>COLLECTIVE AI MEMORY INFRASTRUCTURE</span>
              </div>
              <h1 className="lp-hero-title">
                Different Minds. Different Models.{" "}
                <span className="lp-gradient-text">One Shared Intelligence.</span>
              </h1>
              <p className="lp-hero-subtitle">
                Bring your people and AI agents together through a unified memory that grows with
                every collaboration.
              </p>
              <div className="lp-hero-ctas">
                <button type="button" className="lp-btn-primary lp-btn-lg" onClick={openLogin}>
                  Get Started <ArrowRight size={16} />
                </button>
                <a href="#how-it-works" className="lp-btn-secondary lp-btn-lg">
                  Explore How It Works
                </a>
              </div>
              <div className="lp-hero-meta">
                <span><GitBranch size={13} /> MCP OAuth 2.1 + Stdio</span>
                <span><Shield size={13} /> Workspace RBAC</span>
                <span><Database size={13} /> Source Attribution</span>
              </div>
            </div>

            <div className="lp-hero-visual">
              <LandingHeroNetwork />
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section id="how-it-works" className="lp-section lp-reveal">
          <div className="lp-container">
            <div className="lp-section-head">
              <span className="lp-section-eyebrow">HOW IT WORKS</span>
              <h2>One Memory. Every AI.</h2>
            </div>

            <div className="lp-steps-grid">
              {STEPS.map((step) => {
                const Icon = step.icon;
                return (
                  <article key={step.num} className="lp-step-card">
                    <div className="lp-step-head">
                      <span className="lp-step-icon" style={{ color: step.color, borderColor: `${step.color}44`, background: `${step.color}14` }}>
                        <Icon size={18} />
                      </span>
                      <span className="mono lp-step-num">STEP {step.num}</span>
                    </div>
                    <h3>{step.title}</h3>
                    <p>{step.desc}</p>
                  </article>
                );
              })}
            </div>
          </div>
        </section>

        {/* Multi-User Collaboration */}
        <section id="collaboration" className="lp-section lp-section-alt lp-reveal">
          <div className="lp-container">
            <div className="lp-section-head">
              <span className="lp-section-eyebrow">MULTI-USER COLLABORATION</span>
              <h2>Different People. Different AI. Same Project.</h2>
              <p>
                Your team doesn&apos;t need to use the same AI. Everyone can work with their preferred
                model while contributing to the same project intelligence.
              </p>
            </div>

            <MultiUserProjectDiagram />
          </div>
        </section>

        {/* Supported AI Ecosystem */}
        <section id="ecosystem" className="lp-section lp-reveal">
          <div className="lp-container">
            <div className="lp-section-head">
              <span className="lp-section-eyebrow">AI ECOSYSTEM</span>
              <h2>Your Favourite AI Models. Connected.</h2>
              <p>Honest status across supported and planned integrations.</p>
            </div>

            <div className="lp-eco-grid">
              {ECOSYSTEM.map((item) => (
                <article key={item.name} className="lp-eco-card">
                  <div className="lp-eco-top">
                    <h3><AgentLogo platform={item.name} size={21} />{item.name}</h3>
                    <span className={`lp-eco-badge lp-eco-${item.statusTone}`}>{item.status}</span>
                  </div>
                  <span className="mono lp-eco-mode">{item.mode}</span>
                  <p>{item.desc}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Shared Intelligence Features */}
        <section id="features" className="lp-section lp-section-alt lp-reveal">
          <div className="lp-container">
            <div className="lp-section-head">
              <span className="lp-section-eyebrow">CAPABILITIES</span>
              <h2>Built for Shared Intelligence.</h2>
            </div>

            <div className="lp-features-grid">
              {FEATURES.map((feat) => {
                const Icon = feat.icon;
                return (
                  <article key={feat.title} className="lp-feature-card">
                    <span className="lp-feature-icon">
                      <Icon size={17} />
                    </span>
                    <h3>{feat.title}</h3>
                    <p>{feat.desc}</p>
                  </article>
                );
              })}
            </div>
          </div>
        </section>

        {/* Final CTA */}
        <section className="lp-section lp-cta-section lp-reveal">
          <div className="lp-container">
            <div className="lp-cta-card">
              <span className="lp-section-eyebrow">TEAMBRAIN</span>
              <h2>Stop Starting From Zero With Every AI.</h2>
              <p>Build knowledge once. Access it from any connected AI.</p>
              <button type="button" className="lp-btn-primary lp-btn-lg" onClick={openLogin}>
                Start Building Collective Intelligence <ArrowRight size={16} />
              </button>
              <span className="lp-tagline-sub">
                Different Minds. Different Models. One Shared Intelligence.
              </span>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="lp-footer">
        <div className="lp-container lp-footer-inner">
          <div className="lp-footer-brand">
            <TeamBrainLogo size={24} />
            <p>One collective memory layer for people and AI agents.</p>
          </div>
          <div className="lp-footer-cols">
            <div>
              <strong>Product</strong>
              <a href="#how-it-works">How It Works</a>
              <a href="#features">Features</a>
              <a href="#ecosystem">Integrations</a>
            </div>
            <div>
              <strong>Workspace</strong>
              <a href="#collaboration">Collaboration</a>
              <button type="button" className="lp-footer-btn" onClick={openLogin}>
                Sign In
              </button>
            </div>
          </div>
        </div>
        <div className="lp-container lp-footer-bottom">
          <span>TeamBrain · Multiple People + Multiple AI Models + One Shared Intelligence</span>
        </div>
      </footer>

      {/* Always mount GoogleLogin inside modal container so OAuth callbacks execute immediately */}
      <div
        className={`modal-overlay lp-auth-overlay ${authModalOpen ? "open" : "hidden-oauth-mount"}`}
        onClick={() => setAuthModalOpen(false)}
        aria-hidden={!authModalOpen}
      >
        <div className="modal login-card lp-auth-modal" onClick={(e) => e.stopPropagation()}>
          <div className="lp-auth-head">
            <TeamBrainLogo size={28} />
            <button
              type="button"
              className="modal-close"
              onClick={() => setAuthModalOpen(false)}
              aria-label="Close sign in dialog"
            >
              <X size={18} />
            </button>
          </div>
          <h2><Lock size={17} /> Sign in to TeamBrain</h2>
          <p className="login-note">
            Sign in with your Google account to access shared project memory, connected AI agents, and team workspaces.
          </p>
          <GoogleLogin onLoggedIn={onLoggedIn} onError={() => setAuthModalOpen(true)} />
        </div>
      </div>
    </div>
  );
}
