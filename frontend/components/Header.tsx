"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSession } from "@/lib/session";
import { Icon, type IconName } from "./icons";
import { Avatar, cx } from "./ui";

function NavLink({ href, icon, children }: { href: string; icon: IconName; children: React.ReactNode }) {
  const path = usePathname();
  const active = href === "/" ? path === "/" || path.startsWith("/patient") || path.startsWith("/add") || path.startsWith("/review") : path.startsWith(href);
  return (
    <Link
      prefetch={false}
      href={href}
      aria-current={active ? "page" : undefined}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition-colors",
        active ? "bg-white/15 text-white ring-1 ring-white/20" : "text-teal-100/80 hover:bg-white/10 hover:text-white",
      )}
    >
      <Icon name={icon} className="h-4 w-4" />
      {children}
    </Link>
  );
}

export function Header() {
  const { user, me, can, signOut, disclaimer } = useSession();
  return (
    <header className="sticky top-0 z-30 shadow-sm">
      <div className="bg-gradient-to-r from-teal-900 via-teal-800 to-slate-900 text-white">
        <div className="mx-auto flex max-w-[96rem] flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5">
          <Link prefetch={false} href="/" className="group flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-teal-300 to-cyan-500 shadow-inner shadow-white/30 ring-1 ring-white/30">
              <svg className="h-5 w-5 text-teal-950" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="M12 6v12M6 12h12" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
              </svg>
            </span>
            <span className="leading-tight">
              <span className="block text-[17px] font-semibold tracking-tight">CliniTrace</span>
              <span className="hidden text-[11px] text-teal-200/80 sm:block">Every statement traceable to the record</span>
            </span>
          </Link>
          {user && (
            <nav className="flex items-center gap-1" aria-label="Main">
              <NavLink href="/" icon="users">
                Patients
              </NavLink>
              {can("eval:read") && (
                <NavLink href="/eval" icon="chart">
                  Evaluation
                </NavLink>
              )}
              {can("audit:read") && (
                <NavLink href="/audit" icon="lock">
                  Audit log
                </NavLink>
              )}
            </nav>
          )}
          <div className="ml-auto flex items-center gap-2.5 text-sm">
            {user && (
              <>
                <span className="flex min-w-0 items-center gap-2 rounded-full bg-white/10 py-1 pl-1 pr-3 ring-1 ring-white/15">
                  <Avatar name={me?.name ?? user} size="sm" className="!rounded-full !ring-0" />
                  <span className="min-w-0 leading-tight">
                    <span className="block truncate font-medium">{me?.name ?? user}</span>
                    {me && <span className="block text-[10px] uppercase tracking-wider text-teal-200/90">{me.role}</span>}
                  </span>
                </span>
                <button
                  onClick={signOut}
                  className="rounded-full px-3 py-1.5 text-xs font-medium text-teal-100 ring-1 ring-white/25 transition hover:bg-white/10 hover:text-white"
                >
                  Switch user
                </button>
              </>
            )}
          </div>
        </div>
      </div>
      <div
        className="flex items-center justify-center gap-1.5 border-b border-amber-200/80 bg-amber-50/95 px-4 py-1 text-center text-xs text-amber-900 backdrop-blur dark:border-amber-900/60 dark:bg-amber-950/80 dark:text-amber-100"
        title={disclaimer}
      >
        <Icon name="shield" className="h-3.5 w-3.5" />
        <span className="hidden md:inline">{disclaimer}</span>
        <span className="md:hidden">Decision support only. A clinician must review every output. Demo data is synthetic.</span>
      </div>
    </header>
  );
}
