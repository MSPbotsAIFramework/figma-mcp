"""Review rules for the generated tools: class split, withheld data, paging, size, write-once results."""
import json

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from starlette.testclient import TestClient

from figma_mcp.__main__ import build_http_app
from figma_mcp.api_client import FigmaClient, FigmaCredentials, FigmaError, GeneratedClient
from figma_mcp.config import Settings
from figma_mcp.server import create_mcp_server
from figma_mcp.tools import explicit, generated as G, generated_ops as OPSMOD, generated_page
from figma_mcp.tools.generated_ops import OPS

OPEN = {explicit.HEADER: "1"}
CREDS = {"X-Figma-Token": "k"}
READS = [o for o in OPS if o["cls"] == "read"]
BY = {o["name"]: o for o in OPS}


def _result(response):
    if response.headers["content-type"].startswith("text/event-stream"):
        data = [line[6:] for line in response.text.splitlines() if line.startswith("data: ")]
        return json.loads(data[-1])["result"]
    return response.json()["result"]


@pytest.fixture
def rpc(monkeypatch):
    sent = []
    state = {"body": {"ok": True}}

    async def send(client, request, **kw):
        sent.append(request)
        return httpx.Response(200, json=state["body"], request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with TestClient(build_http_app(create_mcp_server(Settings(), check_grant=explicit.opened))) as client:

        def call(method, params=None, headers=None):
            r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                            headers={"Accept": "application/json, text/event-stream", **CREDS, **(headers or {})})
            assert r.status_code == 200, r.text
            return _result(r)

        call.sent, call.state = sent, state
        yield call


def test_class_counts():
    counts = {c: len([o for o in OPS if o["cls"] == c]) for c in ("read", "restricted_read", "write", "high_risk")}
    assert counts == {"read": 29, "restricted_read": 11, "write": 6, "high_risk": 9}


def test_only_plain_reads_are_registered_and_default_off(rpc):
    plain = {t["name"] for t in rpc("tools/list")["tools"]}
    opened = {t["name"]: t for t in rpc("tools/list", headers=OPEN)["tools"]}
    new = {o["name"] for o in READS}
    assert set(opened) - plain == new
    assert all(opened[n]["_meta"][explicit.MARK] is True for n in new)
    assert all("[not yet tested with a live account]" in opened[n]["description"] for n in new)
    assert not any(n.startswith("figma_") and n in opened for n in BY if BY[n]["cls"] != "read")
    refused = rpc("tools/call", {"name": sorted(new)[0], "arguments": {"file_key": "k"}})
    assert refused["isError"] and "Unknown tool" in refused["content"][0]["text"] and not rpc.sent


@pytest.mark.parametrize("name", ["figma_get_me_profile", "figma_get_webhooks", "figma_get_activity_logs", "figma_get_comments",
                                  "figma_post_comment", "figma_delete_webhook", "figma_post_variables"])
def test_other_classes_look_nonexistent(rpc, name):
    for headers in (None, OPEN):
        got = rpc("tools/call", {"name": name, "arguments": {}}, headers)
        ghost = rpc("tools/call", {"name": "figma_no_such_tool", "arguments": {}}, headers)
        assert got["isError"]
        assert got["content"][0]["text"].replace(name, "X") == ghost["content"][0]["text"].replace("figma_no_such_tool", "X")
    assert not rpc.sent


def test_no_confirm_parameter_on_generated_tools():
    for o in OPS:
        assert all(p["py"] != "confirm" for p in o["params"])


def test_plugin_data_is_not_offered():
    assert not any(p["py"] == "plugin_data" for o in READS for p in o["params"])


def test_list_is_under_one_megabyte(rpc):
    assert len(json.dumps(rpc("tools/list", headers=OPEN)).encode()) < 1_000_000


def test_descriptions_are_clean():
    for o in READS:
        assert o["summary"] and "<br>" not in o["summary"] and "Use this to" not in o["summary"], o["name"]


@pytest.mark.parametrize("key", ["thumbnailUrl", "thumbnail_url", "img-url", "Image URL", "userEmail", "email_address", "api-key",
                                 "apiKey", "plugin_data", "pluginData", "hourlyRate", "unit_cost", "customFields", "external_link",
                                 "linkAccess", "published_id", "passcode", "authToken", "phoneNumber", "user_name", "script", "trace"])
