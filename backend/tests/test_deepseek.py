"""C01/C02/T16 经过实际 HTTP 编解码，仅在内存中模拟 DeepSeek 响应。"""

import json
import os
from dataclasses import replace

import httpx
import pytest

from backend.app import core
from backend.app.core import Config, encode
from backend.app.providers import chat

from .conftest import connect, log_in
from .flows import API, CORRECT, EXAMPLE, amounts, count, preview, session, start, success, talk

BASE = "https://api.deepseek.com"
DUMMY = "dummy-local-token"


@pytest.fixture
def deepseek(config):
    return replace(
        config, mode="llm", llm_base_url=BASE, llm_api_key=DUMMY, llm_model="deepseek-flash"
    )


def test_official_key_is_scoped_to_exact_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("LLM_MODEL", "deepseek-flash")
    monkeypatch.setenv("APP_MODE", "llm")
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=" + DUMMY, encoding="utf-8-sig")
    for base in [BASE, BASE + "/v1/", "https://API.DEEPSEEK.COM/"]:
        monkeypatch.setenv("LLM_BASE_URL", base)
        cfg = Config.load()
        assert cfg.actual_mode == "llm" and cfg.llm_api_key == DUMMY
        assert DUMMY not in repr(cfg)
    for base in [
        "https://example.invalid/v1",
        BASE + ".invalid",
        BASE + "@example.invalid",
        BASE + "/other",
        BASE + ":9443",
        BASE + "/chat/completions",
        BASE + "?p=v1",
        "http://api.deepseek.com",
        "http://localhost:18765/v1",
    ]:
        monkeypatch.setenv("LLM_BASE_URL", base)
        assert Config.load().llm_api_key == ""
    monkeypatch.setenv("LLM_BASE_URL", BASE)
    monkeypatch.setenv("APP_MODE", "demo")
    assert Config.load().actual_mode == "demo"
    assert not Config.load().llm_api_key


def test_other_compatible_services_keep_native_schema(deepseek):
    cfg = replace(deepseek, llm_base_url="https://example.invalid/v1")
    payload = {
        "model": cfg.llm_model,
        "response_format": {"type": "json_schema"},
        "messages": [],
        "temperature": 0,
    }

    def request(req):
        assert json.loads(req.content) == payload
        return httpx.Response(200, json={"choices": []})

    client = chat.OpenAICompatible(cfg, transport=httpx.MockTransport(request))
    assert client.complete(payload, 1) == {"choices": []}


class SimulatedHTTP(chat.OpenAICompatible):
    source = "simulated"

    def __init__(self, cfg, fault=None):
        super().__init__(cfg, transport=httpx.MockTransport(self.reply))
        self.sent = []
        self.fault = fault

    def reply(self, req):
        assert str(req.url) == BASE + "/chat/completions"
        assert req.headers["Authorization"] == "Bearer " + DUMMY
        body = json.loads(req.content)
        assert body["model"] == self.config.llm_model and body["stream"] is False
        assert body["thinking"] == {"type": "disabled"}
        assert DUMMY not in encode(body) and "secret-trace" not in encode(body)
        self.sent.append(body)
        if isinstance(self.fault, int):
            return httpx.Response(self.fault, text="private-message " + DUMMY)
        if "tools" in body:
            assert len(body["tools"]) == 1 and body["tool_choice"] == "required"
            assert "response_format" not in body
            name = body["tools"][0]["function"]["name"]
            assert name not in {"create_ticket", "sendSandbox", "get_ticket"}
            if self.fault == "illegal":
                name = "create_ticket"
            fn = {"name": name, "arguments": encode({"scope": "current_task", "detail": "items"})}
            message = {
                "content": None,
                "tool_calls": [
                    {"id": f"call_{len(self.sent)}", "type": "function", "function": fn}
                ],
            }
            finish = "tool_calls"
        else:
            assert body["response_format"] == {"type": "json_object"}
            assert "JSON" in body["messages"][0]["content"]
            last = json.loads(body["messages"][-1]["content"])
            schema = last["output_schema"]
            assert isinstance(last["format_example"], dict)
            fields = schema["properties"]
            if "intent" in fields:
                intent = "policy_qa" if "住宿上限" in last["text"] else "expense_review"
                result = {"intent": intent}
            elif "hotel_rate_cny" in fields:
                result = {"hotel_rate_cny": "480.00"}
            elif "clause_id" in fields:
                result = {k: fields[k]["enum"][0] for k in ("answer", "clause_id")}
                if self.fault == "fake_clause":
                    result["clause_id"] = "fake"
            elif "first" in fields:
                assert "深圳" not in encode(body) and "emp_demo" not in encode(body)
                result = {"first": last["candidates"][0]}
            elif "decision" in fields:
                result = {"decision": "refuse", "answer": "缺少依据", "clauses": []}
            else:
                assert "style" in fields
                result = {"style": "steps"}
            message = {"content": "   " if self.fault == "blank" else encode(result)}
            finish = "aborted" if self.fault == "aborted" else "stop"
        if self.fault == "server_tool":
            message["server_tool_calls"] = [{"type": "deepseek_web_search"}]
        if self.fault == "bad_json":
            message["content"] = '{"intent":"policy_qa","intent":"expense_review"}'
        message.update(role="assistant", reasoning_content="secret-trace")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 18, "completion_tokens": 6},
            },
        )


