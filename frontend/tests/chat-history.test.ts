import { expect, it } from 'vitest'
import { chatHistory, MAX_MESSAGE_CHARS } from '@/lib/chat-history'

const question = (content: string) => ({ role: 'user' as const, content })
const answer = (content: string) => ({ role: 'assistant' as const, content, outcome: 'answered' as const, id: '1', sources: [] })
const failed = (content: string) => ({ role: 'assistant' as const, content })

it('has nothing to say about a first question', () => {
  expect(chatHistory([])).toEqual([])
})

it('keeps the last two questions with their answers, and only what the backend reads', () => {
  const messages = ['a', 'b', 'c'].flatMap(name => [question(`${name}?`), answer(`${name}!`)])
  expect(chatHistory(messages)).toEqual([
    { role: 'user', content: 'b?' }, { role: 'assistant', content: 'b!' },
    { role: 'user', content: 'c?' }, { role: 'assistant', content: 'c!' },
  ])
})

it('skips a question that failed, together with its error message', () => {
  expect(chatHistory([question('a?'), answer('a!'), question('b?'), failed('Zeitüberschreitung')]))
    .toEqual([{ role: 'user', content: 'a?' }, { role: 'assistant', content: 'a!' }])
})

it('cuts a long answer where the backend would refuse it, without splitting an emoji', () => {
  const [, cut] = chatHistory([question('a?'), answer('👋'.repeat(MAX_MESSAGE_CHARS + 1))])
  expect(cut.content).toBe('👋'.repeat(MAX_MESSAGE_CHARS))
})
