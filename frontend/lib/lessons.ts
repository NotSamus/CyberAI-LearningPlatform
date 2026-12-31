import type { Student } from "@/lib/api";

// A lesson is a list of blocks. These are the blocks as teachers edit them; the server checks the
// same shapes (api/app/lessons.py) and never sends them to students.
export type Option = { id: string; text: string; correct: boolean };
export type Tone = "note" | "tip" | "warning";
// The picture a question shows, between the question and its options. A question without one has no `picture`.
export type Picture = { image_id: number | null; alt: string };
export type Block =
  | { type: "text"; id: string; text: string }                                    // Markdown
  | { type: "code"; id: string; language: string; code: string }
  | { type: "callout"; id: string; tone: Tone; text: string }
  | { type: "image"; id: string; image_id: number | null; alt: string }
  | { type: "video"; id: string; url: string }                                    // a YouTube link
  | { type: "assignment"; id: string; assignment_id: number | null }              // a link to a notebook assignment
  | { type: "multiple_choice"; id: string; question: string; options: Option[]; explanation: string; picture?: Picture }
  | { type: "short_answer"; id: string; question: string; answers: string[]; explanation: string };

// Where the reader is with one knowledge check. The explanation and the right answer (`solution`:
// option ids, or the accepted answer) only arrive once it is closed: answered correctly, or out of tries.
export type CheckState = {
  attempts: number;
  tries_left: number;
  correct: boolean;
  closed: boolean;
  choices?: string[];
  text?: string;
  explanation?: string;
  solution?: string[] | string;
};

// The blocks as a reader gets them: nothing in them gives away an answer.
export type ViewBlock =
  | { type: "text"; id: string; text: string }
  | { type: "code"; id: string; language: string; code: string }
  | { type: "callout"; id: string; tone: Tone; text: string }
  | { type: "image"; id: string; url: string; alt: string }
  | { type: "video"; id: string; video_id: string }
  | { type: "assignment"; id: string; assignment_id: number; title: string }
  | {
    type: "multiple_choice"; id: string; question: string; picture?: { url: string; alt: string };
    options: { id: string; text: string }[]; multiple: boolean; state: CheckState | null;
  }
  | { type: "short_answer"; id: string; question: string; state: CheckState | null };

// A knowledge check, as a reader gets it.
export type CheckBlock = Extract<ViewBlock, { type: "multiple_choice" | "short_answer" }>;

export function isCheck(block: ViewBlock): block is CheckBlock {
  return block.type === "multiple_choice" || block.type === "short_answer";
}

// About how many minutes the lesson's text takes to read, at some 200 words a minute (0: it has no text).
export function readingMinutes(blocks: ViewBlock[]): number {
  const words = blocks.reduce((sum, block) => sum + (block.type === "text" ? block.text.split(/\s+/).filter(Boolean).length : 0), 0);
  return words === 0 ? 0 : Math.max(1, Math.round(words / 200));
}

// How many of the knowledge checks the reader got right at the first try. Only from what the
// server said about each check: the page never knows the answers.
export function rightFirstTime(blocks: ViewBlock[]): number {
  return blocks.filter((block) => isCheck(block) && block.state?.correct && block.state.attempts === 1).length;
}

export type Lesson = {
  id: number;
  title: string;
  summary: string;
  published: boolean;         // false only for teachers looking at a draft
  course_id: number | null;
  course: string | null;
  questions: number;          // how many knowledge checks it has
  tags: string[];             // words the teacher put on it ("Cybersecurity", "AI", ...)
};

export const MAX_TAGS = 8;              // same as MAX_TAGS in api/app/lessons.py
export const MAX_TAG_LENGTH = 30;       // same as MAX_TAG_LENGTH there

