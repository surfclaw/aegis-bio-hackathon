from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class WorkerContractTests(unittest.TestCase):
    def check_worker(self, directory, request_pop, result_push, cancel_pin):
        source = (ROOT / "sw" / directory / "main.c").read_text()
        for fragment in (
            request_pop,
            result_push,
            "for (;;)",
            "AEGIS_ST_ERR_CANCELLED",
            cancel_pin,
            "read_gpio_pins()",
            "set_input_pins(CANCEL_MASK)",
            "while (cancel_pending()) wait_quantum();",
        ):
            with self.subTest(directory=directory, fragment=fragment):
                self.assertIn(fragment, source)
        for forbidden in ("event_status()", "set_event_bits(", "clear_event_bits("):
            with self.subTest(directory=directory, forbidden=forbidden):
                self.assertNotIn(forbidden, source)

    def test_uart_is_a_persistent_worker_on_its_own_banks(self):
        self.check_worker(
            "aegis12_uart",
            "pop_fifo0()",
            "push_fifo2(",
            "AEGIS_PIN_UART_CANCEL",
        )

    def test_spi_is_a_persistent_worker_on_its_own_banks(self):
        self.check_worker(
            "aegis12_spi",
            "pop_fifo1()",
            "push_fifo3(",
            "AEGIS_PIN_SPI_CANCEL",
        )


if __name__ == "__main__":
    unittest.main()
