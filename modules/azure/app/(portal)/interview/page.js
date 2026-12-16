"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Badge,
  Breadcrumbs,
  ConfirmDialog,
  EmptyState,
  PageHeader,
  Progress,
  Tabs,
  Toggle,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatDateTime, formatNumber } from "@/lib/format";
import {
  INTERVIEW_CATEGORIES,
  INTERVIEW_LABS,
  INTERVIEW_QUESTIONS,
  INTERVIEW_SCENARIOS,
} from "@/lib/interview";

function difficultyTone(diff) {
  if (diff === "senior") return "purple";
  if (diff === "mid") return "warning";
  return "info";
}

function shuffle(list) {
  const arr = [...list];
  for (let i = arr.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export default function InterviewPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const es = locale === "es";

  const { data, loading, reload } = useApi("/api/interview");

  const [tab, setTab] = useState("labs");
  const [catFilter, setCatFilter] = useState("all");
  const [diffFilter, setDiffFilter] = useState("all");

  // Labs state
  const [verifyingId, setVerifyingId] = useState("");
  const [openHints, setOpenHints] = useState({});

  // Mock quiz state
  const [quizCount, setQuizCount] = useState("5");
  const [timedMode, setTimedMode] = useState(false);
  const [quizState, setQuizState] = useState(null);
  const [secondsLeft, setSecondsLeft] = useState(45);

  // Scenarios reveal state
  const [revealedScenarios, setRevealedScenarios] = useState({});

  // Reset progress dialog
  const [resetOpen, setResetOpen] = useState(false);
  const [resetting, setResetting] = useState(false);

  const liveMap = data?.live || {};
  const progressMap = data?.progress || {};
  const sessions = data?.sessions || [];

  const labStats = useMemo(() => {
    let completed = 0;
    for (const lab of INTERVIEW_LABS) {
      if (liveMap[lab.id]?.completed || progressMap[lab.id]?.completed) completed += 1;
    }
    return { completed, total: INTERVIEW_LABS.length };
  }, [liveMap, progressMap]);

  const quizStats = useMemo(() => {
    if (!sessions.length) return { avgPct: 0, count: 0 };
    const totalCorrect = sessions.reduce((s, r) => s + r.correct, 0);
    const totalQuestions = sessions.reduce((s, r) => s + r.total, 0);
    return {
      avgPct: totalQuestions ? Math.round((totalCorrect / totalQuestions) * 100) : 0,
      count: sessions.length,
    };
  }, [sessions]);

  const readinessPct = useMemo(() => {
    const labPct = (labStats.completed / Math.max(1, labStats.total)) * 100;
    if (!quizStats.count) return Math.round(labPct * 0.6);
    return Math.round(labPct * 0.55 + quizStats.avgPct * 0.45);
  }, [labStats, quizStats]);

  const filteredLabs = useMemo(() => {
    return INTERVIEW_LABS.filter((lab) => {
      if (catFilter !== "all" && lab.category !== catFilter) return false;
      if (diffFilter !== "all" && lab.difficulty !== diffFilter) return false;
      return true;
    });
  }, [catFilter, diffFilter]);

  const filteredScenarios = useMemo(() => {
    return INTERVIEW_SCENARIOS.filter((sc) => {
      if (catFilter !== "all" && sc.category !== catFilter) return false;
      if (diffFilter !== "all" && sc.difficulty !== diffFilter) return false;
      return true;
    });
  }, [catFilter, diffFilter]);

  const availableQuestions = useMemo(() => {
    return INTERVIEW_QUESTIONS.filter((q) => {
      if (catFilter !== "all" && q.category !== catFilter) return false;
      if (diffFilter !== "all" && q.difficulty !== diffFilter) return false;
      return true;
    });
  }, [catFilter, diffFilter]);

  // Countdown timer for timed interview mode
  useEffect(() => {
    if (!quizState || quizState.finished || quizState.selected != null || !quizState.timed) return undefined;
    if (secondsLeft <= 0) {
      // Time expired on current question: mark as -1 (unanswered)
      setQuizState((cur) => (cur && cur.selected == null ? { ...cur, selected: -1 } : cur));
      return undefined;
    }
    const timer = setTimeout(() => setSecondsLeft((s) => s - 1), 1000);
    return () => clearTimeout(timer);
  }, [quizState, secondsLeft]);

  const verifyLab = async (labId) => {
    setVerifyingId(labId);
    try {
      const res = await apiFetch("/api/interview", {
        method: "POST",
        body: JSON.stringify({ action: "verify_lab", labId }),
      });
      await reload();
      if (res.result?.completed) {
        toast.push({ title: t("int.labPassed"), tone: "success" });
      } else {
        toast.push({
          title: t("int.labPartial"),
          message: t("int.labScoreMsg", { score: res.result?.score ?? 0 }),
          tone: "warning",
        });
      }
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setVerifyingId("");
    }
  };

  const startQuiz = () => {
    if (!availableQuestions.length) return;
    const picked = shuffle(availableQuestions);
    const limit = quizCount === "all" ? picked.length : Math.min(Number(quizCount), picked.length);
    setQuizState({
      questions: picked.slice(0, limit),
      index: 0,
      selected: null,
      correct: 0,
      answers: [],
      finished: false,
      timed: timedMode,
      category: catFilter,
      difficulty: diffFilter,
    });
    setSecondsLeft(45);
  };

  const chooseOption = (optIndex) => {
    if (!quizState || quizState.selected != null) return;
    const currentQ = quizState.questions[quizState.index];
    const isCorrect = optIndex === currentQ.correctIndex;
    setQuizState((cur) => ({
      ...cur,
      selected: optIndex,
      correct: cur.correct + (isCorrect ? 1 : 0),
      answers: [...cur.answers, { id: currentQ.id, chosen: optIndex, correct: isCorrect }],
    }));
  };

  const nextQuestion = async () => {
    if (!quizState) return;
    const isLast = quizState.index + 1 >= quizState.questions.length;
    if (!isLast) {
      setQuizState((cur) => ({ ...cur, index: cur.index + 1, selected: null }));
      setSecondsLeft(45);
      return;
    }

    const total = quizState.questions.length;
    const finalCorrect = quizState.correct;
    setQuizState((cur) => ({ ...cur, finished: true }));
    try {
      await apiFetch("/api/interview", {
        method: "POST",
        body: JSON.stringify({
          action: "save_quiz",
          mode: quizState.timed ? "timed" : "practice",
          category: quizState.category,
          difficulty: quizState.difficulty,
          total,
          correct: finalCorrect,
        }),
      });
      reload();
    } catch {}
  };

  const resetProgress = async () => {
    setResetting(true);
    try {
      await apiFetch("/api/interview", {
        method: "POST",
        body: JSON.stringify({ action: "reset_progress" }),
      });
      toast.push({ title: t("int.progressReset"), tone: "success" });
      setResetOpen(false);
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setResetting(false);
    }
  };

  const categoryLabel = (id) => {
    const found = INTERVIEW_CATEGORIES.find((c) => c.id === id);
    return found ? (es ? found.labelEs : found.labelEn) : id;
  };

  const difficultyLabel = (diff) => {
    if (diff === "senior") return "Senior";
    if (diff === "mid") return "Mid";
    if (diff === "junior") return "Junior";
    return t("common.all");
  };

  const currentQuestion = quizState && !quizState.finished ? quizState.questions[quizState.index] : null;

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("int.title") }]} />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name="sparkle" color="#5c2d91" size={44} />}
          title={t("int.title")}
          subtitle={t("int.subtitle")}
          actions={
            <>
              <Link href="/create" className="btn">
                <Icon name="plusCircle" size={15} />
                {t("nav.createResource")}
              </Link>
              <button type="button" className="btn btn-outline-danger" onClick={() => setResetOpen(true)}>
                <Icon name="refresh" size={14} />
                {t("int.resetBtn")}
              </button>
            </>
          }
        />

        <div className="grid grid-4 mb-16">
          <div className="stat-card">
            <ServiceIcon name="sparkle" color="#5c2d91" size={38} />
            <span>
              <span className="stat-label">{t("int.readiness")}</span>
              <div className="stat-value">{readinessPct}%</div>
              <div className="stat-note">{t("int.readinessNote")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="checkCircle" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("int.labsCompleted")}</span>
              <div className="stat-value">
                {labStats.completed} / {labStats.total}
              </div>
              <div className="stat-note">{t("int.liveChecks")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="chart" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("int.quizAccuracy")}</span>
              <div className="stat-value">{quizStats.avgPct}%</div>
              <div className="stat-note">{t("int.sessionsCount", { count: formatNumber(quizStats.count, locale) })}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="file" color="#8a5300" size={38} />
            <span>
              <span className="stat-label">{t("int.questionBank")}</span>
              <div className="stat-value">{INTERVIEW_QUESTIONS.length}</div>
              <div className="stat-note">{t("int.scenariosCount", { count: INTERVIEW_SCENARIOS.length })}</div>
            </span>
          </div>
        </div>

        <Tabs
          active={tab}
          onChange={setTab}
          tabs={[
            { id: "labs", label: t("int.tabLabs"), icon: "workspaces", badge: `${labStats.completed}/${labStats.total}` },
            { id: "quiz", label: t("int.tabQuiz"), icon: "sparkle", badge: INTERVIEW_QUESTIONS.length },
            { id: "scenarios", label: t("int.tabScenarios"), icon: "shield", badge: INTERVIEW_SCENARIOS.length },
          ]}
        />

        <div className="card mb-16">
          <div className="toolbar" style={{ borderBottom: 0 }}>
            <span className="text-small text-secondary" style={{ fontWeight: 600 }}>
              {t("common.filter")}:
            </span>
            <select className="select" value={catFilter} onChange={(e) => setCatFilter(e.target.value)} disabled={!!quizState && !quizState.finished}>
              {INTERVIEW_CATEGORIES.map((c) => (
                <option key={c.id} value={c.id}>
                  {es ? c.labelEs : c.labelEn}
                </option>
              ))}
            </select>
            <select className="select" value={diffFilter} onChange={(e) => setDiffFilter(e.target.value)} disabled={!!quizState && !quizState.finished}>
              <option value="all">{t("int.allLevels")}</option>
              <option value="junior">Junior (AZ-900 / Entry)</option>
              <option value="mid">Mid (AZ-104 / Admin)</option>
              <option value="senior">Senior (AZ-305 / Architect)</option>
            </select>
            <span className="spacer" />
            <span className="text-small text-secondary">
              {tab === "labs"
                ? t("common.count", { count: filteredLabs.length })
                : tab === "quiz"
                  ? t("common.count", { count: availableQuestions.length })
                  : t("common.count", { count: filteredScenarios.length })}
            </span>
          </div>
        </div>

        {tab === "labs" ? (
          <div className="stack" style={{ gap: 14 }}>
            <div className="callout callout-info">
              <span className="callout-icon">
                <Icon name="info" size={16} />
              </span>
              <span>{t("int.labsBanner")}</span>
            </div>

            {filteredLabs.length ? (
              <div className="grid grid-2">
                {filteredLabs.map((lab) => {
                  const evalResult = liveMap[lab.id];
                  const saved = progressMap[lab.id];
                  const isDone = Boolean(evalResult?.completed || saved?.completed);
                  const checks = evalResult?.checks || [];
                  const passedCount = checks.filter((c) => c.passed).length;
                  const hintOpen = !!openHints[lab.id];

                  return (
                    <div key={lab.id} className="card" style={{ display: "flex", flexDirection: "column" }}>
                      <div className="card-header">
                        <div style={{ minWidth: 0 }}>
                          <div className="card-title" style={{ marginBottom: 4 }}>
                            <Icon name={isDone ? "checkCircle" : "workspaces"} size={16} />
                            <span>{lab.title[locale]}</span>
                          </div>
                          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                            <Badge tone={difficultyTone(lab.difficulty)}>{difficultyLabel(lab.difficulty)}</Badge>
                            <Badge>{categoryLabel(lab.category)}</Badge>
                            <span className="text-small text-secondary">~{lab.durationMin} min</span>
                          </div>
                        </div>
                        <Badge tone={isDone ? "success" : passedCount > 0 ? "warning" : "neutral"} dot>
                          {isDone ? t("int.completed") : `${passedCount}/${checks.length || lab.tasks[locale].length}`}
                        </Badge>
                      </div>

                      <div className="card-body" style={{ flex: 1 }}>
                        <p className="text-small text-secondary mb-16">{lab.scenario[locale]}</p>

                        <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 8 }}>{t("int.requirements")}</div>
                        <ul className="lab-task-list">
                          {lab.tasks[locale].map((task, idx) => (
                            <li key={idx}>{task}</li>
                          ))}
                        </ul>

                        {checks.length ? (
                          <div className="lab-checks mt-16">
                            {checks.map((chk) => (
                              <div key={chk.id} className={`lab-check-row ${chk.passed ? "passed" : ""}`}>
                                <Icon name={chk.passed ? "checkCircle" : "clock"} size={14} />
                                <span>{es ? chk.labelEs : chk.labelEn}</span>
                              </div>
                            ))}
                          </div>
                        ) : null}

                        {hintOpen ? (
                          <div className="callout callout-info mt-16">
                            <span className="callout-icon">
                              <Icon name="info" size={14} />
                            </span>
                            <span>{lab.hint[locale]}</span>
                          </div>
                        ) : null}
                      </div>

                      <div className="modal-footer" style={{ borderTop: "1px solid var(--border)", justifyContent: "space-between" }}>
                        <button
                          type="button"
                          className="btn btn-sm btn-ghost"
                          onClick={() => setOpenHints((h) => ({ ...h, [lab.id]: !h[lab.id] }))}
                        >
                          {hintOpen ? t("common.hide") : t("int.showHint")}
                        </button>
                        <div className="row" style={{ gap: 8 }}>
                          <Link href={lab.href} className="btn btn-sm">
                            <Icon name="external" size={13} />
                            {t("int.openPortal")}
                          </Link>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={verifyingId === lab.id || loading}
                            onClick={() => verifyLab(lab.id)}
                          >
                            {verifyingId === lab.id ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : <Icon name="check" size={13} />}
                            {t("int.verify")}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="card">
                <EmptyState icon="search" title={t("common.noResults")} />
              </div>
            )}
          </div>
        ) : null}

        {tab === "quiz" ? (
          <div className="grid grid-sidebar">
            <div className="card">
              {!quizState ? (
                <div className="card-body">
                  <h2 style={{ fontSize: 17, fontWeight: 600, marginBottom: 6 }}>{t("int.mockTitle")}</h2>
                  <p className="text-small text-secondary mb-16">{t("int.mockDesc")}</p>

                  <div className="field-row mb-16">
                    <div className="field">
                      <label className="field-label">{t("int.questionCount")}</label>
                      <select className="select" value={quizCount} onChange={(e) => setQuizCount(e.target.value)}>
                        <option value="5">5 {t("int.questionsWord")}</option>
                        <option value="10">10 {t("int.questionsWord")}</option>
                        <option value="all">{t("common.all")} ({availableQuestions.length})</option>
                      </select>
                    </div>
                    <div className="field">
                      <label className="field-label">{t("int.timerMode")}</label>
                      <Toggle
                        checked={timedMode}
                        onChange={setTimedMode}
                        label={timedMode ? t("common.enabled") : t("common.disabled")}
                        hint={t("int.timerHint")}
                      />
                    </div>
                  </div>

                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={startQuiz}
                    disabled={!availableQuestions.length}
                  >
                    <Icon name="play" size={14} />
                    {t("int.startMock")}
                  </button>
                </div>
              ) : quizState.finished ? (
                <div className="card-body">
                  <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
                    <h2 style={{ fontSize: 18, fontWeight: 600 }}>{t("int.mockResults")}</h2>
                    <Badge tone={quizState.correct / quizState.questions.length >= 0.7 ? "success" : "warning"} dot>
                      {Math.round((quizState.correct / quizState.questions.length) * 100)}%
                    </Badge>
                  </div>
                  <Progress
                    value={quizState.correct}
                    max={quizState.questions.length}
                    tone={quizState.correct / quizState.questions.length >= 0.7 ? "success" : "warning"}
                    label={`${quizState.correct} / ${quizState.questions.length}`}
                  />
                  <p className="text-small text-secondary mt-16 mb-16">
                    {quizState.correct / quizState.questions.length >= 0.7 ? t("int.passMsg") : t("int.keepPracticing")}
                  </p>
                  <div className="row" style={{ gap: 8 }}>
                    <button type="button" className="btn btn-primary" onClick={startQuiz}>
                      <Icon name="restart" size={14} />
                      {t("int.retryMock")}
                    </button>
                    <button type="button" className="btn" onClick={() => setQuizState(null)}>
                      {t("int.changeSettings")}
                    </button>
                  </div>
                </div>
              ) : currentQuestion ? (
                <>
                  <div className="card-header">
                    <div className="row" style={{ gap: 8 }}>
                      <Badge tone={difficultyTone(currentQuestion.difficulty)}>{difficultyLabel(currentQuestion.difficulty)}</Badge>
                      <Badge>{categoryLabel(currentQuestion.category)}</Badge>
                    </div>
                    <div className="row" style={{ gap: 10 }}>
                      {quizState.timed ? (
                        <Badge tone={secondsLeft <= 10 ? "danger" : "info"}>
                          <Icon name="clock" size={12} />
                          {secondsLeft}s
                        </Badge>
                      ) : null}
                      <span className="text-small text-secondary">
                        {quizState.index + 1} / {quizState.questions.length}
                      </span>
                    </div>
                  </div>
                  <div className="card-body">
                    <Progress value={quizState.index + (quizState.selected != null ? 1 : 0)} max={quizState.questions.length} />
                    <h3 style={{ fontSize: 15.5, fontWeight: 600, margin: "16px 0 14px", lineHeight: 1.45 }}>
                      {currentQuestion.question[locale]}
                    </h3>

                    <div className="stack" style={{ gap: 8 }}>
                      {currentQuestion.options[locale].map((opt, idx) => {
                        const answered = quizState.selected != null;
                        const isRight = idx === currentQuestion.correctIndex;
                        const isChosen = idx === quizState.selected;
                        let cls = "quiz-option";
                        if (answered) {
                          if (isRight) cls += " correct";
                          else if (isChosen) cls += " wrong";
                        }
                        return (
                          <button
                            key={idx}
                            type="button"
                            className={cls}
                            disabled={answered}
                            onClick={() => chooseOption(idx)}
                          >
                            <span className="quiz-letter">{String.fromCharCode(65 + idx)}</span>
                            <span style={{ flex: 1, textAlign: "left" }}>{opt}</span>
                            {answered && isRight ? <Icon name="checkCircle" size={16} /> : null}
                            {answered && isChosen && !isRight ? <Icon name="error" size={16} /> : null}
                          </button>
                        );
                      })}
                    </div>

                    {quizState.selected != null ? (
                      <div className="quiz-feedback mt-16">
                        <div className={`callout ${quizState.selected === currentQuestion.correctIndex ? "callout-info" : "callout-warning"}`}>
                          <span className="callout-icon">
                            <Icon name={quizState.selected === currentQuestion.correctIndex ? "checkCircle" : "info"} size={16} />
                          </span>
                          <div>
                            <div style={{ fontWeight: 600, marginBottom: 4 }}>
                              {quizState.selected === -1
                                ? t("int.timeUp")
                                : quizState.selected === currentQuestion.correctIndex
                                  ? t("int.correctLabel")
                                  : t("int.incorrectLabel")}
                            </div>
                            <p style={{ marginBottom: 8 }}>{currentQuestion.explanation[locale]}</p>
                            {currentQuestion.talkingPoints?.[locale]?.length ? (
                              <>
                                <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 4 }}>{t("int.talkingPoints")}</div>
                                <ul className="copilot-bullets" style={{ margin: 0 }}>
                                  {currentQuestion.talkingPoints[locale].map((pt, i) => (
                                    <li key={i}>{pt}</li>
                                  ))}
                                </ul>
                              </>
                            ) : null}
                          </div>
                        </div>

                        <div className="row mt-16" style={{ justifyContent: "space-between" }}>
                          <Link href={currentQuestion.practiceHref || "/"} className="btn btn-sm">
                            <Icon name="external" size={13} />
                            {t("int.practicePortal")}
                          </Link>
                          <button type="button" className="btn btn-primary" onClick={nextQuestion}>
                            {quizState.index + 1 >= quizState.questions.length ? t("int.finishMock") : t("common.next")}
                            <Icon name="arrowRight" size={14} />
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </div>
                </>
              ) : null}
            </div>

            <div className="stack">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="clock" size={16} />
                    {t("int.recentSessions")}
                  </div>
                </div>
                <div className="card-body">
                  {sessions.length ? (
                    <div className="stack" style={{ gap: 10 }}>
                      {sessions.slice(0, 6).map((s) => {
                        const pct = Math.round((s.correct / Math.max(1, s.total)) * 100);
                        return (
                          <div key={s.id} className="health-row">
                            <div>
                              <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                                {s.correct}/{s.total} ({pct}%) · {categoryLabel(s.category)}
                              </div>
                              <div className="text-small text-secondary">{formatDateTime(s.createdAt, locale)}</div>
                            </div>
                            <Badge tone={pct >= 70 ? "success" : "warning"}>{s.mode}</Badge>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="text-small text-secondary">{t("int.noSessions")}</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : null}

        {tab === "scenarios" ? (
          <div className="stack" style={{ gap: 14 }}>
            <div className="callout callout-info">
              <span className="callout-icon">
                <Icon name="info" size={16} />
              </span>
              <span>{t("int.scenariosBanner")}</span>
            </div>

            {filteredScenarios.map((sc) => {
              const revealed = !!revealedScenarios[sc.id];
              return (
                <div key={sc.id} className="card">
                  <div className="card-header">
                    <div className="card-title">
                      <Icon name="shield" size={16} />
                      <span>{sc.title[locale]}</span>
                    </div>
                    <div className="row" style={{ gap: 6 }}>
                      <Badge tone={difficultyTone(sc.difficulty)}>{difficultyLabel(sc.difficulty)}</Badge>
                      <Badge>{categoryLabel(sc.category)}</Badge>
                    </div>
                  </div>
                  <div className="card-body">
                    <p style={{ fontSize: 13.5, marginBottom: 14 }}>{sc.prompt[locale]}</p>

                    {revealed ? (
                      <div className="callout callout-info mb-16">
                        <span className="callout-icon">
                          <Icon name="checkCircle" size={16} />
                        </span>
                        <div>
                          <div style={{ fontWeight: 600, marginBottom: 6 }}>{t("int.expectedChecklist")}</div>
                          <ul className="copilot-bullets" style={{ margin: 0 }}>
                            {sc.checklist[locale].map((item, idx) => (
                              <li key={idx}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    ) : null}

                    <div className="row" style={{ gap: 8 }}>
                      <button
                        type="button"
                        className={`btn btn-sm ${revealed ? "" : "btn-primary"}`}
                        onClick={() => setRevealedScenarios((cur) => ({ ...cur, [sc.id]: !cur[sc.id] }))}
                      >
                        <Icon name={revealed ? "eyeOff" : "eye"} size={13} />
                        {revealed ? t("int.hideChecklist") : t("int.revealChecklist")}
                      </button>
                      <Link href={sc.practiceHref} className="btn btn-sm">
                        <Icon name="external" size={13} />
                        {t("int.practicePortal")}
                      </Link>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={resetOpen}
        onClose={() => setResetOpen(false)}
        onConfirm={resetProgress}
        title={t("int.resetTitle")}
        message={t("int.resetDesc")}
        confirmLabel={t("int.resetBtn")}
        loading={resetting}
      />
    </>
  );
}
