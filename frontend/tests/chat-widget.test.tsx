import {NextIntlClientProvider} from 'next-intl'
import messages from '../messages/de.json'
import type {ReactElement} from 'react'
import { act, fireEvent, render as baseRender, screen, waitFor, within } from '@testing-library/react'
import { createRef } from 'react'
import { describe, expect, it, vi } from 'vitest'
import ChatbotWidget, { ChatbotWidgetRef } from '@/components/chatbot/ChatbotWidget'

const text = messages.ChatbotWidget
const response = (payload: unknown, status = 200) => new Response(JSON.stringify(payload), {
  status, headers: { 'Content-Type': 'application/json' },
})
const answer = (payload: unknown) =>
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => response(payload)))
const says = (sentence: string) => ({
  answer: `${sentence} [1].`, outcome: 'answered', confidence: 0.8, verification: { is_verified: true, confidence: 0.8 },
  sources: [{ index: 1, title: 'Eintrag', table: 'education', section: 'education', slug: 'bsc', similarity: 0.7 }],
})
const sent = (request: number) => JSON.parse(vi.mocked(fetch).mock.calls[request][1]?.body as string)

function open() {
  const ref = createRef<ChatbotWidgetRef>()
  render(<ChatbotWidget ref={ref} />)
  act(() => ref.current?.open())
  return screen.getByRole<HTMLInputElement>('textbox')
}

async function send(input: HTMLInputElement, question: string) {
  fireEvent.change(input, { target: { value: question } })
  fireEvent.keyDown(input, { key: 'Enter' })
  await waitFor(() => expect(screen.queryByText(text.loading)).toBeNull())
}

async function ask(question = 'Welche Projekte?') {
  const input = open()
  await send(input, question)
  expect(fetch).toHaveBeenCalled()
  return input
}

it('does not display a rejected answer even when work-source similarity is high', async () => {
  answer({
    answer: 'Luca arbeitet bei Google [1].', outcome: 'answered', confidence: 0.99,
    verification: { is_verified: false, confidence: 0.99 },
    sources: [{ index: 1, title: 'Work', table: 'work_experiences', similarity: 0.99, section: 'experience', slug: 'work' }],
  })
  await ask('Welche Firma?')
  expect(screen.queryByText(/Luca arbeitet bei Google/)).toBeNull()
  expect(screen.queryByText(/^Verifiziert$/)).toBeNull()
})

it('shows a verified answer with its sources', async () => {
  answer({
    answer: 'Luca studiert Data Science [1].', outcome: 'answered', confidence: 0.8,
    verification: { is_verified: true, confidence: 0.8 },
    sources: [{ index: 1, title: 'BSc Data Science', table: 'education', section: 'education', slug: 'bsc', similarity: 0.7 }],
  })
  await ask('Was hat er studiert?')
  expect(screen.getByText(/Luca studiert Data Science \[1\]\./)).toBeTruthy()
  expect(screen.getByText(/BSc Data Science/)).toBeTruthy()
})

it.each([
  ['skills', 'skills-overview'], ['projects', 'projects-overview'], ['about', 'profile-overview'],
])('scrolls to the section %s for the overview %s, which has no entry of its own', async (section, slug) => {
  const target = document.body.appendChild(Object.assign(document.createElement('section'), { id: section }))
  Object.defineProperty(target, 'scrollIntoView', { value: vi.fn() })
  answer({
    answer: 'Luca hat an 15 Projekten gearbeitet [1].', outcome: 'answered', confidence: 1,
    verification: { is_verified: true, confidence: 1 },
    sources: [{ index: 1, title: 'Im Überblick', table: 'overview', section, slug, similarity: 0 }],
  })
  await ask()
  fireEvent.click(screen.getByText(/\[1\] Im Überblick/))
  await waitFor(() => expect(target.scrollIntoView).toHaveBeenCalled())
  expect(window.location.hash).toBe('')
  target.remove()
})

it('shows the unverified excerpt fallback as excerpts, not as an answer', async () => {
  answer({
    answer: 'Dafür habe ich keine geprüfte Antwort. Das kommt deiner Frage am nächsten:\n• IT-Supporter bei Novartis: Lehrstelle als Betriebsinformatiker EFZ. [1]',
    outcome: 'source_fallback', verification: null, confidence: 0,
    sources: [{ index: 1, title: 'IT-Supporter bei Novartis', table: 'work_experiences', section: 'experience', slug: 'novartis', similarity: 0.48 }],
  })
  await ask('Wo arbeitest du?')
  expect(screen.getByText(/keine geprüfte Antwort/)).toBeTruthy()
  expect(screen.getByText(/Portfolio-Auszüge/)).toBeTruthy()
})

