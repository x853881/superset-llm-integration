import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Flex, Input, Tooltip, Typography } from 'antd';
import CheckCircleFilled from '@ant-design/icons/CheckCircleFilled';
import CheckOutlined from '@ant-design/icons/CheckOutlined';
import CopyOutlined from '@ant-design/icons/CopyOutlined';
import DislikeFilled from '@ant-design/icons/DislikeFilled';
import DislikeOutlined from '@ant-design/icons/DislikeOutlined';
import DownOutlined from '@ant-design/icons/DownOutlined';
import ExclamationCircleFilled from '@ant-design/icons/ExclamationCircleFilled';
import LikeFilled from '@ant-design/icons/LikeFilled';
import LikeOutlined from '@ant-design/icons/LikeOutlined';
import LoadingOutlined from '@ant-design/icons/LoadingOutlined';
import RedoOutlined from '@ant-design/icons/RedoOutlined';
import ReloadOutlined from '@ant-design/icons/ReloadOutlined';
import UndoOutlined from '@ant-design/icons/UndoOutlined';
import { REASONING_FIELD } from '../../progress';
import type { CallProgress, TraceRef } from '../../progress';
import { highlightSql } from '../../sqlHighlight';
import { tokenStyles } from '../../components/SqlCode';
import { DiffView } from '../../components/ExpandableDiff';
import { Prose } from '../../components/Prose';
import { useTokens } from '../../components/primitives';
import type { Tokens } from '../../components/primitives';
import { FEEDBACK_ENABLED, FeedbackTarget, giveFeedback, reasonsFor, useFeedback } from '../../feedback';
import { useBrief } from '../../verbosity';

export const EASE = 'cubic-bezier(0.22, 1, 0.36, 1)';

/** The chat's animations and hover states - classes, since inline styles can't have either. */
export function ChatStyles() {
  const token = useTokens();
  return (
    <style>{`
@keyframes bravo-rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
@keyframes bravo-fade { from { opacity: 0; } to { opacity: 1; } }
@keyframes bravo-shimmer { from { background-position: 150% 0; } to { background-position: -50% 0; } }
@keyframes bravo-blink { 0%, 45% { opacity: 1; } 55%, 100% { opacity: 0; } }
@keyframes bravo-dot { 0%, 80%, 100% { transform: scale(0.55); opacity: 0.35; } 40% { transform: scale(1); opacity: 1; } }
.bravo-rise { animation: bravo-rise 360ms ${EASE} both; }
.bravo-fade { animation: bravo-fade 280ms ease-out both; }
.bravo-shimmer {
  background: linear-gradient(90deg, ${token.colorTextTertiary} 0%, ${token.colorTextTertiary} 35%, ${token.colorText} 50%, ${token.colorTextTertiary} 65%, ${token.colorTextTertiary} 100%);
  background-size: 250% 100%;
  -webkit-background-clip: text; background-clip: text; color: transparent;
  animation: bravo-shimmer 1.8s linear infinite;
}
.bravo-caret { display: inline-block; width: 0.5em; height: 1em; margin-left: 2px; vertical-align: -0.15em; border-radius: 2px; background: ${token.colorText}; animation: bravo-blink 1s step-end infinite; }
.bravo-dot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: ${token.colorTextTertiary}; animation: bravo-dot 1.2s ease-in-out infinite; }
.bravo-scroll { scrollbar-width: thin; scrollbar-color: ${token.colorFillSecondary} transparent; }
.bravo-scroll::-webkit-scrollbar { width: 8px; }
.bravo-scroll::-webkit-scrollbar-thumb { background: ${token.colorFillSecondary}; border-radius: 8px; }
.bravo-chip { transition: background 140ms ease, border-color 140ms ease, color 140ms ease, transform 140ms ease; cursor: pointer; }
.bravo-chip:hover:not(:disabled) { background: ${token.colorFillTertiary} !important; border-color: ${token.colorBorder} !important; color: ${token.colorText} !important; }
.bravo-chip:active:not(:disabled) { transform: scale(0.98); }
.bravo-chip:focus-visible { outline: 2px solid ${token.colorPrimaryBorder}; outline-offset: 1px; }
.bravo-chip:disabled { cursor: not-allowed; opacity: 0.5; }
.bravo-actions { opacity: 0.55; transition: opacity 160ms ease; }
.bravo-turn:hover .bravo-actions, .bravo-actions:focus-within, .bravo-actions.bravo-latest { opacity: 1; }
.bravo-diff > div { border: none !important; border-radius: 0 !important; min-width: max-content; }
.bravo-composer textarea { resize: none !important; box-shadow: none !important; background: transparent !important; }
@media (prefers-reduced-motion: reduce) {
  .bravo-rise, .bravo-fade, .bravo-shimmer, .bravo-caret, .bravo-dot { animation: none !important; }
  .bravo-shimmer { color: ${token.colorTextSecondary}; background: none; }
}
`}</style>
  );
}

