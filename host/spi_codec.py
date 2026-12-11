"""Independent SPI mode-0/MSB-first codec + MISO slave-waveform generator (host).

This module is the INDEPENDENT reference: it shares no code with the firmware.
Time unit = fclk cycles (bio-sim monitor cycle counter), matching
tools/gen_constants.py SPI constants.
"""
import aegis_const as C

PERIOD = C.SPI_CLOCKS_PER_BIT_FCLK      # 560
HALF = C.SPI_HALF_PERIOD_FCLK           # 280
OFFSET = C.SPI_SAMPLE_OFFSET_FCLK       # 140
MISO_SETTLE = 35                       # host changes MISO this many fclk after SCK fall


def bytes_to_bits_msb(data: bytes):
    """Flatten bytes to MSB-first bit list (byte order preserved)."""
    bits = []
    for byte in data:
        for b in range(7, -1, -1):
            bits.append((byte >> b) & 1)
    return bits


def bits_msb_to_bytes(bits):
    out = bytearray()
    for i in range(0, len(bits) - len(bits) % 8, 8):
        v = 0
        for bit in bits[i:i + 8]:
            v = (v << 1) | bit
        out.append(v)
    return bytes(out)


def _levels(transitions):
    """[(cycle, old, new)] -> (initial_level, sorted events)."""
    events = sorted(transitions)
    initial = events[0][1] if events else 1
    return initial, events


def level_at(events, initial, t):
    lvl = initial
    for cyc, _old, new in events:
        if cyc > t:
            break
        lvl = new
    return lvl


def decode_spi_mosi(sck_trans, mosi_trans, period=PERIOD):
    """Decode MOSI bytes from independent SCK/MOSI transition streams.

    Samples MOSI at each SCK rising edge (mode 0: data stable before rise).
    Returns (bytes, nbits, anomalies).
    """
    sinit, sevents = _levels(sck_trans)
    minit, mevents = _levels(mosi_trans)
    rises = [cyc for cyc, old, new in sevents if old == 0 and new == 1]
    if not rises:
        return b"", 0, ["no SCK rising edges"]
    bits = [level_at(mevents, minit, r) for r in rises]
    nbits = len(bits) - len(bits) % 8
    anomalies = []
    if len(bits) % 8:
        anomalies.append(f"partial trailing byte: {len(bits) % 8} bits dropped")
    return bits_msb_to_bytes(bits[:nbits]), nbits, anomalies


def spi_edges_from_transitions(sck_trans, period=PERIOD):
    """Extract ordered (rise, fall) SCK edge pairs from transitions."""
    _init, events = _levels(sck_trans)
    pairs = []
    pend = None
    for cyc, old, new in events:
        if old == 0 and new == 1:
            pend = cyc
        elif old == 1 and new == 0 and pend is not None:
            pairs.append((pend, cyc))
            pend = None
    return pairs


def miso_slave_events(sck_pairs, response: bytes):
    """Build inject events driving MISO (gpio_in) as SPI slave.

    response bits are MSB-first, byte order preserved; bit k must be stable at
    SCK-rise_k + OFFSET. The host changes MISO at fall_k + MISO_SETTLE (low phase),
    holding each bit through the next rise's sample window.
    Returns [(cycle, value)] absolute-level events (first establishes idle 1).
    """
    bits = bytes_to_bits_msb(response)
    if len(sck_pairs) < len(bits):
        raise ValueError(f"need {len(bits)} SCK cycles, have {len(sck_pairs)}")
    events = [{"cycle": 0, "pin": None, "value": 1}]  # pin filled by caller
    first_rise = sck_pairs[0][0]
    # bit 0 during initial low phase, before first rise
    events.append({"cycle": first_rise - 200, "value": bits[0]})
    for k in range(len(bits) - 1):
        fall_k = sck_pairs[k][1]
        events.append({"cycle": fall_k + MISO_SETTLE, "value": bits[k + 1]})
    # idle restore after final sample window (fall of last bit + settle)
    last_fall = sck_pairs[len(bits) - 1][1]
    events.append({"cycle": last_fall + MISO_SETTLE, "value": 1})
    return events
