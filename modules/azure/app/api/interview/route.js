import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { evaluateAllLabs, evaluateLab } from "@/lib/interview-eval";

export async function GET() {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const progressRows = db.prepare("SELECT * FROM az_lab_progress WHERE tenant_id = ?").all(tid);
  const progressMap = {};
  for (const row of progressRows) {
    progressMap[row.lab_id] = {
      completed: !!row.completed,
      score: row.score,
      lastCheckedAt: row.last_checked_at,
    };
  }

  const liveEvaluations = evaluateAllLabs(db, tid);
  const sessions = db
    .prepare("SELECT * FROM az_interview_sessions WHERE tenant_id = ? ORDER BY created_at DESC LIMIT 20").all(tid)
    .map((row) => ({
      id: row.id,
      mode: row.mode,
      category: row.category,
      difficulty: row.difficulty,
      total: row.total,
      correct: row.correct,
      createdAt: row.created_at,
    }));

  return ok({
    progress: progressMap,
    live: liveEvaluations,
    sessions,
  });
}

export async function POST(request) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const action = str(body.action, 40);
  const db = getDb();
  const now = new Date().toISOString();

  if (action === "verify_lab") {
    const labId = str(body.labId, 80);
    const result = evaluateLab(db, tid, labId);
    if (!result) return fail("not_found", 404);

    db.prepare(
      `INSERT INTO az_lab_progress (tenant_id, lab_id, completed, score, last_checked_at)
       VALUES (?, ?, ?, ?, ?)
       ON CONFLICT(tenant_id, lab_id) DO UPDATE SET
         completed = CASE WHEN excluded.completed = 1 THEN 1 ELSE az_lab_progress.completed END,
         score = MAX(az_lab_progress.score, excluded.score),
         last_checked_at = excluded.last_checked_at`
    ).run(tid, labId, result.completed ? 1 : 0, result.score, now);

    if (result.completed) {
      logActivity({ tenantId: tid,
        operation: "Complete interview lab",
        resourceName: labId,
        principal: auth.user.email,
      });
    }

    return ok({ result });
  }

  if (action === "save_quiz") {
    const mode = str(body.mode, 30) || "mock";
    const category = str(body.category, 40) || "all";
    const difficulty = str(body.difficulty, 20) || "all";
    const total = Math.max(1, Number(body.total || 0));
    const correct = Math.max(0, Math.min(total, Number(body.correct || 0)));
    const id = `int-${crypto.randomUUID()}`;

    db.prepare(
      `INSERT INTO az_interview_sessions (tenant_id, id, mode, category, difficulty, total, correct, details, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
    ).run(tid, id, mode, category, difficulty, total, correct, JSON.stringify(body.details || {}), now);

    logActivity({ tenantId: tid,
      operation: "Complete mock interview",
      resourceName: `${correct}/${total} (${category})`,
      principal: auth.user.email,
    });

    return ok({ item: { id, mode, category, difficulty, total, correct, createdAt: now } });
  }

  if (action === "reset_progress") {
    db.prepare("DELETE FROM az_lab_progress WHERE tenant_id = ?").run(tid);
    db.prepare("DELETE FROM az_interview_sessions WHERE tenant_id = ?").run(tid);
    return ok({ ok: true });
  }

  return fail("validation", 400);
}
