"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Construction } from "lucide-react";
import EmptyState from "@/components/EmptyState";
import PageHeader from "@/components/PageHeader";
import StudentTabs, { STUDENT_TABS } from "@/components/learn/StudentTabs";

// The student tabs that have no page yet (Assignments, Announcements, Grades): the tab bar, so the
// design can be tried out, and a note that the page is still to come.
export default function ComingSoon() {
  const { tab } = useParams<{ tab: string }>();
  const label = STUDENT_TABS.find((t) => t.href === `/my/${tab}`)?.label ?? "This page";
  return (
    <>
      <StudentTabs />
      <main className="page">
        <PageHeader title={label} />
        <EmptyState icon={Construction} title="Coming soon" action={<Link href="/" className="button">Back to Overview</Link>}>
          This page is not built yet.
        </EmptyState>
      </main>
    </>
  );
}