/** A small rounded button - a suggestion, an option, an action on the SQL. */
export function Chip({
  children,
  icon,
  onClick,
  disabled,
  selected,
  tone,
  title,
  style,
}: {
  children: React.ReactNode;
  icon?: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
  selected?: boolean;
  tone?: 'error';
  title?: string;
  style?: React.CSSProperties;
}) {
  const token = useTokens();
  const button = (
    <button
      type="button"
      className="bravo-chip"
      disabled={disabled}
      onClick={onClick}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        maxWidth: '100%',
        padding: `5px ${token.paddingSM}px`,
        border: `1px solid ${selected ? token.colorPrimary : tone === 'error' ? token.colorErrorBorder : token.colorBorderSecondary}`,
        borderRadius: 999,
        background: selected ? token.colorPrimaryBg : token.colorBgContainer,
        color: selected ? token.colorPrimaryText : tone === 'error' ? token.colorErrorText : token.colorTextSecondary,
        fontFamily: token.fontFamily,
        fontSize: token.fontSizeSM,
        lineHeight: 1.4,
        textAlign: 'left',
        whiteSpace: 'normal',
        ...style,
      }}
    >
      {icon}
      <span style={{ minWidth: 0 }}>{children}</span>
    </button>
  );
  return title ? (
    <Tooltip title={title} mouseEnterDelay={0.5}>
      {button}
    </Tooltip>
  ) : (
    button
  );
}

function useCopy(): [boolean, (text: string) => void] {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return undefined;
    const handle = window.setTimeout(() => setCopied(false), 1600);
    return () => window.clearTimeout(handle);
  }, [copied]);
  return [copied, text => navigator.clipboard?.writeText(text).then(() => setCopied(true), () => undefined)];
}

/** A card with a slim header - the SQL, a diff. */
function CodeFrame({ label, extra, children }: { label: React.ReactNode; extra?: React.ReactNode; children: React.ReactNode }) {
  const token = useTokens();
  return (
    <div
      style={{
        border: `1px solid ${token.colorBorderSecondary}`,
        borderRadius: token.borderRadiusLG + 2,
        overflow: 'hidden',
        background: token.colorFillQuaternary,
      }}
    >
      <Flex
        align="center"
        justify="space-between"
        style={{
          padding: `2px ${token.paddingXXS}px 2px ${token.paddingSM}px`,
          borderBottom: `1px solid ${token.colorBorderSecondary}`,
          background: token.colorFillTertiary,
          minHeight: 30,
        }}
      >
        <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM - 1, fontWeight: 500 }}>
          {label}
        </Typography.Text>
        {extra}
      </Flex>
      {children}
    </div>
  );
}

function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const token = useTokens();
  const [copied, copy] = useCopy();
  return (
    <Button
      type="text"
      size="small"
      icon={copied ? <CheckOutlined /> : <CopyOutlined />}
      onClick={() => copy(text)}
      style={{ fontSize: token.fontSizeSM - 1, color: token.colorTextSecondary }}
    >
      {copied ? 'Copied' : label}
    </Button>
  );
}

const FOLDED_LINES = 14;

function SqlLines({ sql, token, caret }: { sql: string; token: Tokens; caret?: boolean }) {
  const styles = useMemo(() => tokenStyles(token), [token]);
  const lines = useMemo(() => highlightSql(sql), [sql]);
  return (
    <>
      {lines.map((line, index) => (
        // eslint-disable-next-line react/no-array-index-key
        <div key={index} style={{ whiteSpace: 'pre', minHeight: '1.55em' }}>
          {line.map((part, at) => (
            // eslint-disable-next-line react/no-array-index-key
            <span key={at} style={styles[part.kind]}>
              {part.text}
            </span>
          ))}
          {caret && index === lines.length - 1 && <span className="bravo-caret" />}
        </div>
      ))}
    </>
  );
}