def test_withheld_keys_are_dropped_in_every_spelling(key):
    out = json.loads(G.render({"a": [{key: "x", "keep": 1, "nested": {key: "y", "id": "2"}}]}))
    assert out == {"a": [{"keep": 1, "nested": {"id": "2"}}]}


def test_kept_keys():
    data = {"name": "F", "key": "abc", "cost_centre": "c", "exchange_rate": 1.1, "tax_rate": 2, "description": "d",
            "uplink": 1, "characters": "text", "login_count_ok": None}
    assert json.loads(G.render(data)) == {k: v for k, v in data.items() if v is not None}


def test_name_value_pairs_are_hidden():
    out = json.loads(G.render({"props": [{"name": "Custom Field 1", "value": "s"}, {"name": "Color", "value": "red"}]}))
    assert out == {"props": [{"name": "Custom Field 1"}, {"name": "Color", "value": "red"}]}


def test_withheld_fields_do_not_reach_the_caller(rpc):
    rpc.state["body"] = {"name": "File", "thumbnailUrl": "https://x", "lastTouchedBy": {"handle": "h", "email": "a@b.c", "img_url": "u"}}
    out = rpc("tools/call", {"name": "figma_get_file_meta_full", "arguments": {"file_key": "k"}}, OPEN)
    body = json.loads(out["content"][0]["text"])
    assert body == {"name": "File", "lastTouchedBy": {"handle": "h"}}


def test_page_size_is_capped(rpc):
    for name in ("figma_get_file_versions", "figma_get_team_components"):
        arg = {"file_key": "k"} if "file" in name else {"team_id": "t"}
        out = rpc("tools/call", {"name": name, "arguments": {**arg, "page_size": 51}}, OPEN)
        assert "page_size must be 50 or less" in out["content"][0]["text"]
    assert not rpc.sent
    out = rpc("tools/call", {"name": "figma_get_file_versions", "arguments": {"file_key": "k", "page_size": 50}}, OPEN)
    assert not out.get("isError") and rpc.sent[-1].url.params["page_size"] == "50"


def test_cursor_is_returned_for_the_next_page(rpc):
    rpc.state["body"] = {"meta": {"components": [{"key": "a"}], "cursor": {"after": 123}}}
    out = json.loads(rpc("tools/call", {"name": "figma_get_team_components", "arguments": {"team_id": "t"}}, OPEN)["content"][0]["text"])
    assert out["result"]["next_cursor"] == "123" and "after" in out["next_page"]
    rpc.state["body"] = {"versions": [{"id": "1"}], "pagination": {"next_page": "https://api.figma.com/v1/files/k/versions?after=77"}}
    out = json.loads(rpc("tools/call", {"name": "figma_get_file_versions", "arguments": {"file_key": "k"}}, OPEN)["content"][0]["text"])
    assert out["result"]["next_cursor"] == "77"


def test_local_limit_offset(rpc):
    rpc.state["body"] = {"projects": [{"id": str(i)} for i in range(120)]}
    call = lambda **a: json.loads(rpc("tools/call", {"name": "figma_get_team_folders", "arguments": {"team_id": "t", **a}}, OPEN)["content"][0]["text"])
    first = call(limit=20)
    assert len(first["result"]["projects"]) == 20 and first["result"]["next_offset"] == 20 and "offset=20" in first["next_page"]
    last = call(limit=50, offset=100)
    assert [p["id"] for p in last["projects"]] == [str(i) for i in range(100, 120)] and "next_offset" not in last
    assert "limit" not in rpc.sent[-1].url.params and "offset" not in rpc.sent[-1].url.params
    assert "limit must be 50 or less" in rpc("tools/call", {"name": "figma_get_team_folders", "arguments": {"team_id": "t", "limit": 99}}, OPEN)["content"][0]["text"]


def test_oversized_answer_says_how_to_narrow(rpc):
    rpc.state["body"] = {"document": {"children": [{"name": "x" * 590, "id": str(i)} for i in range(45)], "more": [{"n": "y" * 590} for _ in range(45)]}}
    text = rpc("tools/call", {"name": "figma_get_file_full", "arguments": {"file_key": "k"}}, OPEN)["content"][0]["text"]
    body = json.loads(text)
    assert body["next_page"] and "depth" in body["next_page"]


