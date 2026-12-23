"""Exercise the local E5 execution path with a disposable untrained miniature model."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from ml.local_e5 import ARTIFACTS, LocalE5, digest
from ml.research.embedding import vectors


class OfflineModelTests(unittest.TestCase):
    def test_local_files_required(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                LocalE5(root / "absent")
            (root / "config.json").write_text("{}")
            (root / "model.safetensors").write_bytes(b"not an E5 model")
            with self.assertRaisesRegex(ValueError, "checksum"):
                LocalE5(root)._load()

    def test_local_mean_pooling_padding_truncation_and_device(self):
        import torch
        from tokenizers import Tokenizer, models, pre_tokenizers, processors
        from transformers import BertConfig, BertModel

        with tempfile.TemporaryDirectory() as folder, torch.random.fork_rng(devices=[]):
            root = Path(folder)
            words = ["<s>", "<pad>", "</s>", "<unk>", "<mask>", "query", ":", "灯", "night", "夜"]
            tokenizer = Tokenizer(models.WordLevel({v: i for i, v in enumerate(words)}, unk_token="<unk>"))
            tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
            tokenizer.post_processor = processors.RobertaProcessing(("</s>", 2), ("<s>", 0))
            tokenizer.save(str(root / "tokenizer.json"))
            torch.manual_seed(26)
            BertModel(BertConfig(vocab_size=len(words), hidden_size=384, num_hidden_layers=1,
                                 intermediate_size=64, num_attention_heads=6)).save_pretrained(root)
            # Only the temporary fixture is allowed to replace the published checksums.
            with patch.dict(ARTIFACTS, {k: digest(root / k) for k in ARTIFACTS}):
                cpu = LocalE5(root)
                texts = ["灯", "night 夜", "夜 " * 600]
                result, count = vectors(texts, cpu, batch_size=3)
                self.assertEqual((count, result.shape), (3, (3, 384)))
                np.testing.assert_allclose(np.linalg.norm(result, axis=1), 1, atol=1e-6)
                tokens = cpu.tokenizer("query: 灯", return_tensors="pt")
                with torch.inference_mode():
                    expected = cpu.model(**tokens).last_hidden_state.mean(1)[0].numpy()
                np.testing.assert_allclose(result[0], expected / np.linalg.norm(expected), atol=1e-6)
                self.assertFalse(np.allclose(result[0], result[1]))
                if torch.cuda.is_available():
                    gpu = LocalE5(root, "cuda")
                    self.assertNotEqual(gpu.recipe, cpu.recipe)
                    cuda, _ = vectors(texts, gpu, batch_size=2)
                    np.testing.assert_allclose((result * cuda).sum(axis=1), 1, atol=1e-4)
