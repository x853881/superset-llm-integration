import React from 'react';
import { Button, Flex, Tooltip, Typography } from 'antd';
import CheckOutlined from '@ant-design/icons/CheckOutlined';
import ToolOutlined from '@ant-design/icons/ToolOutlined';
import { Callout, Flag, ToneIcon, useTokens } from '../../components/primitives';
import { Prose } from '../../components/Prose';
import { costChange, fasterSqlOf } from '../../components/AccelerateCard';
import { useWording } from '../../verbosity';
import type { SqlError } from '../../sqlFixResult';
import type { ChatView } from '../layout';
import type { AssistantTurn, Reply } from './transcript';
import { ActionBar, Bullets, Chip, CodeBlock, DiffBlock, MiniHeading, Paragraphs, StatusLine, TypingDots, WorkLog } from './parts';

export function UserMessage({ text }: { text: string }) {
  const token = useTokens();
  return (
    <Flex justify="flex-end" className="bravo-rise">
      <div
        style={{
          maxWidth: '85%',
          padding: `${token.paddingXS + 1}px ${token.paddingSM + 2}px`,
          borderRadius: 18,
          borderBottomRightRadius: 6,
          background: token.colorFillSecondary,
          color: token.colorText,
          fontSize: token.fontSize,
          lineHeight: 1.55,
          whiteSpace: 'pre-wrap',
          wordBreak: 'break-word',
        }}
      >
        {text}
      </div>
    </Flex>
  );
}

export interface AssistantMessageProps {
  turn: AssistantTurn;
  reply: Reply;
  /** The last turn: its actions act on the editor's SQL now, and its options can be clicked. */
  latest: boolean;
  chat: ChatView;
  /** Starts a fix as a turn of its own - from Accelerate's "fix it first". */
  startFix: () => void;
  pick: (index: number, option: string) => void;
}

export function AssistantMessage(props: AssistantMessageProps) {
  const { turn } = props;
  const token = useTokens();
  return (
    <Flex vertical gap={token.marginSM} className="bravo-rise" style={{ minWidth: 0 }}>
      {turn.kind === 'note' ? <Note {...props} /> : turn.kind === 'sql' ? <SqlReply {...props} /> : turn.kind === 'accelerate' ? <AccelerateReply {...props} /> : <FixReply {...props} />}
    </Flex>
  );
}

function lines(sql: string) {
  const count = sql.trim().split('\n').length;
  return `${count} ${count === 1 ? 'line' : 'lines'}`;
}

/** "Draft ready. 12 lines placed in the editor. Read it over, then press Run." - Alpha's words. */
function PlacedLine({ sql, updated }: { sql: string; updated: boolean }) {
  const say = useWording();
  return (
    <StatusLine tone="success">
      <Typography.Text strong style={{ fontSize: 'inherit', color: 'inherit' }}>
        {updated ? 'Query updated.' : 'Draft ready.'}
      </Typography.Text>{' '}
      {lines(sql)} {say('placed in the editor. Read it over, then press Run.', 'in the editor - check, then Run.')}
    </StatusLine>
  );
}

/** A call that didn't land: stopped, or failed with the panel's error. */
function Unlanded({ reply, retry }: { reply: Reply; retry: (() => void) | null }) {
  const token = useTokens();
  if (reply.status === 'error') {
    return (
      <Flex vertical gap={token.marginXS}>
        <Callout tone="error">
          <Typography.Text style={{ fontSize: token.fontSizeSM + 1 }}>
            <Typography.Text strong style={{ fontSize: 'inherit' }}>
              Something went wrong.
            </Typography.Text>{' '}
            {reply.error}
          </Typography.Text>
        </Callout>
        <ActionBar retry={retry} latest />
      </Flex>
    );
  }
  return (
    <Flex vertical gap={token.marginXXS}>
      <Typography.Text type="secondary" style={{ fontStyle: 'italic' }}>
        Stopped - nothing was changed in the editor.
      </Typography.Text>
      <ActionBar retry={retry} latest />
    </Flex>
  );
}

