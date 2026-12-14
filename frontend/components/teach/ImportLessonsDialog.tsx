"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import Dialog from "@/components/Dialog";
import FileDrop from "@/components/teach/FileDrop";
import { plural } from "@/components/teach/given";
import { api, type Course } from "@/lib/api";
import { message } from "@/lib/errors";
import { MAX_IMPORT_BYTES, type LessonImport } from "@/lib/lessons";

// "Import": lessons from a .zip that Export made, on this platform or another one, with their
// pictures and the notebooks they link to (api/app/lesson_zip.py), or from a zipped folder of
// lectures written as text files (api/app/lesson_folder.py). They come in as drafts, given
// to whom "For" says; `audience` is what it starts at, as in NewLessonDialog. `onImported` reloads
// the list behind the dialog, which then says what was made.
export default function ImportLessonsDialog({ open, onClose, onImported, courses, audience: preset = "none" }: {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
  courses: Course[];
  audience?: string;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [audience, setAudience] = useState(preset);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<LessonImport | null>(null);

  useEffect(() => {
    if (open) { setFile(null); setAudience(preset); setError(""); setDone(null); }
  }, [open, preset]);

  async function bringIn(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    if (file.size > MAX_IMPORT_BYTES) {
      setError(`The file is larger than ${MAX_IMPORT_BYTES / (1024 * 1024)} MB. Import fewer lessons at a time.`);
      return;
    }
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    form.append("for", audience);
    try {
      setDone(await api<LessonImport>("/teach/lesson-imports", { method: "POST", body: form }));
      onImported();
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  const forWhom = audience === "everyone" ? "all students" : courses.find((c) => String(c.id) === audience)?.name;
  const added = done?.notebooks_added ?? [], linked = done?.notebooks_linked ?? [];
  return (
    <Dialog open={open} title="Import lessons" onClose={onClose} dismissible={!busy}>
      {done ? (
        <form onSubmit={(e) => { e.preventDefault(); onClose(); }}>
          <div className="dialog-body">
            <p>
              {plural(done.lessons.length, "lesson")} imported as {done.lessons.length === 1 ? "a draft" : "drafts"}
              {forWhom ? `, for ${forWhom}` : ", given to nobody yet"}. Students see {done.lessons.length === 1 ? "it" : "them"} once
              you publish.
            </p>
            <ul className="import-list">
              {done.lessons.map((lesson) => <li key={lesson.id}><Link href={`/teach/lessons/${lesson.id}`}>{lesson.title}</Link></li>)}
            </ul>
            {added.length > 0 && (
              <p>
                {added.length === 1 ? "A notebook came in as a draft assignment" : `${added.length} notebooks came in as draft assignments`}:{" "}
                {added.join(", ")}. Publish {added.length === 1 ? "it" : "them"} under <Link href="/teach/assignments">Assignments</Link>,
                so that students can open {added.length === 1 ? "it" : "them"} from the lessons.
              </p>
            )}
            {linked.length > 0 && (
              <p className="muted">Linked to {linked.length === 1 ? "an assignment" : "assignments"} already here: {linked.join(", ")}.</p>
            )}
            {done.warnings.length > 0 && (
              <ul className="import-list error">{done.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
            )}
          </div>
          <div className="dialog-foot">
            <button type="submit">Done</button>
          </div>
        </form>
      ) : (
        <form onSubmit={bringIn}>
          <div className="dialog-body">
            <FileDrop
              accept=".zip" what="a .zip file" file={file} busy={busy} required onFile={(f) => { setFile(f); setError(""); }}
              hint={`Made with Export on Teach > Lessons, or a whole folder of lectures, zipped. At most ${MAX_IMPORT_BYTES / (1024 * 1024)} MB.`}
            />
            <details>
              <summary>How to set up a folder of lectures</summary>
              <p className="muted">
                Give each lesson a folder of its own with a <code>lecture.md</code> in it, and compress the whole folder
                (on a Mac: right-click it, then Compress). Lessons come in the order of their folders&apos; names. The text is
                written as in the lesson editor&apos;s &quot;Write or paste a whole lesson as text&quot;, and can start
                with <code>title:</code> and <code>summary:</code> lines between two lines of <code>---</code>. On a line of its
                own, <code>![what it shows](diagrams/loop.png)</code> is a picture, and <code>[[notebook: lab]]</code> links
                to <code>lab/lab.ipynb</code> beside the lecture, with the data files in that folder.
              </p>
            </details>
            <label>
              For
              <select value={audience} disabled={busy} onChange={(e) => setAudience(e.target.value)}>
                <option value="none">Nobody yet</option>
                <option value="everyone">All students</option>
                {courses.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.student_ids.length})</option>)}
              </select>
            </label>
            <p className="muted">
              The lessons come in as drafts with their pictures, after the lessons here. The notebooks they link to come in as
              draft assignments, unless the same one is here already. Autograded notebooks go through Otter again, which can
              take a few minutes.
            </p>
            {error && <p className="error" role="alert">{error}</p>}
          </div>
          <div className="dialog-foot">
            <button type="button" className="secondary" disabled={busy} onClick={onClose}>Cancel</button>
            <button type="submit" disabled={busy || !file}>{busy ? "Importing…" : "Import"}</button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
