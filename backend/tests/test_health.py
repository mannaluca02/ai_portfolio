"""The daily cron and the owner look at this endpoint, so it has to notice what
visitors would otherwise only read as "no verified answer"."""
import asyncio
import time
from unittest.mock import Mock

import httpx
import pytest
from app.api import health as health_api
from app.config import settings
from app.database import get_db
from fastapi import FastAPI


@pytest.fixture
def generator(monkeypatch):
    generator = Mock()
    generator.model_available.return_value = True
    monkeypatch.setattr(health_api, "get_generator_service", lambda: generator)
    monkeypatch.setattr(health_api, "get_embedding_service", lambda: Mock(_model=object()))
    return generator


@pytest.fixture
def client(generator):
    app = FastAPI()
    app.include_router(health_api.router)
    app.dependency_overrides[get_db] = lambda: Mock()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_healthy_when_openai_serves_the_model(client):
    body = (await client.get("/api/health")).json()
    assert body["services"] == {"database": "connected", "embedding_service": "loaded", "openai": "available"}
    assert body["status"] == "healthy"


@pytest.mark.asyncio
async def test_a_retired_model_degrades_the_status(client, generator):
    """A client could be constructed with any key and any model name, so this
    used to report "available" while no question got an answer."""
    generator.model_available.return_value = False
    response = await client.get("/api/health")
    assert response.json()["services"]["openai"] == "unavailable"
    assert response.json()["status"] == "degraded"
    # Excerpts still work, so this is no reason to take the service offline.
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_a_failing_check_is_reported_and_not_exposed(client, generator):
    generator.model_available.side_effect = RuntimeError("private-server-address")
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["services"]["openai"] == "unavailable"
    assert "private-server-address" not in response.text


@pytest.mark.asyncio
async def test_a_slow_check_does_not_block_other_requests(client, generator):
    def slow():
        time.sleep(0.12)
        return True
    generator.model_available.side_effect = slow
    started = time.perf_counter()
    pending = asyncio.create_task(client.get("/api/health"))
    await asyncio.sleep(0.02)
    assert time.perf_counter() - started < 0.09
    assert (await pending).status_code == 200


@pytest.mark.asyncio
async def test_api_root_names_the_configured_model(client):
    features = " ".join((await client.get("/api/")).json()["features"])
    assert settings.OPENAI_MODEL in features