function SqlReply({ turn, reply, latest, chat, pick }: AssistantMessageProps) {
  const token = useTokens();
  const say = useWording();
  const running = reply.status === 'running' || reply.status === 'pending';
  const retry = latest && turn.retry && chat.canSend ? () => (turn.retry!.mode === 'ask' ? chat.ask(turn.retry!.text) : chat.followUp(turn.retry!.text)) : null;
  const streamedSummary = reply.progress?.text.sqlDetailedDescription ?? '';
  const log = reply.status !== 'pending' && (
    <WorkLog progress={reply.progress} running={running} startedAt={reply.startedAt} finishedAt={reply.finishedAt} />
  );

  if (running) {
    return (
      <>
        {log || <TypingDots />}
        {streamedSummary && <Paragraphs text={streamedSummary} streaming />}
      </>
    );
  }
  if (!reply.sql) return <>{log}<Unlanded reply={reply} retry={retry} /></>;

  const { display, before, after } = reply.sql;
  const result = display.result!;
  if (result.status === 'ClarificationsRequired') {
    const specific = result.specificClarificationsNeeded;
    const picked = turn.answered ?? (latest ? chat.clarifications?.picked ?? {} : {});
    return (
      <>
        {log}
        <Paragraphs
          text={`I need a bit more to go on before writing the SQL - ${say('nothing has been written to the editor yet.', 'no SQL written yet.')}${
            latest ? (specific.length > 0 ? ` ${specific.length > 1 ? 'Pick an option for each question' : 'Pick an option'}, or answer in the box below.` : ' Answer in the box below.') : ''
          }`}
        />
        {specific.map((clarification, index) => (
          <Flex vertical gap={token.marginXS} key={clarification.question}>
            <Typography.Text strong style={{ lineHeight: 1.55 }}>
              {clarification.question}
            </Typography.Text>
            <Flex wrap="wrap" gap={6}>
              {clarification.options.map(option => (
                <Chip
                  key={option}
                  selected={picked[index] === option}
                  disabled={!latest || !chat.canSend || turn.answered !== undefined}
                  onClick={() => pick(index, option)}
                  icon={picked[index] === option ? <CheckOutlined /> : undefined}
                  style={{ fontSize: token.fontSize - 1, padding: `6px ${token.paddingSM}px` }}
                >
                  {option}
                </Chip>
              ))}
            </Flex>
          </Flex>
        ))}
        {specific.length === 0 &&
          result.generalClarificationsNeeded.map(question => (
            <Typography.Text strong key={question} style={{ lineHeight: 1.55 }}>
              {question}
            </Typography.Text>
          ))}
      </>
    );
  }

  if (result.status === 'Failure') {
    return (
      <>
        {log}
        <Callout tone="error">
          <Typography.Text style={{ fontSize: token.fontSizeSM + 1, lineHeight: 1.6 }}>
            <Typography.Text strong style={{ fontSize: 'inherit' }}>
              I couldn't answer this.
            </Typography.Text>{' '}
            <Prose text={result.failureMessage || 'No SQL has been written.'} />
          </Typography.Text>
        </Callout>
        {result.whatWasTriedOnFailure.length > 0 && (
          <Flex vertical gap={2}>
            <MiniHeading>What I looked at</MiniHeading>
            <Bullets items={result.whatWasTriedOnFailure} />
          </Flex>
        )}
        {result.suggestionsForFixingOnFailure.length > 0 && (
          <Flex vertical gap={2}>
            <MiniHeading>What you could try</MiniHeading>
            <Bullets items={result.suggestionsForFixingOnFailure} />
          </Flex>
        )}
        <ActionBar retry={retry} trace={result.trace} target="sql-failure" latest={latest} />
      </>
    );
  }

  const refinement = display.type === 'refine' || (before.trim() !== '' && before.trim() !== after.trim() && display.type !== 'generate');
  const showDiff = refinement && before.trim() !== '';
  return (
    <>
      {log}
      {showDiff ? <DiffBlock before={before} after={after} /> : <CodeBlock sql={after || result.sqlText} />}
      {result.sqlDetailedDescription && <Paragraphs text={result.sqlDetailedDescription} />}
      {result.changes && result.changes.length > 0 && (
        <Flex vertical gap={2}>
          <MiniHeading>What changed</MiniHeading>
          <Bullets items={result.changes.map(change => (change.why ? `${change.summary} - ${change.why}` : change.summary))} />
        </Flex>
      )}
      {result.tablesUsed.length > 0 && (
        <Flex wrap="wrap" gap={4} align="center">
          <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM, marginRight: 2 }}>
            Tables
          </Typography.Text>
          {result.tablesUsed.map(table => (
            <span
              key={table}
              style={{
                fontFamily: token.fontFamilyCode,
                fontSize: token.fontSizeSM - 1,
                padding: '1px 7px',
                borderRadius: 6,
                background: token.colorFillTertiary,
                color: token.colorTextSecondary,
              }}
            >
              {table}
            </span>
          ))}
        </Flex>
      )}
      {result.assumptionsMade.length > 0 && (
        <Callout tone="warning" gap={2} style={{ borderRadius: token.borderRadiusLG }}>
          <MiniHeading>Assumptions I made - check these</MiniHeading>
          <Bullets items={result.assumptionsMade} />
        </Callout>
      )}
      <PlacedLine sql={after || result.sqlText} updated={refinement} />
      <ActionBar
        copyText={after || result.sqlText}
        undo={latest ? { onUndo: chat.undo, onRedo: chat.redo, canUndo: chat.canUndo, canRedo: chat.canRedo } : null}
        trace={result.trace}
        target="sql"
        latest={latest}
      />
    </>
  );
}

