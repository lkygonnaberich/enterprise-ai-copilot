"""在有时间和大小限制的子进程读取 PDF 和 DOCX。只返回文本，不提取附件。"""

import io
import json
import logging
import os
import sys
import zipfile
from pathlib import PurePosixPath

MAX_CHARS = 200_000
MAX_DOCX_BYTES = 32 * 1024 * 1024


class Unreadable(Exception):
    pass


def read_pdf(blob: bytes) -> str:
    from pypdf import PdfReader

    pdf = PdfReader(io.BytesIO(blob), strict=True)
    if pdf.is_encrypted:
        raise Unreadable("加密 PDF 暂不支持。")
    if len(pdf.pages) > 100:
        raise Unreadable("PDF 不能超过 100 页。")
    pieces = []
    size = 0
    for i, page in enumerate(pdf.pages, 1):
        text = page.extract_text().strip()
        size += len(text)
        if size > MAX_CHARS:
            raise Unreadable("PDF 文本过长。")
        if text:
            pieces.append(f"## 第 {i} 页\n{text}")
    if not pieces:
        raise Unreadable("未检测到文本层，扫描件暂不支持。")
    return "\n\n".join(pieces)


def read_docx(blob: bytes) -> str:
    from defusedxml.ElementTree import fromstring

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        files = archive.infolist()
        if len(files) > 512 or sum(v.file_size for v in files) > MAX_DOCX_BYTES:
            raise Unreadable("DOCX 解压体积或文件数超限。")
        names = set()
        for f in files:
            name = f.filename
            path = PurePosixPath(name)
            if (
                path.is_absolute()
                or "\\" in name
                or ".." in path.parts
                or ":" in name
                or name in names
            ):
                raise Unreadable("DOCX 中含不安全路径。")
            if f.flag_bits & 1 or name.lower().endswith((".bin", ".exe")) or "/embeddings/" in name:
                raise Unreadable("不支持带密码、宏或嵌入对象的 DOCX。")
            if f.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise Unreadable("DOCX 压缩格式不支持。")
            names.add(name)
        content = fromstring(archive.read("[Content_Types].xml"), forbid_dtd=True)
        if not any(
            n.get("PartName") == "/word/document.xml"
            and n.get("ContentType")
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
            for n in content
        ):
            raise Unreadable("缺少 DOCX 正文信息。")
        doc = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    body = doc.find(ns + "body")
    if body is None:
        raise Unreadable("DOCX 正文为空。")

    def text(element):
        return "".join(node.text or "" for node in element.iter(ns + "t")).strip()

    pieces = []
    for item in body:
        if item.tag == ns + "p" and (paragraph := text(item)):
            style = item.find(f"{ns}pPr/{ns}pStyle")
            if style is not None and style.get(ns + "val", "").lower().startswith(
                ("heading", "标题")
            ):
                paragraph = "## " + paragraph
            pieces.append(paragraph)
        if item.tag == ns + "tbl":
            rows = []
            for row in item.findall(ns + "tr"):
                cells = [text(c).replace("|", "｜") for c in row.findall(ns + "tc")]
                if any(cells):
                    rows.append("|" + "|".join(cells) + "|")
            if rows:
                rows.insert(1, "|" + ("---|" * (rows[0].count("|") - 1)))
                pieces.append("\n".join(rows))
    return "\n\n".join(pieces)


def main():
    logging.disable(logging.CRITICAL)
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (6, 7))
        if sys.platform.startswith("linux"):
            resource.setrlimit(resource.RLIMIT_AS, (600 * 1024**2, 600 * 1024**2))
    try:
        blob = sys.stdin.buffer.read(10 * 1024**2 + 1)
        body = read_pdf(blob) if sys.argv[1] == ".pdf" else read_docx(blob)
        if len(body) > MAX_CHARS:
            raise Unreadable("文档文本过长。")
        response = {"body": body}
    except Unreadable as exc:
        response = {"error": str(exc)}
    except Exception:
        response = {"error": "文件解析失败，请检查是否损坏或格式不符。"}
    sys.stdout.buffer.write(json.dumps(response, ensure_ascii=False).encode())


if __name__ == "__main__":
    main()
