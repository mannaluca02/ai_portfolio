'use client'

import {useTranslations, useLocale} from 'next-intl'

import { useState, useEffect, forwardRef, useImperativeHandle, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { chatHistory, MAX_MESSAGE_CHARS } from '@/lib/chat-history'
import { parseChatResponse, type ChatOutcome } from '@/lib/chat-response'

export interface ChatbotWidgetRef {
  open: () => void
}

type ChatMode = 'listen' | 'natural'

// Each of them is a golden question of the backend, so every measurement covers them.
const START_QUESTIONS = ['work', 'skill', 'project', 'internship'] as const

interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: Array<{
    title: string
    link: string
    index?: number  // Backend index for proper [N] numbering
  }>
  responseTime?: number
  outcome?: ChatOutcome
}

/** On a touch screen the input would open the keyboard, over half of the chat. */
function focusInside(dialog: HTMLElement | null) {
  const start = window.matchMedia('(pointer: fine)').matches ? dialog?.querySelector('input') : dialog
  start?.focus({ preventScroll: true })
}

/** The page behind the dialog is covered, so Tab goes round in here, in every browser alike. */
function keepTabInside(event: KeyboardEvent, dialog: HTMLElement) {
  const stops = Array.from(dialog.querySelectorAll<HTMLElement>('button:enabled, a[href], input, [tabindex="0"]'))
  const here = stops.indexOf(document.activeElement as HTMLElement)
  event.preventDefault()
  stops.at(event.shiftKey ? Math.max(here, 0) - 1 : (here + 1) % stops.length)?.focus()
}

/** Without a mouse one goes on at the source, not at the top of the page. */
function focusSource(link: string) {
  const heading = document.getElementById(link)?.querySelector('h3')
    ?? document.getElementById(link.split('-')[0])?.querySelector('h2')
  if (!heading) return
  heading.tabIndex = -1
  heading.focus({ preventScroll: true })
}