const VERDICT_WORDS = {
  MayDiffer: 'May return different results',
  Unverified: 'No difference found by the checks - which is not proof that nothing changes.',
};

function AccelerateReply({ reply, latest, chat }: AssistantMessageProps) {
  const token = useTokens();
  const say = useWording();
  const running = reply.status === 'running' || reply.status === 'pending';
  const retry = latest && chat.canSend ? chat.runAccelerate : null;
  const log = reply.status !== 'pending' && (
    <WorkLog progress={reply.progress} running={running} startedAt={reply.startedAt} finishedAt={reply.finishedAt} idleLabel="Planning the query" />
  );
  if (running) {
    const explanation = reply.progress?.text.explanation ?? '';
    return (
      <>
        {log || <TypingDots />}
        {explanation && <Paragraphs text={explanation} streaming />}
      </>
    );
  }
  if (!reply.accelerate) return <>{log}<Unlanded reply={reply} retry={retry} /></>;

  const { result, sql: original, applied } = reply.accelerate;
  const faster = fasterSqlOf(result);
  const mayDiffer = faster !== null && result.check.verdict === 'MayDiffer';
  const cost = costChange(result.check.originalCost, result.check.rewrittenCost);
  const findings = result.check.findings.map(finding => finding.message);
  return (
    <>
      {log}
      {faster && <DiffBlock before={original} after={faster} label="Faster version" />}
      {result.explanation && <Paragraphs text={result.explanation} />}
      {cost && (
        <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM + 1 }}>
          Estimated cost {cost}
          {result.check.costUnit ? ` (${result.check.costUnit})` : ''}
        </Typography.Text>
      )}
      {mayDiffer && (
        <Callout tone="warning" gap={2} style={{ borderRadius: token.borderRadiusLG }}>
          <MiniHeading>{VERDICT_WORDS.MayDiffer}</MiniHeading>
          {findings.length > 0 ? (
            <Bullets items={findings} />
          ) : (
            <Typography.Text style={{ fontSize: token.fontSizeSM + 1 }}>
              Something the checks can see would change what the query returns.
            </Typography.Text>
          )}
        </Callout>
      )}
      {mayDiffer && !applied ? (
        <Flex align="center" gap={token.marginXS} wrap="wrap">
          <Button type="primary" shape="round" icon={<CheckOutlined />} disabled={!latest || !chat.canSend} onClick={chat.applyFaster}>
            Apply anyway
          </Button>
          <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
            {say('The editor is unchanged until you apply it.', 'Editor unchanged until applied.')}
          </Typography.Text>
        </Flex>
      ) : faster ? (
        <>
          {result.check.verdict === 'Unverified' && (
            <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
              {say(VERDICT_WORDS.Unverified, 'The checks found no difference - not proof.')}
            </Typography.Text>
          )}
          <PlacedLine sql={faster} updated />
        </>
      ) : (
        <StatusLine tone="info">
          {result.check.verdict === 'Invalid'
            ? 'No faster version passed its checks - the editor is unchanged.'
            : 'No faster version found - the editor is unchanged.'}
        </StatusLine>
      )}
      <ActionBar
        copyText={faster ?? undefined}
        undo={latest && faster ? { onUndo: chat.undo, onRedo: chat.redo, canUndo: chat.canUndo, canRedo: chat.canRedo } : null}
        trace={result.trace}
        target="accelerate"
        latest={latest}
      />
    </>
  );
}

