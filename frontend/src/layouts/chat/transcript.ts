import { useEffect, useState } from 'react';
import type { CallProgress } from '../../progress';
import type { GenerationDisplay } from '../../tabState';
import type { SqlError, SqlFixResult } from '../../sqlFixResult';
import type { AccelerateResult } from '../../performanceResult';
import type { ChatView } from '../layout';

/**
 * Bravo's conversation, kept per SQL Lab tab for as long as the page is open. The panel itself
 * only keeps the latest result of each kind, so each assistant turn keeps a copy of what it showed
 * (`Reply`), taken from the panel's state while it's the latest turn and frozen once it isn't.
 */

export type NoteKind = 'explain' | 'no-sql' | 'no-errors' | 'sql-errors';

export type ReplyStatus = 'pending' | 'running' | 'done' | 'stopped' | 'error';

export interface Reply {
  status: ReplyStatus;
  progress: CallProgress | null;
  startedAt: number | null;
  finishedAt: number | null;
  error: string;
  sql?: { display: GenerationDisplay; before: string; after: string };
  accelerate?: { result: AccelerateResult; sql: string; applied: boolean };
  fix?: { result: SqlFixResult; sql: string; applied: boolean };
}

export interface UserTurn {
  id: string;
  role: 'user';
  text: string;
}

export interface AssistantTurn {
  id: string;
  role: 'assistant';
  kind: 'sql' | 'accelerate' | 'fix' | 'note';
  note?: NoteKind;
  /** When it was asked for: a call that started earlier isn't this turn's. */
  sentAt: number;
  /** What the panel already had before this turn, so a result left from an earlier one isn't taken as its own. */
  baseline: string;
  /** The errors a fix was asked for. */
  errors?: SqlError[];
  /** How to ask again, for a turn that didn't land. */
  retry?: { text: string; mode: 'ask' | 'followUp' };
  reply: Reply;
  /** The options picked for its clarifying questions, once they were sent. */
  answered?: Record<number, string>;
  /** The call has been seen running - so its going away without a result means it stopped. */
  seenRunning?: boolean;
}

export type Turn = UserTurn | AssistantTurn;

const PENDING: Reply = { status: 'pending', progress: null, startedAt: null, finishedAt: null, error: '' };

const transcripts = new Map<string, Turn[]>();
const listeners = new Map<string, Set<(turns: Turn[]) => void>>();

let counter = 0;
const newId = () => `turn-${Date.now().toString(36)}-${(counter += 1)}`;

function publish(tabKey: string, turns: Turn[]) {
  transcripts.set(tabKey, turns);
  listeners.get(tabKey)?.forEach(listener => listener(turns));
}

export function useTranscript(tabKey: string): Turn[] {
  const [turns, setTurns] = useState<Turn[]>(() => transcripts.get(tabKey) ?? []);
  const [shownFor, setShownFor] = useState(tabKey);
  if (shownFor !== tabKey) {
    setShownFor(tabKey);
    setTurns(transcripts.get(tabKey) ?? []);
  }
  useEffect(() => {
    let set = listeners.get(tabKey);
    if (!set) {
      set = new Set();
      listeners.set(tabKey, set);
    }
    set.add(setTurns);
    setTurns(transcripts.get(tabKey) ?? []);
    return () => {
      set!.delete(setTurns);
    };
  }, [tabKey]);
  return turns;
}

export function clearTranscript(tabKey: string): void {
  publish(tabKey, []);
}

export function addTurns(
  tabKey: string,
  userText: string | null,
  assistant: Omit<AssistantTurn, 'id' | 'role' | 'reply' | 'sentAt'> & { reply?: Reply },
): void {
  const turns = [...(transcripts.get(tabKey) ?? [])];
  if (userText !== null) turns.push({ id: newId(), role: 'user', text: userText });
  turns.push({ id: newId(), role: 'assistant', sentAt: Date.now(), reply: PENDING, ...assistant });
  publish(tabKey, turns);
}

const displayKey = (display: GenerationDisplay | null | undefined) =>
  display ? [display.type, display.command, display.result?.trace?.spanId ?? '', display.result?.status ?? '', display.result?.sqlText ?? ''].join('|') : '';