/** SQL in a code card with syntax colouring and Copy - folded to a screenful until expanded. */
export function CodeBlock({ sql, label = 'SQL', streaming = false }: { sql: string; label?: React.ReactNode; streaming?: boolean }) {
  const token = useTokens();
  const [expanded, setExpanded] = useState(false);
  const lineCount = sql.split('\n').length;
  const folds = !streaming && lineCount > FOLDED_LINES + 2;
  const folded = folds && !expanded;
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (streaming && scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight;
  }, [sql, streaming]);
  return (
    <CodeFrame label={label} extra={!streaming && <CopyButton text={sql} />}>
      <div style={{ position: 'relative' }}>
        <div
          ref={scroller}
          className="bravo-scroll"
          style={{
            maxHeight: folded ? `${FOLDED_LINES * 1.55}em` : streaming ? 260 : undefined,
            overflowX: 'auto',
            overflowY: folded ? 'hidden' : streaming ? 'auto' : 'visible',
            padding: `${token.paddingXS}px ${token.paddingSM}px`,
            fontFamily: token.fontFamilyCode,
            fontSize: token.fontSizeSM,
            lineHeight: 1.55,
          }}
        >
          <SqlLines sql={sql} token={token} caret={streaming} />
        </div>
        {folded && (
          <div
            style={{
              position: 'absolute',
              left: 0,
              right: 0,
              bottom: 0,
              height: 48,
              background: `linear-gradient(to bottom, transparent, ${token.colorBgContainer})`,
              pointerEvents: 'none',
            }}
          />
        )}
      </div>
      {folds && (
        <button
          type="button"
          className="bravo-chip"
          onClick={() => setExpanded(!expanded)}
          style={{
            display: 'block',
            width: '100%',
            padding: `${token.paddingXXS}px 0`,
            border: 'none',
            borderTop: `1px solid ${token.colorBorderSecondary}`,
            background: 'transparent',
            color: token.colorTextSecondary,
            fontSize: token.fontSizeSM - 1,
            fontFamily: token.fontFamily,
          }}
        >
          {expanded ? 'Show less' : `Show all ${lineCount} lines`}
        </button>
      )}
    </CodeFrame>
  );
}

const FOLDED_DIFF = 168;

/** What a change did to the SQL: only the lines removed and added, folded until expanded. */
export function DiffBlock({ before, after, label = 'Changes' }: { before: string; after: string; label?: React.ReactNode }) {
  const token = useTokens();
  const [expanded, setExpanded] = useState(false);
  const [overflows, setOverflows] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = box.current;
    if (element && !expanded) setOverflows(element.scrollHeight > element.clientHeight + 1);
  }, [before, after, expanded]);
  return (
    <CodeFrame label={label} extra={<CopyButton text={after} label="Copy SQL" />}>
      <div ref={box} style={{ position: 'relative', maxHeight: expanded ? undefined : FOLDED_DIFF, overflow: 'hidden', background: token.colorBgContainer }}>
        <div className="bravo-scroll bravo-diff" style={{ margin: -1, overflowX: 'auto' }}>
          <DiffView before={before} after={after} maxHeight={null} changesOnly />
        </div>
        {overflows && !expanded && (
          <div
            style={{
              position: 'absolute',
              left: 0,
              right: 0,
              bottom: 0,
              height: 40,
              background: `linear-gradient(to bottom, transparent, ${token.colorBgContainer})`,
              pointerEvents: 'none',
            }}
          />
        )}
      </div>
      {overflows && (
        <button
          type="button"
          className="bravo-chip"
          onClick={() => setExpanded(!expanded)}
          style={{
            display: 'block',
            width: '100%',
            padding: `${token.paddingXXS}px 0`,
            border: 'none',
            borderTop: `1px solid ${token.colorBorderSecondary}`,
            background: 'transparent',
            color: token.colorTextSecondary,
            fontSize: token.fontSizeSM - 1,
            fontFamily: token.fontFamily,
          }}
        >
          {expanded ? 'Show less' : 'Show all changes'}
        </button>
      )}
    </CodeFrame>
  );
}

