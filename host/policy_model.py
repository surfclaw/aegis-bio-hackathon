#!/usr/bin/env python3
"""Independent Python model of the AEGIS-BIO spec v1.1.0 policy decision.

Takes the raw 3-word header (w0, w1, w2) exactly as the transaction format
defines, extracts fields, and applies spec/transaction_spec.json policy_rules
in the frozen check order. Returns (status, pin_en).

This model shares NO code with the firmware or the host protocol codecs; it
reads only the spec JSON. Used as the differential reference for the Hardcaml
FSM (host/diff_policy.py).
"""
import json
import os

_SPEC_PATH = os.path.join(os.path.dirname(__file__), "..", "spec", "transaction_spec.json")
with open(_SPEC_PATH) as f:
    SPEC = json.load(f)

_MAGIC = int(SPEC["magic"], 16)
_OPS = SPEC["opcodes"]
_PROTOS = SPEC["protocols"]
_EPS = {e["name"]: e["id"] for e in SPEC["endpoints"]}
_MAX_LEN = SPEC["limits"]["max_len"]
_MAX_TIMEOUT = SPEC["limits"]["max_timeout_quanta"]
_ST = SPEC["status"]


def _fields(w0, w1, w2):
    return {
        "magic_b": (w0 >> 24) & 0xFF,
        "opcode": (w0 >> 20) & 0xF,
        "proto": (w0 >> 16) & 0xF,
        "endpoint": (w0 >> 12) & 0xF,
        "txn_id": (w1 >> 16) & 0xFFFF,
        "length": w1 & 0xFFFF,
        "timeout": w2 & 0xFFFFFFFF,
    }


def policy(w0, w1, w2):
    """Returns (status_code, pin_en). pin_en=1 only on accept."""
    f = _fields(w0, w1, w2)
    op = f["opcode"]
    proto = f["proto"]
    ep = f["endpoint"]
    ln = f["length"]
    to = f["timeout"]

    if f["magic_b"] != _MAGIC:
        return _ST["ERR_BAD_MAGIC"], 0
    if op not in (_OPS["UART_XFER"], _OPS["PING"], _OPS["SPI_XFER"]):
        return _ST["ERR_BAD_OPCODE"], 0
    if op == _OPS["UART_XFER"] and proto != _PROTOS["UART"]:
        return _ST["ERR_BAD_PROTOCOL"], 0
    if op == _OPS["SPI_XFER"] and proto != _PROTOS["SPI"]:
        return _ST["ERR_BAD_PROTOCOL"], 0
    if op == _OPS["UART_XFER"] and ep != _EPS["uart0"]:
        return _ST["ERR_BAD_ENDPOINT"], 0
    if op == _OPS["SPI_XFER"] and ep != _EPS["spi0"]:
        return _ST["ERR_BAD_ENDPOINT"], 0
    if op == _OPS["PING"] and ep != _EPS["uart0"]:
        return _ST["ERR_BAD_ENDPOINT"], 0
    if op in (_OPS["UART_XFER"], _OPS["SPI_XFER"]) and not (1 <= ln <= _MAX_LEN):
        return _ST["ERR_BAD_LENGTH"], 0
    if op == _OPS["PING"] and ln != 0:
        return _ST["ERR_BAD_LENGTH"], 0
    if to > _MAX_TIMEOUT:
        return _ST["ERR_BAD_TIMEOUT"], 0
    return _ST["OK"], 1
