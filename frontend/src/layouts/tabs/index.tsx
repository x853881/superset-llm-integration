import React, { useLayoutEffect, useState } from 'react';
import { Flex, Typography } from 'antd';
import { components } from '@apache-superset/core';
import { DEFAULT_SEGMENT } from '../../tabState';
import { EmptyWorkflow } from '../../components/EmptyWorkflow';
import { defineLayout, LayoutProps } from '../layout';
import type { PanelModel, WorkflowView } from '../layout';
import { useTokens } from '../../components/primitives';
import { FlowingResponse } from './FlowingResponse';
import { WorkflowTabs } from './WorkflowTabs';
import { Conversation } from './Conversation';

/** Alpha's tabs. Refine and Accelerate both belong to the panel's Refine workflow, so which of the
 * two is showing is kept here. Describe has none: Break it down, under the editor, covers it. */
type AlphaTab = 'ask' | 'refine' | 'accelerate' | 'fix';
const TABS: AlphaTab[] = ['ask', 'refine', 'accelerate', 'fix'];

/** The SQL Lab tabs Alpha has been shown for. Alpha opens each tab on Ask, not on the panel's
 * default (`DEFAULT_SEGMENT`, which the other layouts keep) - but only the first time, so a tab the
 * user moved stays where they left it. */
const OPENED = new Set<string>();

/** The SQL Lab tabs whose Refine workflow is showing as Accelerate rather than Refine. */
const ON_ACCELERATE = new Set<string>();

/**
 * Ask, Refine, Accelerate and Fix as tabs, one on screen at a time - the panel's first layout and its
 * default. Ask and Refine are prompting (`Conversation`); Refine changes only what it's asked to of
 * the editor's SQL. Clicking Accelerate or Fix runs it there and then (see
 * `select`). What the assistant knows about the database is under the header's ⋯ menu
 * (`schemaBarInMenu`), not here.
 */
function TabsLayout({ model }: LayoutProps) {
  const token = useTokens();
  const [, redraw] = useState(0);
  const { workflows } = model;
  const askHidden = workflows.ask.hidden;
  const shown = TABS.filter(tab => tab !== 'ask' || !askHidden);
  const opening = !OPENED.has(model.tabKey) && model.focused === DEFAULT_SEGMENT && !askHidden;
  useLayoutEffect(() => {
    if (OPENED.has(model.tabKey)) return;
    OPENED.add(model.tabKey);
    if (model.focused === DEFAULT_SEGMENT && !askHidden) model.focus('ask');
    // Only on a tab's first showing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [model.tabKey]);
  // Should anything still move the panel to Describe, or to Ask while it's hidden, Refine is shown
  // instead of a workflow with no tab.
  const focused: AlphaTab = opening
    ? 'ask'
    : (model.focused === 'ask' && !askHidden) || model.focused === 'fix'
      ? model.focused
      : ON_ACCELERATE.has(model.tabKey)
        ? 'accelerate'
        : 'refine';
  const accelerate = model.flowing.accelerateStatus;
  const tabs: Record<AlphaTab, WorkflowView> = {
    ask: { ...workflows.ask, running: workflows.ask.running || (model.conversation.sending && !model.flowing.refineRunning) },
    refine: {
      ...workflows.refine,
      hint: 'Change only what you ask for in the SQL in the editor',
      running: model.flowing.refineRunning,
      unread: false,
    },
    accelerate: {
      ...workflows.refine,
      label: 'Accelerate',
      hint: 'A faster query that returns the same result - runs as soon as you click',
      running: Boolean(accelerate?.running),
      // Accelerate only runs when its tab is clicked, so a result arriving elsewhere isn't its own.
      unread: false,
    },
    fix: workflows.fix,
  };

  /** Opening the Accelerate tab is asking for a faster version - unless one for this SQL is on show
   * already, or it can't run now; opening the Fix tab is asking for the errors to be fixed. */
  const select = (tab: AlphaTab) => {
    if (tab === 'accelerate') ON_ACCELERATE.add(model.tabKey);
    else if (tab === 'refine') ON_ACCELERATE.delete(model.tabKey);
    redraw(n => n + 1);
    model.focus(tab === 'accelerate' ? 'refine' : tab);
    if (tab === 'accelerate' && accelerate && !accelerate.disabled && !accelerate.running && !accelerate.current) {
      model.flowing.runAccelerate();
    }
    if (tab === 'fix') model.flowing.runFix();
  };

  return (
    <>
      <WorkflowTabs value={focused} onChange={select} workflows={tabs} segments={shown} />
      {focused === 'ask' || focused === 'refine' ? (
        // Ask and Refine are prompting, which scrolls itself and drops its box to the foot.
        <>
          {model.error && <div style={{ padding: `0 ${token.paddingSM}px` }}>{model.error}</div>}
          <Conversation
            key={focused}
            tabKey={model.tabKey}
            conversation={model.conversation}
            refine={focused === 'refine'}
          />
        </>
      ) : (
        // Accelerate and Fix read the same way as Ask, and are spaced as `Conversation` spaces it:
        // the progress kept once the call lands, the result under it, and the one scrollbar.
        <Flex vertical style={{ flex: 1, minHeight: 0, padding: `0 ${token.paddingSM}px ${token.paddingSM}px` }}>
          <FlowingResponse running={tabs[focused].running} style={{ padding: `${token.paddingSM}px 0` }}>
            {model.error}
            {focused === 'accelerate'
              ? model.flowing.sqlErrors
                ? <FixFirst onFix={() => select('fix')} />
                : model.flowing.accelerate ?? <AccelerateEmpty action={accelerate} run={model.flowing.runAccelerate} askHidden={askHidden} />
              : model.flowing.fix}
          </FlowingResponse>
        </Flex>
      )}
      {model.footer(false)}
    </>
  );
}

/** The Accelerate tab while the editor's SQL has errors: speeding up a query that doesn't work would
 * mean the model fixing it along the way, so it doesn't run - the errors are the Fix tab's job. */
function FixFirst({ onFix }: { onFix: () => void }) {
  return (
    <components.Alert type="warning" showIcon closable={false}>
      <Typography.Text strong>SQL error - fix it first.</Typography.Text> Accelerate runs once the query in the editor has no
      errors. <Typography.Link onClick={onFix}>Go to Fix</Typography.Link>
    </components.Alert>
  );
}

/** The Accelerate tab with nothing run yet - say, the panel reopened on it, which shouldn't call the
 * model by itself. */
function AccelerateEmpty({
  action,
  run,
  askHidden,
}: {
  action: PanelModel['flowing']['accelerateStatus'];
  run: () => void;
  askHidden: boolean;
}) {
  if (!action) {
    return (
      <EmptyWorkflow
        next={`Type or paste some SQL in the editor${askHidden ? '' : ' (or ask for some on the Ask tab)'}, then click Accelerate.`}
      >
        There is no SQL in the editor to speed up yet.
      </EmptyWorkflow>
    );
  }
  return (
    <EmptyWorkflow next="Clicking the Accelerate tab asks for a faster version of the query in the editor.">
      {action.disabled ? (
        'Accelerate can run once the call in progress has finished.'
      ) : (
        <Typography.Link onClick={run}>Accelerate this query</Typography.Link>
      )}
    </EmptyWorkflow>
  );
}

export default defineLayout({
  id: 'tabs',
  name: 'Tabs',
  description: 'Ask, Refine, Accelerate and Fix as tabs, one on screen at a time; the Accelerate tab runs as soon as it is clicked.',
  schemaBarInMenu: true,
  Component: TabsLayout,
});
