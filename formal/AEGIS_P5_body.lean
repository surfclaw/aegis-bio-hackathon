/-! ## P5 additions (universal, sequential, FIFO) — proven with core `omega`/`simp`/induction only. -/

deriving instance DecidableEq for Fields

/-! ### Universal case split -/

set_option maxHeartbeats 20000000 in
theorem policy_range (f : Fields) : policy f ≤ 6 := by
  by_cases h1 : f.magicB = 0xA5
  case neg => simp [policy, h1]
  by_cases h2 : f.opcode = 1 <;> by_cases h3 : f.opcode = 2 <;> by_cases h4 : f.opcode = 3 <;>
    by_cases h5 : f.proto = 0 <;> by_cases h6 : f.proto = 1 <;> by_cases h7 : f.endpoint = 0 <;>
    by_cases h8 : f.endpoint = 1 <;> by_cases h9 : f.len = 0 <;> by_cases h10 : f.len > 16 <;>
    by_cases h11 : f.timeout > 1000000 <;> simp [policy, *] <;> omega

set_option maxHeartbeats 20000000 in
/-- Exact acceptance characterisation over ALL inputs. -/
theorem policy_ok_iff (f : Fields) :
    policy f = stOk ↔
      f.magicB = magic ∧ f.timeout ≤ maxTimeout ∧
      ((f.opcode = opUartXfer ∧ f.proto = protoUart ∧ f.endpoint = epUart0 ∧ 1 ≤ f.len ∧ f.len ≤ maxLen) ∨
       (f.opcode = opSpiXfer ∧ f.proto = protoSpi ∧ f.endpoint = epSpi0 ∧ 1 ≤ f.len ∧ f.len ≤ maxLen) ∨
       (f.opcode = opPing ∧ f.endpoint = epUart0 ∧ f.len = 0)) := by
  by_cases h1 : f.magicB = 0xA5
  case neg => simp [policy, h1]
  by_cases h2 : f.opcode = 1 <;> by_cases h3 : f.opcode = 2 <;> by_cases h4 : f.opcode = 3 <;>
    by_cases h5 : f.proto = 0 <;> by_cases h6 : f.proto = 1 <;> by_cases h7 : f.endpoint = 0 <;>
    by_cases h8 : f.endpoint = 1 <;> by_cases h9 : f.len = 0 <;> by_cases h10 : f.len > 16 <;>
    by_cases h11 : f.timeout > 1000000 <;> simp [policy, *] <;> omega

set_option maxHeartbeats 20000000 in
/-- Bad magic is reported iff the magic byte is wrong (magic is checked first). -/
theorem policy_bad_magic_iff (f : Fields) : policy f = stBadMagic ↔ f.magicB ≠ magic := by
  by_cases h1 : f.magicB = 0xA5
  case neg => simp [policy, h1]
  by_cases h2 : f.opcode = 1 <;> by_cases h3 : f.opcode = 2 <;> by_cases h4 : f.opcode = 3 <;>
    by_cases h5 : f.proto = 0 <;> by_cases h6 : f.proto = 1 <;> by_cases h7 : f.endpoint = 0 <;>
    by_cases h8 : f.endpoint = 1 <;> by_cases h9 : f.len = 0 <;> by_cases h10 : f.len > 16 <;>
    by_cases h11 : f.timeout > 1000000 <;> simp [policy, *] <;> omega

/-! ### Status-word arithmetic -/

theorem statusWord_fields (f : Fields) (s b : Nat) (ht : f.txnId < 65536) (hs : s < 256) (hb : b < 256) :
    statusWord f s b / 65536 = f.txnId ∧ statusWord f s b / 256 % 256 = s ∧
    statusWord f s b % 256 = b ∧ statusWord f s b < 2^32 := by
  unfold statusWord; omega

