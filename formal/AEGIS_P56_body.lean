
/-! ## P5.6 fail-closed worker model (specification level).

Model assumptions: one worker, its request bank `q` (unread words, FIFO
order), its result bank `res` (status words only), and `log`, the ordered
record of every header the worker decided on. An entry is an *executed*
transaction iff `policy = stOk`. Host inputs are `push`, `clearReq`,
`recover`; `tick` is one worker scheduling step. Timing, pins, payload data
words in the result bank and FIFO capacity are not modelled. -/

namespace AegisBio

inductive Mode | normal | fault
  deriving DecidableEq, Repr

structure Worker where
  mode : Mode
  q : List Nat
  res : List Nat
  log : List (Fields × List Nat)

/-- One worker step. Mirrors the firmware loop: pop three header words,
check magic first (latch on failure), otherwise take `payloadWords` words. -/
def Worker.step (w : Worker) : Worker :=
  match w.mode, w.q with
  | .fault, _ => w
  | .normal, w0 :: w1 :: w2 :: rest =>
      let f := decode w0 w1 w2
      if f.magicB ≠ magic then
        { mode := .fault, q := rest, res := w.res ++ [statusWord f stBadMagic 0],
          log := w.log ++ [(f, [])] }
      else if rest.length < payloadWords f then w
      else
        { mode := .normal, q := rest.drop (payloadWords f),
          res := w.res ++ [statusWord f (policy f) (bytesDone f)],
          log := w.log ++ [(f, rest.take (payloadWords f))] }
  | .normal, _ => w

inductive Input
  | push (ws : List Nat)
  | clearReq
  | recover
  | tick

def Worker.apply (w : Worker) : Input → Worker
  | .push ws => { w with q := w.q ++ ws }
  | .clearReq => { w with q := [] }
  | .recover => { mode := .normal, q := [], res := [], log := w.log }
  | .tick => w.step

def Worker.run (w : Worker) : List Input → Worker
  | [] => w
  | i :: is => (w.apply i).run is

def Worker.stepN : Nat → Worker → Worker
  | 0, w => w
  | n + 1, w => Worker.stepN n w.step

def executed (e : Fields × List Nat) : Prop := policy e.1 = stOk

/-! ### Fault latch -/

theorem fault_step (w : Worker) (h : w.mode = .fault) : w.step = w := by
  cases w with
  | mk mode q res log => cases h; simp [Worker.step]

/-- Goal 3/4: without `recover`, any further input keeps FAULT and adds no
decision and no result. -/
theorem fault_persists (is : List Input) (w : Worker) (h : w.mode = .fault)
    (hno : ∀ i ∈ is, i ≠ .recover) :
    (w.run is).mode = .fault ∧ (w.run is).log = w.log ∧ (w.run is).res = w.res := by
  induction is generalizing w with
  | nil => simp [Worker.run, h]
  | cons i is ih =>
    have hrest : ∀ j ∈ is, j ≠ Input.recover := fun j hj => hno j (by simp [hj])
    have hi : i ≠ Input.recover := hno i (by simp)
    simp only [Worker.run]
    cases i with
    | push ws => exact ih { w with q := w.q ++ ws } h hrest
    | clearReq => exact ih { w with q := [] } h hrest
    | recover => exact absurd rfl hi
    | tick =>
      simp only [Worker.apply]
      rw [fault_step w h]; exact ih w h hrest

/-- Goal 1/2: a bad-magic header latches FAULT, reports exactly one
`stBadMagic` word and its log entry is not an executed transaction. -/
theorem bad_magic_latches (m : Mode) (w0 w1 w2 : Nat) (rest res : List Nat)
    (log : List (Fields × List Nat)) (hm : m = .normal)
    (hb : (decode w0 w1 w2).magicB ≠ magic) :
    let w' := Worker.step ⟨m, w0 :: w1 :: w2 :: rest, res, log⟩
    w'.mode = .fault ∧ w'.q = rest ∧
    w'.res = res ++ [statusWord (decode w0 w1 w2) stBadMagic 0] ∧
    w'.log = log ++ [(decode w0 w1 w2, [])] ∧ ¬ executed (decode w0 w1 w2, []) := by
  subst hm
  have hp : policy (decode w0 w1 w2) = stBadMagic := rejects_bad_magic _ hb
  simp [Worker.step, hb, executed, hp]

