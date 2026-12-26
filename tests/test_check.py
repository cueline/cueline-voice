import unittest
from dataclasses import replace
from unittest import mock

from cueline_voice import check

GPU = check.Gpu("Test GPU", 12227, "616.87", "8.9", "GPU-1")
HARDWARE = check.Hardware("Windows AMD64", GPU, 31.7, 200, 11)


class CheckTests(unittest.TestCase):
    def test_capable_computer(self):
        result = check.assess(1800, HARDWARE)
        self.assertTrue(result["canRun"])
        self.assertEqual(
            (113, {"min": 147, "max": 420}), (result["speechSeconds"], result["workSeconds"])
        )
        self.assertIn("ESTIMATE", check.report(result))
        self.assertNotIn(
            "GPU-1", str(result)
        )  # the serial number of the card is nobody's business

    def test_every_reason(self):
        for code, hardware in {
            "os_unsupported": replace(HARDWARE, system="Linux x86_64"),
            "no_gpu": replace(HARDWARE, gpu=None),
            "vram_too_small": replace(HARDWARE, gpu=replace(GPU, memory_mib=8192)),
            "gpu_too_old": replace(HARDWARE, gpu=replace(GPU, compute="7.0")),
            "driver_too_old": replace(HARDWARE, gpu=replace(GPU, driver="579.99")),
            "ram_too_small": replace(HARDWARE, ram_gib=8),
            "disk_full": replace(HARDWARE, disk_free_gb=10),
        }.items():
            with self.subTest(code):
                result = check.assess(1800, hardware)
                self.assertEqual([code], [reason["code"] for reason in result["reasons"]])
                self.assertIn(f"[{code}]", check.report(result))

    def test_only_a_card_that_meets_the_requirements_is_used(self):
        for gpu, expected in ((GPU, GPU), (replace(GPU, memory_mib=8192), None), (None, None)):
            with mock.patch.object(check, "_best_gpu", return_value=gpu):
                self.assertEqual(check.usable_gpu(), expected)

    def test_nvidia_smi_output(self):
        output = "Test GPU, 12227, 616.87, 8.9, GPU-1\nBroken, [N/A], 616.87, 8.9, GPU-2\nnoise\n"
        self.assertEqual([GPU], check.parse_gpus(output))

    def test_bad_character_count(self):
        for value in (0, -1, True, "5", 10**7):
            with (
                self.subTest(value=value),
                mock.patch.object(check, "read_hardware") as read,
                self.assertRaises(check.CharactersError),
            ):
                check.check(value)
            read.assert_not_called()  # it takes seconds, and the answer is already known


if __name__ == "__main__":
    unittest.main()
