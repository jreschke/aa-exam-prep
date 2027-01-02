import { useSyncExternalStore } from "react";

import type { QuizQuestion, AnswerResult } from "./apiClient";

export interface QuizSessionState {
  sessionId: string;
  notice?: string;
  feedback?: { counted?: boolean; question: QuizQuestion; selected: string; result: AnswerResult } | null;
  mode: string;
  totalQuestions: number;
  answeredCount: number;
  currentQuestion: QuizQuestion | null;
  sessionComplete: boolean;
}

let state: QuizSessionState | null = null;
const listeners = new Set<() => void>();

function emit(): void {
  listeners.forEach((listener) => listener());
}

export function setQuizSession(next: QuizSessionState | null): void {
  try {
    if (next) sessionStorage.setItem("activeQuiz", next.sessionId);
    else {
      sessionStorage.removeItem("activeQuiz");
      sessionStorage.removeItem("advancedQuiz");
    }
  } catch { /* Private browsing can disable tab storage. */ }
  state = next;
  emit();
}

export function updateQuizSession(patch: Partial<QuizSessionState>): void {
  if (!state) return;
  state = { ...state, ...patch };
  emit();
}

function getSnapshot(): QuizSessionState | null {
  return state;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useQuizSession(): QuizSessionState | null {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}
