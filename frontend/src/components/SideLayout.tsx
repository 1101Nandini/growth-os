export function SideLayout({ sidebar, children }: { sidebar: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="sticky top-0 flex h-dvh w-14 shrink-0 flex-col overflow-y-auto bg-slate-950 px-2 pb-4 pt-5 md:w-52 md:p-5">
        {sidebar}
      </aside>
      <main className="mx-auto w-full min-w-0 max-w-7xl px-3 py-6 sm:px-6 lg:px-9 lg:py-8">{children}</main>
    </div>
  );
}

export function sideLink(active = false) {
  return `flex min-h-10 items-center justify-center gap-3 rounded-lg px-2 text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-300 md:justify-start md:px-3 ${
    active ? 'bg-emerald-300/15 text-emerald-200' : 'text-slate-300 hover:bg-white/10 hover:text-white'
  }`;
}
