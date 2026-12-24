import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react';
import { copilotApi, type CopilotHistoryMessage } from '../api/copilotApi';
import { useAuth } from './AuthContext';
import { useLocationContext } from './LocationContext';

export interface CopilotChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  error?: boolean;
  retryPrompt?: string;
  suggestedFollowups?: string[];
}

interface CopilotContextValue {
  messages: CopilotChatMessage[];
  sending: boolean;
  floatingOpen: boolean;
  setFloatingOpen: React.Dispatch<React.SetStateAction<boolean>>;
  sendMessage: (rawText: string) => Promise<void>;
  retryMessage: (messageId: string, prompt: string) => Promise<void>;
  clearMessages: () => void;
}

const DEFAULT_SUGGESTIONS = [
  'What is the air quality right now?',
  'Best time to go out today?',
  'Should I open my windows?',
  'Nearest monitoring stations',
];

const CopilotContext = createContext<CopilotContextValue | null>(null);

export const CopilotProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { location } = useLocationContext();
  const { user } = useAuth();

  const [messages, setMessages] = useState<CopilotChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [floatingOpen, setFloatingOpen] = useState(false);

  const prevUserIdRef = useRef<number | null>(user?.id ?? null);
  const abortRef = useRef<AbortController | null>(null);

  // Clear conversation on logout
  useEffect(() => {
    const prevId = prevUserIdRef.current;
    const currentId = user?.id ?? null;
    if (prevId !== null && currentId === null) {
      abortRef.current?.abort();
      setMessages([]);
      setSending(false);
      setFloatingOpen(false);
    }
    prevUserIdRef.current = currentId;
  }, [user]);

  const clearMessages = useCallback(() => {
    abortRef.current?.abort();
    setMessages([]);
    setSending(false);
  }, []);

  const executeChat = useCallback(
    async (text: string, historySource: CopilotChatMessage[]) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const history: CopilotHistoryMessage[] = historySource
        .filter((m) => !m.error)
        .slice(-10)
        .map((m) => ({ role: m.role, content: m.content }));

      setSending(true);
      try {
        const res = await copilotApi.chat(
          {
            message: text,
            location_name: location.city ?? location.name,
            location_id: location.location_id ?? undefined,
            latitude: location.latitude,
            longitude: location.longitude,
            history,
          },
          controller.signal
        );

        const assistantMsg: CopilotChatMessage = {
          id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          role: 'assistant',
          content: res.reply,
          suggestedFollowups: res.suggested_followups,
        };
        setMessages((prev) => [...prev, assistantMsg]);
      } catch (err) {
        if ((err as Error)?.name === 'AbortError') return;
        setMessages((prev) => [
          ...prev,
          {
            id: `e-${Date.now()}`,
            role: 'assistant',
            content:
              'I could not reach AIRZA Copilot right now. Please check your connection and try again.',
            error: true,
            retryPrompt: text,
          },
        ]);
      } finally {
        setSending(false);
      }
    },
    [location.city, location.latitude, location.location_id, location.longitude, location.name]
  );

  const sendMessage = useCallback(
    async (rawText: string) => {
      const text = rawText.trim();
      if (!text || sending) return;

      const userMsg: CopilotChatMessage = {
        id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        role: 'user',
        content: text,
      };

      const nextHistory = [...messages, userMsg];
      setMessages(nextHistory);
      await executeChat(text, messages);
    },
    [executeChat, messages, sending]
  );

  const retryMessage = useCallback(
    async (messageId: string, prompt: string) => {
      if (sending) return;
      const filtered = messages.filter((m) => m.id !== messageId);
      setMessages(filtered);
      await executeChat(prompt, filtered);
    },
    [executeChat, messages, sending]
  );

  return (
    <CopilotContext.Provider
      value={{
        messages,
        sending,
        floatingOpen,
        setFloatingOpen,
        sendMessage,
        retryMessage,
        clearMessages,
      }}
    >
      {children}
    </CopilotContext.Provider>
  );
};

export function useCopilot() {
  const ctx = useContext(CopilotContext);
  if (!ctx) throw new Error('useCopilot must be used inside CopilotProvider');
  return ctx;
}

export { DEFAULT_SUGGESTIONS };
