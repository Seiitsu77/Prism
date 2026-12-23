"""Pinned multilingual E5-small for symmetric, offline item-to-item encoding."""

import hashlib
import json
from importlib.metadata import version
from pathlib import Path

# Official files from the revision below. No fallback to a Hub ID or pickle.
ARTIFACTS = {
    "model.safetensors": "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


class LocalE5:
    name = "intfloat/multilingual-e5-small"
    revision = "fd1525a9fd15316a2d503bf26ab031a61d056e98"
    dimension = 384

    def __init__(self, directory: Path, device: str = "cpu"):
        if device not in ("cpu", "cuda") or not directory.is_dir():
            raise ValueError("expected local E5 directory and cpu or cuda")
        self.directory = directory.resolve()
        self.device = device
        self.model = None
        self.config = (self.directory / "config.json").read_bytes()
        precision = "cuda-fp16" if device == "cuda" else "cpu-fp32"
        packages = "/".join(f"{p}-{version(p)}" for p in ("torch", "tokenizers", "transformers"))
        self.recipe = (f"query-both/masked-mean-fp32/512/v1/{precision}/{packages}/"
                       f"config-{hashlib.sha256(self.config).hexdigest()}")

    def _load(self):
        for name, expected in ARTIFACTS.items():
            if digest(self.directory / name) != expected:
                raise ValueError(f"wrong E5 checksum for {name}")
        if (self.directory / "adapter_config.json").exists():
            raise ValueError("unexpected adapter")
        import torch
        from transformers import BertConfig, BertModel, XLMRobertaTokenizerFast

        config = BertConfig.from_dict(json.loads(self.config))
        if config.hidden_size != self.dimension or config.max_position_embeddings != 512:
            raise ValueError("incompatible E5 configuration")
        self.tokenizer = XLMRobertaTokenizerFast(tokenizer_file=str(self.directory / "tokenizer.json"))
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = BertModel.from_pretrained(
            self.directory, config=config, local_files_only=True, use_safetensors=True, dtype=dtype,
        ).eval().to(self.device)

    def encode(self, texts):
        import torch

        if self.model is None:
            self._load()
        batch = self.tokenizer(["query: " + text for text in texts], return_tensors="pt",
                               padding=True, truncation=True, max_length=512).to(self.device)
        with torch.inference_mode():
            hidden = self.model(**batch).last_hidden_state.float()
            mask = batch["attention_mask"].unsqueeze(-1)
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
            return pooled.cpu().numpy()
