/* SPIN small-model COMPLETE verification: host + UART worker + sentinel.
 * Output FIFO drained by host so channels never stay full.
 */
#define FIFO_CAP 2
#define MAXLEN 16
#define STATUS_OK   1
#define STATUS_REJ  2
#define STATUS_CAN  3

chan in_uart  = [FIFO_CAP] of { byte, byte }; /* magic_ok, dlen */
chan out_uart = [FIFO_CAP] of { byte };       /* status */

byte prog_uart = 0;
byte alarm_pin = 0;
byte pin_uart = 0;
byte canceled_uart = 0;
byte reset_req = 0;
byte saw_rej = 0, saw_ok = 0, saw_can = 0;   /* coverage witnesses */

inline check_policy(magic_ok, dlen, result) {
  if
  :: (magic_ok == 1 && dlen >= 1 && dlen <= MAXLEN) -> result = 1
  :: else -> result = 0
  fi
}

proctype host() {
  byte magic_ok, dlen, st;
  do
  :: reset_req = 1; reset_req = 0
  :: canceled_uart = 1; canceled_uart = 0
  :: if :: magic_ok = 1 :: magic_ok = 0 fi;
     if :: dlen = 0 :: dlen = 3 :: dlen = 20 fi;
     if
     :: len(in_uart) < FIFO_CAP -> in_uart ! magic_ok, dlen
     :: else -> skip
     fi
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
        pin_uart = 1;  /* MUTATION: leak remains through reject */
        assert(pin_uart == 0);      /* fail-closed: reject before pin activity */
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

proctype sentinel() {
  byte last_u = 255, stall_u = 0;
  do
  :: d_step {
       if
       :: prog_uart == last_u && prog_uart > 0 ->
          if :: stall_u < 8 -> stall_u++ :: else -> skip fi
       :: else -> stall_u = 0
       fi;
       last_u = prog_uart;
       if
       :: stall_u > 6 -> alarm_pin = 1
       :: else -> alarm_pin = 0
       fi
     }
  od
}

init {
  atomic { run host(); run worker_uart(); run sentinel() }
}
