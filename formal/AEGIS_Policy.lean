-- AEGIS-BIO P2 Lean4 spec-level invariants (Lean 4.15.0, core only, NO mathlib).
-- SCOPE: proofs are about the SPEC-LEVEL policy model below, mirroring
-- spec/transaction_spec.json v1.1.0 policy_rules and the firmware policy
-- chain order in sw/aegis_spi/main.c / sw/aegis_uart/main.c.
-- These do NOT prove properties of the compiled RISC-V firmware binary;
-- firmware-level evidence remains simulation + mutation testing.
-- No `sorry`/`admit`; `#print axioms` output is recorded in the build log.
--
-- Machine-checked here: per-branch reject/accept lemmas (exact preconditions)
-- and the accepted-length/timeout bounds derived from them by pure logic.
-- NOT proven here (documented, not faked): the universal "every input falls
-- into exactly one branch" case-split and status-word bit-field arithmetic
-- (requires omega/ring infrastructure not in Lean core; revisit with Std).

namespace AegisBio

-- Protocol constants (spec/transaction_spec.json v1.1.0)
@[simp] abbrev magic     : Nat := 0xA5
@[simp] abbrev opUartXfer : Nat := 1
@[simp] abbrev opPing     : Nat := 2
@[simp] abbrev opSpiXfer  : Nat := 3
@[simp] abbrev protoUart  : Nat := 0
@[simp] abbrev protoSpi   : Nat := 1
@[simp] abbrev epUart0    : Nat := 0
@[simp] abbrev epSpi0     : Nat := 1
@[simp] abbrev maxLen     : Nat := 16
@[simp] abbrev maxTimeout : Nat := 1000000

-- Status codes
@[simp] abbrev stOk          : Nat := 0
@[simp] abbrev stBadMagic    : Nat := 1
@[simp] abbrev stBadOpcode   : Nat := 2
@[simp] abbrev stBadProtocol : Nat := 3
@[simp] abbrev stBadEndpoint : Nat := 4
@[simp] abbrev stBadLength   : Nat := 5
@[simp] abbrev stBadTimeout  : Nat := 6

structure Fields where
  magicB   : Nat  -- w0[31:24]
  opcode   : Nat  -- w0[23:20]
  proto    : Nat  -- w0[19:16]
  endpoint : Nat  -- w0[15:12]
  txnId    : Nat  -- w1[31:16]
  len      : Nat  -- w1[15:0]
  timeout  : Nat  -- w2

/-- Policy decision: mirrors the firmware else-if chain EXACTLY (order matters). -/
def policy (f : Fields) : Nat :=
  if f.magicB != magic then stBadMagic
  else if f.opcode != opUartXfer ∧ f.opcode != opPing ∧ f.opcode != opSpiXfer then stBadOpcode
  else if f.opcode = opUartXfer ∧ f.proto != protoUart then stBadProtocol
  else if f.opcode = opSpiXfer ∧ f.proto != protoSpi then stBadProtocol
  else if f.opcode = opUartXfer ∧ f.endpoint != epUart0 then stBadEndpoint
  else if f.opcode = opSpiXfer ∧ f.endpoint != epSpi0 then stBadEndpoint
  else if f.opcode = opPing ∧ f.endpoint != epUart0 then stBadEndpoint
  else if f.opcode = opUartXfer ∧ (f.len = 0 ∨ f.len > maxLen) then stBadLength
  else if f.opcode = opSpiXfer ∧ (f.len = 0 ∨ f.len > maxLen) then stBadLength
  else if f.opcode = opPing ∧ f.len != 0 then stBadLength
  else if f.timeout > maxTimeout then stBadTimeout
  else stOk

/-- Status word: [31:16]=txn_id, [15:8]=status, [7:0]=bytes_done (spec). -/
def statusWord (f : Fields) (status bytesDone : Nat) : Nat :=
  f.txnId * 65536 + status * 256 + bytesDone

/-! ### Rejection branch lemmas (each with exact preconditions) -/

theorem rejects_bad_magic (f : Fields) (h : f.magicB ≠ magic) : policy f = stBadMagic := by
  simp [policy, h]

theorem rejects_bad_opcode (f : Fields) (h1 : f.magicB = magic)
    (h2 : f.opcode ≠ opUartXfer ∧ f.opcode ≠ opPing ∧ f.opcode ≠ opSpiXfer) :
    policy f = stBadOpcode := by
  simp [policy, h1, h2]

theorem rejects_uart_proto (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opUartXfer)
    (h3 : f.proto ≠ protoUart) : policy f = stBadProtocol := by
  simp [policy, h1, h2, h3]