it('reports a refused request without leaving a half-written message behind', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 429 })))
  await ask()
  expect(screen.getByText(/Chat-Limit/)).toBeTruthy()
})

it('sends the conversation along, so that a follow-up question can be understood', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(response(says('Paxi ist ein Projekt')))
    .mockResolvedValueOnce(response({}, 503))
    .mockResolvedValueOnce(response(says('Luca baute die Stimmeingabe'))))
  const input = await ask('Was ist Paxi?')
  await send(input, 'Und was hat er gebaut?')
  await send(input, 'Was hat er dort gebaut?')
  expect(sent(0)).toEqual({ message: 'Was ist Paxi?', history: [], mode: 'natural', language: 'de' })
  // The refused question is not part of it.
  expect(sent(2).history).toEqual([
    { role: 'user', content: 'Was ist Paxi?' }, { role: 'assistant', content: 'Paxi ist ein Projekt [1].' },
  ])
})

it('offers questions to start with until the first one is asked', async () => {
  answer(says('Luca arbeitete bei Novartis'))
  open()
  const questions = Object.values(text.startQuestions)
  for (const question of questions) expect(screen.getByRole('button', { name: question })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: questions[0] }))
  await screen.findByText(/Luca arbeitete bei Novartis/)
  expect(sent(0).message).toBe(questions[0])
  for (const question of questions) expect(screen.queryByRole('button', { name: question })).toBeNull()
})

it('keeps what the visitor has typed when they click a start question', async () => {
  answer(says('Luca arbeitete bei Novartis'))
  const input = open()
  fireEvent.change(input, { target: { value: 'Und dann?' } })
  fireEvent.click(screen.getByRole('button', { name: text.startQuestions.work }))
  await screen.findByText(/Luca arbeitete bei Novartis/)
  expect(input.value).toBe('Und dann?')
})

it('opens at the greeting, and at the last answer once there is one', async () => {
  answer(says('Luca arbeitete bei Novartis'))
  const shown = vi.spyOn(HTMLElement.prototype, 'scrollIntoView').mockImplementation(() => {})
  const input = open()
  await new Promise(resolve => setTimeout(resolve, 150))
  expect(shown).not.toHaveBeenCalled()
  await send(input, 'Wo hat er gearbeitet?')
  expect(shown).toHaveBeenCalled()
})

it('keeps what is being typed while a question is on its way, and sends it only afterwards', async () => {
  let arrive = (_: Response) => {}
  vi.stubGlobal('fetch', vi.fn().mockImplementation(() => new Promise<Response>(resolve => { arrive = resolve })))
  const input = open()
  fireEvent.click(screen.getByRole('button', { name: text.startQuestions.work }))
  fireEvent.change(input, { target: { value: 'Und dann?' } })
  fireEvent.keyDown(input, { key: 'Enter' })
  expect(input.disabled).toBe(false)
  expect(input.value).toBe('Und dann?')
  expect(fetch).toHaveBeenCalledTimes(1)
  await act(async () => arrive(response(says('Luca arbeitete bei Novartis'))))
  expect(screen.queryByText(text.loading)).toBeNull()
  expect(input.value).toBe('Und dann?')
})

