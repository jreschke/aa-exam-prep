import { supabase } from "./supabaseClient";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function authHeaders(): Promise<Record<string, string>> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(await authHeaders()),
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText}${body ? `: ${body}` : ""}`);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export interface TaxonomyCategory {
  id: string;
  name: string;
  parent_id: string | null;
  exam_blueprint_weight: number | null;
  version: number;
}

export interface QuizQuestion {
  id: string;
  stem: string;
  options: { id: string; text: string }[];
  status: string;
}

export interface QuizSessionResponse {
  session_id: string;
  mode: string;
  total_questions: number;
  first_question: QuizQuestion | null;
}

export interface AnswerResult {
  skipped?: boolean;
  total_questions?: number;
  is_correct: boolean | null;
  correct_option_id: string;
  explanation: string;
  citation: Record<string, unknown>;
  status: string;
  next_question: QuizQuestion | null;
  session_complete: boolean;
}

export interface DisputeResponse {
  id: string;
  question_id: string;
  status: string;
  claimed_error: string;
  user_source: string;
  lead_locator: string | null;
}

export interface RatingResponse {
  id: string;
  question_id: string;
  source: string;
  is_administrative: boolean;
  has_incorrect_answer: boolean;
  too_easy: boolean;
  poorly_written: boolean;
  quality_score: number | null;
  question_hidden: boolean;
}

export interface ReviewQuestion {
  id: string;
  stem: string;
  options: { id: string; text: string; is_correct: boolean }[];
  explanation: string;
  citation: Record<string, unknown>;
  status: string;
  hidden_by_admin: boolean;
}

export interface OpenDispute {
  id: string;
  claimed_error: string;
  user_source: string;
  created_at: string;
  question: ReviewQuestion;
}

export interface FlaggedQuestion {
  flagged_at: string;
  is_administrative: boolean;
  has_incorrect_answer: boolean;
  question: ReviewQuestion;
}

export type DisputeResolution =
  | {
      outcome: "validated";
      changed_component: "prompt" | "retrieval_index" | "knowledge_base" | "question_direct_edit";
      description: string;
      exclude_question: boolean;
    }
  | { outcome: "rejected"; resolution_notes: string };

export interface HistoryAnswer {
  question_id: string;
  position: number;
  version: number;
  topic: string;
  stem: string;
  options: { id: string; text: string; is_correct: boolean }[];
  explanation: string;
  citation: Record<string, unknown>;
  selected: string;
  original_correct: boolean;
  answered_at: string;
  invalidated_at: string | null;
  reason: string | null;
}

export interface HistoryAttempt extends Omit<QuizAttemptResponse, "completed_at"> {
  completed_at: string | null;
  answers: HistoryAnswer[];
}

export interface QuizAttemptResponse {
  started_at?: string | null;
  adjusted_at?: string | null;
  original_total?: number | null;
  original_correct?: number | null;
  id: string;
  mode: "category" | "comprehensive";
  category_ids: string[];
  category_label: string;
  total_questions: number;
  correct_count: number;
  completed_at: string;
}

export interface MasteryRecordResponse {
  id: string;
  sub_category_id: string;
  attempts: number;
  correct_count: number;
  consecutive_full_passes: number;
  mastery_status: "unmastered" | "mastered";
  retention_preference: "reduced_rate" | "excluded";
}

export interface ReviewCoverage {
  topic: string;
  total: number;
  available: number;
  pending: number;
  passed: number;
  held: number;
  corrected: number;
  excluded: number;
}

export type ReviewAction = "verify" | "correct" | "categorize";
export type ManualDecision = {
  draft_id?: string;
  version: number; action: "flag" | "deleted" | "human"; reason: string;
  invalidate?: boolean; stem?: string; choices?: string[]; correct?: number;
  explanation?: string; topic_id?: string; source_text?: string;
};
export type ReviewItem = {
  draft_stem?: string;
  priority?: string; reasons?: string[];
  id: string; stem: string; version: number; topic: string; status: string;
  review_state: string; request: string | null;
};
export type ReviewDetail = {
  draft?: { id: string; ready: boolean; stem: string; explanation: string;
    citation: Record<string, unknown>; passage: string | null;
    options: { id: string; text: string; is_correct: boolean }[] } | null;
  notes?: { action: string; reason: string; created_at: string; source_text?: string }[];
  screen?: { priority: string; reasons: string[] };
  ratings?: Record<string,boolean>[];
  disputed?: boolean; other_hold?: boolean;
  worker_recent?: boolean;
  id: string; stem: string; version: number; current_version: number; topic_id: string;
  status: string; review_state: string; explanation: string;
  options: { id: string; text: string; is_correct: boolean }[];
  citation: Record<string, unknown>; passage: string | null; access: boolean; source_changed: boolean;
  actions: ReviewAction[];
  review: {
    model_name: string | null; prompt_template_id: string | null; reviewed_at: string | null;
    reasoning: string | null; source_support: string | null; excerpt?: string | null;
    reviewer_reason?: string | null; matched: boolean | null; has_incorrect_answer: boolean;
    is_administrative: boolean; too_easy: boolean; poorly_written: boolean;
  };
  versions: { version: number; captured_at: string; topic: string; decision: string | null;
    quality_score: number | null; adjustments: number; invalid_reason: string | null; invalidated_at: string | null }[];
  requests: { action: ReviewAction; state: string; version: number; result_version: number | null; updated_at: string }[];
};

export const api = {
  manualReview: (id: string, body: ManualDecision) =>
    request<{ version: number; status: string }>(`/admin/reviews/${id}/human`, {
      method: "POST", body: JSON.stringify(body),
    }),
  reviews: (state: string, topic: string, search: string, offset: number, available = false) => {
    const params = new URLSearchParams({ state, search, offset: String(offset) });
    if (available) params.set("available", "true");
    if (topic) params.set("topic", topic);
    return request<{ items: ReviewItem[]; total: number; worker_recent?: boolean }>(`/admin/reviews?${params}`, { cache: "no-store" });
  },
  reviewDetail: (id: string, version?: number) =>
    request<ReviewDetail>(`/admin/reviews/${id}${version ? "?version=" + version : ""}`, { cache: "no-store" }),
  reviewAction: (id: string, version: number, action: ReviewAction, topic_id?: string) =>
    request<{ state: string; version: number }>(`/admin/reviews/${id}`, {
      method: "POST", body: JSON.stringify({ action, version, topic_id }),
    }),
  reviewCoverage: () => request<ReviewCoverage[]>("/admin/review-coverage"),
  presentationUsers: () => request<string[]>("/admin/presentation-access"),
  setPresentationAccess: (id: string, approved: boolean) =>
    request("/admin/presentation-access/" + encodeURIComponent(id), {
      method: "PUT", body: JSON.stringify({ approved }),
    }),
  guideAnchors: (question: string, signal: AbortSignal) =>
    request<{ anchors: string[] }>(`/presentations/guide/${encodeURIComponent(question)}/anchors`,
      { method: "POST", signal, cache: "no-store" }),
  checkLocalAccess: (id: string, revision: string, signal: AbortSignal) =>
    request<{ allowed: boolean }>(`/presentations/${encodeURIComponent(id)}/${encodeURIComponent(revision)}/local-access`,
      { method: "POST", signal, cache: "no-store" }),
  presentation: async (id: string, revision: string, signal: AbortSignal) => {
    const res = await fetch(API_URL + "/presentations/" + encodeURIComponent(id) + "/" + encodeURIComponent(revision),
      { headers: await authHeaders(), signal, cache: "no-store" });
    if (!res.ok) throw new Error("Presentation unavailable");
    return res.arrayBuffer();
  },
  getMe: () => request<{ user_id: string; is_admin: boolean }>("/me"),

  listOpenDisputes: () => request<OpenDispute[]>("/admin/disputes"),

  resolveDispute: (disputeId: string, resolution: DisputeResolution) =>
    request<DisputeResponse>(`/disputes/${disputeId}/resolve`, {
      method: "POST",
      body: JSON.stringify(resolution),
    }),

  listFlaggedQuestions: () => request<FlaggedQuestion[]>("/admin/flagged-questions"),

  hideQuestion: (questionId: string) =>
    request<ReviewQuestion>(`/admin/questions/${questionId}/hide`, { method: "POST" }),

  restoreQuestion: (questionId: string) =>
    request<ReviewQuestion>(`/admin/questions/${questionId}/restore`, { method: "POST" }),

  listCategories: (parentId?: string) =>
    request<TaxonomyCategory[]>(`/taxonomy${parentId ? `?parent_id=${parentId}` : ""}`),

  startCategorySession: (categoryIds: string[]) =>
    request<QuizSessionResponse>("/quiz/sessions", {
      method: "POST",
      body: JSON.stringify({ mode: "category", category_ids: categoryIds }),
    }),

  startComprehensiveSession: (questionCount: number) =>
    request<QuizSessionResponse>("/quiz/sessions", {
      method: "POST",
      body: JSON.stringify({ mode: "comprehensive", question_count: questionCount }),
    }),

  resumeSession: (id: string) =>
    request<import("./session").QuizSessionState>(`/quiz/sessions/${encodeURIComponent(id)}`),
  exitSession: (id: string) =>
    request<void>(`/quiz/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }),
  history: (userId: string, offset = 0, limit = 10) =>
    request<{ items: HistoryAttempt[]; more: boolean }>(
      `/users/${userId}/quiz-attempts/history?offset=${offset}&limit=${limit}`
    ),

  submitAnswer: (sessionId: string, questionId: string, answerOptionId: string) =>
    request<AnswerResult>(`/quiz/sessions/${sessionId}/answers`, {
      method: "POST",
      body: JSON.stringify({ question_id: questionId, answer_option_id: answerOptionId }),
    }),

  submitDispute: (questionId: string, claimedError: string, userSource: string, attemptId?: string) =>
    request<DisputeResponse>("/disputes", {
      method: "POST",
      body: JSON.stringify({ question_id: questionId, claimed_error: claimedError, user_source: userSource, attempt_id: attemptId }),
    }),

  submitRating: (
    questionId: string,
    flags: { is_administrative: boolean; has_incorrect_answer: boolean; too_easy: boolean; poorly_written: boolean }
  ) =>
    request<RatingResponse>(`/questions/${questionId}/ratings`, {
      method: "POST",
      body: JSON.stringify(flags),
    }),

  listQuizAttempts: (userId: string, limit = 20) =>
    request<QuizAttemptResponse[]>(`/users/${userId}/quiz-attempts?limit=${limit}`),

  getMastery: (userId: string) => request<MasteryRecordResponse[]>(`/users/${userId}/mastery`),

  resetMastery: (userId: string) => request<void>(`/users/${userId}/mastery`, { method: "DELETE" }),

  setRetentionPreference: (userId: string, subCategoryId: string, preference: "reduced_rate" | "excluded") =>
    request<MasteryRecordResponse>(`/users/${userId}/mastery/${subCategoryId}/retention`, {
      method: "PATCH",
      body: JSON.stringify({ preference }),
    }),
};
