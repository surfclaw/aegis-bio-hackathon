/* Reduced deterministic-scenario SPIN model: scripted host, exhaustive.
 * Scenario covers: bad magic, oversize length, valid accept, mid-transfer
 * cancel, valid-after-reset recovery. Same worker/policy logic as the
 * nondeterministic model — ONLY host nondeterminism is removed (scope
 * honestly reduced to this scenario class).
 */
#define FIFO_CAP 2
#define MAXLEN 16
#define STATUS_OK   1
#define STATUS_REJ  2
#define STATUS_CAN  3

chan in_uart  = [FIFO_CAP] of { byte, byte };
chan out_uart = [FIFO_CAP] of { byte };

byte prog_uart = 0;
byte pin_uart = 0;
byte canceled_uart = 0;
byte reset_req = 0;
byte saw_rej = 0, saw_ok = 0, saw_can = 0;

inline check_policy(magic_ok, dlen, result) {
  if
  :: (magic_ok == 1 && dlen >= 1 && dlen <= MAXLEN) -> result = 1
  :: else -> result = 0
  fi
}

proctype host() {
  byte st;
  /* scripted scenario */
  in_uart ! 0, 3;          /* bad magic  -> reject */
  in_uart ! 1, 20;         /* oversize   -> reject */
  in_uart ! 1, 3;          /* valid      -> accept */
  canceled_uart = 1; canceled_uart = 0;   /* cancel pulse */
  reset_req = 1; reset_req = 0;           /* reset */
  in_uart ! 1, 3;          /* valid after reset -> accept */
  do
  :: timeout -> break
  :: len(out_uart) > 0 ->
     out_uart ? st;
     if
     :: st == STATUS_REJ -> saw_rej = 1
     :: st == STATUS_OK  -> saw_ok  = 1
     :: st == STATUS_CAN -> saw_can = 1
     fi
  od
}

proctype worker_uart() {
  byte magic_ok, dlen, ok;
  do
  :: timeout -> break
  :: reset_req ->
     reset_req = 0; prog_uart = 0; pin_uart = 0
  :: canceled_uart ->
     canceled_uart = 0;
     pin_uart = 0;
     if
     :: len(out_uart) < FIFO_CAP -> out_uart ! STATUS_CAN
     :: else -> skip
     fi
  :: len(in_uart) > 0 ->
     in_uart ? magic_ok, dlen;
     check_policy(magic_ok, dlen, ok);
     if
     :: ok == 0 ->
        pin_uart = 1;  /* MUTATION */
        assert(pin_uart == 0);
        if
        :: len(out_uart) < FIFO_CAP -> out_uart ! STATUS_REJ
        :: else -> skip
        fi
     :: else ->
        pin_uart = 1;
        prog_uart = (prog_uart + 1) % 8;
        pin_uart = 0;
        if
        :: len(out_uart) < FIFO_CAP -> out_uart ! STATUS_OK
        :: else -> skip
        fi
     fi
  od
}

init {
  atomic { run host(); run worker_uart() }
}