// With the logged-in person's own progress.
// On Home, a built-in lesson a teacher gave with a due date also has `due_at` and `due_id`
// (its LessonDue), and the course it was given to.
export type MyLesson = Lesson & {
  opened_at: string | null;
  completed_at: string | null;
  answered: number;
  due_at?: string | null;
  due_id?: number | null;
};
// A built-in lesson given to a course (null: every student) to be done by a date.
export type LessonDue = { id: number; lesson_id: number; course_id: number | null; course: string | null; due_at: string };
// A lesson the platform comes with, under Explore: "cyber" or "ai" (TOPICS in api/app/builtin_lessons.py),
// with the due dates it was given with: those that apply to a student, or all of them for a teacher.
export type ExploreLesson = MyLesson & { topic: string; dues: LessonDue[] };
export type LessonPage = MyLesson & {
  preview: boolean;           // a teacher trying out the working copy
  max_tries: number;
  blocks: ViewBlock[];
  next: { id: number; title: string } | null;
};

// What Teach > Lessons works with (teachers and admins only).
export type ManagedLesson = Lesson & {
  for_everyone: boolean;
  published_at: string | null;
  changed: boolean;           // edited since it was published: students still have the published version
  blocks_count: number;
  archived_at: string | null; // archived instead of deleted: listed only under Archived, hidden from students
  due_at: string | null;      // when its students should have completed it; shown on their Home
};
export type LessonDraft = ManagedLesson & { blocks: Block[] };

type Tally = { answered: number; correct: number; first_try: number; missed: number };
export type LessonProgress = {
  lesson: ManagedLesson;
  questions: ({ id: string; question: string } & Tally)[];
  students: (Student & { opened_at: string | null; completed_at: string | null } & Tally)[];
};

export const MAX_OPTIONS = 8;
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024;     // same as MAX_IMAGE_BYTES in api/app/lessons.py

// Lessons as a .zip, with their pictures and linked notebooks, to import here or on another
// platform (api/app/lesson_zip.py). The path of the file of these lessons, in this order:
export const lessonsZip = (ids: number[]) => `/teach/lessons.zip?ids=${ids.join(",")}`;
export const MAX_IMPORT_BYTES = 100 * 1024 * 1024;  // same as MAX_FILE_BYTES in api/app/lesson_zip.py
export const MAX_EXPORT_LESSONS = 200;              // same as MAX_LESSONS there
export type LessonImport = {
  lessons: { id: number; title: string }[];         // made, as drafts
  notebooks_added: string[];                        // titles of the draft assignments made for the linked notebooks
  notebooks_linked: string[];                       // were here already: the lessons link to those
  warnings: string[];                               // pictures or notebooks the file left out
};

// Ids for blocks and options. Not crypto.randomUUID: that one is missing when the site is opened
// over plain http at a network address (./dev.sh --lan).
export function newId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(6)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function option(text = "", correct = false): Option {
  return { id: newId(), text, correct };
}

// The blocks a teacher can add: the menu of the editor. `words` are what typing "/" looks through.
export type Kind =
  | "text" | "multiple_choice" | "true_false" | "picture_choice" | "picture_true_false" | "short_answer"
  | "code" | "callout" | "image" | "video" | "assignment";
export const BLOCK_MENU: { kind: Kind; label: string; words: string[]; make: () => Block }[] = [
  { kind: "text", label: "Text", words: ["text", "paragraph", "heading"], make: () => ({ type: "text", id: newId(), text: "" }) },
  {
    kind: "multiple_choice", label: "Multiple choice", words: ["multiple choice", "mc", "choice", "question", "quiz"],
    make: () => ({ type: "multiple_choice", id: newId(), question: "", options: [option(), option()], explanation: "" }),
  },
  {
    kind: "true_false", label: "True or false", words: ["true or false", "tf", "false"],
    make: () => ({ type: "multiple_choice", id: newId(), question: "", options: [option("True"), option("False")], explanation: "" }),
  },
  {
    kind: "short_answer", label: "Short answer", words: ["short answer", "answer", "fill"],
    make: () => ({ type: "short_answer", id: newId(), question: "", answers: [], explanation: "" }),
  },
  { kind: "code", label: "Code", words: ["code", "snippet"], make: () => ({ type: "code", id: newId(), language: "python", code: "" }) },
  { kind: "callout", label: "Callout", words: ["callout", "note", "tip", "warning"], make: () => ({ type: "callout", id: newId(), tone: "note", text: "" }) },
  { kind: "image", label: "Picture", words: ["picture", "image", "photo"], make: () => ({ type: "image", id: newId(), image_id: null, alt: "" }) },
  // After Picture, so that typing "/pic" and Enter still gives a picture block.
  {
    kind: "picture_choice", label: "Picture + multiple choice", words: ["picture question", "picture choice", "image question", "photo question"],
    make: () => ({
      type: "multiple_choice", id: newId(), question: "", options: [option(), option()], explanation: "", picture: { image_id: null, alt: "" },
    }),
  },
  {
    kind: "picture_true_false", label: "Picture + true or false", words: ["picture true or false", "picture tf", "image true or false"],
    make: () => ({
      type: "multiple_choice", id: newId(), question: "", options: [option("True"), option("False")], explanation: "",
      picture: { image_id: null, alt: "" },
    }),
  },
  { kind: "video", label: "Video", words: ["video", "youtube"], make: () => ({ type: "video", id: newId(), url: "" }) },
  { kind: "assignment", label: "Notebook", words: ["notebook", "assignment", "lab"], make: () => ({ type: "assignment", id: newId(), assignment_id: null }) },
];

