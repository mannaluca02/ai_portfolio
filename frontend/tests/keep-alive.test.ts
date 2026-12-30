// @vitest-environment node
import { afterEach, expect, it, vi } from 'vitest'
import { GET } from '@/app/api/keep-alive/route'

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs() })
const request = (headers = {}) => new Request('http://localhost/api/keep-alive', { headers })
const health = (services: Record<string, string>) => {
  const upstream = vi.fn().mockResolvedValue(Response.json({ status: 'any', services }))
  vi.stubGlobal('fetch', upstream)
  return upstream
}

it('reports success when the database and the model answer', async () => {
  health({ database: 'connected', embedding_service: 'loaded', openai: 'available' })
  const result = await GET(request())
  expect(result.status).toBe(200)
  expect(await result.json()).toMatchObject({ ok: true, database: 'connected', openai: 'available' })
})

it('fails the cron run when OpenAI no longer serves the model', async () => {
  // Visitors only read "no verified answer" then, so nobody would notice.
  health({ database: 'connected', embedding_service: 'loaded', openai: 'unavailable' })
  const result = await GET(request())
  expect(result.status).toBe(503)
  expect(await result.json()).toMatchObject({ ok: false, database: 'connected', openai: 'unavailable' })
})

it('still fails when the database is gone, although the backend answers 200', async () => {
  health({ database: 'disconnected', embedding_service: 'loaded', openai: 'available' })
  const result = await GET(request())
  expect(result.status).toBe(503)
  expect(await result.json()).toMatchObject({ ok: false, database: 'disconnected' })
})

it('reports an unreachable backend', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('Timed out', 'TimeoutError')))
  const result = await GET(request())
  expect(result.status).toBe(503)
  expect(await result.json()).toMatchObject({ ok: false, database: 'unreachable', openai: 'unreachable' })
})

it('does not call the backend without the cron secret', async () => {
  vi.stubEnv('CRON_SECRET', 'secret')
  const upstream = health({ database: 'connected', openai: 'available' })
  expect((await GET(request())).status).toBe(401)
  expect(upstream).not.toHaveBeenCalled()
  expect((await GET(request({ authorization: 'Bearer secret' }))).status).toBe(200)
})
