from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / ".upstream" / "bio-sim"
PATCH_DIR = ROOT / "tools" / "bio-sim-patch"
UPSTREAM_PIN = "7e9c9615e1c900c7ddae1c4645a87078b217abc3"


class DrivenPatchTests(unittest.TestCase):
    def test_patch_applies_to_the_pinned_upstream_simulator(self):
        self.assertEqual(
            subprocess.check_output(
                ["git", "-C", str(UPSTREAM), "rev-parse", "HEAD"], text=True
            ).strip(),
            UPSTREAM_PIN,
        )
        patches = sorted(PATCH_DIR.glob("*.patch"))
        self.assertTrue(patches, "expected a v1.2 driven-mode patch")
        self.assertEqual(len(patches), 1)
        result = subprocess.run(
            ["patch", "--dry-run", "--batch", "-p1", "-i", str(patches[0])],
            cwd=UPSTREAM,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_patch_adds_only_the_required_driven_ops(self):
        patches = sorted(PATCH_DIR.glob("*.patch"))
        self.assertTrue(patches, "expected a v1.2 driven-mode patch")
        text = "\n".join(path.read_text() for path in patches)
        for fragment in (
            'op=="fifo_write"',
            'op=="peek"',
            'op=="poke"',
            'reply << "wrote "',
            'send_line(reply.str())',
            'send_line("ok")',
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, text)
        self.assertEqual(
            {line.split()[-1].removeprefix("a/") for path in patches for line in path.read_text().splitlines()
             if line.startswith("--- a/")},
            {"sim/sim_main.cpp"},
        )


if __name__ == "__main__":
    unittest.main()
