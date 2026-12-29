"""上传输入的类型边界。只把通过解析的文本交给分段器。"""

import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from ..core import Problem
from ..schemas.contracts import Day, Id, Model
from .catalog import segments

MIMES = {
    ".md": {"text/markdown", "text/plain", "text/x-markdown"},
    ".txt": {"text/plain"},
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
}


class Metadata(Model):
    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    version: Id
    visibility: Literal["employees", "admin"]
    effective_from: Day
    effective_to: Day | None = None
    replaces_id: Id | None = None

    @model_validator(mode="after")
    def check_bounds(self):
        if re.search(r"[\x00-\x1f\x7f]", self.title):
            raise ValueError("标题不能含控制字符")
        start = date.fromisoformat(self.effective_from)
        if self.effective_to and date.fromisoformat(self.effective_to) < start:
            raise ValueError("资料日期倒置")
        return self


class ParseFailure(Exception):
    pass


def extension(name: str, mime: str, data: bytes) -> str:
    if not name or len(name) > 255 or re.search(r"[\\/\x00-\x1f:]", name):
        raise Problem(422, "VALIDATION_ERROR", "请使用不含路径的文件名。")
    ext = Path(name).suffix.lower()
    mime = mime.split(";")[0].strip().lower()
    if ext not in MIMES or mime not in MIMES[ext] | {"application/octet-stream", ""}:
        raise Problem(
            415, "UNSUPPORTED_MEDIA", "请上传 Markdown、TXT、PDF 或 DOCX，检查扩展名和类型。"
        )
    if data:
        binary = next(
            (
                kind
                for kind, prefix in ((".pdf", b"%PDF-"), (".docx", b"PK\x03\x04"))
                if data.startswith(prefix)
            ),
            None,
        )
        if binary != (ext if ext in (".pdf", ".docx") else None) or (not binary and b"\0" in data):
            raise Problem(415, "UNSUPPORTED_MEDIA", "文件内容与扩展名不一致。")
    return ext


def read_body(data: bytes, ext: str) -> str:
    if not data:
        raise ParseFailure("文件为空。")
    if ext in (".md", ".txt"):
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ParseFailure("请使用 UTF-8 文本。") from exc
    try:
        completed = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("parse_worker.py")), ext],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=8,
            env={
                key: os.environ[key]
                for key in ("SYSTEMROOT", "TEMP", "TMP", "PATH")
                if key in os.environ
            },
        )
        result = json.loads(completed.stdout)
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise ParseFailure("解析超时或文件过于复杂，请缩小文件再试。") from exc
    if "error" in result:
        raise ParseFailure(result["error"])
    return result["body"]


def parse_sections(data: bytes, ext: str, title: str) -> list[tuple[str, list[str]]]:
    body = read_body(data, ext).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise ParseFailure("正文为空。")
    if len(body) > 200_000:
        raise ParseFailure("正文不能超过 20 万字。")
    parts = re.split(
        r"^(?:#{1,6}[ \t]+(.+)|(?=第[一二三四五六七八九十百0-9]+[章节条])([^\n]{1,120})$)",
        body,
        flags=re.M,
    )
    groups = [(title, parts[0])]
    for i in range(1, len(parts), 3):
        heading = parts[i] or parts[i + 1]
        groups.append((heading, parts[i + 2] if parts[i] else heading + parts[i + 2]))
    sections = []
    count = 0
    for heading, content in groups:
        chunks = segments(content)
        if not chunks:
            continue
        count += len(chunks)
        if len(heading) > 200 or count > 1000 or any(len(chunk) > 1500 for chunk in chunks):
            raise ParseFailure("标题、表格行或分块数量超限，请拆分资料。")
        sections.append((heading, chunks))
    if not sections:
        raise ParseFailure("正文为空，请在标题后提供内容。")
    return sections