// The line the cursor is on, when that line is a "/" command ("/", "/pic", "/short answer") and the
// cursor is after its "/": the text before that line, what was typed after the "/", and the text
// after the line. null otherwise. The editor's "/" menu works on any line this way, not only the last.
export function slashAt(text: string, caret: number): { before: string; typed: string; after: string } | null {
  const start = text.lastIndexOf("\n", caret - 1) + 1;
  const newline = text.indexOf("\n", caret);
  const line = text.slice(start, newline === -1 ? text.length : newline);
  if (caret <= start || !/^\/[a-z ]{0,20}$/i.test(line)) return null;
  return { before: text.slice(0, start), typed: line.slice(1).toLowerCase(), after: newline === -1 ? "" : text.slice(newline + 1) };
}

// The list with the item at `from` moved to `slot`, a place between items (0: before the first,
// list.length: after the last), as where a dragged block is dropped.
export function moveTo<T>(list: T[], from: number, slot: number): T[] {
  const to = slot > from ? slot - 1 : slot;
  if (to === from) return list;
  const moved = [...list];
  moved.splice(to, 0, ...moved.splice(from, 1));
  return moved;
}

export const BLOCK_LABELS: Record<Block["type"], string> = {
  text: "Text", code: "Code", callout: "Callout", image: "Picture", video: "Video", assignment: "Notebook assignment",
  multiple_choice: "Multiple choice", short_answer: "Short answer",
};

// What the editor calls a block, above it. A multiple-choice question with a picture is a "picture question".
export function blockLabel(block: Block): string {
  if (block.type !== "multiple_choice" || !block.picture) return BLOCK_LABELS[block.type];
  const trueFalse = block.options.length === 2 && block.options[0].text === "True" && block.options[1].text === "False";
  return trueFalse ? "Picture + true or false" : "Picture + multiple choice";
}

// A copy of a block with ids of its own.
export function duplicate(block: Block): Block {
  if (block.type === "multiple_choice") {
    return { ...block, id: newId(), options: block.options.map((o) => ({ ...o, id: newId() })) };
  }
  return { ...block, id: newId() };
}

// A heading written in a lesson's text ("#", "##" or "###"): one line of the index beside the lesson.
// `id` is also the id of the heading on the page (components/Markdown.tsx gives it), and `block`
// the text block the heading is in.
export type Topic = { id: string; block: string; level: number; text: string };

export function topicId(block: string, line: number): string {
  return `topic-${block}-${line}`;
}