const MAX_LISTED_ERRORS = 4;

function ErrorsCard({ errors }: { errors: SqlError[] }) {
  const token = useTokens();
  const say = useWording();
  const sources = new Set(errors.map(error => error.source));
  return (
    <Callout tone="error" tinted gap={4} style={{ borderRadius: token.borderRadiusLG }}>
      <Flex align="center" gap={6}>
        <ToneIcon tone="error" style={{ fontSize: token.fontSizeSM }} />
        <Typography.Text strong style={{ fontSize: token.fontSizeSM + 1 }}>
          {errors.length === 1 ? '1 problem in this query' : `${errors.length} problems in this query`}
        </Typography.Text>
      </Flex>
      {errors.slice(0, MAX_LISTED_ERRORS).map((error, index) => (
        // eslint-disable-next-line react/no-array-index-key
        <Typography.Text key={index} style={{ fontSize: token.fontSizeSM, wordBreak: 'break-word' }}>
          {error.line !== undefined && (
            <span style={{ fontFamily: token.fontFamilyCode, color: token.colorTextTertiary, marginRight: 6 }}>line {error.line}</span>
          )}
          {error.message}
        </Typography.Text>
      ))}
      {errors.length > MAX_LISTED_ERRORS && (
        <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
          and {errors.length - MAX_LISTED_ERRORS} more
        </Typography.Text>
      )}
      <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM - 1 }}>
        {sources.has('query')
          ? say('Reported by the database when the query last ran.', "From the database's last run.")
          : sources.has('parser')
            ? say(
                'Found by parsing the SQL — this database has no SQL validator in Superset, so only syntax is checked until it runs.',
                'Syntax only - no validator for this database.',
              )
            : say("Reported by Superset's SQL validator — the same errors marked in the editor's gutter.", "From Superset's SQL validator.")}
      </Typography.Text>
    </Callout>
  );
}