theorem statusWord_injective (f g : Fields) (s s' b b' : Nat)
    (ht : f.txnId < 65536) (ht' : g.txnId < 65536) (hs : s < 256) (hs' : s' < 256)
    (hb : b < 256) (hb' : b' < 256) (h : statusWord f s b = statusWord g s' b') :
    f.txnId = g.txnId ∧ s = s' ∧ b = b' := by
  unfold statusWord at h; omega

/-! ### Wire decoding and the v1.2 payload-discard rule -/

def decode (w0 w1 w2 : Nat) : Fields :=
  { magicB := w0 / 2^24 % 256, opcode := w0 / 2^20 % 16, proto := w0 / 2^16 % 16,
    endpoint := w0 / 2^12 % 16, txnId := w1 / 65536 % 65536, len := w1 % 65536, timeout := w2 }

/-- Words that follow the header on the wire (host contract = firmware discard rule). -/
def payloadWords (f : Fields) : Nat :=
  if f.magicB = magic ∧ (f.opcode = opUartXfer ∨ f.opcode = opSpiXfer) ∧ 1 ≤ f.len ∧ f.len ≤ maxLen
  then (f.len + 3) / 4 else 0

theorem payloadWords_le_4 (f : Fields) : payloadWords f ≤ 4 := by
  unfold payloadWords; split
  · simp only [maxLen] at *; omega
  · omega

/-- Every transaction (3 header words + payload) fits the host flow-control budget of 8 words. -/
theorem txn_fits_budget (f : Fields) : 3 + payloadWords f ≤ 8 := by
  have := payloadWords_le_4 f; omega

/-- An accepted transfer's payload count is exactly what the transfer needs. -/
theorem accepted_xfer_payload (f : Fields) (h : policy f = stOk) (hx : f.opcode ≠ opPing) :
    payloadWords f = (f.len + 3) / 4 := by
  have := (policy_ok_iff f).mp h
  unfold payloadWords; rw [if_pos]
  simp only [magic, opUartXfer, opSpiXfer, opPing, maxLen, protoUart, protoSpi, epUart0, epSpi0,
    maxTimeout] at *
  omega

/-! ### Sequential stream: framing and txn-id/result correspondence -/

structure Txn where
  w0 : Nat
  w1 : Nat
  w2 : Nat
  payload : List Nat

def Txn.fields (t : Txn) : Fields := decode t.w0 t.w1 t.w2
abbrev Txn.wellFormed (t : Txn) : Prop := t.payload.length = payloadWords t.fields
def Txn.words (t : Txn) : List Nat := [t.w0, t.w1, t.w2] ++ t.payload

def stream : List Txn → List Nat
  | [] => []
  | t :: ts => t.words ++ stream ts

/-- Worker model: pop 3-word header, decode, take/discard `payloadWords` words, repeat. -/
def parse : Nat → List Nat → List (Fields × List Nat)
  | 0, _ => []
  | n + 1, w0 :: w1 :: w2 :: rest =>
      let f := decode w0 w1 w2
      (f, rest.take (payloadWords f)) :: parse n (rest.drop (payloadWords f))
  | _ + 1, _ => []

theorem parse_stream (ts : List Txn) (hwf : ∀ t ∈ ts, t.wellFormed) :
    parse ts.length (stream ts) = ts.map (fun t => (t.fields, t.payload)) := by
  induction ts with
  | nil => simp [parse, stream]
  | cons t ts ih =>
    have ht : t.payload.length = payloadWords (decode t.w0 t.w1 t.w2) := hwf t (by simp)
    have hrest : ∀ u ∈ ts, u.wellFormed := fun u hu => hwf u (by simp [hu])
    have hs : stream (t :: ts) = t.w0 :: t.w1 :: t.w2 :: (t.payload ++ stream ts) := by
      simp [stream, Txn.words]
    rw [List.length_cons, hs]
    simp only [parse]
    rw [← ht]
    simp [ih hrest, Txn.fields]

def bytesDone (f : Fields) : Nat := if policy f = stOk then f.len else 0

/-- One status word per transaction, in order (data words are separate; bank-local). -/
def statusWords (ts : List Txn) : List Nat :=
  (parse ts.length (stream ts)).map (fun p => statusWord p.1 (policy p.1) (bytesDone p.1))

theorem bytesDone_lt (f : Fields) : bytesDone f < 256 := by
  unfold bytesDone; split
  · have := (policy_ok_iff f).mp ‹_›; simp at this; omega
  · omega

/-- Result i carries exactly the txn id of request i, for every well-formed request stream. -/
theorem result_txn_ids (ts : List Txn) (hwf : ∀ t ∈ ts, t.wellFormed) :
    (statusWords ts).map (· / 65536) = ts.map (fun t => t.fields.txnId) := by
  unfold statusWords; rw [parse_stream ts hwf]
  simp only [List.map_map]
  apply List.map_congr_left
  intro t _
  simp only [Function.comp]
  have h6 := policy_range t.fields
  have hid : t.fields.txnId < 65536 := by simp [Txn.fields, decode]; omega
  exact (statusWord_fields t.fields _ _ hid (by omega) (bytesDone_lt _)).1

/-! ### Counterexample: a worker that does NOT discard rejected payload desynchronises. -/

def parseNoDiscard : Nat → List Nat → List (Fields × List Nat)
  | 0, _ => []
  | n + 1, w0 :: w1 :: w2 :: rest =>
      let f := decode w0 w1 w2
      let k := if policy f = stOk then payloadWords f else 0
      (f, rest.take k) :: parseNoDiscard n (rest.drop k)
  | _ + 1, _ => []

/-- SPI header with bad endpoint (len 8, 2 payload words) followed by a valid PING. -/
def cexStream : List Txn :=
  [⟨0xA5312000, 0x00070008, 1000, [0xA5200000, 0x00080000]⟩, ⟨0xA5200000, 0x00090000, 1000, []⟩]

theorem cex_wellFormed : ∀ t ∈ cexStream, t.wellFormed := by decide

theorem cex_desync :
    (parseNoDiscard 2 (stream cexStream)).map (·.1.txnId) ≠ cexStream.map (·.fields.txnId) := by decide

/-! ### FIFO safety: host flow control vs. silent tail drop (bio-sim regfifo, F3) -/

def fifoPush (cap : Nat) (q : List Nat) (w : Nat) : List Nat := if q.length < cap then q ++ [w] else q
def fifoPushAll (cap : Nat) (q ws : List Nat) : List Nat := ws.foldl (fifoPush cap) q

theorem flow_control_no_loss (cap : Nat) (q ws : List Nat) (h : q.length + ws.length ≤ cap) :
    fifoPushAll cap q ws = q ++ ws := by
  induction ws generalizing q with
  | nil => simp [fifoPushAll]
  | cons w ws ih =>
    simp only [fifoPushAll, List.foldl_cons] at *
    have hlt : q.length < cap := by simp at h; omega
    rw [show fifoPush cap q w = q ++ [w] by simp [fifoPush, hlt]]
    rw [ih (q ++ [w]) (by simp at h ⊢; omega)]; simp

theorem full_fifo_drops_all (cap : Nat) (q ws : List Nat) (h : q.length = cap) :
    fifoPushAll cap q ws = q := by
  induction ws with
  | nil => simp [fifoPushAll]
  | cons w ws ih =>
    simp only [fifoPushAll, List.foldl_cons] at *
    rw [show fifoPush cap q w = q by simp [fifoPush, h]]; exact ih

end AegisBio

#print axioms AegisBio.policy_range
#print axioms AegisBio.policy_ok_iff
#print axioms AegisBio.policy_bad_magic_iff
#print axioms AegisBio.statusWord_fields
#print axioms AegisBio.statusWord_injective
#print axioms AegisBio.payloadWords_le_4
#print axioms AegisBio.txn_fits_budget
#print axioms AegisBio.accepted_xfer_payload
#print axioms AegisBio.parse_stream
#print axioms AegisBio.bytesDone_lt
#print axioms AegisBio.result_txn_ids
#print axioms AegisBio.cex_wellFormed
#print axioms AegisBio.cex_desync
#print axioms AegisBio.flow_control_no_loss
#print axioms AegisBio.full_fifo_drops_all
