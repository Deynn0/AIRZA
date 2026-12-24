import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, RotateCcw, Send, Trash2 } from 'lucide-react';
import { DEFAULT_SUGGESTIONS, useCopilot } from '../../context/CopilotContext';
import { useLocationContext } from '../../context/LocationContext';
import { CopilotIcon } from './CopilotIcon';

interface CopilotChatProps {
  variant?: 'full' | 'widget';
  showClearInBar?: boolean;
}

export const CopilotChat: React.FC<CopilotChatProps> = ({
  variant = 'full',
  showClearInBar = false,
}) => {
  const { location } = useLocationContext();
  const { messages, sending, sendMessage, retryMessage, clearMessages } = useCopilot();
  const [input, setInput] = useState('');
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;
    setInput('');
    void sendMessage(text);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      const text = input.trim();
      if (!text || sending) return;
      setInput('');
      void sendMessage(text);
    }
  };

  const latestSuggestions =
    [...messages]
      .reverse()
      .find((m) => m.role === 'assistant' && m.suggestedFollowups?.length)
      ?.suggestedFollowups ?? DEFAULT_SUGGESTIONS;

  return (
    <div className={`copilot-chat copilot-chat--${variant}`}>
      <div className="copilot-messages" role="log" aria-live="polite">
        {messages.length === 0 ? (
          <div className="copilot-empty">
            <div className="copilot-empty__icon">
              <CopilotIcon size={variant === 'full' ? 24 : 20} />
            </div>
            <h3>Ask AIRZA Copilot</h3>
            <p>
              Get clear answers on current AQI, cleanest outdoor hours, windows, purifiers, and
              exposure for <strong>{location.name}</strong>.
            </p>
          </div>
        ) : (
          messages.map((msg) => {
            const isUser = msg.role === 'user';
            return (
              <div
                key={msg.id}
                className={`copilot-row ${isUser ? 'copilot-row--user' : 'copilot-row--bot'}`}
              >
                {!isUser && (
                  <div
                    className={`copilot-avatar ${msg.error ? 'copilot-avatar--error' : ''}`}
                    aria-hidden="true"
                  >
                    {msg.error ? <AlertCircle size={15} /> : <CopilotIcon size={15} />}
                  </div>
                )}

                <div
                  className={`copilot-bubble ${
                    isUser
                      ? 'copilot-bubble--user'
                      : msg.error
                      ? 'copilot-bubble--error'
                      : 'copilot-bubble--bot'
                  }`}
                >
                  <div className="copilot-bubble__text">{msg.content}</div>
                  {msg.error && msg.retryPrompt && (
                    <button
                      type="button"
                      className="copilot-retry-btn"
                      onClick={() => void retryMessage(msg.id, msg.retryPrompt!)}
                      disabled={sending}
                    >
                      <RotateCcw size={13} />
                      <span>Retry</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}

        {sending && (
          <div className="copilot-row copilot-row--bot">
            <div className="copilot-avatar" aria-hidden="true">
              <CopilotIcon size={15} />
            </div>
            <div className="copilot-bubble copilot-bubble--bot copilot-typing" aria-label="Typing">
              <span className="copilot-dot" />
              <span className="copilot-dot" />
              <span className="copilot-dot" />
            </div>
          </div>
        )}

        <div ref={endRef} />
      </div>

      <div className="copilot-suggestions" aria-label="Suggested questions">
        {latestSuggestions.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="copilot-chip"
            disabled={sending}
            onClick={() => void sendMessage(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>

      <form className="copilot-input-bar" onSubmit={handleSubmit}>
        <input
          ref={inputRef}
          type="text"
          className="copilot-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={`Ask about ${location.name}...`}
          disabled={sending}
          maxLength={2000}
          aria-label="Message AIRZA Copilot"
        />
        {showClearInBar && messages.length > 0 && (
          <button
            type="button"
            className="btn btn-secondary btn-sm copilot-clear-inline"
            onClick={clearMessages}
            title="Clear conversation"
          >
            <Trash2 size={14} />
          </button>
        )}
        <button
          type="submit"
          className="btn btn-primary copilot-send-btn"
          disabled={sending || !input.trim()}
          aria-label="Send message"
        >
          <Send size={15} />
          {variant === 'full' && <span>Send</span>}
        </button>
      </form>
    </div>
  );
};
