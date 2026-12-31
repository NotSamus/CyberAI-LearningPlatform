"use client";
import { ChevronDown, Compass, GraduationCap, House, LogOut, Shield, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import Brand from "@/components/Brand";
import Menu from "@/components/Menu";
import { api, endHubSession } from "@/lib/api";
import { applyMode, applyTheme, isMode, isTheme, shownMode, shownTheme } from "@/lib/themes";
import { useMe } from "@/lib/useMe";

// The first letters of the first and the last word of a name. Words that do not start with a
// letter or a digit, such as "(test)", are skipped.
function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter((word) => /^[\p{L}\p{N}]/u.test(word));
  return ((words[0]?.[0] ?? "") + (words.length > 1 ? words[words.length - 1][0] : "")).toUpperCase() || "?";
}

// The navy bar at the top: the logo, the areas this account has (Home and Explore for everyone,
// Teach for teachers and admins, Admin for admins), and the menu under the person's name. Showing a link is
// only tidiness: every page's data comes from the server, which checks the account each time.
export default function TopBar() {
  const me = useMe();
  const path = usePathname();
  const nav = useRef<HTMLElement | null>(null);
  // The tab under the area you are in (.topnav .tab in globals.css): where it is, and whether it
  // slides there. It slides only from one area to another, never when it first shows.
  const [tab, setTab] = useState<{ left: number; width: number; slide: boolean } | null>(null);

  const placeTab = useCallback((slide: boolean) => {
    const link = nav.current?.querySelector<HTMLElement>("a.active");
    setTab((now) => (link ? { left: link.offsetLeft, width: link.offsetWidth, slide: slide && now !== null } : null));
  }, []);

  // Before the page is painted, so the tab is never seen in the wrong place.
  useLayoutEffect(() => placeTab(true), [placeTab, path, me]);

  // The links change width when the site's font arrives or the window changes size: follow them, without sliding.
  useEffect(() => {
    const settle = () => placeTab(false);
    document.fonts?.ready.then(settle);
    window.addEventListener("resize", settle);
    return () => window.removeEventListener("resize", settle);
  }, [placeTab]);

  // The account's own theme and light or dark, once known: this browser may have shown others last time.
  useEffect(() => {
    if (me && isTheme(me.theme) && me.theme !== shownTheme()) applyTheme(me.theme);
    if (me && isMode(me.mode) && me.mode !== shownMode()) applyMode(me.mode);
  }, [me]);

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    await endHubSession();      // so the next person on this computer cannot reach this account's notebooks
    window.location.assign("/login");
  }

  const elsewhere = ["/explore", "/teach", "/admin", "/account"].some((area) => path === area || path.startsWith(`${area}/`));
  const areas = me ? [
    { href: "/", label: "Home", icon: House, here: !elsewhere },
    { href: "/explore", label: "Explore", icon: Compass, here: path === "/explore" || path.startsWith("/explore/") },
    ...(me.can_teach ? [{ href: "/teach", label: "Teach", icon: GraduationCap, here: path === "/teach" || path.startsWith("/teach/") }] : []),
    ...(me.is_admin ? [{ href: "/admin", label: "Admin", icon: Shield, here: path === "/admin" || path.startsWith("/admin/") }] : []),
  ] : [];

  return (
    <header className="topbar">
      <Link href="/" className="brand" aria-label="cyberAI Platform, home"><Brand /></Link>
      {me && (
        <nav ref={nav} className="topnav" aria-label="Areas">
          {tab && <span className={`tab ${tab.slide ? "slide" : ""}`} style={{ left: tab.left, width: tab.width }} aria-hidden />}
          {areas.map(({ href, label, icon: Icon, here }) => (
            <Link key={href} href={href} className={here ? "active" : ""} aria-current={here ? "page" : undefined}>
              <Icon aria-hidden />{label}
            </Link>
          ))}
        </nav>
      )}
      <span className="spacer" />
      {me && (
        <Menu
          label={`${me.name}: your account`} triggerClass="who"
          trigger={<><span className="avatar" aria-hidden>{initials(me.name)}</span>{me.name}<ChevronDown aria-hidden /></>}
          items={[
            { label: "My account", icon: UserRound, href: "/account" },
            { label: "Log out", icon: LogOut, onSelect: logout },
          ]}
        />
      )}
    </header>
  );
}
