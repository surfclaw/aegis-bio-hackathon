; 30-bit modular counter timeout safety: for any start/now/quanta with
; quanta <= 1000000 < 2^29 and true elapsed = quanta, firmware's modular
; subtraction (now-start mod 2^30) must equal quanta (no false timeout, no missed timeout).
(set-logic QF_BV)
(declare-fun start () (_ BitVec 30))
(declare-fun q () (_ BitVec 30))
; true elapsed equals q (physical time advanced by exactly q ticks mod 2^30 space)
(define-fun now () (_ BitVec 30) (bvadd start q))
(define-fun elapsed () (_ BitVec 30) (bvsub now start))
(assert (bvule q #b000000000011110100001001000000)) ; q <= 1000000
; violation: modular elapsed differs from q
(assert (not (= elapsed q)))
(check-sat)
