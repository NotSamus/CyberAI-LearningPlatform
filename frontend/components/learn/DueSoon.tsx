import Link from "next/link";
import { CircleAlert, GraduationCap } from "lucide-react";
import Chip from "@/components/Chip";
import DueDate from "@/components/DueDate";
import Status, { Label, lessonLabel, publishLabel } from "@/components/Status";
import { hoursUntil, isPast } from "@/lib/dates";
import type { DueItem } from "@/lib/due";

const TWO_WEEKS = 14 * 24;      // hours

// Where a student is with something due: an assignment's own status, or a lesson's.
function standing(a: DueItem) {
  if (a.assignment) return <Status assignment={a.assignment} />;
  if (a.lesson && !a.lesson.completed_at && isPast(a.due_at)) return <Chip tone="bad" icon={CircleAlert}>Overdue</Chip>;
  return a.lesson ? <Label standing={lessonLabel(a.lesson)} /> : null;
}

// What is due (assignments, and lessons given with a due date): for a student, what is past its
// due date or due in the next two weeks and not done yet, leaving out what Up next shows above it
// (`shown`: those things' keys in Up next). For a teacher (`asTeacher`), what is due in the next
// two weeks, drafts marked. `items` come soonest first.
export default function DueSoon({ items, asTeacher, shown = [] }: { items: DueItem[]; asTeacher: boolean; shown?: string[] }) {
  const due = items
    .filter((a) => asTeacher || (!a.done && !shown.includes(a.next)))
    .filter((a) => (isPast(a.due_at) ? !asTeacher : hoursUntil(a.due_at) <= TWO_WEEKS));

  return (
    <section aria-labelledby="due-soon">
      <h2 id="due-soon">Due soon</h2>
      {due.length === 0 ? (
        <p className="muted">{asTeacher || shown.length === 0 ? "Nothing is due in the next two weeks." : "Nothing else is due in the next two weeks."}</p>
      ) : (
        <ul className="list compact">
          {due.map((a) => (
            <li key={a.key}>
              <div className="grow">
                <Link href={a.href} className="title">{a.title}</Link>
                <p className="meta">
                  <DueDate due_at={a.due_at} done={a.done} />
                  {a.course && <span className="fact"><GraduationCap aria-hidden />{a.course}</span>}
                </p>
              </div>
              <span className="badges">
                {asTeacher ? !a.published && <Label standing={publishLabel(a)} /> : standing(a)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
