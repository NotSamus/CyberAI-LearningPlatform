"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BookOpen, Bot, CalendarPlus, GraduationCap, Library, ListChecks, Pencil, ShieldCheck } from "lucide-react";
import Dialog from "@/components/Dialog";
import DueDate from "@/components/DueDate";
import EmptyState from "@/components/EmptyState";
import PageHeader from "@/components/PageHeader";
import ProgressBar from "@/components/ProgressBar";
import { Label, lessonLabel, publishLabel } from "@/components/Status";
import TagChips from "@/components/TagChips";
import { courseName } from "@/components/learn/courses";
import { api, type Course } from "@/lib/api";
import { fromLocalInput, toLocalInput } from "@/lib/dates";
import { JSON_HEADERS, message } from "@/lib/errors";
import type { ExploreLesson, LessonDue } from "@/lib/lessons";
import { useMe } from "@/lib/useMe";

// Explore: the lessons the platform comes with, topic by topic, for everyone to read. They are
// written in content/lessons/ (see the README there) and brought in by api/app/builtin_lessons.py.
// The lessons teachers write are on Home, under their courses.
//
// A teacher can give one to a course, or to every student, with a due date (Assign). Its students
// then find it on Home with the date, in Due soon and in the timeline, until they mark it complete.

// The same topics, in the same order, as TOPICS in api/app/builtin_lessons.py.
const TOPICS = [
  { id: "cyber", title: "Cybersecurity", icon: ShieldCheck, blurb: "Networks, cryptography, attacks and how to defend against them." },
  { id: "ai", title: "AI", icon: Bot, blurb: "Machine learning, models and how they are used and misused." },
];

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

// What the Assign dialog is open for: a new due date for a lesson, or changing one it has.
type Assigning = { lesson: ExploreLesson; due: LessonDue | null };