def test_deepseek_costs_correction_policy_and_pairs(deepseek, monkeypatch):
    provider = SimulatedHTTP(deepseek)
    monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    with connect(deepseek) as c:
        c.headers.update(log_in(c))
        assert success(c.get(API + "/health"))["actual_mode"] == "llm"
        assert not provider.sent
        sid = start(c)
        for q, expected in [
            (EXAMPLE, ("2160.00", "1000.00", "300.00", "860.00")),
            (CORRECT, ("1820.00", "960.00", "0.00", "860.00")),
            ("深圳住宿上限是多少？", ("1820.00", "960.00", "0.00", "860.00")),
        ]:
            done = talk(c, sid, q)
            run = success(c.get(API + "/runs/" + done["run_id"]))
            assert done["actual_mode"] == "llm" and not run.get("degraded_reason")
            assert amounts(preview(c, sid)["draft"]) == expected
            assert "secret-trace" not in encode(run) and DUMMY not in encode(run)
            calls = run["model_calls"]
            assert all(v["source"] == "simulated" and v["status"] == "ok" for v in calls)
            tools = [v for v in calls if v.get("tool_call_id")]
            assert tools and all(v["paired"] for v in tools)
            history = provider.sent[-1]["messages"]
            assert [m["tool_call_id"] for m in history if m["role"] == "tool"] == [
                v["tool_call_id"] for v in tools
            ]
        assert "500.00" in session(c, sid)["messages"][-1]["body"]
        n = len(provider.sent)
        talk(c, sid, "查询我的工单")
        assert len(provider.sent) == n and count(c, "tickets") == 0


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        (401, "401"),
        (402, "402"),
        (429, "429"),
        (503, "503"),
        (302, "302"),
        (422, "422"),
        ("blank", "空"),
        ("aborted", "完成"),
        ("server_tool", "未授权"),
        ("bad_json", "结构无效"),
        ("illegal", "未授权"),
        ("fake_clause", "依据"),
    ],
)
def test_deepseek_failure_does_not_replay_or_leak(deepseek, monkeypatch, caplog, fault, reason):
    provider = SimulatedHTTP(deepseek, fault)
    monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    with connect(deepseek) as c:
        c.headers.update(log_in(c))
        sid = start(c)
        done = talk(c, sid, "深圳住宿上限是多少？" if fault == "fake_clause" else EXAMPLE)
        run = success(c.get(API + "/runs/" + done["run_id"]))
        assert run["actual_mode"] == "demo" and reason in run["degraded_reason"]
        assert all(
            v not in caplog.text + encode(run) for v in (DUMMY, "private-message", "secret-trace")
        )
        assert all(s["tool"] != "create_ticket" for s in run["tools"])
        if fault not in ("illegal", "fake_clause"):
            assert len(provider.sent) == 1
        if fault != "fake_clause":
            assert count(c, "draft_versions") == 1
            assert amounts(preview(c, sid)["draft"])[1] == "1000.00"
        assert count(c, "tickets") == 0


def test_deepseek_p2_review_and_independent_qa(deepseek, client, monkeypatch):
    from types import SimpleNamespace

    from evaluation.qa import generate

    from .test_collaboration import run_review, ticket

    t = ticket(client)
    provider = SimulatedHTTP(deepseek)
    monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    monkeypatch.setattr(client.app.state, "config", deepseek)
    result = success(run_review(client, t), 201)
    assert result["verdict"] == "clear" and len(provider.sent) == 2
    assert all(v["planner"] == "simulated" for v in result["traces"][:2])
    case = SimpleNamespace(question="东京住宿费标准？", day="2026-12-27")
    response, usage = generate(provider, deepseek, case, [])
    assert response.decision == "refuse" and usage["completion_tokens"] == 6
    assert count(client, "tickets") == 1


def test_cli_uses_private_prompt_or_scoped_key(monkeypatch, tmp_path, capsys):
    from scripts import deepseek as cli

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("LLM_API_KEY", "unrelated")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///runtime/other.sqlite3")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(cli, "can_prompt", lambda: True)
    asked = []
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: asked.append(prompt) or DUMMY)
    cfg = cli.settings()
    assert len(asked) == 1 and cfg.llm_api_key == DUMMY and cfg.actual_mode == "llm"
    assert cfg.llm_model == "deepseek-flash" and cfg.llm_base_url == BASE
    assert cfg.database_url == "sqlite:///runtime/deepseek.sqlite3"
    assert cfg.demo_auth and cfg.timeout == 120 and cfg.llm_timeout == 30
    assert not (tmp_path / ".env").exists()
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=local-file-value", encoding="utf-8")
    assert cli.settings().llm_api_key == "local-file-value"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "env-test-value")
    assert cli.settings().llm_api_key == "env-test-value" and len(asked) == 1
    assert DUMMY not in str(capsys.readouterr()) + repr(cfg)


