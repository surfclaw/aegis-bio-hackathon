---- MODULE AegisTxnExt ----
(* TLA+ abstraction of the AEGIS-BIO transaction lifecycle. Counters model
 * pending requests (policy outcome is all that matters); all state bounded.
 * Scope: lifecycle/FIFO/fail-closed/cancel/reset — NOT pin encoding. *)
EXTENDS Naturals, FiniteSets

CONSTANTS FIFO_CAP, MAX_LEN

VARIABLES pendV, pendI, resQLen, wstate, pinData, curValid,
          cancelReq, stalled, alarmed

vars == <<pendV, pendI, resQLen, wstate, pinData, curValid, cancelReq, stalled, alarmed>>

Init ==
    /\ pendV = 0 /\ pendI = 0
    /\ resQLen = 0
    /\ wstate = "idle"
    /\ pinData = 0 /\ curValid = 0 /\ cancelReq = 0
    /\ stalled = 0 /\ alarmed = 0

Submit ==
    /\ pendV + pendI < FIFO_CAP
    /\ \/ /\ pendV' = pendV + 1 /\ pendI' = pendI
       \/ /\ pendI' = pendI + 1 /\ pendV' = pendV
    /\ UNCHANGED <<resQLen, wstate, pinData, curValid, cancelReq, stalled, alarmed>>

Validate ==
    /\ resQLen < FIFO_CAP
    /\ wstate = "idle"
    /\ pendV + pendI > 0
    /\ \/ /\ pendV > 0
          /\ pendV' = pendV - 1
          /\ wstate' = "transferring"
          /\ curValid' = 1
          /\ UNCHANGED <<pendI, resQLen, pinData, cancelReq, stalled, alarmed>>
       \/ /\ pendI > 0
          /\ pendI' = pendI - 1
          /\ pinData' = 0
          /\ curValid' = 0
          /\ resQLen' = resQLen + 1
          /\ UNCHANGED <<pendV, wstate, cancelReq, stalled, alarmed>>

TransferBeat ==
    /\ wstate = "transferring"
    /\ curValid = 1
    /\ pinData' = 1
    /\ UNCHANGED <<pendV, pendI, resQLen, wstate, curValid, cancelReq, stalled, alarmed>>

Complete ==
    /\ resQLen < FIFO_CAP
    /\ wstate = "transferring"
    /\ pinData' = 0
    /\ wstate' = "idle"
    /\ resQLen' = resQLen + 1
    /\ UNCHANGED <<pendV, pendI, curValid, cancelReq, stalled, alarmed>>

CancelPulse ==
    /\ cancelReq' = 1 - cancelReq
    /\ UNCHANGED <<pendV, pendI, resQLen, wstate, pinData, curValid, stalled, alarmed>>

CancelAbort ==
    /\ resQLen < FIFO_CAP
    /\ cancelReq = 1
    /\ wstate = "transferring"
    /\ pinData' = 0
    /\ wstate' = "idle"
    /\ resQLen' = resQLen + 1
    /\ UNCHANGED <<pendV, pendI, curValid, cancelReq, stalled, alarmed>>

DrainResult ==
    /\ resQLen > 0
    /\ resQLen' = resQLen - 1
    /\ UNCHANGED <<pendV, pendI, wstate, pinData, curValid, cancelReq, stalled, alarmed>>

Reset ==
    /\ pinData' = 0
    /\ wstate' = "idle"
    /\ cancelReq' = 0
    /\ stalled' = 0
    /\ alarmed' = 0
    /\ UNCHANGED <<pendV, pendI, resQLen, curValid>>

Sentinel ==
    /\ IF wstate = "transferring" /\ pinData = 0
       THEN stalled' = IF stalled < 8 THEN stalled + 1 ELSE stalled
       ELSE stalled' = 0
    /\ alarmed' = IF stalled' > 3 THEN 1 ELSE 0
    /\ UNCHANGED <<pendV, pendI, resQLen, wstate, pinData, curValid, cancelReq>>

Next ==
    \/ Submit \/ Validate \/ TransferBeat \/ Complete
    \/ CancelPulse \/ CancelAbort \/ DrainResult \/ Reset \/ Sentinel

Spec == Init /\ [][Next]_vars /\ WF_vars(Validate) /\ WF_vars(Complete) /\ WF_vars(DrainResult)

FailClosed == pinData = 1 => curValid = 1
FifoBound == resQLen <= FIFO_CAP
TypeOK ==
    /\ pinData \in {0,1} /\ curValid \in {0,1} /\ cancelReq \in {0,1}
    /\ wstate \in {"idle","transferring"} /\ resQLen \in 0..FIFO_CAP
    /\ pendV \in 0..FIFO_CAP /\ pendI \in 0..FIFO_CAP /\ stalled \in 0..8

EventualService == <>(pendV + pendI = 0)

\* ---- extended liveness candidates (P5.32) ----
TransferProgress == wstate = "transferring" ~> wstate = "idle"
CancelTerminates == (cancelReq = 1 /\ wstate = "transferring") ~> wstate = "idle"
ServiceResumes == (pinData = 1) ~> (pinData = 0)
=============================================================================
