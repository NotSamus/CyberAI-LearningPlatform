"use client";
import { Award, LayoutDashboard, Megaphone, NotebookPen } from "lucide-react";
import Tabs from "@/components/Tabs";

// A student's sections of Home, in a strip under the bar like Teach's. A design to try out: only
// Overview (Home itself) has a page yet; the others show app/my/[tab]/page.tsx, "coming soon".
export const STUDENT_TABS = [
  { href: "/", label: "Overview", icon: LayoutDashboard, exact: true },
  { href: "/my/assignments", label: "Assignments", icon: NotebookPen },
  { href: "/my/announcements", label: "Announcements", icon: Megaphone },
  { href: "/my/grades", label: "Grades", icon: Award },
];

export default function StudentTabs() {
  return <Tabs kind="area" label="Home" tabs={STUDENT_TABS} />;
}
