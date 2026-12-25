import {
  Activity,
  Bot,
  ChevronLeft,
  ChevronRight,
  Clock,
  Database,
  FolderKanban,
  GitBranch,
  History,
  LogOut,
  Menu,
  Moon,
  Plug,
  Settings,
  Sun,
  X,
} from "lucide-react";
import TeamBrainLogo from "./TeamBrainLogo";

const NAV_SECTIONS = [
  {
    label: "WORKSPACE",
    items: [
      { id: "overview", label: "Overview", icon: Activity },
      { id: "workspaces", label: "Projects", icon: FolderKanban, badgeKey: "invites" },
      { id: "shared-memory", label: "Shared Memory", icon: Database },
      { id: "agent-activity", label: "Agent Activity", icon: GitBranch },
      { id: "failed-fixes", label: "Failed Fixes", icon: History },
    ],
  },
  {
    label: "MANAGEMENT",
    items: [
      { id: "workspace-settings", label: "Workspace Settings", icon: Settings },
      { id: "integrations", label: "Integrations", icon: Plug },
    ],
  },
];

export default function AppSidebar({
  activeNav,
  onNav,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onToggleMobile,
  inviteCount = 0,
  connectionIndicator,
  humanUser,
  onLogout,
  theme = "light",
  onToggleTheme,
}) {
  const initials = (humanUser?.name || humanUser?.email || "U")
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || "")
    .join("");

  const handleSelect = (id) => {
    onNav(id);
    if (mobileOpen) onToggleMobile(false);
  };

  return (
    <>
      {/* Mobile top bar */}
      <div className="tb-mobile-bar">
        <TeamBrainLogo size={24} />
        <div className="tb-mobile-actions">
          {onToggleTheme && (
            <button
              type="button"
              className="tb-icon-btn tb-theme-icon-btn"
              onClick={onToggleTheme}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            >
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>
          )}
          <button
            type="button"
            className="tb-icon-btn"
            onClick={() => onToggleMobile(!mobileOpen)}
            aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          >
            {mobileOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div
          className="tb-sidebar-backdrop"
          onClick={() => onToggleMobile(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`sidebar tb-sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}
        aria-label="Primary navigation"
      >
        <div className="tb-sidebar-head">
          <TeamBrainLogo size={28} compact={collapsed} />
          <button
            type="button"
            className="tb-collapse-btn"
            onClick={onToggleCollapse}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
          </button>
        </div>

        <nav className="tb-sidebar-nav">
          {NAV_SECTIONS.map((section) => (
            <div key={section.label} className="tb-nav-group">
              {!collapsed && <p className="label tb-nav-section-label">{section.label}</p>}
              {section.items.map((item) => {
                const Icon = item.icon;
                const isActive =
                  activeNav === item.id ||
                  (item.id === "workspaces" && activeNav.startsWith("workspace-") && activeNav !== "workspace-settings");
                const showBadge = item.badgeKey === "invites" && inviteCount > 0;
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`nav tb-nav-item ${isActive ? "active" : ""}`}
                    onClick={() => handleSelect(item.id)}
                    title={collapsed ? item.label : undefined}
                  >
                    <Icon size={17} />
                    {!collapsed && <span className="tb-nav-text">{item.label}</span>}
                    {showBadge && <span className="nav-badge">{inviteCount}</span>}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-bottom tb-sidebar-bottom">
          {!collapsed && connectionIndicator}
          <div className="tb-profile-card">
            <span className="tb-profile-avatar" aria-hidden="true">
              {initials || "U"}
            </span>
            {!collapsed && (
              <div className="tb-profile-info">
                <strong>{humanUser?.name || humanUser?.email || "User"}</strong>
                {humanUser?.email && <span className="user-email-muted">{humanUser.email}</span>}
              </div>
            )}
          </div>
          <div className="tb-bottom-actions">
            {onToggleTheme && (
              <button
                type="button"
                className="secondary tb-bottom-btn tb-bottom-theme-btn"
                onClick={onToggleTheme}
                aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              >
                {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
                {!collapsed && <span>{theme === "dark" ? "Light mode" : "Dark mode"}</span>}
              </button>
            )}
            <button
              type="button"
              className="secondary tb-bottom-btn"
              onClick={() => handleSelect("workspace-settings")}
              title="Settings"
            >
              <Settings size={14} />
              {!collapsed && <span>Settings</span>}
            </button>
            <button
              type="button"
              className="secondary tb-bottom-btn logout-btn"
              onClick={onLogout}
              title="Log out"
            >
              <LogOut size={14} />
              {!collapsed && <span>Log out</span>}
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
