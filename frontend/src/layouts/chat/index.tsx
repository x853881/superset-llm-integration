import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Button, Flex, Tooltip, Typography } from 'antd';
import type { TextAreaRef } from 'antd/es/input/TextArea';
import ArrowDownOutlined from '@ant-design/icons/ArrowDownOutlined';
import FormOutlined from '@ant-design/icons/FormOutlined';
import PartitionOutlined from '@ant-design/icons/PartitionOutlined';
import ThunderboltOutlined from '@ant-design/icons/ThunderboltOutlined';
import ToolOutlined from '@ant-design/icons/ToolOutlined';
import { AiLogo } from '../../components/Logo';
import { useTokens } from '../../components/primitives';
import CloseOutlined from '@ant-design/icons/CloseOutlined';
import ExclamationCircleOutlined from '@ant-design/icons/ExclamationCircleOutlined';
import InfoCircleFilled from '@ant-design/icons/InfoCircleFilled';
import { useDismissible } from '../../notices';
import { useWording } from '../../verbosity';
import { defineLayout, LayoutProps } from '../layout';
import type { ChatView } from '../layout';
import { Composer } from './Composer';
import { AssistantMessage, UserMessage } from './Messages';
import { ChatStyles, Chip, EASE } from './parts';
import { addTurns, AssistantTurn, baselineFor, clearTranscript, keepReply, liveReply, useTranscript } from './transcript';

/** What each SQL Lab tab's box held, so switching tabs and back keeps a half-written message. */
const drafts = new Map<string, string>();

const COLUMN: React.CSSProperties = { width: '100%', maxWidth: 760, margin: '0 auto' };

/** The box's move from the middle of the panel to its foot. */
const DROP = { duration: 520, easing: EASE };

/**
 * Bravo: a conversation. Every question, follow-up, Accelerate, Fix and Explain is a turn - what was
 * asked on the right, the reply under it - and earlier turns stay on screen as they landed. Before
 * anything's been said the box sits in the middle of the panel under a greeting; the first message
 * drops it to the foot.
 */