theorem rejects_spi_proto (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opSpiXfer)
    (h3 : f.proto ≠ protoSpi) : policy f = stBadProtocol := by
  simp [policy, h1, h2, h3]

theorem rejects_uart_endpoint (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opUartXfer)
    (h3 : f.proto = protoUart) (h4 : f.endpoint ≠ epUart0) : policy f = stBadEndpoint := by
  simp [policy, h1, h2, h3, h4]

theorem rejects_spi_endpoint (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opSpiXfer)
    (h3 : f.proto = protoSpi) (h4 : f.endpoint ≠ epSpi0) : policy f = stBadEndpoint := by
  simp [policy, h1, h2, h3, h4]

theorem rejects_ping_endpoint (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opPing)
    (h3 : f.endpoint ≠ epUart0) : policy f = stBadEndpoint := by
  simp [policy, h1, h2, h3]

theorem rejects_uart_length (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opUartXfer)
    (h3 : f.proto = protoUart) (h4 : f.endpoint = epUart0)
    (h5 : f.len = 0 ∨ f.len > maxLen) : policy f = stBadLength := by
  simp [policy, h1, h2, h3, h4, h5]

theorem rejects_spi_length (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opSpiXfer)
    (h3 : f.proto = protoSpi) (h4 : f.endpoint = epSpi0)
    (h5 : f.len = 0 ∨ f.len > maxLen) : policy f = stBadLength := by
  simp [policy, h1, h2, h3, h4, h5]

theorem rejects_ping_length (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opPing)
    (h3 : f.endpoint = epUart0) (h4 : f.len ≠ 0) : policy f = stBadLength := by
  simp [policy, h1, h2, h3, h4]

/-- Timeout is the LAST check: valid everything else + timeout too large → stBadTimeout. -/
theorem rejects_timeout_uart (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opUartXfer)
    (h3 : f.proto = protoUart) (h4 : f.endpoint = epUart0)
    (h5 : ¬ (f.len = 0 ∨ f.len > maxLen)) (h6 : f.timeout > maxTimeout) :
    policy f = stBadTimeout := by
  simp [policy, h1, h2, h3, h4, h5, h6]

theorem rejects_timeout_spi (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opSpiXfer)
    (h3 : f.proto = protoSpi) (h4 : f.endpoint = epSpi0)
    (h5 : ¬ (f.len = 0 ∨ f.len > maxLen)) (h6 : f.timeout > maxTimeout) :
    policy f = stBadTimeout := by
  simp [policy, h1, h2, h3, h4, h5, h6]

/-! ### Acceptance branch lemmas -/

theorem accepts_uart_xfer (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opUartXfer)
    (h3 : f.proto = protoUart) (h4 : f.endpoint = epUart0)
    (h5 : ¬ (f.len = 0 ∨ f.len > maxLen)) (h6 : ¬ (f.timeout > maxTimeout)) :
    policy f = stOk := by
  simp [policy, h1, h2, h3, h4, h5, h6]

theorem accepts_spi_xfer (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opSpiXfer)
    (h3 : f.proto = protoSpi) (h4 : f.endpoint = epSpi0)
    (h5 : ¬ (f.len = 0 ∨ f.len > maxLen)) (h6 : ¬ (f.timeout > maxTimeout)) :
    policy f = stOk := by
  simp [policy, h1, h2, h3, h4, h5, h6]

theorem accepts_ping (f : Fields) (h1 : f.magicB = magic) (h2 : f.opcode = opPing)
    (h3 : f.endpoint = epUart0) (h4 : f.len = 0) (h5 : ¬ (f.timeout > maxTimeout)) :
    policy f = stOk := by
  simp [policy, h1, h2, h3, h4, h5]

/-! ### Accepted length/timeout bounds (pure logic, no arithmetic tactics) -/

theorem accepted_bounds {f : Fields}
    (h5 : ¬ (f.len = 0 ∨ f.len > maxLen)) (h6 : ¬ (f.timeout > maxTimeout)) :
    1 ≤ f.len ∧ f.len ≤ maxLen ∧ f.timeout ≤ maxTimeout := by
  have hlen_ne : f.len ≠ 0 := fun he => h5 (Or.inl he)
  have hlen_le : f.len ≤ maxLen := Nat.le_of_not_gt (fun hgt => h5 (Or.inr hgt))
  exact ⟨Nat.pos_of_ne_zero hlen_ne, hlen_le, Nat.not_lt.mp h6⟩

end AegisBio

#print axioms AegisBio.rejects_bad_magic
#print axioms AegisBio.rejects_timeout_uart
#print axioms AegisBio.accepts_uart_xfer
#print axioms AegisBio.accepted_bounds
