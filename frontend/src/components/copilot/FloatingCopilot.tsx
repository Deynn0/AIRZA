import React from 'react';
import { Maximize2, Trash2, X } from 'lucide-react';
import { useCopilot } from '../../context/CopilotContext';
import { useLocationContext } from '../../context/LocationContext';
import { CopilotChat } from './CopilotChat';
import { CopilotIcon } from './CopilotIcon';

interface FloatingCopilotProps {
  onExpand: () => void;
}

export const FloatingCopilot: React.FC<FloatingCopilotProps> = ({ onExpand }) => {
  const { location } = useLocationContext();
  const { messages, floatingOpen, setFloatingOpen, clearMessages } = useCopilot();

  const handleExpand = () => {
    setFloatingOpen(false);
    onExpand();
  };

  return (
    <div className="floating-copilot-root">
      {floatingOpen && (
        <section
          className="floating-copilot-window"
          aria-label="AIRZA Copilot chat"
          role="dialog"
        >
          <header className="floating-copilot-header">
            <div className="floating-copilot-header__title">
              <CopilotIcon size={18} />
              <div>
                <strong>AIRZA Copilot</strong>
                <span>{location.name}</span>
              </div>
            </div>

            <div className="floating-copilot-header__actions">
              {messages.length > 0 && (
                <button
                  type="button"
                  className="floating-copilot-icon-btn"
                  onClick={clearMessages}
                  title="Clear conversation"
                  aria-label="Clear conversation"
                >
                  <Trash2 size={15} />
                </button>
              )}
              <button
                type="button"
                className="floating-copilot-icon-btn"
                onClick={handleExpand}
                title="Expand to full page"
                aria-label="Expand to full page"
              >
                <Maximize2 size={15} />
              </button>
              <button
                type="button"
                className="floating-copilot-icon-btn"
                onClick={() => setFloatingOpen(false)}
                title="Close chat"
                aria-label="Close chat"
              >
                <X size={16} />
              </button>
            </div>
          </header>

          <CopilotChat variant="widget" />
        </section>
      )}

      <button
        type="button"
        className={`floating-copilot-fab ${floatingOpen ? 'is-open' : ''}`}
        onClick={() => setFloatingOpen((prev) => !prev)}
        aria-label={floatingOpen ? 'Close AIRZA Copilot' : 'Open AIRZA Copilot'}
        title="AIRZA Copilot"
      >
        {floatingOpen ? <X size={22} /> : <CopilotIcon size={24} />}
      </button>
    </div>
  );
};