const accelerateKey = (accelerate: ChatView['accelerate']) =>
  accelerate ? [accelerate.sql, accelerate.result.trace?.spanId ?? '', accelerate.result.rewrittenSql].join('|') : '';

/** What the panel holds now of the kind a new `kind` turn would produce. */
export function baselineFor(kind: AssistantTurn['kind'], chat: ChatView): string {
  if (kind === 'sql') return displayKey(chat.generation?.display);
  if (kind === 'accelerate') return accelerateKey(chat.accelerate);
  if (kind === 'fix') return chat.lastFix ? String(chat.lastFix.call.startedAt) : '';
  return '';
}

/** The latest turn's reply, from the panel's state now. */
export function liveReply(turn: AssistantTurn, chat: ChatView): Reply {
  if (turn.kind === 'note') return { ...PENDING, status: 'done' };
  const ours = <T extends { startedAt: number }>(call: T | null | undefined): T | null => (call && call.startedAt >= turn.sentAt ? call : null);
  const settledWithout = (progress: CallProgress | null, startedAt: number | null, finishedAt: number | null): Reply => ({
    status: chat.error ? 'error' : 'stopped',
    progress,
    startedAt,
    finishedAt,
    error: chat.error,
  });

  if (turn.kind === 'sql') {
    const live = ours(chat.sqlCall);
    if (live) return { status: 'running', progress: live.progress, startedAt: live.startedAt, finishedAt: null, error: '' };
    const settled = ours(chat.lastSqlCall);
    if (!settled) return turn.seenRunning ? settledWithout(turn.reply.progress, turn.reply.startedAt, Date.now()) : turn.reply;
    const mine = chat.generation && displayKey(chat.generation.display) !== turn.baseline ? chat.generation : null;
    if (!mine) return settledWithout(settled.progress, settled.startedAt, settled.finishedAt);
    return { status: 'done', progress: settled.progress, startedAt: settled.startedAt, finishedAt: settled.finishedAt, error: '', sql: mine };
  }

  if (turn.kind === 'accelerate') {
    const live = ours(chat.perfCall);
    if (live) return { status: 'running', progress: live.progress, startedAt: live.startedAt, finishedAt: null, error: '' };
    const settled = ours(chat.lastPerfCall);
    if (!settled) return turn.seenRunning ? settledWithout(turn.reply.progress, turn.reply.startedAt, Date.now()) : turn.reply;
    const mine = chat.accelerate && accelerateKey(chat.accelerate) !== turn.baseline ? chat.accelerate : null;
    if (!mine) return settledWithout(settled.progress, settled.startedAt, settled.finishedAt);
    return { status: 'done', progress: settled.progress, startedAt: settled.startedAt, finishedAt: settled.finishedAt, error: '', accelerate: mine };
  }

  const live = ours(chat.fixCall);
  if (live) return { status: 'running', progress: live.progress, startedAt: live.startedAt, finishedAt: null, error: '' };
  const landed = chat.lastFix && String(chat.lastFix.call.startedAt) !== turn.baseline && chat.lastFix.call.startedAt >= turn.sentAt ? chat.lastFix : null;
  if (landed) {
    return {
      status: 'done',
      progress: landed.call.progress,
      startedAt: landed.call.startedAt,
      finishedAt: landed.call.finishedAt,
      error: '',
      fix: { result: landed.result, sql: landed.sql, applied: landed.applied },
    };
  }
  return turn.seenRunning ? settledWithout(turn.reply.progress, turn.reply.startedAt, Date.now()) : turn.reply;
}

/** Keeps `reply` as what `turn` shows from now on, without redrawing anything - it is what was just drawn. */
export function keepReply(turn: AssistantTurn, reply: Reply): void {
  if (reply.status === 'running') turn.seenRunning = true;
  if (turn.reply.status !== 'pending' && turn.reply.status !== 'running' && reply.status === 'stopped' && turn.reply.finishedAt) {
    // Settled already: keep when it settled rather than moving it on every draw.
    turn.reply = { ...reply, finishedAt: turn.reply.finishedAt };
    return;
  }
  turn.reply = reply;
}