/** Prose the model wrote, a paragraph per blank line, with a caret while it's still being written. */
export function Paragraphs({ text, streaming = false, secondary = false }: { text: string; streaming?: boolean; secondary?: boolean }) {
  const token = useTokens();
  const paragraphs = text.split(/\n\s*\n/).filter(paragraph => paragraph.trim() !== '');
  if (paragraphs.length === 0) return streaming ? <span className="bravo-caret" /> : null;
  return (
    <Flex vertical gap={token.marginXS}>
      {paragraphs.map((paragraph, index) => (
        <div
          // eslint-disable-next-line react/no-array-index-key
          key={index}
          style={{
            fontSize: token.fontSize,
            lineHeight: 1.65,
            color: secondary ? token.colorTextSecondary : token.colorText,
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          <Prose text={paragraph.trim()} />
          {streaming && index === paragraphs.length - 1 && <span className="bravo-caret" />}
        </div>
      ))}
    </Flex>
  );
}

export function TypingDots() {
  return (
    <Flex gap={5} align="center" style={{ height: 22 }} aria-label="Working">
      <span className="bravo-dot" />
      <span className="bravo-dot" style={{ animationDelay: '0.15s' }} />
      <span className="bravo-dot" style={{ animationDelay: '0.3s' }} />
    </Flex>
  );
}

function useNow(running: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return undefined;
    const handle = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(handle);
  }, [running]);
  return now;
}

/**
 * What the call did, in one line - the step it's on (shimmering) while it runs, how long it took
 * once it's done - opening to every step and the model's thinking.
 */
export function WorkLog({
  progress,
  running,
  startedAt,
  finishedAt,
  idleLabel = 'Thinking',
}: {
  progress: CallProgress | null;
  running: boolean;
  startedAt: number | null;
  finishedAt: number | null;
  idleLabel?: string;
}) {
  const token = useTokens();
  const [open, setOpen] = useState(false);
  const now = useNow(running);
  const stages = progress?.stages ?? [];
  const active = stages.find(stage => stage.status === 'active');
  const seconds = startedAt ? ((running ? now : finishedAt ?? now) - startedAt) / 1000 : 0;
  const reasoning = progress?.text[REASONING_FIELD] ?? '';
  const failed = stages.filter(stage => stage.status === 'failed');
  const done = stages.filter(stage => stage.status === 'done').length;
  const label = running ? `${active?.label ?? (stages.length ? 'Working' : idleLabel)}…` : `Worked for ${seconds.toFixed(1)}s`;
  const hasDetail = stages.length > 0 || reasoning !== '';

  return (
    <Flex vertical gap={token.marginXS}>
      <button
        type="button"
        onClick={() => hasDetail && setOpen(!open)}
        aria-expanded={open}
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 6,
          alignSelf: 'flex-start',
          maxWidth: '100%',
          padding: 0,
          border: 'none',
          background: 'transparent',
          cursor: hasDetail ? 'pointer' : 'default',
          fontFamily: token.fontFamily,
          fontSize: token.fontSizeSM,
          color: token.colorTextTertiary,
        }}
      >
        <span className={running ? 'bravo-shimmer' : undefined} style={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {label}
        </span>
        {running && stages.length > 0 && (
          <span style={{ fontVariantNumeric: 'tabular-nums', flexShrink: 0 }}>
            {done}/{stages.length} · {seconds.toFixed(0)}s
          </span>
        )}
        {!running && failed.length > 0 && <ExclamationCircleFilled style={{ color: token.colorWarning, flexShrink: 0 }} />}
        {hasDetail && (
          <DownOutlined
            style={{ fontSize: 9, flexShrink: 0, transition: `transform 200ms ${EASE}`, transform: open ? 'rotate(0deg)' : 'rotate(-90deg)' }}
          />
        )}
      </button>
      {open && (
        <div
          className="bravo-fade"
          style={{ borderLeft: `2px solid ${token.colorBorderSecondary}`, paddingLeft: token.paddingSM, marginLeft: 3 }}
        >
          <Flex vertical gap={6}>
            {stages.map(stage => (
              <Flex key={stage.key} gap={token.marginXS} align="flex-start">
                <span style={{ width: 14, flexShrink: 0, marginTop: 2, textAlign: 'center', fontSize: token.fontSizeSM }}>
                  {stage.status === 'active' ? (
                    <LoadingOutlined spin style={{ color: token.colorPrimary }} />
                  ) : stage.status === 'done' ? (
                    <CheckCircleFilled style={{ color: token.colorSuccess }} />
                  ) : stage.status === 'failed' ? (
                    <ExclamationCircleFilled style={{ color: token.colorWarning }} />
                  ) : (
                    <span
                      style={{
                        display: 'inline-block',
                        width: 9,
                        height: 9,
                        borderRadius: '50%',
                        border: `1px solid ${token.colorTextQuaternary}`,
                      }}
                    />
                  )}
                </span>
                <Flex vertical style={{ minWidth: 0, flex: 1 }}>
                  <Typography.Text style={{ fontSize: token.fontSizeSM, color: stage.status === 'pending' ? token.colorTextQuaternary : token.colorTextSecondary }}>
                    {stage.label}
                  </Typography.Text>
                  {stage.detail && (
                    <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM - 1, wordBreak: 'break-word' }}>
                      {stage.detail}
                    </Typography.Text>
                  )}
                </Flex>
                {stage.seconds !== null && (
                  <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM - 1, fontVariantNumeric: 'tabular-nums', flexShrink: 0 }}>
                    {stage.seconds.toFixed(1)}s
                  </Typography.Text>
                )}
              </Flex>
            ))}
            {reasoning && (
              <div
                className="bravo-scroll"
                style={{
                  maxHeight: 220,
                  overflowY: 'auto',
                  whiteSpace: 'pre-wrap',
                  fontSize: token.fontSizeSM - 1,
                  lineHeight: 1.6,
                  color: token.colorTextTertiary,
                  fontStyle: 'italic',
                }}
              >
                {reasoning}
              </div>
            )}
          </Flex>
        </div>
      )}
    </Flex>
  );
}

