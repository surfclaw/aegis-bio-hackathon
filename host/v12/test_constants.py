import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "spec" / "transaction_spec_v1_2.json"
GENERATOR = ROOT / "tools" / "gen_constants.py"


class V12ConstantsTests(unittest.TestCase):
    def test_spec_has_the_design_maps_and_cancel_status(self):
        spec = json.loads(SPEC.read_text())
        self.assertEqual(spec["spec_version"], "1.2.0-candidate")
        self.assertEqual(spec["status"]["ERR_CANCELLED"], 10)
        self.assertEqual(spec["pins"]["SPI_READY"], 26)
        self.assertEqual(spec["pins"]["UART_CANCEL"], 29)
        self.assertEqual(spec["pins"]["SPI_CANCEL"], 30)
        self.assertEqual(spec["banks"]["SPI_REQUEST"], 1)
        self.assertNotIn("events", spec)
        self.assertEqual(spec["flow_control"]["max_level_plus_write"], 8)

    def test_generator_writes_v12_header_without_touching_v11_outputs(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as out:
            header = Path(out) / "aegis_regs_v1_2.h"
            result = subprocess.run(
                [
                    sys.executable,
                    str(GENERATOR),
                    "--spec",
                    str(SPEC),
                    "--out",
                    str(header),
                ],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            generated = header.read_text()
        for definition in (
            "#define AEGIS_ST_ERR_CANCELLED 10u",
            "#define AEGIS_PIN_SPI_READY 26u",
            "#define AEGIS_PIN_UART_CANCEL 29u",
            "#define AEGIS_PIN_SPI_CANCEL 30u",
            "#define AEGIS_BANK_SPI_REQUEST 1u",
        ):
            with self.subTest(definition=definition):
                self.assertIn(definition, generated)
        self.assertNotIn("#define AEGIS_EVENT_", generated)


if __name__ == "__main__":
    unittest.main()
