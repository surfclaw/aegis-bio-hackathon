# P5.17 property-based testing of the independent transaction model.
# Hypothesis (MPL-2.0), derandomized for reproducibility. Host-model evidence.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from hypothesis import HealthCheck, given, settings, seed
from hypothesis import strategies as st

from host.v12 import model as m
from host import policy_model as pm

MAGIC = m.MAGIC
MAX_LEN = m.MAX_LEN

u32 = st.integers(min_value=0, max_value=0xFFFFFFFF)
workers = st.sampled_from(["UART", "SPI"])

COMMON = dict(
    derandomize=True,
    deadline=None,
    max_examples=int(os.environ.get("PBT_EXAMPLES", "20000")),
    suppress_health_check=list(HealthCheck),
    print_blob=True,
)


@given(w0=u32, w1=u32, worker=workers)
@settings(**COMMON)
def test_payload_words_bounds(w0, w1, worker):
    del worker
    pw = m.payload_words(w0, w1)
    length = w1 & 0xFFFF
    op = (w0 >> 20) & 0xF
    valid = ((w0 >> 24) & 0xFF) == MAGIC and op in (m.OP_UART_XFER, m.OP_SPI_XFER) and 1 <= length <= MAX_LEN
    if valid:
        assert pw == (length + 3) // 4
        assert 1 <= pw <= (MAX_LEN + 3) // 4
    else:
        assert pw == 0


@given(w0=u32, w1=u32, w2=u32, worker=workers)
@settings(**COMMON)
def test_policy_never_raises_and_magic_rule(w0, w1, w2, worker):
    stt = m.policy(worker, w0, w1, w2)
    assert 0 <= stt <= 10
    if ((w0 >> 24) & 0xFF) != MAGIC:
        assert stt == m.ERR_BAD_MAGIC


@given(w0=u32, w1=u32, w2=u32, worker=workers)
@settings(**COMMON)
def test_timeout_bound_enforced(w0, w1, w2, worker):
    stt = m.policy(worker, w0, w1, w2)
    if stt == m.STATUS["OK"]:
        assert w2 <= pm.MAX_TIMEOUT_QUANTA


@given(w0=u32, w1=u32, w2=u32, worker=workers)
@settings(**COMMON)
def test_reject_has_no_payload(w0, w1, w2, worker):
    p = m.predict(worker, w0, w1, w2, received=b"\x00" * 64)
    if p.status != m.STATUS["OK"]:
        assert len(p.data_words) == 0
        assert p.bytes_done == 0


@given(w0=u32, w1=u32, w2=u32, worker=workers)
@settings(**COMMON)
def test_accept_structure(w0, w1, w2, worker):
    p = m.predict(worker, w0, w1, w2, received=bytes(range(64)))
    op = (w0 >> 20) & 0xF
    if p.status == m.STATUS["OK"] and op != m.OP_PING:
        length = w1 & 0xFFFF
        assert len(p.data_words) == (length + 3) // 4
        assert p.bytes_done == min(length, 64)
    sw = p.status_word
    assert (sw >> 16) & 0xFFFF == (w1 >> 16) & 0xFFFF
    assert (sw >> 8) & 0xFF == p.status & 0xFF
    assert sw & 0xFF == p.bytes_done & 0xFF


@given(data=st.binary(min_size=0, max_size=64))
@settings(**COMMON)
def test_payload_roundtrip(data):
    words = m.pack_payload(data)
    assert m.unpack_payload(words, len(data)) == data


if __name__ == "__main__":
    import traceback
    names = [n for n in dir() if n.startswith("test_")]
    total_fail = 0
    for n in names:
        fn = globals()[n]
        try:
            fn()
            print(f"PBT {n}: PASS ({os.environ.get("PBT_EXAMPLES","20000")} examples)")
        except Exception as e:
            total_fail += 1
            print(f"PBT {n}: FAIL {type(e).__name__}: {e}")
            traceback.print_exc()
    print(f"PBT_TOTAL_FUNCTIONS={len(names)} FAILED={total_fail}")