// The headings of a lesson, in order: lines of its text blocks that start with one to three "#".
// A "#" inside code (between ``` lines) is a comment, not a heading.
export function outline(blocks: (Block | ViewBlock)[]): Topic[] {
  const topics: Topic[] = [];
  for (const block of blocks) {
    if (block.type !== "text") continue;
    let inCode = false;
    block.text.split("\n").forEach((line, index) => {
      if (/^ {0,3}(```|~~~)/.test(line)) inCode = !inCode;
      const heading = inCode ? null : line.match(/^ {0,3}(#{1,3})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$/);
      if (!heading) return;
      // As it reads, without the marks for bold, code and links.
      const text = heading[2].replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/\*\*|__|\*|`|~~/g, "").trim();
      if (text) topics.push({ id: topicId(block.id, index + 1), block: block.id, level: heading[1].length, text });
    });
  }
  return topics;
}

// The same rule as `video_id` in api/app/lessons.py, to show the video while editing. What students
// get is decided by the server.
const YOUTUBE = /^https?:\/\/(?:www\.|m\.)?(?:youtube(?:-nocookie)?\.com\/(?:watch\?(?:[^#]*&)?v=|embed\/|shorts\/|live\/)|youtu\.be\/)([A-Za-z0-9_-]{11})(?:[?&#/].*)?$/;

export function youtubeId(url: string): string | null {
  return url.trim().match(YOUTUBE)?.[1] ?? null;
}

// Turns a lesson written as one piece of text into blocks, for the editor's "Paste a whole lesson".
//
//   Markdown text. A heading (#, ##, ...) starts a new text block.
//   ``` python          a code block, up to the closing ```
//   > [!TIP] ...        a callout: NOTE, TIP or WARNING
//   ?? A question       a knowledge check, up to the next empty line:
//   - [ ] an option       wrong
//   - [x] an option       correct (several may be)
//   = an answer           an accepted answer: makes it a short-answer question
//   > why                 the explanation
//
// The server reads the same text from a zipped folder of lectures (_blocks in api/app/lesson_folder.py):
// change the two together.
export function importText(source: string): Block[] {
  const blocks: Block[] = [];
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  let prose: string[] = [];
  const endProse = () => {
    const text = prose.join("\n").trim();
    if (text) blocks.push({ type: "text", id: newId(), text });
    prose = [];
  };

  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^```\s*([\w+#.-]*)\s*$/);
    const question = line.match(/^\?\?\s*(.+)$/);
    const callout = line.match(/^>\s*\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*(.*)$/i);

    if (fence) {
      endProse();
      const code: string[] = [];
      for (i++; i < lines.length && !/^```\s*$/.test(lines[i]); i++) code.push(lines[i]);
      i++;    // the closing ```
      blocks.push({ type: "code", id: newId(), language: fence[1], code: code.join("\n") });
    } else if (question) {
      endProse();
      const asked = [question[1]], options: Option[] = [], answers: string[] = [], why: string[] = [];
      for (i++; i < lines.length && lines[i].trim() !== ""; i++) {
        const choice = lines[i].match(/^\s*[-*]\s*\[([ xX])\]\s*(.+)$/);
        const accepted = lines[i].match(/^\s*=\s*(.+)$/);
        const reason = lines[i].match(/^\s*>\s?(.*)$/);
        if (choice) options.push(option(choice[2].trim(), choice[1] !== " "));
        else if (accepted) answers.push(accepted[1].trim());
        else if (reason) why.push(reason[1]);
        else if (options.length === 0 && answers.length === 0) asked.push(lines[i]);     // the question goes on
        else break;
      }
      const shared = { id: newId(), question: asked.join("\n").trim(), explanation: why.join("\n").trim() };
      blocks.push(
        options.length === 0 && answers.length > 0
          ? { type: "short_answer", ...shared, answers }
          : { type: "multiple_choice", ...shared, options: options.slice(0, MAX_OPTIONS) },
      );
    } else if (callout) {
      endProse();
      const said = callout[2] ? [callout[2]] : [];
      for (i++; i < lines.length && lines[i].startsWith(">"); i++) said.push(lines[i].replace(/^>\s?/, ""));
      const kind = callout[1].toUpperCase();
      const tone: Tone = kind === "TIP" ? "tip" : kind === "WARNING" || kind === "CAUTION" ? "warning" : "note";
      blocks.push({ type: "callout", id: newId(), tone, text: said.join("\n").trim() });
    } else {
      if (/^#{1,6}\s/.test(line)) endProse();
      prose.push(line);
      i++;
    }
  }
  endProse();
  return blocks;
}
