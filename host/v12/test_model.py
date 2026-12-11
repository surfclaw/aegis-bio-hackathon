from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host" / "v12"))
import model


class V12ModelTests(unittest.TestCase):
    def test_wire_payload_rule_is_independent_of_policy_acceptance(self):
        w0 = model.header_word0(model.OP_SPI_XFER, model.PROTO_UART, model.EP_SPI)
        w1 = model.header_word1(7, 5)
        self.assertEqual(model.payload_words(w0, w1), 2)
        bad_magic = model.header_word0(
            model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI, magic=0x44
        )
        self.assertEqual(model.payload_words(bad_magic, w1), 0)
        invalid_len = model.header_word1(7, 0)
        self.assertEqual(model.payload_words(w0, invalid_len), 0)

    def test_cancel_prediction_pads_unreceived_result_bytes(self):
        w0 = model.header_word0(model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI)
        w1 = model.header_word1(0x1234, 5)
        expected = model.predict("SPI", w0, w1, 0, received=b"\xAA\xBB",
                                 status_override=model.ERR_CANCELLED)
        self.assertEqual(expected.status, model.ERR_CANCELLED)
        self.assertEqual(expected.bytes_done, 2)
        self.assertEqual(expected.data_words, (0x0000BBAA, 0))

    def test_policy_rejection_returns_status_only(self):
        w0 = model.header_word0(model.OP_UART_XFER, model.PROTO_SPI, model.EP_UART)
        w1 = model.header_word1(9, 4)
        expected = model.predict("UART", w0, w1, 0)
        self.assertEqual(expected.status, model.ERR_BAD_PROTOCOL)
        self.assertEqual(expected.data_words, ())
        self.assertEqual(expected.request_payload_words, 1)


if __name__ == "__main__":
    unittest.main()
