; Negative control, meaningful formulation: the 30-bit wrap hazard class.
; WRONG implementation: compare zero-extended now against a 31-bit deadline.
; When start+q wraps past 2^30 the wrong compare NEVER fires past expiry,
; while the modular subtraction compare DOES. Expect SAT with a concrete
; start/q witness (demonstrates the hazard is real and bound-dependent).
(set-logic QF_BV)
(declare-fun start () (_ BitVec 30))
(declare-fun q () (_ BitVec 30))
(define-fun start31 () (_ BitVec 31) ((_ zero_extend 1) start))
(define-fun q31 () (_ BitVec 31) ((_ zero_extend 1) q))
(define-fun deadline31 () (_ BitVec 31) (bvadd start31 q31))
; one tick past expiry: true elapsed e = q+1
(define-fun e31 () (_ BitVec 31) (bvadd q31 (_ bv1 31)))
(define-fun now30 () (_ BitVec 30) (bvadd start (bvadd q (_ bv1 30))))
(define-fun elapsed_mod () (_ BitVec 30) (bvsub now30 start))
(assert (bvule q #b000000000011110100001001000000)) ; q <= 1000000
(assert (bvuge deadline31 #b1000000000000000000000000000000)) ; wrap: start+q >= 2^30
; wrong compare (zero-extended now vs 31-bit deadline) fails to fire
(assert (not (bvugt ((_ zero_extend 1) now30) deadline31)))
; correct modular compare DOES fire
(assert (bvugt elapsed_mod q))
(check-sat)
