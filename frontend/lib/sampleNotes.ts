// Sample notes for demonstrating the Notes section and semantic search.
// Seeding goes through the existing authenticated API, so every note belongs to
// whoever is signed in. Nothing here knows a user id, a credential or a database.

export interface NewNote {
  title: string;
  content: string;
  tags: string[];
}

export const SAMPLE_NOTES: NewNote[] = [
  {
    title: "Machine Learning Fundamentals",
    content:
      "Machine learning allows computers to learn patterns from historical data and make predictions without explicitly programming every rule.",
    tags: ["AI / ML"],
  },
  {
    title: "Deep Learning and Neural Networks",
    content:
      "Deep learning uses multiple layers of artificial neural networks to learn complex patterns from large datasets.",
    tags: ["AI / ML"],
  },
  {
    title: "Natural Language Processing",
    content:
      "Natural Language Processing enables machines to understand, interpret and generate human language using computational techniques.",
    tags: ["AI / ML"],
  },
  {
    title: "Vector Embeddings",
    content:
      "Vector embeddings convert text, images or other information into numerical representations that capture semantic meaning.",
    tags: ["AI Engineering"],
  },
  {
    title: "Semantic Search",
    content:
      "Semantic search retrieves information based on the meaning and contextual similarity of a query rather than exact keyword matches.",
    tags: ["AI Engineering"],
  },
  {
    title: "Retrieval Augmented Generation",
    content:
      "RAG combines information retrieval with language models to generate answers grounded in external knowledge sources.",
    tags: ["AI Engineering"],
  },
  {
    title: "Database Management Systems",
    content:
      "Database management systems organize, store, retrieve and manage structured information efficiently.",
    tags: ["Database"],
  },
  {
    title: "MongoDB and NoSQL",
    content:
      "MongoDB is a document-oriented NoSQL database that stores information in flexible BSON documents.",
    tags: ["Database"],
  },
  {
    title: "Python Programming",
    content:
      "Python is a high-level programming language widely used for automation, data science, artificial intelligence and backend development.",
    tags: ["Programming"],
  },
  {
    title: "REST API Development",
    content:
      "REST APIs allow applications to communicate through HTTP methods such as GET, POST, PUT and DELETE.",
    tags: ["Backend"],
  },
  {
    title: "Cloud Computing",
    content:
      "Cloud computing provides computing resources such as storage, servers and databases over the internet.",
    tags: ["Cloud"],
  },
  {
    title: "Software Engineering",
    content:
      "Software engineering involves designing, developing, testing and maintaining reliable software applications.",
    tags: ["Engineering"],
  },
];

// GET /api/notes returns at most this many notes (see list_notes in backend/app/routers/notes.py).
// At or above it, the list may be incomplete, so duplicates cannot be ruled out.
export const NOTES_LIST_CAP = 200;

export function normalizeTitle(title: string): string {
  return title.trim().replace(/\s+/g, " ").toLowerCase();
}

export interface SeedDeps {
  listNotes: () => Promise<{ title: string }[]>;
  createNote: (note: NewNote) => Promise<unknown>;
}

export interface SeedResult {
  created: string[];
  skipped: string[]; // a note with the same title already exists, left untouched
  failed: { title: string; message: string } | null;
  notAttempted: string[]; // not tried because an earlier create failed
  refused: string | null; // set when seeding was not started
}

/**
 * Idempotent: a sample whose title already exists (case and spacing ignored) is
 * skipped, never overwritten. Existing notes are only read, never changed or deleted.
 * Creation stops at the first failure so nothing is half-hidden.
 */
export async function seedSampleNotes(
  deps: SeedDeps,
  samples: NewNote[] = SAMPLE_NOTES
): Promise<SeedResult> {
  const result: SeedResult = {
    created: [],
    skipped: [],
    failed: null,
    notAttempted: [],
    refused: null,
  };

  const existing = await deps.listNotes();
  if (existing.length >= NOTES_LIST_CAP) {
    result.refused = `You already have ${existing.length} notes, which is the most this list can show. Duplicates cannot be ruled out, so nothing was added.`;
    return result;
  }

  const existingTitles = new Set(existing.map((n) => normalizeTitle(n.title)));
  const seenInThisRun = new Set<string>();
  const toCreate: NewNote[] = [];
  for (const sample of samples) {
    const key = normalizeTitle(sample.title);
    if (existingTitles.has(key) || seenInThisRun.has(key)) {
      result.skipped.push(sample.title);
    } else {
      seenInThisRun.add(key);
      toCreate.push(sample);
    }
  }

  // The list is newest first. Creating in reverse order makes the first sample
  // appear at the top, so the notes read 1 to 12 on screen.
  const ordered = [...toCreate].reverse();
  for (let i = 0; i < ordered.length; i++) {
    const note = ordered[i];
    try {
      await deps.createNote({ title: note.title, content: note.content, tags: [...note.tags] });
      result.created.push(note.title);
    } catch (err) {
      result.failed = {
        title: note.title,
        message: err instanceof Error ? err.message : "Request failed.",
      };
      result.notAttempted = ordered.slice(i + 1).map((n) => n.title);
      break;
    }
  }
  return result;
}

export function describeSeedResult(r: SeedResult): string {
  if (r.refused) return r.refused;
  const parts = [`${r.created.length} created`, `${r.skipped.length} skipped (already exist)`];
  if (r.failed) {
    parts.push(
      `1 failed ("${r.failed.title}": ${r.failed.message})`,
      `${r.notAttempted.length} not attempted`
    );
  }
  return `Sample notes: ${parts.join(", ")}.`;
}
