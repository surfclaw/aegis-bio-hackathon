-- AEGIS-BIO P5.11: bit-vector model of the per-worker header check and the
-- result-word packing, proved for ALL 32-bit inputs with `bv_decide`.
-- Lean 4.15.0 core + Std (no Mathlib). No `sorry`/`admit`.
--
-- SCOPE: this is a MODEL written from sw/aegis12_spi/main.c and
-- sw/aegis12_uart/main.c (the else-if chain, in order). It is not extracted
-- from the C source or from the RTL, and proves nothing about the compiled
-- firmware or the gate netlist.
-- TRUST: `bv_decide` checks a SAT certificate with compiled code, so these
-- theorems depend on the axiom `Lean.ofReduceBool` (printed below) in
-- addition to the three standard axioms.
import Std.Tactic.BVDecide

namespace AegisBV

abbrev W := BitVec 32

def magicOf (w0 : W) : W := w0 >>> 24
def opOf    (w0 : W) : W := (w0 >>> 20) &&& 0xF
def protoOf (w0 : W) : W := (w0 >>> 16) &&& 0xF
def epOf    (w0 : W) : W := (w0 >>> 12) &&& 0xF
def lenOf   (w1 : W) : W := w1 &&& 0xFFFF
def txnOf   (w1 : W) : W := w1 >>> 16

/-- Header check of one worker. `myOp`/`myProto`/`myEp` are 3/1/1 for the SPI
worker and 1/0/0 for the UART worker. Ping (op 2) uses endpoint 0. -/
def status (myOp myProto myEp w0 w1 w2 : W) : W :=
  if magicOf w0 != 0xA5 then 1
  else if opOf w0 != myOp && opOf w0 != 2 then 2
  else if opOf w0 == myOp && protoOf w0 != myProto then 3
  else if opOf w0 == myOp && epOf w0 != myEp then 4
  else if opOf w0 == 2 && epOf w0 != 0 then 4
  else if opOf w0 == myOp && (lenOf w1 == 0 || lenOf w1 > 16) then 5
  else if opOf w0 == 2 && lenOf w1 != 0 then 5
  else if w2 > 1000000 then 6
  else 0

def spiStatus  := status 3 1 1
def uartStatus := status 1 0 0

/-- `payload_words` of the firmware. -/
def payloadWords (w0 w1 : W) : W :=
  if magicOf w0 != 0xA5 then 0
  else if opOf w0 != 1 && opOf w0 != 3 then 0
  else if lenOf w1 == 0 || lenOf w1 > 16 then 0
  else (lenOf w1 + 3) >>> 2

/-- Final result word. -/
def resultWord (txn st done : W) : W := (txn <<< 16) ||| (st <<< 8) ||| (done &&& 0xFF)

-- 1. The check is total: every header gets one of the seven codes.
theorem spi_status_range (w0 w1 w2 : W) : spiStatus w0 w1 w2 ≤ 6 := by
  unfold spiStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem uart_status_range (w0 w1 w2 : W) : uartStatus w0 w1 w2 ≤ 6 := by
  unfold uartStatus status magicOf opOf protoOf epOf lenOf; bv_decide

-- 2. Accepted transfer => every policy field is inside its bound (stated as
--    impossibility of the violating case; the single-conjunction form made
--    bv_decide 4.15 abstract two sub-terms, logs kept as attempt1/2).
theorem spi_ok_xfer_magic (w0 w1 w2 : W) :
    ¬ (spiStatus w0 w1 w2 = 0 ∧ opOf w0 = 3 ∧ magicOf w0 ≠ 0xA5) := by
  unfold spiStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem spi_ok_xfer_proto_ep (w0 w1 w2 : W) :
    ¬ (spiStatus w0 w1 w2 = 0 ∧ opOf w0 = 3 ∧ (protoOf w0 ≠ 1 ∨ epOf w0 ≠ 1)) := by
  unfold spiStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem spi_ok_xfer_len (w0 w1 w2 : W) :
    ¬ (spiStatus w0 w1 w2 = 0 ∧ opOf w0 = 3 ∧ (lenOf w1 = 0 ∨ lenOf w1 > 16)) := by
  unfold spiStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem spi_ok_timeout (w0 w1 w2 : W) :
    ¬ (spiStatus w0 w1 w2 = 0 ∧ w2 > 1000000) := by
  unfold spiStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem uart_ok_xfer_magic (w0 w1 w2 : W) :
    ¬ (uartStatus w0 w1 w2 = 0 ∧ opOf w0 = 1 ∧ magicOf w0 ≠ 0xA5) := by
  unfold uartStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem uart_ok_xfer_proto_ep (w0 w1 w2 : W) :
    ¬ (uartStatus w0 w1 w2 = 0 ∧ opOf w0 = 1 ∧ (protoOf w0 ≠ 0 ∨ epOf w0 ≠ 0)) := by
  unfold uartStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem uart_ok_xfer_len (w0 w1 w2 : W) :
    ¬ (uartStatus w0 w1 w2 = 0 ∧ opOf w0 = 1 ∧ (lenOf w1 = 0 ∨ lenOf w1 > 16)) := by
  unfold uartStatus status magicOf opOf protoOf epOf lenOf; bv_decide