function ChatLayout({ model }: LayoutProps) {
  const token = useTokens();
  const say = useWording();
  const { chat, tabKey } = model;
  const turns = useTranscript(tabKey);
  const started = turns.length > 0;

  const [draft, setDraftState] = useState(() => drafts.get(tabKey) ?? '');
  const [draftFor, setDraftFor] = useState(tabKey);
  if (draftFor !== tabKey) {
    setDraftFor(tabKey);
    setDraftState(drafts.get(tabKey) ?? '');
  }
  const setDraft = (text: string) => {
    drafts.set(tabKey, text);
    setDraftState(text);
  };
  const [refused, setRefused] = useState(false);

  const latest = [...turns].reverse().find((turn): turn is AssistantTurn => turn.role === 'assistant') ?? null;
  const latestReply = latest ? liveReply(latest, chat) : null;
  useLayoutEffect(() => {
    if (latest && latestReply) keepReply(latest, latestReply);
  });

  const running = Boolean(chat.sqlCall || chat.perfCall || chat.fixCall);
  const blocked = !running && !chat.canSend;
  const awaitingAnswer = latest?.kind === 'sql' && latestReply?.sql?.display.result?.status === 'ClarificationsRequired' && chat.clarifications !== null;

  const input = useRef<TextAreaRef>(null);
  const focusInput = () => window.requestAnimationFrame(() => input.current?.focus());

  // Following the conversation down as it grows - unless the reader has scrolled up to read.
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [showJump, setShowJump] = useState(false);
  const toBottom = (smooth: boolean) => {
    const element = scroller.current;
    if (!element) return;
    if (smooth && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' });
    } else {
      element.scrollTop = element.scrollHeight;
    }
  };
  const turnCount = useRef(turns.length);
  useLayoutEffect(() => {
    const added = turns.length > turnCount.current;
    turnCount.current = turns.length;
    if (added) {
      pinned.current = true;
      toBottom(true);
    } else if (pinned.current) {
      toBottom(false);
    }
  });
  useEffect(() => {
    const element = content.current;
    if (!element || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(() => {
      if (pinned.current) toBottom(false);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [started]);
  useLayoutEffect(() => {
    pinned.current = true;
    setShowJump(false);
    toBottom(false);
  }, [tabKey]);
  const onScroll = () => {
    const element = scroller.current;
    if (!element) return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    pinned.current = distance < 64;
    setShowJump(distance > 160);
  };

  // FLIP: the box keeps its place in the tree as it moves from the middle to the foot, so it eases
  // there from where it was rather than jumping.
  const box = useRef<HTMLDivElement>(null);
  const lastBoxTop = useRef<number | null>(null);
  const wasStarted = useRef(started);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const top = element.getBoundingClientRect().top;
    const moved = wasStarted.current !== started;
    wasStarted.current = started;
    const from = lastBoxTop.current;
    lastBoxTop.current = top;
    if (!moved || from === null || from === top) return;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    element.animate([{ transform: `translateY(${from - top}px)` }, { transform: 'translateY(0)' }], DROP);
  });

  const guard = () => {
    if (chat.canSend) return true;
    setRefused(true);
    return false;
  };

  const send = (text: string) => {
    const message = text.trim();
    if (!message || !guard()) return;
    const mode = chat.hasSql && !awaitingAnswer ? 'followUp' : 'ask';
    if (mode === 'ask' && chat.askHidden) {
      addTurns(tabKey, message, { kind: 'note', note: 'no-sql', baseline: '' });
      setRefused(false);
      return;
    }
    addTurns(tabKey, message, { kind: 'sql', baseline: baselineFor('sql', chat), retry: { text: message, mode } });
    if (mode === 'ask') chat.ask(message);
    else chat.followUp(message);
    setRefused(false);
  };

  const sendDraft = () => {
    if (!draft.trim()) return;
    if (!chat.canSend) {
      setRefused(true);
      return;
    }
    send(draft);
    setDraft('');
  };

  const accelerate = () => {
    if (!guard()) return;
    const asked = 'Make this query faster';
    if (!chat.hasSql) addTurns(tabKey, asked, { kind: 'note', note: 'no-sql', baseline: '' });
    else if (chat.sqlErrors) addTurns(tabKey, asked, { kind: 'note', note: 'sql-errors', baseline: '' });
    else {
      addTurns(tabKey, asked, { kind: 'accelerate', baseline: baselineFor('accelerate', chat) });
      chat.runAccelerate();
    }
  };

  const fix = () => {
    if (!guard()) return;
    const asked = 'Fix the errors in my SQL';
    if (!chat.hasSql) addTurns(tabKey, asked, { kind: 'note', note: 'no-sql', baseline: '' });
    else if (chat.problems.length === 0) addTurns(tabKey, asked, { kind: 'note', note: 'no-errors', baseline: '' });
    else {
      addTurns(tabKey, asked, { kind: 'fix', baseline: baselineFor('fix', chat), errors: chat.problems });
      chat.fix();
    }
  };

  const explain = () => {
    if (!guard()) return;
    const asked = 'Explain this query';
    if (!chat.hasSql) {
      addTurns(tabKey, asked, { kind: 'note', note: 'no-sql', baseline: '' });
      return;
    }
    addTurns(tabKey, asked, { kind: 'note', note: 'explain', baseline: '' });
    chat.explain();
  };

  const pick = (index: number, option: string) => {
    const pending = chat.clarifications;
    if (!pending || !guard()) return;
    const picked = { ...pending.picked, [index]: option };
    const questions = pending.result.specificClarificationsNeeded;
    if (questions.every((_, at) => picked[at] !== undefined)) {
      if (latest) latest.answered = picked;
      addTurns(tabKey, questions.map((_, at) => picked[at]).join(' · '), {
        kind: 'sql',
        baseline: baselineFor('sql', chat),
      });
    }
    chat.pick(index, option);
  };

  const newChat = () => {
    clearTranscript(tabKey);
    chat.dismissError();
    setRefused(false);
    focusInput();
  };

  const placeholder = awaitingAnswer
    ? 'Type your answer…'
    : chat.hasSql
      ? 'Ask to change the query…'
      : chat.askHidden
        ? 'Type or paste SQL in the editor, then ask to change it…'
        : say('Ask a question about your data in plain English…', 'Ask a question…');

  const looseError = model.error && !(latestReply && latestReply.status === 'error');

  return (
    <div style={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <ChatStyles />
      {started && (
        <Flex
          align="center"
          justify="flex-end"
          style={{ flexShrink: 0, padding: `${token.paddingXXS}px ${token.paddingSM}px`, borderBottom: `1px solid ${token.colorSplit}` }}
        >
          <Tooltip title={running ? 'Available once the current request has finished' : 'Clear this conversation and start again'} mouseEnterDelay={0.5}>
            <Button
              type="text"
              size="small"
              icon={<FormOutlined />}
              disabled={running}
              onClick={newChat}
              style={{ color: token.colorTextSecondary, fontSize: token.fontSizeSM }}
            >
              New chat
            </Button>
          </Tooltip>
        </Flex>
      )}

      {/* The greeting or the thread, then the box, then what sits under it - the box always the
          second child, so it isn't remounted (and keeps its focus) as it moves. */}
      {started ? (
        <div
          ref={scroller}
          onScroll={onScroll}
          className="bravo-scroll"
          style={{ flex: 1, minHeight: 0, overflowY: 'auto', overflowAnchor: 'none' }}
        >
          <div ref={content} style={{ ...COLUMN, padding: `${token.paddingLG}px ${token.paddingMD}px ${token.paddingMD}px` }}>
            <Flex vertical gap={22}>
              <RunNote key={String(chat.hasSql)} refinement={chat.hasSql} />
              {turns.map(turn =>
                turn.role === 'user' ? (
                  <UserMessage key={turn.id} text={turn.text} />
                ) : (
                  <div key={turn.id} className="bravo-turn">
                    <AssistantMessage
                      turn={turn}
                      reply={turn === latest && latestReply ? latestReply : turn.reply}
                      latest={turn === latest}
                      chat={chat}
                      startFix={fix}
                      pick={pick}
                    />
                  </div>
                ),
              )}
            </Flex>
          </div>
        </div>
      ) : (
        <div style={{ flex: 0.7, minHeight: 0, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', overflow: 'hidden' }}>
          <Greeting />
        </div>
      )}

      <div ref={box} style={{ flexShrink: 0, position: 'relative' }}>
        {started && showJump && (
          <Button
            shape="circle"
            size="small"
            icon={<ArrowDownOutlined />}
            aria-label="Scroll to the latest message"
            onClick={() => {
              pinned.current = true;
              toBottom(true);
            }}
            className="bravo-fade"
            style={{ position: 'absolute', top: -40, left: '50%', marginLeft: -14, zIndex: 2, boxShadow: token.boxShadowSecondary }}
          />
        )}
        <div style={{ ...COLUMN, padding: `${started ? token.paddingXS : token.paddingLG}px ${token.paddingMD}px 0` }}>
          {looseError && <div style={{ marginBottom: token.marginXS }}>{model.error}</div>}
          {refused && chat.waitingOn && (
            <Typography.Text type="secondary" className="bravo-fade" style={{ display: 'block', fontSize: token.fontSizeSM, marginBottom: token.marginXS, paddingLeft: token.paddingXS }}>
              {chat.waitingOn} - send this once it has finished.
            </Typography.Text>
          )}
          <Composer
            value={draft}
            onChange={text => {
              setDraft(text);
              setRefused(false);
            }}
            onSend={sendDraft}
            onStop={chat.stop}
            running={running}
            blocked={blocked}
            placeholder={placeholder}
            inputRef={input}
            roomy={!started}
          />
        </div>
      </div>

      <div style={started ? { flexShrink: 0 } : { flex: 1.3, minHeight: 0, overflowY: 'auto' }} className="bravo-scroll">
        <div style={{ ...COLUMN, padding: started ? `${token.paddingMD}px ${token.paddingMD}px ${token.paddingMD}px` : `${token.paddingXS}px ${token.paddingMD}px ${token.paddingSM}px` }}>
          {started ? (
            <Flex vertical gap={token.marginMD}>
              {chat.hasSql && <QuickActions chat={chat} accelerate={accelerate} explain={explain} fix={fix} />}
              <CentredNote />
            </Flex>
          ) : (
            <Flex vertical gap={token.marginMD}>
              <CentredNote />
              <Starters chat={chat} accelerate={accelerate} explain={explain} fix={fix} />
              <RunNote key={String(chat.hasSql)} refinement={chat.hasSql} />
            </Flex>
          )}
        </div>
      </div>
    </div>
  );
}

/** That the model can be wrong - always in view, one quiet line. */
function CentredNote() {
  const token = useTokens();
  return (
    <Flex justify="center" align="center" gap={6} role="note" aria-label="AI can make mistakes">
      <ExclamationCircleOutlined style={{ color: token.colorTextQuaternary, fontSize: token.fontSizeSM - 1 }} />
      <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM - 1 }}>
        AI can make mistakes - check a query before you run it.
      </Typography.Text>
    </Flex>
  );
}

/** That nothing is run for you - a slim blue ribbon, closed for good once read (the same notices as Alpha's). */
function RunNote({ refinement }: { refinement: boolean }) {
  const token = useTokens();
  const [visible, dismiss] = useDismissible(refinement ? 'how-refinement-works' : 'how-generation-works');
  if (!visible) return null;
  return (
    <Flex
      align="center"
      gap={token.marginXS}
      role="note"
      style={{
        padding: `5px ${token.paddingXS}px 5px ${token.paddingSM}px`,
        borderRadius: token.borderRadiusLG,
        border: `1px solid ${token.colorInfoBorder}`,
        background: token.colorInfoBg,
        fontSize: token.fontSizeSM,
        color: token.colorText,
      }}
    >
      <InfoCircleFilled style={{ color: token.colorInfo, flexShrink: 0 }} />
      <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {refinement ? 'Changes go into the editor' : 'SQL goes into the editor'} - nothing runs until you press <strong>Run</strong>.
      </span>
      <Button
        type="text"
        size="small"
        icon={<CloseOutlined style={{ fontSize: 10 }} />}
        onClick={dismiss}
        aria-label="Dismiss"
        style={{ width: 20, height: 20, minWidth: 20, color: token.colorTextTertiary }}
      />
    </Flex>
  );
}

/** Accelerate, Explain and Fix as prompts under the box, once a conversation is under way. */
function QuickActions({ chat, accelerate, explain, fix }: { chat: ChatView; accelerate: () => void; explain: () => void; fix: () => void }) {
  const token = useTokens();
  const style = { padding: `7px ${token.paddingMD}px` };
  return (
    <Flex wrap="wrap" gap={token.marginSM} justify="center">
      {chat.problems.length > 0 && (
        <Chip icon={<ToolOutlined />} tone="error" onClick={fix} disabled={!chat.canSend} style={style}>
          Fix {chat.problems.length === 1 ? 'the error' : `${chat.problems.length} errors`}
        </Chip>
      )}
      <Chip icon={<ThunderboltOutlined />} onClick={accelerate} disabled={!chat.canSend} style={style}>
        Make this query faster
      </Chip>
      <Chip icon={<PartitionOutlined />} onClick={explain} disabled={!chat.canSend} style={style}>
        Explain this query
      </Chip>
    </Flex>
  );
}

function Greeting() {
  const token = useTokens();
  return (
    <Flex vertical align="center" gap={token.marginXS} className="bravo-fade" style={{ ...COLUMN, padding: `0 ${token.paddingLG}px`, textAlign: 'center' }}>
      <div
        style={{
          width: 44,
          height: 44,
          borderRadius: 14,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: token.colorPrimaryBg,
          color: token.colorPrimary,
          fontSize: 22,
          marginBottom: token.marginXXS,
        }}
      >
        <AiLogo />
      </div>
      <Typography.Text strong style={{ fontSize: token.fontSizeHeading4, color: token.colorText, lineHeight: 1.3 }}>
        Ask me about your SQL queries!
      </Typography.Text>
    </Flex>
  );
}

/** Ways to begin, under the box on the empty panel. */
function Starters({
  chat,
  accelerate,
  explain,
  fix,
}: {
  chat: ChatView;
  accelerate: () => void;
  explain: () => void;
  fix: () => void;
}) {
  const token = useTokens();
  const card = (key: string, icon: React.ReactNode, title: string, onClick: () => void, disabled = false) => (
    <button
      key={key}
      type="button"
      className="bravo-chip"
      disabled={disabled}
      onClick={onClick}
      style={{
        display: 'flex',
        alignItems: 'flex-start',
        gap: token.marginXS,
        width: '100%',
        padding: `${token.paddingXS + 2}px ${token.paddingSM}px`,
        border: `1px solid ${token.colorBorderSecondary}`,
        borderRadius: 14,
        background: token.colorBgContainer,
        textAlign: 'left',
        fontFamily: token.fontFamily,
      }}
    >
      <span style={{ color: token.colorTextTertiary, marginTop: 2, flexShrink: 0 }}>{icon}</span>
      <span style={{ minWidth: 0 }}>
        <span style={{ display: 'block', fontSize: token.fontSize - 1, color: token.colorText, lineHeight: 1.45 }}>{title}</span>
      </span>
    </button>
  );
  if (!chat.hasSql) return null;
  return (
    <Flex vertical gap={6}>
      {chat.problems.length > 0 &&
        card(
          'fix',
          <ToolOutlined style={{ color: token.colorError }} />,
          `Fix ${chat.problems.length === 1 ? 'the error' : `the ${chat.problems.length} errors`} in this query`,
          fix,
          !chat.canSend,
        )}
      {card('accelerate', <ThunderboltOutlined />, 'Make this query faster', accelerate, !chat.canSend)}
      {card('explain', <PartitionOutlined />, 'Explain this query', explain, !chat.canSend)}
    </Flex>
  );
}

export default defineLayout({
  id: 'chat',
  name: 'Chat',
  description: 'A conversation: questions, follow-ups, Accelerate, Fix and Explain as turns in one thread, with the box at its foot.',
  schemaBarInMenu: true,
  Component: ChatLayout,
});