/-- Goal 2: whatever words follow a bad-magic header (including a
well-formed request), no further decision is logged before `recover`. -/
theorem crafted_payload_not_executed (w0 w1 w2 : Nat) (payload : List Nat)
    (is : List Input) (hb : (decode w0 w1 w2).magicB ≠ magic)
    (hno : ∀ i ∈ is, i ≠ .recover) :
    ((Worker.step ⟨.normal, w0 :: w1 :: w2 :: payload, [], []⟩).run is).log =
      [(decode w0 w1 w2, [])] := by
  have h := bad_magic_latches .normal w0 w1 w2 payload [] [] rfl hb
  simp only at h
  have hp := fault_persists is _ h.1 hno
  rw [hp.2.1, h.2.2.2.1]; rfl

/-- Every step appends at most one decision, and only in NORMAL mode. -/
theorem step_log (w : Worker) :
    w.step.log = w.log ∨ (w.mode = .normal ∧ ∃ e, w.step.log = w.log ++ [e]) := by
  cases w with
  | mk mode q res log =>
    cases mode with
    | fault => left; simp [Worker.step]
    | normal =>
      match q with
      | [] => left; simp [Worker.step]
      | [_] => left; simp [Worker.step]
      | [_, _] => left; simp [Worker.step]
      | w0 :: w1 :: w2 :: rest =>
        simp only [Worker.step]
        split
        · right; exact ⟨trivial, _, rfl⟩
        · split
          · left; rfl
          · right; exact ⟨trivial, _, rfl⟩

/-! ### Recovery -/

/-- Goal 6: after `recover` the result bank is empty, so no completion of
an earlier request can be read as the result of a later one. -/
theorem recover_clears (w : Worker) :
    (w.apply .recover).mode = .normal ∧ (w.apply .recover).q = [] ∧
    (w.apply .recover).res = [] := by
  simp [Worker.apply]