theorem uart_ok_timeout (w0 w1 w2 : W) :
    ¬ (uartStatus w0 w1 w2 = 0 ∧ w2 > 1000000) := by
  unfold uartStatus status magicOf opOf protoOf epOf lenOf; bv_decide

-- 3. Accepted => the opcode is this worker's transfer or ping; never the other worker's.
theorem spi_ok_opcode (w0 w1 w2 : W) (h : spiStatus w0 w1 w2 = 0) :
    opOf w0 = 3 ∨ opOf w0 = 2 := by
  unfold spiStatus status magicOf opOf protoOf epOf lenOf at *; bv_decide
theorem uart_ok_opcode (w0 w1 w2 : W) (h : uartStatus w0 w1 w2 = 0) :
    opOf w0 = 1 ∨ opOf w0 = 2 := by
  unfold uartStatus status magicOf opOf protoOf epOf lenOf at *; bv_decide
theorem no_cross_worker_accept (w0 w1 w2 : W) :
    ¬ (spiStatus w0 w1 w2 = 0 ∧ opOf w0 = 1) ∧ ¬ (uartStatus w0 w1 w2 = 0 ∧ opOf w0 = 3) := by
  unfold spiStatus uartStatus status magicOf opOf protoOf epOf lenOf; bv_decide

-- 4. Bad magic always yields code 1, whatever the other 88 bits are.
theorem bad_magic_code (myOp myProto myEp w0 w1 w2 : W) (h : magicOf w0 ≠ 0xA5) :
    status myOp myProto myEp w0 w1 w2 = 1 := by
  unfold status magicOf opOf protoOf epOf lenOf at *; bv_decide

-- 5. The payload count never exceeds the 4-word buffers, and an accepted
--    transfer of `len` bytes owns exactly ceil(len/4) words.
theorem payload_words_le_4 (w0 w1 : W) : payloadWords w0 w1 ≤ 4 := by
  unfold payloadWords magicOf opOf lenOf; bv_decide
theorem byte_index_in_buffer (w0 w1 i : W) (hi : i < lenOf w1)
    (hp : payloadWords w0 w1 ≠ 0) : (i >>> 2) < payloadWords w0 w1 := by
  unfold payloadWords magicOf opOf lenOf at *; bv_decide

-- 6. Result-word packing: the three fields come back unchanged when the
--    status is a valid code and bytes_done fits a byte.
theorem result_word_fields (txn st done : W) (hs : st ≤ 0xFF) (hd : done ≤ 0xFF) :
    (resultWord txn st done) >>> 16 = txn &&& 0xFFFF ∧
    ((resultWord txn st done) >>> 8) &&& 0xFF = st ∧
    (resultWord txn st done) &&& 0xFF = done := by
  unfold resultWord at *; bv_decide
theorem result_word_txn (w1 st done : W) (hs : st ≤ 0xFF) :
    (resultWord (txnOf w1) st done) >>> 16 = txnOf w1 := by
  unfold resultWord txnOf at *; bv_decide

end AegisBV

#print axioms AegisBV.spi_status_range
#print axioms AegisBV.spi_ok_xfer_len
#print axioms AegisBV.uart_ok_xfer_len
#print axioms AegisBV.spi_ok_timeout
#print axioms AegisBV.no_cross_worker_accept
#print axioms AegisBV.byte_index_in_buffer
#print axioms AegisBV.result_word_fields