const ChatbotWidget = forwardRef<ChatbotWidgetRef>((props, ref) => {
  const t = useTranslations('ChatbotWidget')
  const locale = useLocale()

  const [isOpen, setIsOpen] = useState(false)
  const [showFloatingButton, setShowFloatingButton] = useState(false)
  const mode: ChatMode = 'natural'
  const requestRef = useRef<AbortController | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [inputValue, setInputValue] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  const floatingButtonRef = useRef<HTMLButtonElement>(null)
  const openerRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    const handleScroll = () => {
      if (window.scrollY > 200) {
        setShowFloatingButton(true)
      } else {
        setShowFloatingButton(false)
      }
    }

    window.addEventListener('scroll', handleScroll)
    return () => window.removeEventListener('scroll', handleScroll)
  }, [])

  useEffect(() => {
    // Auto-scroll to bottom when new messages arrive
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    // Auto-scroll to bottom when chatbot opens
    if (isOpen) {
      setTimeout(() => {
        messagesEndRef.current?.scrollIntoView({ behavior: 'auto' })
      }, 100)
    }
  }, [isOpen])

  useEffect(() => {
    if (isOpen) {
      focusInside(dialogRef.current)
      const handleKey = (event: KeyboardEvent) => {
        if (event.key === 'Escape') setIsOpen(false)
        if (event.key === 'Tab' && dialogRef.current) keepTabInside(event, dialogRef.current)
      }
      window.addEventListener('keydown', handleKey)
      document.documentElement.classList.add('chat-open')
      return () => {
        window.removeEventListener('keydown', handleKey)
        document.documentElement.classList.remove('chat-open')
      }
    }
    // Back to where the visitor was. The floating button is a new one by now.
    const opener = openerRef.current
    openerRef.current = null
    if (opener) (opener.isConnected ? opener : floatingButtonRef.current)?.focus({ preventScroll: true })
  }, [isOpen])

  const openChat = () => {
    openerRef.current = document.activeElement as HTMLElement | null
    setIsOpen(true)
  }

  useImperativeHandle(ref, () => ({ open: openChat }))

  useEffect(() => () => requestRef.current?.abort(), [])

  const handleSendMessage = async (question = inputValue) => {
    const userQuery = question.trim()
    if (!userQuery || requestRef.current) return
    const controller = new AbortController()
    requestRef.current = controller
    const timeout = setTimeout(() => controller.abort(), 35_000)
    setMessages(previous => [...previous, {
      id: Date.now().toString(), role: 'user', content: userQuery,
    }])
    if (question === inputValue) setInputValue('')
    setIsLoading(true)
    // The button that sent the question disappears or is disabled now.
    focusInside(dialogRef.current)
    const started = performance.now()

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: userQuery, history: chatHistory(messages), mode, language: locale }),
        signal: controller.signal,
      })
      if (!response.ok) {
        const message = response.status === 429
          ? t('limit')
          : response.status === 503
            ? t('busy')
            : response.status === 504
              ? t('timeout')
              : t('unavailable')
        throw new Error(message)
      }
      const answer = parseChatResponse(await response.json(), t('invalidResponse'))
      setMessages(previous => [...previous, {
        id: (Date.now() + 1).toString(), role: 'assistant', ...answer,
        responseTime: Number(((performance.now() - started) / 1000).toFixed(1)),
      }])
    } catch (error) {
      setMessages(previous => [...previous, {
        id: (Date.now() + 1).toString(), role: 'assistant', sources: [],
        content: controller.signal.aborted
          ? t('timeout')
          : error instanceof Error ? error.message : t('unavailableShort'),
      }])
    } finally {
      clearTimeout(timeout)
      requestRef.current = null
      setIsLoading(false)
    }
  }

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSendMessage()
    }
  }

  return (
    <>
      {/* Backdrop when chat is open */}
      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-text-light/20 dark:bg-dark-bg/50 backdrop-blur-sm z-[60]"
            data-lenis-prevent
            onClick={() => setIsOpen(false)}
          />
        )}
      </AnimatePresence>

      {/* Floating Button */}
      <AnimatePresence>
        {showFloatingButton && !isOpen && (
          <motion.button
            ref={floatingButtonRef}
            aria-label={t('open')}
            initial={{ x: 100, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 100, opacity: 0 }}
            transition={{ duration: 0.3, type: 'spring' }}
            onClick={openChat}
            className="fixed bottom-6 right-6 bg-tekhelet text-cream p-4 rounded-full shadow-2xl hover:opacity-90 transition-all transform hover:scale-110 z-50"
          >
            <svg aria-hidden="true" className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
            </svg>
          </motion.button>
        )}
      </AnimatePresence>

      {/* Expanded Chat Window */}
      <AnimatePresence>
        {isOpen && (
          <motion.div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="chat-title"
            tabIndex={-1}
            initial={{ scale: 0, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0, opacity: 0 }}
            transition={{ duration: 0.3, type: 'spring' }}
            className="fixed bottom-4 right-4 w-[95vw] sm:w-96 h-[85vh] sm:h-[600px] bg-cream dark:bg-dark-bg-secondary rounded-2xl shadow-2xl overflow-hidden z-[70] border border-cream-dark dark:border-dark-bg flex flex-col focus:outline-none"
            data-lenis-prevent
          >
            {/* Header */}
            <div className="bg-tekhelet text-cream p-4 flex-shrink-0">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 bg-green-400 rounded-full animate-pulse"></div>
                  <h3 id="chat-title" className="font-medium text-cream">Portfolio Chatbot</h3>
                </div>
                <button
                  onClick={() => setIsOpen(false)}
                  aria-label={t('close')}
                  className="hover:opacity-80 p-2 rounded-lg transition-opacity"
                >
                  <svg aria-hidden="true" className="w-5 h-5 text-cream" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>
            </div>

            {/* Messages Area */}
            <div
              role="log"
              aria-label={t('conversation')}
              tabIndex={0}
              className="flex-1 overflow-y-auto p-4 space-y-4 bg-cream dark:bg-dark-bg-secondary -outline-offset-2"
            >
              {/* Welcome Message */}
              {messages.length === 0 && (
                <div className="bg-text-light/5 dark:bg-text-dark/5 rounded-lg p-4">
                  <p className="text-sm text-text-light dark:text-text-dark mb-2">
                    {t('welcome')}
                  </p>
                  <p className="text-xs text-text-secondary-light dark:text-text-secondary-dark">
                    {t('intro')}
                  </p>
                  <div className="mt-4 space-y-2">
                    {START_QUESTIONS.map(key => (
                      <button
                        key={key}
                        onClick={() => handleSendMessage(t(`startQuestions.${key}`))}
                        className="block w-full px-3 py-2.5 text-left text-sm rounded-lg border border-tekhelet/40 dark:border-text-dark/30 text-text-light dark:text-text-dark hover:bg-tekhelet/10 dark:hover:bg-text-dark/10 transition-colors"
                      >
                        {t(`startQuestions.${key}`)}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Messages */}
              {messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[85%] rounded-lg p-3 ${
                      message.role === 'user'
                        ? 'bg-tekhelet text-cream'
                        : 'bg-text-light/5 dark:bg-text-dark/5 text-text-light dark:text-text-dark'
                    }`}
                  >
                    <p className="text-sm whitespace-pre-wrap">
                      <span className="sr-only">{message.role === 'user' ? t('you') : 'Chatbot'}: </span>
                      {message.content}
                    </p>

                    {/* Sources */}
                    {message.sources && message.sources.length > 0 && (
                      <div className="mt-3 pt-3 border-t border-text-light/10 dark:border-text-dark/10 space-y-2">
                        <p className="text-xs font-medium opacity-75">{t('sources')}</p>
                        {message.sources.map((source, index) => (
                          <a
                            key={index}
                            href={`#${source.link}`}
                            className="block text-xs p-2 rounded bg-text-light/5 dark:bg-text-dark/5 hover:bg-text-light/10 dark:hover:bg-text-dark/10 transition-colors"
                            onClick={(e) => {
                              e.preventDefault()
                              setIsOpen(false)

                              // Navigate to the section and item
                              setTimeout(() => {
                                const link = source.link.replace('#', '')

                                // An overview has no entry of its own, only the section it sums up
                                if (link.endsWith('-overview')) {
                                  document.getElementById(link.split('-')[0])
                                    ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                                }
                                // Check if it's a skills link (no accordion, just scroll to section)
                                else if (link.includes('skill')) {
                                  const skillsSection = document.getElementById('skills')
                                  if (skillsSection) {
                                    skillsSection.scrollIntoView({ behavior: 'smooth', block: 'start' })
                                  }
                                }
                                // Check if it's a social link or contact info (scroll to contact section)
                                else if (link.includes('social') || link.includes('contact')) {
                                  const contactSection = document.getElementById('contact')
                                  if (contactSection) {
                                    contactSection.scrollIntoView({ behavior: 'smooth', block: 'start' })
                                  }
                                }
                                // For other sections with accordions
                                else {
                                  window.location.hash = link

                                  // Trigger a custom event for accordion opening
                                  window.dispatchEvent(new CustomEvent('openAccordion', {
                                    detail: { link }
                                  }))
                                }
                                // Projects first switches to the tab with the entry
                                requestAnimationFrame(() => focusSource(link))
                              }, 300)
                            }}
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-medium">[{source.index || index + 1}] {source.title}</span>
                            </div>
                            <div className="flex items-center gap-1 mt-1 text-text-secondary-light dark:text-text-secondary-dark">
                              <svg aria-hidden="true" className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                              </svg>
                              {t('details')}
                            </div>
                          </a>
                        ))}
                      </div>
                    )}

                    {/* Response Time & Verification */}
                    {message.role === 'assistant' && (message.responseTime !== undefined || message.outcome !== undefined) && (
                      <div className="mt-2 pt-2 border-t border-text-light/10 dark:border-text-dark/10 flex items-center gap-3 text-xs opacity-60">
                        {message.outcome !== undefined && (
                          <span className="flex items-center gap-1">
                            {message.outcome === 'answered' ? t('answered') : message.outcome === 'source_fallback' ? t('excerpts') : t('noAnswer')}
                          </span>
                        )}
                        {message.responseTime && (
                          <span>⏱️ {message.responseTime}s</span>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {/* Loading Indicator */}
              {isLoading && (
                <div className="flex justify-start">
                  <div className="bg-text-light/5 dark:bg-text-dark/5 rounded-lg p-3">
                    <span className="sr-only">{t('loading')}</span>
                    <div className="flex items-center gap-2">
                      <div className="w-2 h-2 bg-tekhelet rounded-full animate-bounce" style={{ animationDelay: '0ms' }}></div>
                      <div className="w-2 h-2 bg-tekhelet rounded-full animate-bounce" style={{ animationDelay: '150ms' }}></div>
                      <div className="w-2 h-2 bg-tekhelet rounded-full animate-bounce" style={{ animationDelay: '300ms' }}></div>
                    </div>
                  </div>
                </div>
              )}

              {/* On a small screen, scrolling here would hide the greeting */}
              {messages.length > 0 && <div ref={messagesEndRef} />}
            </div>

            {/* Input Area */}
            <div className="flex-shrink-0 p-4 bg-cream dark:bg-dark-bg-secondary border-t border-cream-dark dark:border-dark-bg">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={inputValue}
                  onChange={(e) => setInputValue(e.target.value)}
                  onKeyDown={handleKeyPress}
                  placeholder={t('placeholder')}
                  aria-label={t('question')}
                  maxLength={MAX_MESSAGE_CHARS}
                  className="flex-1 min-w-0 px-4 py-2 border border-cream-dark dark:border-dark-bg rounded-lg focus:outline-none focus:border-tekhelet dark:focus:border-text-dark/60 bg-cream dark:bg-dark-bg text-text-light dark:text-text-dark"
                />
                <button
                  onClick={() => handleSendMessage()}
                  disabled={isLoading || !inputValue.trim()}
                  aria-label={t('send')}
                  className="bg-tekhelet text-cream px-4 py-2 rounded-lg hover:opacity-90 transition-opacity disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <svg aria-hidden="true" className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8" />
                  </svg>
                </button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  )
})

ChatbotWidget.displayName = 'ChatbotWidget'

export default ChatbotWidget
