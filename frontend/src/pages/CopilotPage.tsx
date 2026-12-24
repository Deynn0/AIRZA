import React from 'react';
import { Trash2 } from 'lucide-react';
import { CopilotChat } from '../components/copilot/CopilotChat';
import { CopilotIcon } from '../components/copilot/CopilotIcon';
import { useCopilot } from '../context/CopilotContext';
import { useLocationContext } from '../context/LocationContext';

export const CopilotPage: React.FC = () => {
  const { location } = useLocationContext();
  const { messages, clearMessages } = useCopilot();

  return (
    <div className="copilot-page">
      <div className="copilot-page__header">
        <div className="copilot-page__title">
          <div className="copilot-page__badge">
            <CopilotIcon size={20} />
          </div>
          <div>
            <h1>AIRZA Copilot</h1>
            <p>
              Location-aware air quality assistant for <strong>{location.name}</strong>
            </p>
          </div>
        </div>

        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={clearMessages}
          disabled={messages.length === 0}
        >
          <Trash2 size={14} />
          <span>Clear</span>
        </button>
      </div>

      <div className="copilot-page__body">
        <CopilotChat variant="full" />
      </div>
    </div>
  );
};
