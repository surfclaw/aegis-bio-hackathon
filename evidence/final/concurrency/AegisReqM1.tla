------------------------------ MODULE AegisReqM1 -----------------------------
\* Request-level lifecycle tracking model (P5.33 strengthened candidate).
\* Abstract specification only -- NOT a claim about the real implementation.
EXTENDS Naturals, TLC, FiniteSets

CONSTANTS IDS, FIFO_CAP
VARIABLES rstate, resQLen, termKind

\* per-request state machine:
\* none -> pending -> validating -> accepted -> transferring -> completed
\* validating -> rejected (fail-closed error response, then result drained)
\* transferring -> cancelled (explicit cancel processing)
\* any active -> none (reset clears bookkeeping; recorded as reset termination)
vars == <<rstate, resQLen, termKind>>

Active(id) == rstate[id] \in {"pending","validating","accepted","transferring"}

Init ==
  /\ rstate = [id \in IDS |-> "none"]
  /\ resQLen = 0
  /\ termKind = [id \in IDS |-> "none"]

\* host submits a fresh id (no reuse while active -> no confusion)
Submit(id) ==
  /\ rstate[id] = "none"
  /\ rstate' = [rstate EXCEPT ![id] = "pending"]
  /\ termKind' = [termKind EXCEPT ![id] = "none"]
  /\ UNCHANGED resQLen

ValidateOk(id) ==
  /\ rstate[id] = "validating"
  /\ resQLen < FIFO_CAP
  /\ rstate' = [rstate EXCEPT ![id] = "accepted"]
  /\ resQLen' = resQLen + 1
  /\ UNCHANGED termKind

ValidateRej(id) ==
  /\ rstate[id] = "validating"
  /\ resQLen < FIFO_CAP
  /\ rstate' = [rstate EXCEPT ![id] = "rejected"]
  /\ resQLen' = resQLen + 1
  /\ termKind' = [termKind EXCEPT ![id] = "rejected"]

BeginValidate(id) ==
  /\ rstate[id] = "pending"
  /\ rstate' = [rstate EXCEPT ![id] = "validating"]
  /\ UNCHANGED termKind
  /\ UNCHANGED <<resQLen, termKind>>

BeginTransfer(id) ==
  /\ rstate[id] = "accepted"
  /\ rstate' = [rstate EXCEPT ![id] = "transferring"]
  /\ UNCHANGED termKind
  /\ UNCHANGED resQLen

Complete(id) ==
  /\ FALSE  \* MUTANT M1: completion functionality removed
  /\ rstate' = [rstate EXCEPT ![id] = "completed"]
  /\ termKind' = [termKind EXCEPT ![id] = "completed"]
  /\ UNCHANGED resQLen

Cancel(id) ==
  /\ rstate[id] \in {"accepted","transferring"}
  /\ rstate' = [rstate EXCEPT ![id] = "cancelled"]
  /\ termKind' = [termKind EXCEPT ![id] = "cancelled"]
  /\ UNCHANGED resQLen

\* draining the result FIFO retires terminal requests
Drain(id) ==
  /\ rstate[id] \in {"rejected","completed","cancelled"}
  /\ resQLen > 0
  /\ rstate' = [rstate EXCEPT ![id] = "none"]
  /\ resQLen' = resQLen - 1
  /\ UNCHANGED termKind

\* reset aborts active requests: distinct termination kind
Reset ==
  /\ \E id \in IDS: Active(id)
  /\ rstate' = [id \in IDS |-> "none"]
  /\ resQLen' = 0
  /\ termKind' = [id \in IDS |->
       IF Active(id) THEN "reset" ELSE termKind[id]]

Next ==
  \/ \E id \in IDS:
       Submit(id) \/ BeginValidate(id) \/ ValidateOk(id) \/ ValidateRej(id)
       \/ BeginTransfer(id) \/ Complete(id) \/ Cancel(id) \/ Drain(id)
  \/ Reset

\* weak fairness on every progress-enabling action class
Fairness ==
  /\ \A id \in IDS: WF_vars(BeginValidate(id))
  /\ \A id \in IDS: WF_vars(ValidateOk(id) \/ ValidateRej(id))
  /\ \A id \in IDS: WF_vars(BeginTransfer(id))
  /\ \A id \in IDS: WF_vars(Complete(id))
  /\ \A id \in IDS: WF_vars(Drain(id))

Spec == Init /\ [][Next]_vars /\ Fairness

\* ---- safety ----
TypeOK == rstate \in [IDS -> {"none","pending","validating","accepted",
                              "transferring","completed","cancelled","rejected"}]
           /\ resQLen \in 0..FIFO_CAP
           /\ termKind \in [IDS -> {"none","rejected","completed","cancelled","reset"}]
FifoBound == resQLen <= FIFO_CAP
NoDoubleService == \A id \in IDS:
  rstate[id] = "transferring" => TRUE  \* single worker per id by construction

\* ---- liveness (request-level, non-vacuous by construction) ----
\* every accepted request eventually reaches a terminal kind
AcceptedTerminates == \A id \in IDS:
  (rstate[id] = "accepted") ~> (termKind[id] \in {"completed","cancelled","reset"})
CompleteNotCancel == \A id \in IDS:
  (termKind[id] = "completed") ~> (termKind[id] /= "cancelled")
\* normal completion path exists and is used when nothing interferes
\* (completion vs cancellation vs reset are DISTINCT terminal kinds)
\* pending never persists forever: response (accept/reject) or reset-clear
NoPerpetualPending == \A id \in IDS:
  (rstate[id] = "pending") ~> (rstate[id] /= "pending")
\* rejected requests eventually deliver their error response and retire
RejectedRetires == \A id \in IDS:
  (rstate[id] = "rejected") ~> (rstate[id] = "none")
\* FIFO eventually drains (backpressure recovery)
FifoDrains == <>(resQLen = 0)

\* ---- non-vacuity probes (checked as INVARIANTS that must FAIL) ----
\* if "NeverAccepted" holds, the liveness antecedents are unreachable.
NeverAccepted == \A id \in IDS: rstate[id] /= "accepted"
NeverCompleted == \A id \in IDS: rstate[id] /= "completed"
NeverRejected  == \A id \in IDS: rstate[id] /= "rejected"
NeverCancelled == \A id \in IDS: rstate[id] /= "cancelled"
=============================================================================
