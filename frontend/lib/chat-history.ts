import type { ChatOutcome } from './chat-response'

// The same limits as MAX_MESSAGE_CHARS and ChatRequest.history in backend/app/schemas/chat.py.
export const MAX_MESSAGE_CHARS = 1000
const MAX_TURNS = 4

export interface ChatTurn {
  role: 'user' | 'assistant'
  content: string
}

/** The last two questions with their answers. Without them nobody knows what "And there?" is about. */
export function chatHistory(messages: Array<ChatTurn & { outcome?: ChatOutcome }>): ChatTurn[] {
  const answered = messages.flatMap((question, index) => {
    const answer = messages[index + 1]
    // Without an outcome the request failed, and nobody goes on from there.
    return question.role === 'user' && answer?.outcome ? [question, answer] : []
  })
  return answered.slice(-MAX_TURNS).map(({ role, content }) => (
    // By characters, because the backend counts an emoji as one.
    { role, content: Array.from(content).slice(0, MAX_MESSAGE_CHARS).join('') }))
}
