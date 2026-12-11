"""Independent v1.2 transaction and stream model."""
from dataclasses import dataclass
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
import policy_model

SPEC = json.loads((ROOT / "spec" / "transaction_spec_v1_2.json").read_text())
MAGIC = int(SPEC["magic"], 16)
OP_UART_XFER = SPEC["opcodes"]["UART_XFER"]
OP_PING = SPEC["opcodes"]["PING"]
OP_SPI_XFER = SPEC["opcodes"]["SPI_XFER"]
PROTO_UART = SPEC["protocols"]["UART"]
PROTO_SPI = SPEC["protocols"]["SPI"]
EP_UART = next(ep["id"] for ep in SPEC["endpoints"] if ep["name"] == "uart0")
EP_SPI = next(ep["id"] for ep in SPEC["endpoints"] if ep["name"] == "spi0")
MAX_LEN = SPEC["limits"]["max_len"]
STATUS = SPEC["status"]
ERR_BAD_MAGIC = STATUS["ERR_BAD_MAGIC"]
ERR_BAD_OPCODE = STATUS["ERR_BAD_OPCODE"]
ERR_BAD_PROTOCOL = STATUS["ERR_BAD_PROTOCOL"]
ERR_BAD_ENDPOINT = STATUS["ERR_BAD_ENDPOINT"]
ERR_BAD_LENGTH = STATUS["ERR_BAD_LENGTH"]
ERR_BAD_TIMEOUT = STATUS["ERR_BAD_TIMEOUT"]
ERR_CANCELLED = STATUS["ERR_CANCELLED"]


@dataclass(frozen=True)
class Prediction:
    worker: str
    txn_id: int
    status: int
    bytes_done: int
    data_words: tuple
    status_word: int
    request_payload_words: int


def header_word0(op, proto, endpoint, magic=MAGIC):
    return ((magic & 0xFF) << 24) | ((op & 0xF) << 20) | \
        ((proto & 0xF) << 16) | ((endpoint & 0xF) << 12)


def header_word1(txn_id, length):
    return ((txn_id & 0xFFFF) << 16) | (length & 0xFFFF)


def pack_payload(data):
    data = bytes(data)
    return tuple(
        int.from_bytes(data[i:i + 4].ljust(4, b"\x00"), "little")
        for i in range(0, len(data), 4)
    )


def unpack_payload(words, nbytes):
    return b"".join(int(word).to_bytes(4, "little") for word in words)[:nbytes]


def payload_words(w0, w1):
    op = (w0 >> 20) & 0xF
    length = w1 & 0xFFFF
    if ((w0 >> 24) & 0xFF) != MAGIC:
        return 0
    if op not in (OP_UART_XFER, OP_SPI_XFER) or not 1 <= length <= MAX_LEN:
        return 0
    return (length + 3) // 4


def policy(worker, w0, w1, w2):
    if worker not in ("UART", "SPI"):
        raise ValueError("worker must be UART or SPI")
    op = (w0 >> 20) & 0xF
    if (w0 >> 24) & 0xFF != MAGIC:
        return ERR_BAD_MAGIC
    expected_op = OP_UART_XFER if worker == "UART" else OP_SPI_XFER
    if op not in (expected_op, OP_PING):
        return ERR_BAD_OPCODE
    return policy_model.policy(w0, w1, w2)[0]


def status_word(txn_id, status, bytes_done):
    return ((txn_id & 0xFFFF) << 16) | ((status & 0xFF) << 8) | \
        (bytes_done & 0xFF)


def predict(worker, w0, w1, w2, received=b"", status_override=None):
    txn_id = (w1 >> 16) & 0xFFFF
    length = w1 & 0xFFFF
    op = (w0 >> 20) & 0xF
    status = policy(worker, w0, w1, w2)
    data_words = ()
    bytes_done = 0
    if status == STATUS["OK"] and op != OP_PING:
        status = status_override if status_override is not None else status
        received = bytes(received[:length])
        bytes_done = len(received)
        data_words = pack_payload(received.ljust(length, b"\x00"))
    return Prediction(
        worker=worker,
        txn_id=txn_id,
        status=status,
        bytes_done=bytes_done,
        data_words=data_words,
        status_word=status_word(txn_id, status, bytes_done),
        request_payload_words=payload_words(w0, w1),
    )
