import React, { useState } from 'react';
import { Button, Flex, Input, Tooltip } from 'antd';
import type { TextAreaRef } from 'antd/es/input/TextArea';
import ArrowUpOutlined from '@ant-design/icons/ArrowUpOutlined';
import { SquareIcon, useTokens } from '../../components/primitives';
import { EASE } from './parts';

export interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  /** One of the chat's own calls is running: the send button is Stop. */
  running: boolean;
  /** Something else is running - sending waits for it. */
  blocked: boolean;
  placeholder: string;
  inputRef: React.Ref<TextAreaRef>;
  /** Taller, on the empty panel. */
  roomy: boolean;
}

/** The box to type in - Enter sends, Shift+Enter is a new line. */
export function Composer({
  value,
  onChange,
  onSend,
  onStop,
  running,
  blocked,
  placeholder,
  inputRef,
  roomy,
}: ComposerProps) {
  const token = useTokens();
  const [focused, setFocused] = useState(false);
  const empty = value.trim() === '';
  return (
    <div
      className="bravo-composer"
      onMouseDown={event => {
        const target = event.target as HTMLElement;
        if (!target.closest('button') && target.tagName !== 'TEXTAREA') {
          event.preventDefault();
          (inputRef as React.RefObject<TextAreaRef>)?.current?.focus();
        }
      }}
      style={{
        border: `1px solid ${focused ? token.colorPrimaryBorderHover : token.colorBorder}`,
        borderRadius: 22,
        background: token.colorBgContainer,
        boxShadow: focused
          ? `0 0 0 3px ${token.colorPrimaryBg}, 0 4px 16px rgba(0, 0, 0, 0.06)`
          : '0 2px 12px rgba(0, 0, 0, 0.05)',
        transition: `border-color 160ms ease, box-shadow 220ms ${EASE}`,
        padding: `${token.paddingXS}px ${token.paddingXS}px ${token.paddingXS}px ${token.paddingSM}px`,
        cursor: 'text',
      }}
    >
      <Flex align="flex-end" gap={token.marginXS}>
        <Input.TextArea
          ref={inputRef}
          variant="borderless"
          value={value}
          placeholder={placeholder}
          autoSize={{ minRows: roomy ? 2 : 1, maxRows: 9 }}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onChange={event => onChange(event.target.value)}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              onSend();
            }
          }}
          aria-label="Message the assistant"
          style={{ flex: 1, padding: `${token.paddingXXS + 2}px 0`, fontSize: token.fontSize, lineHeight: 1.55 }}
        />
        {running ? (
          <Tooltip title="Stop">
            <Button
              shape="circle"
              aria-label="Stop"
              onClick={onStop}
              icon={<SquareIcon style={{ fontSize: 11 }} />}
              style={{ flexShrink: 0, width: 34, height: 34, background: token.colorText, borderColor: token.colorText, color: token.colorBgContainer }}
            />
          </Tooltip>
        ) : (
          <Tooltip title={blocked ? 'Waiting for another request to finish' : empty ? null : 'Send (Enter)'}>
            <Button
              type="primary"
              shape="circle"
              aria-label="Send"
              disabled={empty || blocked}
              onClick={onSend}
              icon={<ArrowUpOutlined />}
              style={{ flexShrink: 0, width: 34, height: 34, transition: `transform 160ms ${EASE}, background 160ms ease` }}
            />
          </Tooltip>
        )}
      </Flex>
    </div>
  );
}