export default function Explore() {
  const me = useMe();
  const [lessons, setLessons] = useState<ExploreLesson[] | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [assigning, setAssigning] = useState<Assigning | null>(null);
  const [error, setError] = useState("");
  const teacher = Boolean(me?.can_teach);

  const load = useCallback(() => {
    api<ExploreLesson[]>("/explore").then(setLessons).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);
  useEffect(() => {
    if (teacher) api<Course[]>("/teach/courses").then(setCourses).catch(() => {});
  }, [teacher]);

  return (
    <main className="page explore">
      <PageHeader title="Explore" description="Lessons that come with the platform, ready for anyone to read." />
      {error && <p className="error" role="alert">Could not load this page: {error}</p>}
      {lessons === null && !error && <p className="muted">Loading…</p>}

      {lessons !== null && TOPICS.map(({ id, title, icon, blurb }) => {
        const shown = lessons.filter((lesson) => lesson.topic === id);
        const done = shown.filter((lesson) => lesson.completed_at).length;
        return (
          <section key={id} className="explore-topic" aria-labelledby={`topic-${id}`}>
            <div className="course-head">
              <h2 id={`topic-${id}`}>{title}</h2>
              {shown.length > 0 && <span className="muted">{count(shown.length, "lesson", "lessons")}</span>}
              {!teacher && shown.length > 0 && <ProgressBar value={done} max={shown.length} label={`${done} of ${shown.length} done`} />}
            </div>
            <p className="muted">{blurb}</p>
            {shown.length === 0 ? (
              <EmptyState icon={icon} title={`No ${title} lessons yet`}>
                Built-in {title} lessons will be listed here.
              </EmptyState>
            ) : (
              <ul className="list">
                {shown.map((lesson) => (
                  <li key={lesson.id}>
                    <span className="tile"><BookOpen aria-hidden /></span>
                    <div className="grow">
                      <Link href={`/lessons/${lesson.id}`} className="title">{lesson.title}</Link>
                      {lesson.summary && <span className="summary clamp-2">{lesson.summary}</span>}
                      <TagChips tags={lesson.tags} />
                      {(lesson.questions > 0 || (!teacher && lesson.dues.length > 0)) && (
                        <p className="meta">
                          {!teacher && lesson.dues[0] && <DueDate due_at={lesson.dues[0].due_at} done={Boolean(lesson.completed_at)} />}
                          {lesson.questions > 0 && (
                            <span className="fact">
                              <ListChecks aria-hidden />
                              {teacher || !lesson.opened_at
                                ? count(lesson.questions, "knowledge check", "knowledge checks")
                                : `${lesson.answered} of ${count(lesson.questions, "check", "checks")} done`}
                            </span>
                          )}
                        </p>
                      )}
                      {teacher && lesson.dues.length > 0 && (
                        <ul className="explore-dues" aria-label="Given with a due date to">
                          {lesson.dues.map((due) => (
                            <li key={due.id}>
                              <span className="fact"><GraduationCap aria-hidden />{courseName(due.course)}</span>
                              <DueDate due_at={due.due_at} done />
                              <button type="button" className="icon" onClick={() => setAssigning({ lesson, due })}
                                aria-label={`Change the due date for ${courseName(due.course)}`} title="Change the due date">
                                <Pencil aria-hidden />
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <span className="badges">
                      {teacher ? !lesson.published && <Label standing={publishLabel(lesson)} /> : <Label standing={lessonLabel(lesson)} />}
                      {teacher && (
                        <button type="button" className="secondary" onClick={() => setAssigning({ lesson, due: null })}>
                          <CalendarPlus aria-hidden />Assign
                        </button>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}

      <p className="muted explore-note"><Library aria-hidden /> Lessons from your own courses are on Home.</p>

      {assigning && (
        <AssignDialog
          key={`${assigning.lesson.id}-${assigning.due?.id ?? "new"}`} {...assigning} courses={courses}
          onClose={() => setAssigning(null)} onSaved={() => { setAssigning(null); load(); }}
        />
      )}
    </main>
  );
}

// Gives a lesson to a course (or every student) with a due date, or changes or removes one it has.
function AssignDialog({ lesson, due, courses, onClose, onSaved }: {
  lesson: ExploreLesson;
  due: LessonDue | null;
  courses: Course[];
  onClose: () => void;
  onSaved: () => void;
}) {
  // A course it is not given to yet; "everyone" for every student.
  const given = new Set(lesson.dues.map((d) => (d.course_id === null ? "everyone" : String(d.course_id))));
  const choices = [
    ...courses.map((c) => ({ value: String(c.id), label: c.name })),
    { value: "everyone", label: courseName(null) },
  ].filter((choice) => !given.has(choice.value));
  const [to, setTo] = useState(choices[0]?.value ?? "");
  const [when, setWhen] = useState(toLocalInput(due?.due_at ?? null));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send(path: string, init: RequestInit) {
    setBusy(true);
    setError("");
    try {
      await api(path, init);
      onSaved();
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const due_at = fromLocalInput(when);
    if (due) {
      send(`/teach/lesson-dues/${due.id}`, { method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify({ due_at }) });
    } else {
      const course_id = to === "everyone" ? null : Number(to);
      send("/teach/lesson-dues", { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ lesson_id: lesson.id, course_id, due_at }) });
    }
  }

  return (
    <Dialog open title={due ? "Change the due date" : `Assign "${lesson.title}"`} onClose={onClose}>
      <form onSubmit={submit}>
        <div className="dialog-body">
          {due ? (
            <p>For <strong>{courseName(due.course)}</strong>.</p>
          ) : choices.length === 0 ? (
            <p className="muted">This lesson is already given to every course and to all students. Change a due date instead.</p>
          ) : (
            <label>
              Give it to
              <select value={to} onChange={(e) => setTo(e.target.value)} autoFocus>
                {choices.map((choice) => <option key={choice.value} value={choice.value}>{choice.label}</option>)}
              </select>
            </label>
          )}
          <label>
            Due
            <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} required autoFocus={Boolean(due)} />
          </label>
          <p className="muted">Students find it on Home with this date. It is done once they mark the lesson complete.</p>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
        <div className="dialog-foot">
          {due && (
            <button type="button" className="secondary danger" disabled={busy}
              onClick={() => send(`/teach/lesson-dues/${due.id}`, { method: "DELETE" })}>
              Remove the due date
            </button>
          )}
          <button type="button" className="secondary" onClick={onClose}>Cancel</button>
          <button type="submit" disabled={busy || !when || (!due && !to)}>{busy ? "Saving…" : due ? "Save" : "Assign"}</button>
        </div>
      </form>
    </Dialog>
  );
}
