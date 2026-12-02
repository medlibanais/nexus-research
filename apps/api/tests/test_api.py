"""API integration tests: auth, CSRF, user isolation, credentials, research lifecycle, SSE, exports."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.main import build_container, build_runner, create_app
from app.models import Base, StoredCredential
from app.services.provider_factory import ProviderFactory

PASSWORD = "Correct-Horse-42"
FAKE_KEY = "sk-test-SECRETVALUE-1234567890abcdef"


def _llm_transport() -> httpx.MockTransport:
    """Fake OpenAI-compatible endpoint used to exercise genuine connection tests without network."""

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        if auth != f"Bearer {FAKE_KEY}":
            return httpx.Response(401, json={"error": {"message": "Incorrect API key provided"}})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-test"}, {"id": "gpt-test-mini"}]})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
                "model": "gpt-test",
            },
        )

    return httpx.MockTransport(handler)


async def _public_resolver(host: str, port: int) -> list[str]:
    """Stub DNS: the mocked endpoint never opens a socket, so tests must not depend on real DNS."""
    return ["93.184.216.34"]


@pytest.fixture
async def app_ctx(settings: Settings) -> AsyncIterator[tuple[Any, Any]]:
    container = build_container(
        settings,
        provider_factory=lambda: ProviderFactory(
            settings, transport=_llm_transport(), resolver=_public_resolver
        ),
    )
    async with container.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    app = create_app(settings, container=container, start_worker=False)
    yield app, container
    await container.engine.dispose()


class Client:
    def __init__(self, app: Any) -> None:
        # The resolver is irrelevant (ASGI transport); base_url must be http for non-secure cookies in tests.
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        self.csrf = ""

    async def register(self, email: str) -> dict[str, Any]:
        r = await self.http.post(
            "/api/v1/auth/register", json={"email": email, "password": PASSWORD, "display_name": "T"}
        )
        assert r.status_code == 201, r.text
        self.csrf = r.json()["csrf_token"]
        return r.json()

    async def call(self, method: str, url: str, **kw: Any) -> httpx.Response:
        headers = kw.pop("headers", {})
        if method not in {"GET", "HEAD"}:
            headers.setdefault("X-CSRF-Token", self.csrf)
        return await self.http.request(method, url, headers=headers, **kw)


async def _demo_run(
    client: Client, app_ctx: tuple[Any, Any], objective: str = "Investigate vector databases"
) -> dict[str, Any]:
    r = await client.call("POST", "/api/v1/runs", json={"objective": objective, "depth": "quick"})
    assert r.status_code == 201, r.text
    _, container = app_ctx
    assert await build_runner(container).run_once()
    return r.json()


async def test_health(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    assert (await c.http.get("/api/v1/health/live")).json() == {"status": "ok"}
    assert (await c.http.get("/api/v1/health/ready")).status_code == 200


async def test_register_login_logout_and_me(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("a@example.com")
    me = await c.http.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["email"] == "a@example.com"
    assert (await c.call("POST", "/api/v1/auth/logout")).status_code == 204
    assert (await c.http.get("/api/v1/auth/me")).status_code == 401
    bad = await c.http.post(
        "/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong-password"}
    )
    assert bad.status_code == 401
    good = await c.http.post("/api/v1/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    assert good.status_code == 200


async def test_session_cookie_flags_and_fixation(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    r = await c.http.post("/api/v1/auth/register", json={"email": "f@example.com", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    first = c.http.cookies.get("nexus_session")
    await c.http.post("/api/v1/auth/login", json={"email": "f@example.com", "password": PASSWORD})
    assert c.http.cookies.get("nexus_session") != first, "login must issue a fresh session token"
    # The pre-login token was revoked.
    stale = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_ctx[0]),
        base_url="http://testserver",
        cookies={"nexus_session": first or ""},
    )
    assert (await stale.get("/api/v1/auth/me")).status_code == 401


async def test_weak_password_and_duplicate_email(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    r = await c.http.post(
        "/api/v1/auth/register", json={"email": "w@example.com", "password": "alllowercase1"}
    )
    assert r.status_code == 422
    await c.register("dup@example.com")
    r = await c.http.post("/api/v1/auth/register", json={"email": "dup@example.com", "password": PASSWORD})
    assert r.status_code == 409


async def test_login_brute_force_is_rate_limited(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("bf@example.com")
    codes = [
        (
            await c.http.post(
                "/api/v1/auth/login", json={"email": "bf@example.com", "password": "nope-nope-1A"}
            )
        ).status_code
        for _ in range(12)
    ]
    assert 429 in codes


async def test_csrf_required_for_mutations(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("c@example.com")
    r = await c.http.post("/api/v1/runs", json={"objective": "Investigate vector databases"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"
    r = await c.http.post(
        "/api/v1/runs", json={"objective": "Investigate vector databases"}, headers={"X-CSRF-Token": "wrong"}
    )
    assert r.status_code == 403


async def test_error_envelope_and_request_id(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    r = await c.http.get("/api/v1/runs")
    body = r.json()
    assert r.status_code == 401
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["request_id"] == r.headers["x-request-id"]
    assert r.headers["x-content-type-options"] == "nosniff"


async def test_new_user_gets_working_demo_setup(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("demo@example.com")
    providers = (await c.http.get("/api/v1/providers")).json()
    assert {p["kind"] for p in providers} == {"mock", "fixture"}
    run = await _demo_run(c, app_ctx)
    detail = (await c.http.get(f"/api/v1/runs/{run['id']}")).json()
    assert detail["mode"] == "demo"
    assert detail["status"] in {"completed", "completed_with_limitations"}
    assert detail["plan"]["tasks"]


async def test_user_isolation(app_ctx: tuple[Any, Any]) -> None:
    alice, bob = Client(app_ctx[0]), Client(app_ctx[0])
    await alice.register("alice@example.com")
    await bob.register("bob@example.com")
    run = await _demo_run(alice, app_ctx)
    rid = run["id"]
    for path in (
        "",
        "/tasks",
        "/sources",
        "/evidence",
        "/claims",
        "/reports",
        "/evaluations",
        "/events",
        "/graph",
        "/export",
        "/duplicate",
    ):
        r = await bob.http.get(f"/api/v1/runs/{rid}{path}")
        assert r.status_code == 404, (path, r.status_code)
    assert (await bob.call("POST", f"/api/v1/runs/{rid}/cancel")).status_code == 404
    assert (await bob.call("DELETE", f"/api/v1/runs/{rid}")).status_code == 404
    assert (await bob.http.get("/api/v1/runs")).json()["total"] == 0
    alice_provider = (await alice.http.get("/api/v1/providers")).json()[0]["id"]
    assert (await bob.http.get(f"/api/v1/providers/{alice_provider}")).status_code == 404
    assert (await bob.call("DELETE", f"/api/v1/providers/{alice_provider}")).status_code == 404
    # Bob cannot route a run through Alice's provider.
    r = await bob.call(
        "POST",
        "/api/v1/runs",
        json={
            "objective": "Investigate vector databases",
            "routing": {"default": {"provider_config_id": alice_provider, "model": "mock-deterministic-1"}},
        },
    )
    assert r.status_code == 422


async def test_credentials_are_masked_encrypted_and_deletable(app_ctx: tuple[Any, Any]) -> None:
    app, container = app_ctx
    c = Client(app)
    await c.register("k@example.com")
    r = await c.call(
        "POST",
        "/api/v1/providers",
        json={"category": "llm", "kind": "openai", "label": "My OpenAI", "default_model": "gpt-test"},
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    r = await c.call(
        "PUT", f"/api/v1/providers/{pid}/credential", json={"api_key": FAKE_KEY, "mode": "saved"}
    )
    assert r.status_code == 200
    body = r.text
    assert FAKE_KEY not in body and "SECRETVALUE" not in body
    assert r.json()["credential_hint"] == "••••cdef"
    async with container.factory() as s:
        row = (await s.execute(select(StoredCredential))).scalar_one()
    assert FAKE_KEY.encode() not in row.ciphertext
    listing = (await c.http.get("/api/v1/providers")).text
    assert FAKE_KEY not in listing
    # A genuine (mocked transport) connection test succeeds with the right key...
    test = (await c.call("POST", f"/api/v1/providers/{pid}/test")).json()
    assert test["ok"] is True and "2 models" in test["message"]
    models = (await c.http.get(f"/api/v1/providers/{pid}/models")).json()
    assert [m["id"] for m in models] == ["gpt-test", "gpt-test-mini"]
    # ...and fails with a wrong key, without echoing it.
    await c.call(
        "PUT",
        f"/api/v1/providers/{pid}/credential",
        json={"api_key": "sk-wrong-key-000000000000", "mode": "session"},
    )
    test = (await c.call("POST", f"/api/v1/providers/{pid}/test")).json()
    assert test["ok"] is False and test["error_kind"] == "authentication"
    assert "sk-wrong-key" not in json.dumps(test)
    r = await c.call("DELETE", f"/api/v1/providers/{pid}/credential")
    assert r.json()["credential_mode"] == "none" and r.json()["credential_available"] is False


async def test_run_without_credential_is_rejected_with_actionable_message(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("nokey@example.com")
    pid = (
        await c.call(
            "POST", "/api/v1/providers", json={"category": "llm", "kind": "anthropic", "label": "Claude"}
        )
    ).json()["id"]
    search = (
        await c.call(
            "POST", "/api/v1/providers", json={"category": "search", "kind": "tavily", "label": "Tavily"}
        )
    ).json()["id"]
    r = await c.call(
        "POST",
        "/api/v1/runs",
        json={
            "objective": "Investigate vector databases",
            "search_provider_config_id": search,
            "routing": {"default": {"provider_config_id": pid, "model": "some-model"}},
        },
    )
    assert r.status_code == 422
    assert "no usable API key" in r.json()["error"]["message"]


async def test_private_custom_endpoint_is_rejected(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("ssrf@example.com")
    for url in (
        "http://localhost:11434/v1",
        "file:///etc/passwd",
        "http://user:pw@example.com/v1",
        "http://metadata.google.internal/v1",
    ):
        r = await c.call(
            "POST",
            "/api/v1/providers",
            json={"category": "llm", "kind": "openai_compatible", "label": f"x{hash(url)}", "base_url": url},
        )
        assert r.status_code == 422, url
    # A literal private IP passes syntax checks but is refused at connection time by the pinned transport.
    r = await c.call(
        "POST",
        "/api/v1/providers",
        json={
            "category": "llm",
            "kind": "openai_compatible",
            "label": "ip",
            "base_url": "http://169.254.169.254/latest",
            "default_model": "m",
        },
    )
    assert r.status_code == 201
    test = (await c.call("POST", f"/api/v1/providers/{r.json()['id']}/test")).json()
    assert test["ok"] is False and "network policy" in test["message"]


async def test_sse_stream_and_replay(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("sse@example.com")
    run = await _demo_run(c, app_ctx)
    url = f"/api/v1/runs/{run['id']}/events/stream"
    async with c.http.stream("GET", url) as resp:
        assert resp.status_code == 200
        ids = [
            int(line[3:].strip())
            for line in [ln async for ln in resp.aiter_lines()]
            if line.startswith("id:")
        ]
    assert ids[0] == 1 and ids == sorted(ids) and len(ids) > 10
    # Reconnect with Last-Event-ID: only later events are replayed.
    async with c.http.stream("GET", url, headers={"Last-Event-ID": str(ids[5])}) as resp:
        replay = [
            int(line[3:].strip())
            for line in [ln async for ln in resp.aiter_lines()]
            if line.startswith("id:")
        ]
    assert replay[0] == ids[6] and replay[-1] == ids[-1]


async def test_exports_exclude_secrets_and_internal_config(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("exp@example.com")
    run = await _demo_run(c, app_ctx)
    md = await c.http.get(f"/api/v1/runs/{run['id']}/export?format=markdown")
    assert md.status_code == 200 and "## References" in md.text and "Demonstration output" in md.text
    js = await c.http.get(f"/api/v1/runs/{run['id']}/export?format=json")
    data = js.json()
    assert data["run"]["mode"] == "demo" and data["sources"] and data["claims"] and data["report"]["markdown"]
    text = js.text
    for forbidden in ("provider_config_id", "lease_owner", "lease_version", "password", "csrf", "api_key"):
        assert forbidden not in text, forbidden


async def test_history_search_filter_duplicate_and_delete(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("hist@example.com")
    run = await _demo_run(c, app_ctx, "Investigate retrieval-augmented generation")
    page = (await c.http.get("/api/v1/runs?q=retrieval")).json()
    assert page["total"] == 1
    assert (await c.http.get("/api/v1/runs?q=nonexistent")).json()["total"] == 0
    assert (await c.http.get("/api/v1/runs?status=failed")).json()["total"] == 0
    dup = (await c.http.get(f"/api/v1/runs/{run['id']}/duplicate")).json()
    assert dup["objective"] == "Investigate retrieval-augmented generation"
    assert (await c.call("DELETE", f"/api/v1/runs/{run['id']}")).status_code == 204
    assert (await c.http.get(f"/api/v1/runs/{run['id']}")).status_code == 404


async def test_request_validation(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    await c.register("val@example.com")
    r = await c.call("POST", "/api/v1/runs", json={"objective": "short"})
    assert r.status_code == 422 and r.json()["error"]["details"]["errors"]
    r = await c.call(
        "POST",
        "/api/v1/runs",
        json={"objective": "Investigate vector databases", "limits": {"max_model_calls": 100000}},
    )
    assert r.status_code == 422
    r = await c.call(
        "POST", "/api/v1/runs", content=b"x" * 400_000, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 413


async def test_csrf_token_recoverable_after_page_reload(app_ctx: tuple[Any, Any]) -> None:
    """A browser that reloads keeps only the cookie; /auth/me must hand back the CSRF token."""
    c = Client(app_ctx[0])
    await c.register("reload@example.com")
    cookie = c.http.cookies.get("nexus_session") or ""
    fresh = Client(app_ctx[0])
    fresh.http.cookies.set("nexus_session", cookie)
    me = await fresh.http.get("/api/v1/auth/me")
    fresh.csrf = me.json()["csrf_token"]
    r = await fresh.call("POST", "/api/v1/runs", json={"objective": "Investigate vector databases"})
    assert r.status_code == 201


async def test_docs_page_has_relaxed_csp_but_api_stays_strict(app_ctx: tuple[Any, Any]) -> None:
    c = Client(app_ctx[0])
    docs = await c.http.get("/api/docs")
    assert docs.status_code == 200 and "cdn.jsdelivr.net" in docs.headers["content-security-policy"]
    api = await c.http.get("/api/v1/health/live")
    assert api.headers["content-security-policy"].startswith("default-src 'none'")
