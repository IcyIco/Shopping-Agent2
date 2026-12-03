"""Local CPU inference. Model files are installed explicitly, outside the repository."""
import asyncio
from pathlib import Path

import numpy as np

from app.retrieval.artifacts import MODELS

EMBED = "bge-small-zh-v1.5"
RERANK = "bge-reranker-base"
EMBED_VERSION = "cls-normalized-int8:" + MODELS[EMBED][0]
MODEL_VERSION = ":".join(MODELS[name][0] for name in (EMBED, RERANK))


class RetrievalUnavailable(RuntimeError):
    pass


class LocalModels:
    def __init__(self, directory: Path | None):
        self.directory = directory
        self.loaded = {}
        self.lock = asyncio.Lock()

    def _load(self, name):
        from onnxruntime import InferenceSession, SessionOptions
        from tokenizers import Tokenizer

        if not self.directory:
            raise RetrievalUnavailable("模型目录尚未配置")
        directory = self.directory / name / MODELS[name][0]
        tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=512)
        pad = "[PAD]" if name == EMBED else "<pad>"
        tokenizer.enable_padding(pad_id=tokenizer.token_to_id(pad), pad_token=pad)
        options = SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        session = InferenceSession(str(directory / "model_quantized.onnx"), sess_options=options,
                                   providers=["CPUExecutionProvider"])
        return tokenizer, session

    def _run(self, name, values):
        if name not in self.loaded:
            self.loaded[name] = self._load(name)
        tokenizer, session = self.loaded[name]
        encoded = tokenizer.encode_batch(values)
        fields = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
        inputs = {i.name: np.asarray([getattr(e, fields[i.name]) for e in encoded], dtype=np.int64)
                  for i in session.get_inputs()}
        output = session.run(None, inputs)[0]
        if name == EMBED:
            cls = output[:, 0, :]
            return (cls / np.linalg.norm(cls, axis=1, keepdims=True)).tolist()
        logits = np.clip(output.reshape(-1), -50, 50)
        return (1 / (1 + np.exp(-logits))).tolist()

    async def _infer(self, name, values):
        async with self.lock:
            try:
                return await asyncio.to_thread(self._run, name, values)
            except Exception as exc:
                raise RetrievalUnavailable("本地检索模型不可用") from exc

    async def embeddings(self, passages):
        return await self._infer(EMBED, passages)

    async def query(self, text):
        return (await self.embeddings(["为这个句子生成表示以用于检索相关文章：" + text]))[0]

    async def rerank(self, query, passages):
        return await self._infer(RERANK, [(query, p) for p in passages])
