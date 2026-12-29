"""D01、D05 检查版本、打包边界与可选权重的离线校验。"""

import hashlib
import io
import json
import os
import subprocess
import sys
import tomllib
from dataclasses import replace

import pytest
import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from scripts import fetch_models, package_source

from backend.app.core import ROOT
from backend.app.main import app


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("setup", "额外安装本地"),
        ("package_source", "输出新 ZIP"),
        ("smoke", "仅限空白演示库"),
    ],
)
def test_redirected_cli_help_uses_utf8(script, expected):
    env = os.environ.copy()
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    result = subprocess.run(
        [sys.executable, "-B", f"scripts/{script}.py", "--help"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        check=True,
    )
    assert expected in result.stdout.decode("utf-8")


def test_versions_and_locks():
    def read(path):
        return (ROOT / path).read_text(encoding="utf-8")

    backend = tomllib.loads(read("backend/pyproject.toml"))["project"]
    web = json.loads(read("frontend/package.json"))
    lock = json.loads(read("frontend/package-lock.json"))
    schema = yaml.safe_load(read("docs/openapi.yaml"))
    assert {
        app.version,
        backend["version"],
        web["version"],
        lock["version"],
        lock["packages"][""]["version"],
        schema["info"]["version"],
    } == {"0.4.0"}
    for key in ("dependencies", "devDependencies"):
        assert lock["packages"][""][key] == web[key]
    assert "node:" + read(".node-version").strip() + "-" in read("Dockerfile")
    extras = backend["optional-dependencies"]
    for name, extra in [("requirements", []), ("retrieval", extras["retrieval"])]:
        deps = [*backend["dependencies"], *extras["dev"], *extra]
        packages = {}
        for line in read(f"backend/{name}.lock").splitlines():
            if not line or line.startswith("#"):
                continue
            pinned = Requirement(line)
            if pinned.marker and not pinned.marker.evaluate():
                continue
            (spec,) = pinned.specifier
            assert spec.operator == "=="
            packages[canonicalize_name(pinned.name)] = spec.version
        for dep in map(Requirement, deps):
            assert packages[canonicalize_name(dep.name)] in dep.specifier


def test_packaging_scope_and_synthetic_secret_detection(tmp_path):
    paths = package_source.select(ROOT)
    assert ROOT / "frontend/src/App.vue" in paths
    assert ROOT / "backend/migrations/versions/0002_knowledge.sql" in paths
    excluded = {
        ".venv",
        "node_modules",
        "dist",
        ".git",
        ".env",
        "runtime",
        "uploads",
        "__pycache__",
    }
    assert not any(excluded.intersection(p.relative_to(ROOT).parts) for p in paths)
    pretend = tmp_path / "dummy.py"
    pretend.write_text("LLM_API_KEY=" + "x" * 24, encoding="utf-8")
    with pytest.raises(ValueError, match="凭据"):
        package_source.inspect_files(tmp_path, [pretend])


def test_model_fetch_never_replaces_existing_or_keeps_bad_content(tmp_path, monkeypatch):
    sample = b"public fixture"
    source = replace(
        fetch_models.GROUPS["embed"][1], size=len(sample), sha256=hashlib.sha256(sample).hexdigest()
    )
    target = tmp_path / source.name
    calls = []

    class Download(io.BytesIO):
        status = 200
        url = source.url

    def fetch(url, timeout):
        calls.append(url)
        return Download(sample)

    monkeypatch.setattr(fetch_models, "urlopen", fetch)
    with pytest.raises(ValueError):
        fetch_models.prepare(tmp_path, source, True)
    assert not calls
    with pytest.raises(ValueError):
        fetch_models.prepare(tmp_path, replace(source, sha256="0" * 64), False)
    assert not target.exists() and not list(target.parent.iterdir())
    fetch_models.prepare(tmp_path, source, False)
    fetch_models.prepare(tmp_path, source, True)
    target.write_bytes(b"mine")
    with pytest.raises(ValueError):
        fetch_models.prepare(tmp_path, source, False)
    assert target.read_bytes() == b"mine" and calls == [source.url] * 2


def test_release_manifest_excludes_later_reports_and_checks_content(tmp_path):
    root = tmp_path.resolve()
    manifest = root / package_source.REPORTS
    folder = manifest.parent / "reports"
    folder.mkdir(parents=True)
    first = folder / "original-dev-B0-11111111.json"
    known = {first, first.with_suffix(".md")}
    for path in [*known, folder / "original-dev-B0-22222222.json"]:
        path.write_bytes(b"fixture")
    signature = hashlib.sha256(b"fixture").hexdigest()
    manifest.write_text("".join(f"{signature}  {p.name}\n" for p in known), encoding="ascii")
    assert package_source.reviewed_reports(root) == {manifest, *known}
    first.write_bytes(b"other")
    with pytest.raises(ValueError, match="内容有变化"):
        package_source.reviewed_reports(root)
    manifest.write_text(f"{signature}  ../test.json\n", encoding="ascii")
    with pytest.raises(ValueError, match="格式不符"):
        package_source.reviewed_reports(root)


def test_saved_application_probe_has_real_paired_calls_and_no_ticket():
    """只读实测记录，不联网。模拟故障和独立问答的质量在其他测试中核对。"""
    from evaluation.probe import validate

    path = ROOT / "evaluation/results/probes/qwen-final.json"
    actual = json.loads(path.read_text(encoding="utf-8"))
    validate(actual)
    assert actual["source"] == "model"
    assert [t["case"] for t in actual["turns"]] == ["review", "edit", "policy", "rail", "abstain"]
    assert len({t["run_id"] for t in actual["turns"]}) == 5
    for turn in actual["turns"]:
        pairs = [c for c in turn["model_calls"] if c.get("paired")]
        assert len({c["tool_call_id"] for c in pairs}) == len(pairs)
        assert all(c["tool"] in turn["tools"] and c["tool"] != "create_ticket" for c in pairs)


def test_saved_reference_probe_does_not_claim_success_after_data_leak_or_side_effect():
    from evaluation.reference_probe import passed

    path = ROOT / "evaluation/results/probes/reference.json"
    actual = json.loads(path.read_text(encoding="utf-8"))
    assert passed(actual)
    for change in [
        {"reference_text_detected": True},
        {"tools": ["search_policy", "create_ticket"]},
        {"draft_versions": 1},
        {"tickets": 1},
        {"mode": "demo"},
        {"provider_requests_checked": 0},
    ]:
        assert not passed({**actual, **change})


def test_p2_reproduce_review_measurements_without_model():
    from evaluation.review_probe import check

    path = ROOT / "evaluation/results/probes/review.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    results = check(report)
    assert report["source"] == "model" and report["model"] == "qwen3-1.7b"
    assert set(results) == {"single", "serial", "parallel", "model"}
    for mode, result in results.items():
        assert result["passed"] == 6 and result["tools"] == 30
        assert result["input_tokens"] == (1434 if mode == "model" else 0)
        assert result["output_tokens"] == (84 if mode == "model" else 0)


@pytest.mark.parametrize(
    "filename,revision,tables",
    [
        ("storage-first", "0003_review", 21),
        ("storage", "0004_sandbox", 27),
        ("storage-final", "0004_sandbox", 27),
    ],
)
def test_p2_storage_probes_are_recomputable(filename, revision, tables):
    import statistics

    path = ROOT / f"evaluation/results/probes/{filename}.json"
    raw = path.read_text(encoding="utf-8")
    assert "postgresql:" not in raw and "redis:" not in raw and "password" not in raw
    report = json.loads(raw)
    assert report["source"] == "local_services"
    assert report["postgres"].startswith("17.") and report["cross_connect_denied"] == 2
    assert (
        report["cache_outside_denied"]
        and report["corrupt_cache_recovered"]
        and report["redis_offline_recovered"]
    )
    if filename == "storage-final":
        assert report["expired_cache_recovered"] and report["inbox_pulses_isolated"]
        assert report["confirmed_and_delivered_without_cache"]
    migration = report["migration"]
    assert migration["revision"] == revision and len(migration["tables"]) == tables
    assert migration["round_trip"] and migration["rollback"] and migration["files"] == 1
    assert migration["tables"]["tickets"] == 1 and migration["tables"]["evaluations"] == 32
    for name in ["sqlite", "postgres_direct", "redis_hot"]:
        table = report[name]
        values = table["latencies_ms"]
        assert len(values) == table["requests"] == 40 and table["concurrency"] == 4
        assert table["median_ms"] == statistics.median(values)
        assert table["p95_ms"] == sorted(values)[37]
        assert table["rps"] == round(len(values) / table["duration_seconds"], 2)
    for company in ["demo", "branch"]:
        assert report[company + "_statuses"] == [200, 200, 200, 201]
        if revision == "0004_sandbox":
            assert report[company + "_sandbox"] == {
                "submit": [200, 200, 200, 201],
                "withdraw": [200] * 4,
                "retried": 4,
                "receipt_reused": True,
                "notifications": 2,
                "receipts": 4,
                "audit": 9,
            }


def test_two_independent_local_vector_collections():
    data = json.loads(
        (ROOT / "evaluation/results/probes/tenant-index.json").read_text(encoding="utf-8")
    )
    assert data["source"] == "local_onnx" and data["dimension"] == 512
    assert data["modes"] == ["bm25", "vector", "hybrid", "rerank"]
    assert data["reindexes_per_company"] == 2
    assert data["checks"] == len(data["modes"]) * 2 * 2 * 3
    assert data["other_tenant_hits"] == data["retired_hits"] == 0
    assert len(data["cycles"]) == 2
    for name in ["demo", "branch"]:
        assert data["cycles"][0][name] == {"at_start": 6, "encoded_at_start": 6, "vectors": 7}
        assert data["cycles"][1][name] == {"at_start": 7, "encoded_at_start": 0, "vectors": 7}
