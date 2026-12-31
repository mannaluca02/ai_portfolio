"""Who counts as a visitor, how much all of them may ask, and how long they are remembered."""
import logging
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from app.config import Settings, settings
from app.middleware import rate_limiter
from app.middleware.rate_limiter import DailyMonthlyRateLimiter
from fastapi import FastAPI

SECRET = "a-shared-secret"
LIMITS = {"natural": {"daily": 2, "monthly": 3, "total_daily": 5}, "listen": {"daily": 2, "monthly": 3}}


def from_visitor(address, secret=SECRET):
    return {"X-Chat-Proxy-Secret": secret, "X-Chat-Visitor-IP": address}


@pytest.fixture
def clock(monkeypatch):
    """The middle of a month, so that a day later is still the same one."""
    class Clock(datetime):
        current = datetime(2027, 1, 15, 12).astimezone()

        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr(rate_limiter, "datetime", Clock)
    return Clock


@pytest.fixture
def limiter(clock, monkeypatch):
    monkeypatch.setattr(settings, "CHAT_PROXY_SECRET", SECRET)
    app = FastAPI()

    @app.post("/api/chat")
    def chat():
        return {}

    @app.get("/api/health")
    def health():
        return {}

    return DailyMonthlyRateLimiter(app, mode_limits=LIMITS)


@pytest.fixture
def ask(limiter):
    async def ask(headers=None, mode="natural", caller="10.0.0.1"):
        transport = httpx.ASGITransport(app=limiter, client=(caller, 443))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/api/chat", json={"message": "Python?", "mode": mode}, headers=headers or {})
    return ask


@pytest.mark.asyncio
async def test_every_visitor_has_a_limit_of_their_own(ask):
    codes = [(await ask(from_visitor("203.0.113.1"))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert (await ask(from_visitor("203.0.113.2"))).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("headers", [
    lambda n: {"X-Forwarded-For": f"203.0.113.{n}"},
    lambda n: {"X-Real-IP": f"203.0.113.{n}"},
    lambda n: {"X-Chat-Visitor-IP": f"203.0.113.{n}"},
    lambda n: from_visitor(f"203.0.113.{n}", secret="guessed"),
    # Header values arrive as Latin-1, and comparing them must not fail.
    lambda n: from_visitor(f"203.0.113.{n}", secret="gerät".encode("latin-1")),
], ids=["forwarded", "real-ip", "no-secret", "wrong-secret", "not-ascii"])
async def test_nobody_picks_a_new_identity(ask, caplog, headers):
    """The backend is public. Without the secret every caller counts as the same one."""
    assert [(await ask(headers(n), caller=f"10.0.0.{n}")).status_code for n in range(3)] == [200, 200, 429]
    # Also how the log shows that the value is missing in Vercel or not the same there.
    assert "CHAT_PROXY_SECRET" in caplog.text


@pytest.mark.asyncio
async def test_the_proxy_counts_visitors_without_an_address_together(ask):
    codes = [(await ask({"X-Chat-Proxy-Secret": SECRET}, caller=f"10.0.0.{n}")).status_code for n in range(3)]
    assert codes == [200, 200, 429]


@pytest.mark.asyncio
@pytest.mark.parametrize("host", ["x/api/health?", "x/#", "x/docs?"])
async def test_no_host_header_gets_around_the_limit(ask, host):
    """Starlette builds request.url from this header, and the path in it with it."""
    assert [(await ask({"Host": host})).status_code for _ in range(3)] == [200, 200, 429]


@pytest.mark.asyncio
async def test_a_line_break_behind_the_configured_secret_does_no_harm(ask, monkeypatch):
    monkeypatch.setattr(settings, "CHAT_PROXY_SECRET", SECRET + "\n")
    assert [(await ask(from_visitor(f"203.0.113.{n}"))).status_code for n in range(3)] == [200, 200, 200]


@pytest.mark.asyncio
async def test_without_a_configured_secret_no_header_is_believed(ask, monkeypatch):
    monkeypatch.setattr(settings, "CHAT_PROXY_SECRET", "")
    assert [(await ask(from_visitor(f"203.0.113.{n}", secret=""))).status_code for n in range(3)] == [200, 200, 429]


@pytest.mark.asyncio
async def test_all_visitors_together_have_a_daily_limit(ask, clock):
    """It caps the bill, however many addresses somebody has."""
    assert [(await ask(from_visitor(f"203.0.113.{n}"))).status_code for n in range(5)] == [200] * 5
    refused = await ask(from_visitor("203.0.113.9"))
    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) == 12 * 3600 + 1
    # A search costs nothing.
    assert (await ask(from_visitor("203.0.113.9"), mode="listen")).status_code == 200
    clock.current += timedelta(days=1)
    assert (await ask(from_visitor("203.0.113.9"))).status_code == 200


@pytest.mark.asyncio
async def test_a_refused_question_uses_up_nothing(ask):
    for _ in range(9):
        await ask(from_visitor("203.0.113.1"))
    assert [(await ask(from_visitor(f"203.0.113.{n}"))).status_code for n in (2, 3, 4)] == [200] * 3


@pytest.mark.asyncio
async def test_the_monthly_limit_outlives_the_day(ask, clock):
    codes = []
    for _ in range(4):
        codes.append((await ask(from_visitor("203.0.113.1"))).status_code)
        clock.current += timedelta(days=1)
    assert codes == [200, 200, 200, 429]


@pytest.mark.asyncio
async def test_addresses_are_forgotten_when_their_month_is_over(limiter, ask, clock):
    """The privacy page promises it. The daily health check is enough to trigger it."""
    await ask(from_visitor("203.0.113.1"))
    clock.current += timedelta(days=1)
    await ask(from_visitor("203.0.113.2"))
    assert set(limiter.usage) == {"203.0.113.1", "203.0.113.2"}
    clock.current = datetime(2027, 2, 1, 6).astimezone()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=limiter), base_url="http://test") as client:
        assert (await client.get("/api/health")).status_code == 200
    assert not limiter.usage


@pytest.mark.asyncio
async def test_addresses_stay_out_of_the_log(ask, caplog):
    with caplog.at_level(logging.DEBUG):
        for n in (1, 1, 1, 2, 3, 4, 5):
            await ask(from_visitor(f"203.0.113.{n}"))
    assert "limit" in caplog.text
    assert "203.0.113" not in caplog.text


def test_the_total_leaves_room_for_several_visitors():
    assert settings.RATE_LIMIT_NATURAL_TOTAL_DAILY >= 5 * settings.RATE_LIMIT_NATURAL_DAILY


def test_the_privacy_page_names_the_limits_that_apply():
    page = " ".join((Path(__file__).parents[2] / "frontend/app/[locale]/datenschutz/page.tsx").read_text().split())
    limits = {name.removeprefix("RATE_LIMIT_"): field.default for name, field in Settings.model_fields.items()}
    for mode in ("NATURAL", "LISTEN"):
        assert f"{limits[f'{mode}_DAILY']} Anfragen pro Tag und {limits[f'{mode}_MONTHLY']} pro Monat" in page
    assert f"{limits['NATURAL_TOTAL_DAILY']} pro Tag für alle Besucher zusammen" in page
