"""显式提供的本地中文 BERT 向量与交叉编码器。没有模型下载路径。"""

import hashlib
import math
from pathlib import Path


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class LocalEncoder:
    def __init__(self, path: Path, *, reranker: bool = False):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model = path / "model.onnx"
        token = path / "tokenizer.json"
        self.model_sha = checksum(model)
        self.token_sha = checksum(token)
        self.tokenizer = Tokenizer.from_file(str(token)).compile()
        self.pad_id = (
            self.tokenizer.token_to_id("[PAD]") or self.tokenizer.token_to_id("<pad>") or 0
        )
        self.reranker = reranker
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 4
        self.session = ort.InferenceSession(
            str(model), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        first = self.session.get_outputs()[0]
        if reranker:
            if len(first.shape) != 2 or first.shape[-1] != 1:
                raise ValueError("需要单分数重排模型")
        else:
            if (
                len(first.shape) != 3
                or not isinstance(first.shape[-1], int)
                or not 1 <= first.shape[-1] <= 4096
            ):
                raise ValueError("需要固定维度的 token 向量")
        self.dimension = first.shape[-1]
        self.name = {
            "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc": "bge-small-zh-v1.5",
            "dd98f3e67837d23210a6b7550c08cced4f61845b940ac45be3565840a10f3244": "bge-reranker-base",
        }.get(self.model_sha, "local-onnx")
        self.name += "-" + self.model_sha[:12]
        self.encoded = 0

    def _run(self, values: list):
        import numpy as np
        from tokenizers import Padding, Truncation

        if not values:
            raise ValueError("不能推理空批次")
        tokens = self.tokenizer.encode_batch(
            values, truncation=Truncation(512), padding=Padding(pad_id=self.pad_id)
        )
        data = {
            "input_ids": [v.ids for v in tokens],
            "attention_mask": [v.attention_mask for v in tokens],
            "token_type_ids": [v.type_ids for v in tokens],
        }
        inputs = {
            k.name: np.asarray(data[k.name], dtype=np.int64) for k in self.session.get_inputs()
        }
        result = self.session.run(None, inputs)[0]
        if not np.isfinite(result).all() or len(result) != len(values):
            raise ValueError("模型输出不可用")
        self.encoded += len(values)
        return result

    def embed(self, values: list[str]) -> list[list[float]]:
        import numpy as np

        matrix = self._run(values)[:, 0, :]
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        if (norms <= 1e-9).any() or not np.isfinite(norms).all():
            raise ValueError("向量长度异常")
        return (matrix / norms).tolist()

    def score(self, query: str, bodies: list[str]) -> list[float]:
        scores = []
        for start in range(0, len(bodies), 4):
            logits = self._run([(query, text) for text in bodies[start : start + 4]])[:, 0]
            scores.extend(float(x) for x in logits)
        if not all(math.isfinite(x) for x in scores):
            raise ValueError("重排值异常")
        return scores