/-- Goal 5/6: from any state (FAULT included), recover + push of one
well-formed good-magic request + one step yields exactly that request's
decision and exactly its status word. -/
theorem recover_then_request (w : Worker) (t : Txn) (hwf : t.wellFormed)
    (hg : t.fields.magicB = magic) :
    let w' := w.run [.recover, .push t.words, .tick]
    w'.mode = .normal ∧ w'.q = [] ∧ w'.log = w.log ++ [(t.fields, t.payload)] ∧
    w'.res = [statusWord t.fields (policy t.fields) (bytesDone t.fields)] := by
  have ht : t.payload.length = payloadWords (decode t.w0 t.w1 t.w2) := hwf
  have hg' : (decode t.w0 t.w1 t.w2).magicB = magic := hg
  simp only [Worker.run, Worker.apply, Txn.words, List.nil_append, List.cons_append,
    Worker.step, hg', ne_eq, not_true_eq_false, ite_false]
  rw [← ht]
  simp [Txn.fields]

/-! ### Preservation of the v1.2 stream semantics and progress -/

/-- Goal 8: in NORMAL mode a complete request at the head is consumed. -/
theorem normal_progress (w0 w1 w2 : Nat) (rest res : List Nat)
    (log : List (Fields × List Nat))
    (hc : payloadWords (decode w0 w1 w2) ≤ rest.length) :
    (Worker.step ⟨.normal, w0 :: w1 :: w2 :: rest, res, log⟩).log.length = log.length + 1 := by
  simp only [Worker.step]
  split
  · simp
  · rw [if_neg (by omega)]; simp

/-- Goal 7: on a well-formed stream with no bad magic the fail-closed
worker makes exactly the decisions of the P5 `parse` model, in order,
stays NORMAL and empties the bank. -/
theorem stepN_stream (ts : List Txn) (res : List Nat) (log : List (Fields × List Nat))
    (hwf : ∀ t ∈ ts, t.wellFormed) (hg : ∀ t ∈ ts, t.fields.magicB = magic) :
    (Worker.stepN ts.length ⟨.normal, stream ts, res, log⟩).mode = .normal ∧
    (Worker.stepN ts.length ⟨.normal, stream ts, res, log⟩).q = [] ∧
    (Worker.stepN ts.length ⟨.normal, stream ts, res, log⟩).log =
      log ++ ts.map (fun t => (t.fields, t.payload)) := by
  induction ts generalizing res log with
  | nil => simp [Worker.stepN, stream]
  | cons t ts ih =>
    have ht : t.payload.length = payloadWords (decode t.w0 t.w1 t.w2) := hwf t (by simp)
    have hgt : (decode t.w0 t.w1 t.w2).magicB = magic := hg t (by simp)
    have hs : stream (t :: ts) = t.w0 :: t.w1 :: t.w2 :: (t.payload ++ stream ts) := by
      simp [stream, Txn.words]
    have hstep : Worker.step ⟨.normal, stream (t :: ts), res, log⟩ =
        ⟨.normal, stream ts,
         res ++ [statusWord t.fields (policy t.fields) (bytesDone t.fields)],
         log ++ [(t.fields, t.payload)]⟩ := by
      rw [hs]
      simp only [Worker.step, hgt, ne_eq, not_true_eq_false, ite_false]
      rw [← ht]
      simp [Txn.fields]
    simp only [List.length_cons, Worker.stepN]
    rw [hstep]
    have := ih (res ++ [statusWord t.fields (policy t.fields) (bytesDone t.fields)])
      (log ++ [(t.fields, t.payload)])
      (fun u hu => hwf u (by simp [hu])) (fun u hu => hg u (by simp [hu]))
    simpa [List.append_assoc] using this

theorem stepN_matches_parse (ts : List Txn)
    (hwf : ∀ t ∈ ts, t.wellFormed) (hg : ∀ t ∈ ts, t.fields.magicB = magic) :
    (Worker.stepN ts.length ⟨.normal, stream ts, [], []⟩).log =
      parse ts.length (stream ts) := by
  rw [(stepN_stream ts [] [] hwf hg).2.2, parse_stream ts hwf]; simp

/-! ### Two workers: model invariant of independence -/

/-- Goal 9 (model invariant): the system is a pair of workers with disjoint
banks; an input routed to one leaves the other unchanged. -/
def System := Worker × Worker

def System.applyA (s : System) (i : Input) : System := (s.1.apply i, s.2)
def System.applyB (s : System) (i : Input) : System := (s.1, s.2.apply i)

theorem independent_A (s : System) (i : Input) : (s.applyA i).2 = s.2 := rfl
theorem independent_B (s : System) (i : Input) : (s.applyB i).1 = s.1 := rfl

/-- Concrete instance of the P5.5 X1 input: bad-magic SPI header followed by
a well-formed SPI request (txn 0x77, len 4), then three scheduling steps. -/
def x1Words : List Nat :=
  [0x44311000, 0x00010010, 1000000, 0xA5311000, 0x00770004, 1000000, 0xDEADBEEF]

theorem x1_fail_closed :
    let w := Worker.run ⟨.normal, [], [], []⟩ [.push x1Words, .tick, .tick, .tick]
    w.mode = .fault ∧ w.res = [0x00010100] ∧ w.q.length = 4 ∧ w.log.length = 1 := by
  decide

end AegisBio

#print axioms AegisBio.fault_step
#print axioms AegisBio.fault_persists
#print axioms AegisBio.bad_magic_latches
#print axioms AegisBio.crafted_payload_not_executed
#print axioms AegisBio.step_log
#print axioms AegisBio.recover_clears
#print axioms AegisBio.recover_then_request
#print axioms AegisBio.normal_progress
#print axioms AegisBio.stepN_stream
#print axioms AegisBio.stepN_matches_parse
#print axioms AegisBio.independent_A
#print axioms AegisBio.independent_B
#print axioms AegisBio.x1_fail_closed