describe('with a keyboard or a screen reader', () => {
  const pointer = (kind: 'fine' | 'coarse') => vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query === `(pointer: ${kind})`, addListener: vi.fn(), removeListener: vi.fn(),
    addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }))
  const widget = createRef<ChatbotWidgetRef>()
  const tab = (shiftKey = false) => fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Tab', shiftKey })

  it('is a dialog in which everything has a name', () => {
    open()
    const dialog = within(screen.getByRole('dialog', { name: 'Portfolio Chatbot' }))
    expect(dialog.getByRole('log', { name: text.conversation })).toBeTruthy()
    expect(dialog.getByRole('textbox', { name: text.question })).toBeTruthy()
    expect(dialog.getAllByRole('button').map(button => button.getAttribute('aria-label') ?? button.textContent))
      .toEqual([text.close, ...Object.values(text.startQuestions), text.send])
  })

  it('announces the answer where the question was, and that it is being looked for', async () => {
    answer(says('Luca studiert Data Science'))
    const input = open()
    fireEvent.change(input, { target: { value: 'Was studiert er?' } })
    fireEvent.keyDown(input, { key: 'Enter' })
    const log = within(screen.getByRole('log'))
    expect(log.getByText(text.loading)).toBeTruthy()
    expect(await log.findByText(/Luca studiert Data Science/)).toBeTruthy()
    // Who says what is otherwise only visible by side and colour.
    expect(log.getAllByRole('paragraph').map(said => said.textContent).slice(0, 2))
      .toEqual([`${text.you}: Was studiert er?`, 'Chatbot: Luca studiert Data Science [1].'])
  })

  it.each([['fine', 'textbox'], ['coarse', 'dialog']] as const)(
    'starts and goes on at the right place with a %s pointer', async (kind, role) => {
      pointer(kind)
      answer(says('Luca arbeitete bei Novartis'))
      open()
      // On a touch screen the input would open the keyboard, over half of the chat.
      expect(document.activeElement).toBe(screen.getByRole(role))
      const start = screen.getByRole('button', { name: text.startQuestions.work })
      start.focus()
      fireEvent.click(start)
      expect(document.activeElement).toBe(screen.getByRole(role))
      await screen.findByText(/Luca arbeitete bei Novartis/)
    })

  it('goes round in circles inside the dialog', () => {
    open()
    const dialog = screen.getByRole('dialog')
    const [close, ...others] = within(dialog).getAllByRole('button')
    // The button for sending is disabled while there is nothing to send.
    const stops = [close, screen.getByRole('log'), ...others.slice(0, -1), screen.getByRole('textbox')]
    dialog.focus()
    for (const stop of [...stops, close]) {
      // Safari goes from the input to the next one on the page, if it is left to it.
      expect(tab()).toBe(false)
      expect(document.activeElement).toBe(stop)
    }
    for (const stop of [...stops].reverse()) {
      tab(true)
      expect(document.activeElement).toBe(stop)
    }
    dialog.focus()
    tab(true)
    expect(document.activeElement).toBe(screen.getByRole('textbox'))
    screen.getByRole('textbox').blur()
    tab()
    expect(document.activeElement).toBe(close)
  })

  it('keeps the page behind it where it is', () => {
    const { unmount } = render(<ChatbotWidget ref={widget} />)
    const locked = () => document.documentElement.classList.contains('chat-open')
    expect(locked()).toBe(false)
    act(() => widget.current?.open())
    expect(locked()).toBe(true)
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(locked()).toBe(false)
    act(() => widget.current?.open())
    unmount()
    expect(locked()).toBe(false)
  })

  it('closes with Escape and goes back to the button that opened it', async () => {
    const opener = document.body.appendChild(document.createElement('button'))
    opener.focus()
    open()
    expect(document.activeElement).not.toBe(opener)
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(document.activeElement).toBe(opener)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    opener.remove()
  })

  it('goes back to the floating button, which was gone in the meantime', async () => {
    vi.stubGlobal('scrollY', 500)
    render(<ChatbotWidget />)
    fireEvent.scroll(window)
    const floating = await screen.findByRole('button', { name: text.open })
    floating.focus()
    fireEvent.click(floating)
    await waitFor(() => expect(screen.queryByRole('button', { name: text.open })).toBeNull())
    fireEvent.click(screen.getByRole('button', { name: text.close }))
    expect(document.activeElement).toBe(screen.getByRole('button', { name: text.open }))
  })

  it.each([
    ['the entry', '<div id="education-bsc"><h3>BSc</h3></div>', 'h3'],
    ['its section, if the entry has no place of its own', '', 'h2'],
  ])('goes on at %s after following a source', async (_, entry, heading) => {
    const page = document.body.appendChild(document.createElement('div'))
    page.innerHTML = `<button></button><section id="education"><h2>Ausbildung</h2>${entry}</section>`
    page.querySelector('button')!.focus()
    answer(says('Luca studiert Data Science'))
    await ask('Was studiert er?')
    fireEvent.click(screen.getByText(/\[1\] Eintrag/))
    await waitFor(() => expect(document.activeElement).toBe(page.querySelector(heading)))
    page.remove()
  })
})

function render(element: ReactElement) { return baseRender(<NextIntlClientProvider locale="de" messages={messages}>{element}</NextIntlClientProvider>) }
