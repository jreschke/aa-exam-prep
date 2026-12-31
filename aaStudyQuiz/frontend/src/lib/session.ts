/**
 * T059 (FR-019): quiz session state lives ONLY in memory (a module-level
 * variable), never in localStorage/sessionStorage/cookies. A page refresh
 * or browser close loses it, matching "session ends when the user exits
 * the app" - there is deliberately no rehydration path, since the backend
 * has no GET /quiz/sessions/{id} endpoint to resume from either.
 */
import { useSyncExternalStore } from "react";

import type { QuizQuestion } from "./apiClient";

export interface QuizSessionState {
  sessionId: string;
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