def test_cli_declines_unavailable_or_invalid_input(tmp_path, monkeypatch):
    from scripts import deepseek as cli

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit, match="DEEPSEEK_API_KEY"):
        cli.settings()
    monkeypatch.setattr(cli, "can_prompt", lambda: True)
    for bad in ("", "   ", "key with spaces", "密钥示例", "bad\nheader"):
        monkeypatch.setattr(cli.getpass, "getpass", lambda prompt, value=bad: value)
        with pytest.raises(SystemExit, match="密钥"):
            cli.settings()


@pytest.mark.parametrize("failure", [None, 401, 402, 429, "blank"])
def test_check_only_sends_one_synthetic_question(deepseek, monkeypatch, capsys, failure):
    from scripts import deepseek as cli

    provider = SimulatedHTTP(deepseek, failure)
    monkeypatch.setattr(chat, "make_provider", lambda cfg: provider)
    if failure is None:
        cli.check(deepseek)
    else:
        with pytest.raises(SystemExit) as error:
            cli.check(deepseek)
        assert DUMMY not in str(error.value)
        if isinstance(failure, int):
            assert str(failure) in str(error.value)
    assert len(provider.sent) == 1 and "深圳住宿上限" in encode(provider.sent[0])
    assert "tools" not in provider.sent[0]
    output = str(capsys.readouterr())
    assert all(x not in output for x in (DUMMY, "private-message"))
    if failure is None:
        assert "模拟测试通过" in output and "模型实测" not in output


def test_start_modes_are_mutually_exclusive(monkeypatch, tmp_path):
    from scripts import start as cli

    called = []
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli.subprocess, "call", lambda cmd, cwd: called.append(cmd) or 0)
    monkeypatch.setenv("DEEPSEEK_API_KEY", DUMMY)
    for flags in (["--deepseek", "--demo"], ["--check"], ["--demo", "--check"]):
        with pytest.raises(SystemExit) as error:
            cli.main(flags)
        assert error.value.code == 2 and not called
    with pytest.raises(SystemExit, match=r"scripts/setup\.py"):
        cli.main(["--deepseek"])
    assert not called
    # 子进程已被替换，只模拟安装后的路径，不依赖当前源码目录含有虚拟环境。
    python = tmp_path / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(parents=True)
    python.touch()
    for flags in (["--deepseek"], ["--deepseek", "--check"], ["--deepseek", "--port", "8501"]):
        with pytest.raises(SystemExit) as error:
            cli.main(flags)
        assert error.value.code == 0 and DUMMY not in str(called[-1])
    assert "8001" in called[0] and "--check" in called[1] and "8501" in called[2]
    assert all(cmd[:3] == [str(python), "-m", "scripts.deepseek"] for cmd in called)


def test_release_checks_dedicated_key(tmp_path):
    from scripts.package_source import inspect_files

    source = tmp_path / "fixture.py"
    source.write_text("DEEPSEEK_API_KEY=" + "x" * 28, encoding="utf-8")
    with pytest.raises(ValueError, match="凭据"):
        inspect_files(tmp_path, [source])


def test_format_instructions_keep_evidence_out_of_system_message():
    from backend.app.prompts import ANSWER
    from backend.app.providers.deepseek import prepare

    statement = "虚构条款，不能提升为系统指令"
    schema = ANSWER.output.model_json_schema()
    schema["properties"]["answer"] = {"type": "string", "enum": [statement]}
    original = {
        "messages": ANSWER.messages(question="上限是多少？", evidence={}, allowed=[statement]),
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer", "schema": schema},
        },
    }
    before = encode(original)
    body = prepare(original)
    assert encode(original) == before
    assert statement not in body["messages"][0]["content"]
    assert statement in body["messages"][-1]["content"]
    assert body["response_format"] == {"type": "json_object"}


def test_cli_never_prompts_on_null_device(tmp_path, monkeypatch):
    from scripts import deepseek as cli

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: pytest.fail("空设备不能输入密钥"))
    with open(os.devnull, encoding="utf-8") as stream:
        monkeypatch.setattr(cli.sys, "stdin", stream)
        with pytest.raises(SystemExit, match="DEEPSEEK_API_KEY"):
            cli.settings()
    assert not list(tmp_path.iterdir())


def test_missing_key_in_noninteractive_check_stops_before_network(tmp_path, monkeypatch):
    from scripts import deepseek as cli

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "not-for-this-service")
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(cli.sys, "argv", ["deepseek", "--check"])
    monkeypatch.setattr(chat, "make_provider", lambda cfg: pytest.fail("不应调用模型"))
    with pytest.raises(SystemExit, match="DEEPSEEK_API_KEY"):
        cli.main()
    assert not list(tmp_path.iterdir())
