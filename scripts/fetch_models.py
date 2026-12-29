"""显式下载或离线核对 P1 复现权重。普通安装、启动、测试和构建都不调用此脚本。"""

import argparse
import hashlib
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "runtime/models"


@dataclass(frozen=True)
class Asset:
    repo: str
    commit: str
    source: str
    name: str
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.commit}/{self.source}"


def onnx(repo, revision, directory, weights, vocab):
    return (
        Asset(
            repo,
            revision,
            "onnx/model_quantized.onnx",
            directory + "/model.onnx",
            *weights,
        ),
        Asset(repo, revision, "tokenizer.json", directory + "/tokenizer.json", *vocab),
    )


def qwen(size, revision, length, sha):
    filename = f"Qwen3-{size}-Q8_0.gguf"
    return (
        Asset(
            f"Qwen/Qwen3-{size}-GGUF",
            revision,
            filename,
            "chat/" + filename,
            length,
            sha,
        ),
    )


GROUPS = {
    "embed": onnx(
        "Xenova/bge-small-zh-v1.5",
        "75c43b069aac4d136ba6bc1122f995fedcfd2781",
        "embed",
        (24010842, "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"),
        (439125, "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"),
    ),
    "rerank": onnx(
        "Xenova/bge-reranker-base",
        "280bcc27a84e0b898c251e06fddb25171bd9b101",
        "rerank",
        (279301077, "dd98f3e67837d23210a6b7550c08cced4f61845b940ac45be3565840a10f3244"),
        (17098079, "48564c5c7d3fa64d85d95e65414a542385f88b0f128fd8d4163fd7a57f2be05c"),
    ),
    "qa": qwen(
        "0.6B",
        "23749fefcc72300e3a2ad315e1317431b06b590a",
        639446688,
        "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",
    ),
    "tools": qwen(
        "1.7B",
        "90862c4b9d2787eaed51d12237eafdfe7c5f6077",
        1834426016,
        "061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a",
    ),
}


def verify(path: Path, asset: Asset):
    if not path.is_file() or path.stat().st_size != asset.size:
        raise ValueError("文件不存在或大小不符")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != asset.sha256:
            raise ValueError("文件校验失败。请核对来源和版本，脚本不会覆盖已有文件")


def prepare(folder: Path, asset: Asset, check: bool):
    path = folder / asset.name
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("请提供独立的模型目录")
    if check or path.exists():
        verify(path, asset)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"下载 {asset.name}，{asset.size / 1_000_000:.1f} MB", flush=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        with urlopen(asset.url, timeout=120) as response, temp.open("wb") as out:
            if response.status != 200 or not response.url.startswith("https://"):
                raise ValueError("未获得完整的 HTTPS 响应")
            while chunk := response.read(1024 * 1024):
                if out.tell() + len(chunk) > asset.size:
                    raise ValueError("响应超过预期大小")
                out.write(chunk)
        verify(temp, asset)
        if path.exists():
            verify(path, asset)
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups", choices=list(GROUPS), nargs="+")
    parser.add_argument("--dir", type=Path, default=MODELS, help="模型根目录")
    parser.add_argument("--check", action="store_true", help="只验证本地文件，禁止下载")
    args = parser.parse_args()
    for key in dict.fromkeys(args.groups):
        for asset in GROUPS[key]:
            try:
                prepare(args.dir, asset, args.check)
            except (ValueError, OSError) as error:
                raise SystemExit(f"{asset.name} 未就绪。{error}") from None
            print("已校验", asset.name)


if __name__ == "__main__":
    main()
