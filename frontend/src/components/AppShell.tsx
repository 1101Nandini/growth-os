'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Activity, Building2, ClipboardCheck, PanelTop, TrendingUp } from 'lucide-react';
import { SideLayout, sideLink } from './SideLayout';

const navigation = [
  { href: '/', label: 'Clients', icon: Building2 },
  { href: '/queue', label: 'Approvals', icon: ClipboardCheck },
  { href: '/runs', label: 'Workflow runs', icon: Activity },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <SideLayout sidebar={<>
      <Link href="/" aria-label="Growth OS home" className="mb-8 flex items-center justify-center gap-3 rounded-lg md:justify-start">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-emerald-300 text-slate-950">
          <TrendingUp className="size-4" aria-hidden="true" />
        </span>
        <span className="hidden text-sm font-semibold text-white md:inline">Growth OS</span>
      </Link>
      <nav aria-label="Main navigation" className="space-y-1">
        {navigation.map(({ href, label, icon: Icon }) => {
          const active = href === '/' ? pathname === '/' || pathname.startsWith('/clients/') : pathname === href;
          return <Link key={href} href={href} aria-label={label} title={label} aria-current={active ? 'page' : undefined}
            className={sideLink(active)}>
            <Icon className="size-4 shrink-0" aria-hidden="true" />
            <span className="hidden md:inline">{label}</span>
          </Link>;
        })}
      </nav>
      <div className="mt-auto border-t border-white/10 pt-3">
        <Link href="/login" aria-label="Portal preview" title="Portal preview" aria-current={pathname === '/login' ? 'page' : undefined}
          className={sideLink(pathname === '/login')}>
          <PanelTop className="size-4 shrink-0" aria-hidden="true" />
          <span className="hidden md:inline">Portal preview</span>
        </Link>
      </div>
    </>}>
      {children}
    </SideLayout>
  );
}
