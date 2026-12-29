import gc
import importlib.util
import tempfile
import unittest
from pathlib import Path

from cueline_voice import shims


@unittest.skipUnless(
    importlib.util.find_spec("torch") and importlib.util.find_spec("safetensors"),
    "torch and safetensors are not installed",
)
class WeightTests(unittest.TestCase):
    def test_mapped_weights_equal_what_safetensors_loads(self):
        import torch
        from safetensors.torch import load_file, save_file

        saved = {
            "single": torch.tensor([[1.5, -2.0, 3.25], [0.0, 4.0, -5.5]], dtype=torch.float32),
            "half": torch.tensor([1.0, -0.5, 256.0], dtype=torch.bfloat16),
        }
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "weights.safetensors")
            save_file(saved, path, metadata={"format": "pt"})
            mapped, expected = shims.map_weights(path), load_file(path)
            self.assertEqual(mapped.keys(), expected.keys())
            for name, tensor in expected.items():
                with self.subTest(name=name):
                    self.assertEqual(mapped[name].dtype, tensor.dtype)
                    self.assertTrue(torch.equal(mapped[name], tensor))
            del mapped, expected, tensor
            gc.collect()  # Windows cannot delete a file that is still mapped


if __name__ == "__main__":
    unittest.main()
