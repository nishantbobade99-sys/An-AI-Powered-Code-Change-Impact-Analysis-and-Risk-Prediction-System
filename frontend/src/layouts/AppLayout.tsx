import React, { useState } from 'react';
import { Link, NavLink, Outlet, useNavigate, useParams } from 'react-router-dom';
import {
  Activity,
  Bot,
  FileText,
  FolderGit2,
  GitCompare,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Network,
  PlusCircle,
  Settings,
  ShieldAlert,
  Sun,
  X,
} from 'lucide-react';
import { useAuthStore } from '../stores/authStore';
import { api } from '../services/api';

export function AppLayout() {
  const { user, theme, toggleTheme, clearAuth } = useAuthStore();
  const navigate = useNavigate();
  const { projectId } = useParams();
  const [mobileOpen, setMobileOpen] = useState(false);

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    clearAuth();
    navigate('/login');
  };

  const navItems = [
    { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { to: '/analyze', label: 'New Analysis', icon: PlusCircle },
    { to: '/history', label: 'History & Reports', icon: FileText },
    { to: '/settings', label: 'Profile & Settings', icon: Settings },
  ];

  const projectItems = projectId
    ? [
        { to: `/projects/${projectId}`, label: 'Project Overview', icon: FolderGit2, end: true },
        { to: `/projects/${projectId}/graph`, label: 'Dependency Explorer', icon: Network },
        { to: `/projects/${projectId}/impact`, label: 'Change Impact', icon: GitCompare },
        { to: `/projects/${projectId}/ai`, label: 'AI Insights', icon: Bot },
      ]
    : [];

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
      isActive
        ? 'bg-blue-600/15 text-blue-600 dark:text-blue-400 border border-blue-500/20'
        : 'text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-navy-800 dark:hover:text-slate-200'
    }`;

  return (
    <div className="flex min-h-screen bg-slate-50 dark:bg-navy-950">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 transform border-r border-slate-200 bg-white transition-transform dark:border-navy-800 dark:bg-navy-900 lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-slate-200 px-4 dark:border-navy-800">
          <Link to="/dashboard" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-blue-600 text-white">
              <ShieldAlert className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-slate-900 dark:text-white">
                ImpactIQ
              </div>
              <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
                Change Intelligence
              </div>
            </div>
          </Link>
          <button
            onClick={() => setMobileOpen(false)}
            className="rounded p-1 text-slate-400 lg:hidden"
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex flex-col gap-1 p-3">
          <div className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Workspace
          </div>
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={linkClass}
              onClick={() => setMobileOpen(false)}
            >
              <item.icon className="h-4 w-4" />
              {item.label}
            </NavLink>
          ))}

          {projectItems.length > 0 && (
            <>
              <div className="mt-4 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Active Project
              </div>
              {projectItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={linkClass}
                  onClick={() => setMobileOpen(false)}
                >
                  <item.icon className="h-4 w-4" />
                  {item.label}
                </NavLink>
              ))}
            </>
          )}
        </nav>

        <div className="absolute bottom-0 left-0 right-0 border-t border-slate-200 p-3 dark:border-navy-800">
          <div className="flex items-center justify-between rounded-md bg-slate-100 px-3 py-2 dark:bg-navy-850">
            <div className="min-w-0">
              <div className="truncate text-xs font-medium text-slate-900 dark:text-slate-100">
                {user?.full_name || 'Developer'}
              </div>
              <div className="truncate text-[11px] text-slate-500 dark:text-slate-400">
                {user?.email}
              </div>
            </div>
            <button
              onClick={handleLogout}
              title="Sign out"
              className="rounded p-1.5 text-slate-500 hover:bg-slate-200 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-navy-800 dark:hover:text-white"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="flex h-14 items-center justify-between border-b border-slate-200 bg-white px-4 dark:border-navy-800 dark:bg-navy-900 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-navy-800 lg:hidden"
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
              <Activity className="h-3.5 w-3.5 text-emerald-500" />
              <span className="hidden sm:inline">Static AST + Graph Engine Ready</span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={toggleTheme}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 dark:border-navy-700 dark:text-slate-300 dark:hover:bg-navy-800"
              aria-label="Toggle theme"
            >
              {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              <span className="hidden sm:inline">{theme === 'dark' ? 'Light' : 'Dark'}</span>
            </button>
            <Link
              to="/analyze"
              className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-500"
            >
              <PlusCircle className="h-3.5 w-3.5" />
              Analyze Project
            </Link>
          </div>
        </header>

        <main className="flex-1 overflow-x-hidden p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
