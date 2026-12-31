import type { MyAssignment } from "@/lib/api";
import type { MyLesson } from "@/lib/lessons";

// Something with a due date on Home: a notebook assignment, or a built-in lesson a teacher gave with
// a due date (Explore). Due soon, the timeline and the calendar list these.
export type DueItem = {
  key: string;                // unique on the page
  next: string;               // the key Up next gives the same thing ("assignment-7", "lesson-3")
  href: string;
  title: string;
  course: string | null;
  due_at: string;
  published: boolean;
  done: boolean;              // handed in, or the lesson marked complete
  assignment?: MyAssignment;
  lesson?: MyLesson;
};

// Every assignment and lesson with a due date, soonest first.
export function dueItems(assignments: MyAssignment[], lessons: MyLesson[]): DueItem[] {
  const items: DueItem[] = [
    ...assignments.filter((a) => a.due_at).map((a) => ({
      key: `assignment-${a.id}`, next: `assignment-${a.id}`, href: `/assignments/${a.id}`, title: a.title, course: a.course,
      due_at: a.due_at!, published: a.published, done: Boolean(a.submission), assignment: a,
    })),
    ...lessons.filter((l) => l.due_at).map((l) => ({
      key: `lesson-${l.id}-${l.due_id ?? "own"}`, next: `lesson-${l.id}`, href: `/lessons/${l.id}`, title: l.title, course: l.course,
      due_at: l.due_at!, published: l.published, done: Boolean(l.completed_at), lesson: l,
    })),
  ];
  return items.sort((a, b) => new Date(a.due_at).getTime() - new Date(b.due_at).getTime());
}