function FixReply({ turn, reply, latest, chat }: AssistantMessageProps) {
  const token = useTokens();
  const running = reply.status === 'running' || reply.status === 'pending';
  const retry = latest && chat.canSend && chat.problems.length > 0 ? chat.fix : null;
  const log = reply.status !== 'pending' && (
    <WorkLog progress={reply.progress} running={running} startedAt={reply.startedAt} finishedAt={reply.finishedAt} idleLabel="Reading the error" />
  );
  const errors = turn.errors ?? [];
  if (running) {
    return (
      <>
        {errors.length > 0 && <ErrorsCard errors={errors} />}
        {log || <TypingDots />}
        {reply.progress?.text.problemSummary && <Paragraphs text={reply.progress.text.problemSummary} streaming />}
      </>
    );
  }
  if (!reply.fix) {
    return (
      <>
        {errors.length > 0 && <ErrorsCard errors={errors} />}
        {log}
        <Unlanded reply={reply} retry={retry} />
      </>
    );
  }
  const { result, sql: original, applied } = reply.fix;
  const fixed = applied && result.status === 'Fixed';
  const confidence = result.confidence.trim();
  return (
    <>
      {errors.length > 0 && <ErrorsCard errors={errors} />}
      {log}
      {result.problemSummary && <Paragraphs text={result.problemSummary} />}
      {result.cause && <Paragraphs text={result.cause} secondary />}
      {fixed && <DiffBlock before={original} after={result.fixedSql} label="The fix" />}
      {result.fixExplanation && <Paragraphs text={result.fixExplanation} />}
      {result.remainingRisks.length > 0 && (
        <Callout tone="warning" gap={2} style={{ borderRadius: token.borderRadiusLG }}>
          <MiniHeading>Still worth checking</MiniHeading>
          <Bullets items={result.remainingRisks} />
        </Callout>
      )}
      {fixed ? (
        <>
          {confidence && (
            <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
              Confidence: {confidence.toLowerCase()}
            </Typography.Text>
          )}
          <PlacedLine sql={result.fixedSql} updated />
        </>
      ) : result.status === 'Failure' ? (
        <Flag tone="warning">{result.failureMessage || "The error couldn't be explained."}</Flag>
      ) : (
        <StatusLine tone="info">No fix found - the editor is unchanged.</StatusLine>
      )}
      <ActionBar
        copyText={fixed ? result.fixedSql : undefined}
        undo={latest && fixed ? { onUndo: chat.undo, onRedo: chat.redo, canUndo: chat.canUndo, canRedo: chat.canRedo } : null}
        retry={!fixed ? retry : null}
        trace={result.trace}
        target="fix"
        latest={latest}
      />
    </>
  );
}

function Note({ turn, latest, chat, startFix }: AssistantMessageProps) {
  const token = useTokens();
  const say = useWording();
  if (turn.note === 'explain') {
    return (
      <Paragraphs
        text={say(
          "I've opened Break it down under the editor. It walks through the query part by part - hover a section to highlight its lines.",
          'Opened Break it down under the editor.',
        )}
      />
    );
  }
  if (turn.note === 'no-sql' && chat.askHidden) {
    return (
      <Paragraphs
        text={say(
          "There's no SQL in the editor yet. Type or paste a query into the editor, and I can change it, speed it up or fix it.",
          'No SQL in the editor yet - write some first.',
        )}
      />
    );
  }
  if (turn.note === 'no-sql') {
    return (
      <Paragraphs
        text={say(
          "There's no SQL in the editor yet. Ask me a question in plain English and I'll write some, or type or paste a query into the editor.",
          'No SQL in the editor yet - ask me a question first.',
        )}
      />
    );
  }
  if (turn.note === 'no-errors') {
    return (
      <Paragraphs
        text={say(
          "Nothing is reported against the SQL in the editor right now. Errors show up as you type - from Superset's SQL validator, or from parsing the SQL where the database has none - and as soon as a run comes back rejected.",
          "No problems with the editor's SQL.",
        )}
      />
    );
  }
  return (
    <Flex vertical gap={token.marginSM}>
      <Callout tone="warning" style={{ borderRadius: token.borderRadiusLG }}>
        <Typography.Text style={{ fontSize: token.fontSizeSM + 1, lineHeight: 1.6 }}>
          <Typography.Text strong style={{ fontSize: 'inherit' }}>
            SQL error - fix it first.
          </Typography.Text>{' '}
          Accelerate runs once the query in the editor has no errors.
        </Typography.Text>
      </Callout>
      {latest && chat.problems.length > 0 && (
        <Tooltip title="Explain and correct the errors on the editor's SQL">
          <Button shape="round" icon={<ToolOutlined />} disabled={!chat.canSend} onClick={startFix} style={{ alignSelf: 'flex-start' }}>
            Fix the errors
          </Button>
        </Tooltip>
      )}
    </Flex>
  );
}