/** "Placed in the editor" and the like - one quiet line with a mark. */
export function StatusLine({ tone, children }: { tone: 'success' | 'info'; children: React.ReactNode }) {
  const token = useTokens();
  return (
    <Flex gap={token.marginXS} align="flex-start">
      {tone === 'success' ? (
        <CheckCircleFilled style={{ color: token.colorSuccess, marginTop: 4, flexShrink: 0 }} />
      ) : (
        <ExclamationCircleFilled style={{ color: token.colorTextQuaternary, marginTop: 4, flexShrink: 0 }} />
      )}
      <Typography.Text style={{ fontSize: token.fontSizeSM + 1, color: token.colorTextSecondary, lineHeight: 1.6 }}>{children}</Typography.Text>
    </Flex>
  );
}

/** A heading over a short list in a reply - "Assumptions", "Still worth checking". */
export function MiniHeading({ children }: { children: React.ReactNode }) {
  const token = useTokens();
  return (
    <Typography.Text strong style={{ fontSize: token.fontSizeSM, color: token.colorTextSecondary }}>
      {children}
    </Typography.Text>
  );
}

export function Bullets({ items }: { items: string[] }) {
  const token = useTokens();
  return (
    <ul style={{ margin: 0, paddingLeft: 18, color: token.colorTextSecondary, fontSize: token.fontSizeSM + 1, lineHeight: 1.6 }}>
      {items.map((item, index) => (
        // eslint-disable-next-line react/no-array-index-key
        <li key={index} style={{ marginBottom: 2 }}>
          <Prose text={item} />
        </li>
      ))}
    </ul>
  );
}

function IconAction({ title, icon, onClick, disabled, pressed }: { title: string; icon: React.ReactNode; onClick: () => void; disabled?: boolean; pressed?: boolean }) {
  const token = useTokens();
  return (
    <Tooltip title={title} mouseEnterDelay={0.4}>
      <Button
        type="text"
        size="small"
        aria-label={title}
        aria-pressed={pressed}
        disabled={disabled}
        icon={icon}
        onClick={onClick}
        style={{ color: pressed ? token.colorPrimary : token.colorTextTertiary, width: 28, height: 28 }}
      />
    </Tooltip>
  );
}

/**
 * The row of small icons under a reply: copy, undo and redo (the latest reply only), try again
 * (one that didn't land), and the thumbs - a thumbs down then offering the likeliest reasons.
 */