# ---- write-once: tool level, all classes served -----------------------------------------------------------

def _app(responder):
    async def send(client, request, **kw):
        return responder(request)

    app = FastMCP("t")
    G.register(app, lambda: GeneratedClient(FigmaClient(FigmaCredentials("k"))), check_grant=lambda n: True,
               served=("read", "restricted_read", "write", "high_risk"), guard=generated_page.guard, shape=generated_page.shape)
    return app, send


async def _run(monkeypatch, name, args, responder):
    app, send = _app(responder)
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    res = await app.call_tool(name, args)
    content = res[0] if isinstance(res, tuple) else res
    return json.loads(content[0].text)


WRITES = [("figma_post_comment", {"file_key": "k", "body": {"message": "hi"}}),
          ("figma_delete_file_comment", {"file_key": "k", "comment_id": "c"}),
          ("figma_post_team_folder", {"team_id": "t", "body": {"name": "n"}})]


@pytest.mark.asyncio
@pytest.mark.parametrize("name,args", WRITES)
@pytest.mark.parametrize("make,unknown", [
    (lambda r: httpx.Response(500, json={"err": "x"}, request=r), True),
    (lambda r: httpx.Response(503, text="", request=r), True),
    (lambda r: httpx.Response(200, content=b"", request=r), True),
    (lambda r: httpx.Response(302, headers={"Location": "http://x"}, request=r), True),
    (lambda r: httpx.Response(429, json={"err": "slow"}, request=r), False),
])
async def test_write_is_sent_once_and_outcome_is_clear(monkeypatch, name, args, make, unknown):
    sent = []

    def responder(request):
        sent.append(request)
        return make(request)

    err = (await _run(monkeypatch, name, args, responder))["error"]
    assert len(sent) == 1
    if unknown:
        assert "may have been made" in err["message"] and err["retryable"] is False
    else:
        assert "Not executed" in err["message"] and err["retryable"] is True and err["code"] == "rate_limited"


@pytest.mark.asyncio
@pytest.mark.parametrize("name,args", WRITES)
async def test_write_timeout_is_unknown(monkeypatch, name, args):
    def responder(request):
        raise httpx.ReadTimeout("t", request=request)

    err = (await _run(monkeypatch, name, args, responder))["error"]
    assert "may have been made" in err["message"] and err["retryable"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("name,args", WRITES)
async def test_write_4xx_gives_the_real_reason(monkeypatch, name, args):
    err = (await _run(monkeypatch, name, args, lambda r: httpx.Response(403, json={"message": "Invalid scope for this token"}, request=r)))["error"]
    assert "Invalid scope for this token" in err["message"] and "may have been made" not in err["message"] and err["retryable"] is False


@pytest.mark.asyncio
async def test_write_success_and_empty_204(monkeypatch):
    out = await _run(monkeypatch, "figma_post_comment", WRITES[0][1], lambda r: httpx.Response(200, json={"id": "9"}, request=r))
    assert out == {"id": "9"}
    out = await _run(monkeypatch, "figma_delete_file_comment", WRITES[1][1], lambda r: httpx.Response(204, request=r))
    assert out == {"ok": True}


@pytest.mark.asyncio
async def test_read_still_retries_429(monkeypatch):
    calls = []

    def responder(request):
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "0"}, json={"err": "x"}, request=request)

    err = (await _run(monkeypatch, "figma_get_team", {"team_id": "t"}, responder))["error"]
    assert len(calls) == 3 and err["retryable"] is True and "Not executed" not in err["message"]


@pytest.mark.asyncio
async def test_old_client_behaviour_unchanged(monkeypatch):
    async def send(client, request, **kw):
        return httpx.Response(302, headers={"Location": "http://x"}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    data, _ = await FigmaClient(FigmaCredentials("k")).request("POST", "https://api.figma.com", "/v1/x")
    assert data is None  # old tools keep their answer for a redirect


def test_figma_error_flags():
    assert FigmaError(429, "m", "refused").refused is True
    assert FigmaError(500, "m", "unknown").retryable is False
    assert FigmaError(404, "m").refused is None
