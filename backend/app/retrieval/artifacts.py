"""Immutable model and tokenizer revisions used by the installer and inference."""
MODELS = {
    "bge-small-zh-v1.5": ("75c43b069aac4d136ba6bc1122f995fedcfd2781", {
        "onnx/model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
        "tokenizer.json": "cdb3043fc938fc918c06e66cf704c2ba58f88747",
    }),
    "bge-reranker-base": ("280bcc27a84e0b898c251e06fddb25171bd9b101", {
        "onnx/model_quantized.onnx": "dd98f3e67837d23210a6b7550c08cced4f61845b940ac45be3565840a10f3244",
        "tokenizer.json": "48564c5c7d3fa64d85d95e65414a542385f88b0f128fd8d4163fd7a57f2be05c",
    }),
}