export function ActionBar({
  copyText,
  undo,
  retry,
  trace,
  target,
  latest,
}: {
  copyText?: string;
  undo?: { onUndo: () => void; onRedo: () => void; canUndo: boolean; canRedo: boolean } | null;
  retry?: (() => void) | null;
  trace?: TraceRef;
  target?: FeedbackTarget;
  latest: boolean;
}) {
  const token = useTokens();
  const brief = useBrief();
  const [copied, copy] = useCopy();
  const given = useFeedback(trace);
  const [choosing, setChoosing] = useState(false);
  const [other, setOther] = useState<string | null>(null);
  const rate = (rating: 'up' | 'down') => {
    if (!trace || !target) return;
    giveFeedback(trace, target, { rating });
    setChoosing(rating === 'down');
    setOther(null);
  };
  const sendOther = () => {
    if (!trace || !target || !other?.trim()) return;
    giveFeedback(trace, target, { rating: 'down', reason: 'other', comment: other.trim() });
    setOther(null);
    setChoosing(false);
  };
  const thanks =
    given?.status === 'failed' ? "Couldn't send that" : given && !choosing ? `Thanks${given.label ? ` - ${given.label}` : ''}` : null;

  return (
    <Flex vertical gap={token.marginXXS}>
      <Flex align="center" gap={0} className={`bravo-actions${latest ? ' bravo-latest' : ''}`} style={{ marginLeft: -6 }}>
        {copyText && <IconAction title={copied ? 'Copied' : 'Copy SQL'} icon={copied ? <CheckOutlined /> : <CopyOutlined />} onClick={() => copy(copyText)} />}
        {undo && (
          <>
            <IconAction title="Undo - put the editor's SQL back" icon={<UndoOutlined />} onClick={undo.onUndo} disabled={!undo.canUndo} />
            <IconAction title="Redo" icon={<RedoOutlined />} onClick={undo.onRedo} disabled={!undo.canRedo} />
          </>
        )}
        {retry && <IconAction title="Try again" icon={<ReloadOutlined />} onClick={retry} />}
        {FEEDBACK_ENABLED && trace && target && (
          <>
            <IconAction
              title="Helpful"
              icon={given?.rating === 'up' ? <LikeFilled /> : <LikeOutlined />}
              pressed={given?.rating === 'up'}
              onClick={() => rate('up')}
            />
            <IconAction
              title="Not helpful"
              icon={given?.rating === 'down' ? <DislikeFilled /> : <DislikeOutlined />}
              pressed={given?.rating === 'down'}
              onClick={() => (given?.rating === 'down' ? setChoosing(!choosing) : rate('down'))}
            />
          </>
        )}
        {thanks && (
          <Typography.Text className="bravo-fade" type="secondary" ellipsis style={{ fontSize: token.fontSizeSM - 1, marginLeft: 6, maxWidth: 200 }}>
            {thanks}
          </Typography.Text>
        )}
      </Flex>
      {choosing && trace && target && (
        <Flex vertical gap={token.marginXS} className="bravo-rise" style={{ paddingTop: 2 }}>
          <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
            What was wrong?
          </Typography.Text>
          {other === null ? (
            <Flex wrap="wrap" gap={6}>
              {reasonsFor(target, brief).map(reason => (
                <Chip
                  key={reason.id}
                  onClick={() => {
                    giveFeedback(trace, target, { rating: 'down', reason: reason.id, label: reason.label });
                    setChoosing(false);
                  }}
                >
                  {reason.label}
                </Chip>
              ))}
              <Chip onClick={() => setOther('')}>Other…</Chip>
            </Flex>
          ) : (
            <Flex gap={6}>
              <Input
                size="small"
                autoFocus
                maxLength={2000}
                placeholder="Tell us what went wrong"
                value={other}
                onChange={event => setOther(event.target.value)}
                onPressEnter={sendOther}
                onKeyDown={event => {
                  if (event.key === 'Escape') setOther(null);
                }}
                style={{ borderRadius: 999 }}
              />
              <Button size="small" type="primary" shape="round" disabled={!other.trim()} onClick={sendOther}>
                Send
              </Button>
            </Flex>
          )}
        </Flex>
      )}
    </Flex>
  );
}
