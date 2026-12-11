#!/usr/bin/env python3
"""Render captured BIO GPIO samples and transitions as dependency-free SVG."""
import argparse
from collections import Counter, defaultdict
import hashlib
import html
from pathlib import Path
import re


MONITOR = re.compile(
    r"\[mon\]\s+cyc=(\d+).*?\s+(gpio_out|gpio_in)\[(\d+)\]:\s+(\d+)\s+->\s+(\d+)"
)
RUN = re.compile(r"^< ran (\d+)$")
GPIO_VALUE = re.compile(r"^< val gpio_out 0x([0-9a-fA-F]+)$")
SET_PIN = re.compile(r"^> set (\d+) ([01])$")
INJECT = re.compile(r"^> inject (\d+) (\d+) ([01])$")
FIFO_WRITE = re.compile(r"^> fifo_write (\d+)")
POKE_CTRL = re.compile(r"^> poke sfr_ctrl 0x([0-9a-fA-F]+)$")

CHANNELS = {
    "uart": [
        ("TX", "out", 20), ("RX", "in", 19),
        ("READY", "out", 18), ("DONE", "out", 17),
    ],
    "spi": [
        ("CS", "out", 24), ("SCK", "out", 21), ("MOSI", "out", 22),
        ("MISO", "in", 23), ("READY", "out", 26), ("DONE", "out", 27),
    ],
    "cancel": [
        ("CANCEL-UART", "in", 29), ("CANCEL-SPI", "in", 30),
        ("TX", "out", 20), ("RX", "in", 19),
        ("READY", "out", 18), ("DONE", "out", 17),
    ],
    "sentinel": [
        ("ALARM", "out", 28), ("CODE-0", "out", 13),
        ("CODE-1", "out", 14), ("CODE-2", "out", 15),
    ],
}


def transitions(path, channels, kind):
    selected = {(direction, pin): name for name, direction, pin in channels}
    events = {name: [] for name, _, _ in channels}
    input_commands = defaultdict(list)
    input_monitors = set()
    injected_inputs = set()
    marker_commands = defaultdict(list)
    cycle = 0
    previous_output = None
    saw_record = False
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        match = MONITOR.search(line)
        if match:
            when, signal_kind, pin, old, new = match.groups()
            key = (signal_kind.removeprefix("gpio_"), int(pin))
            if key in selected:
                channel = selected[key]
                events[channel].append((int(when), int(old), int(new)))
                if key[0] == "in":
                    input_monitors.add(channel)
                saw_record = True
            continue
        match = RUN.match(line)
        if match:
            cycle += int(match.group(1))
            continue
        match = GPIO_VALUE.match(line)
        if match:
            value = int(match.group(1), 16)
            if previous_output is None:
                for name, direction, pin in channels:
                    if direction == "out":
                        bit = (value >> pin) & 1
                        events[name].append((cycle, bit, bit))
                        saw_record = True
            else:
                changed = previous_output ^ value
                for name, direction, pin in channels:
                    if direction == "out" and (changed & (1 << pin)):
                        events[name].append(
                            (cycle, (previous_output >> pin) & 1, (value >> pin) & 1)
                        )
                        saw_record = True
            previous_output = value
            continue
        match = SET_PIN.match(line)
        if match:
            pin, new = int(match.group(1)), int(match.group(2))
            key = ("in", pin)
            if key in selected:
                channel = selected[key]
                input_commands[channel].append((cycle, int(new)))
                saw_record = True
            continue
        match = INJECT.match(line)
        if match:
            relative_cycle, pin, new = map(int, match.groups())
            key = ("in", pin)
            if key in selected:
                channel = selected[key]
                input_commands[channel].append((cycle + relative_cycle, new))
                injected_inputs.add(channel)
                saw_record = True
            continue
        if kind == "sentinel":
            match = FIFO_WRITE.match(line)
            if match:
                bank = int(match.group(1))
                marker_commands[cycle].append(f"enqueue bank {bank}")
                continue
            match = POKE_CTRL.match(line)
            if match:
                restart_mask = (int(match.group(1), 16) >> 4) & 0xF
                cores = [str(core) for core in range(4) if restart_mask & (1 << core)]
                if cores:
                    marker_commands[cycle].append(
                        "restart core " + ",".join(cores)
                    )
    initial_inputs = {
        "RX": 1,
        "MISO": 0,
        "CANCEL-UART": 0,
        "CANCEL-SPI": 0,
    }
    input_labels = {}
    for name, _kind, _pin in channels:
        if _kind != "in":
            continue
        if name in input_monitors:
            input_labels[name] = f"{name} (gpio_in)"
            continue
        input_labels[name] = (
            f"{name} (injected)" if name in injected_inputs else f"{name} (input)"
        )
        value = initial_inputs.get(name.split(" (")[0], 0)
        events[name].append((0, value, value))
        for when, new in sorted(input_commands[name], key=lambda item: item[0]):
            if value != new:
                events[name].append((when, value, new))
                value = new
    if not saw_record:
        raise ValueError(f"no selected GPIO samples found in {path}")
    for name in events:
        events[name].sort(key=lambda event: event[0])
    markers = [
        (when, "; ".join(
            f"{label} x{count}" if count > 1 else label
            for label, count in sorted(Counter(labels).items())
        ))
        for when, labels in sorted(marker_commands.items())
    ]
    max_event_cycle = max(
        (event[0] for lane in events.values() for event in lane), default=1
    )
    return events, max(cycle, max_event_cycle), input_labels, markers


def render(source, output, kind):
    source_bytes = source.read_bytes()
    digest = hashlib.sha256(source_bytes).hexdigest()
    channels = CHANNELS[kind]
    events, max_cycle, input_labels, markers = transitions(source, channels, kind)
    output.parent.mkdir(parents=True, exist_ok=True)
    width, left, right = 1200, 180, 28
    top = 92 if kind == "sentinel" else 48
    lane_height = 42
    height = top + lane_height * len(channels) + 86
    span = max(1, max_cycle)
    plot_width = width - left - right

    def x(cycle):
        return left + (cycle / span) * plot_width

    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{left}" y="24" font-family="sans-serif" font-size="16">'
        f'{html.escape(kind.upper())} GPIO capture</text>',
    ]
    for tick in range(6):
        cycle = round(span * tick / 5)
        tick_x = x(cycle)
        body.append(
            f'<line x1="{tick_x:.1f}" y1="{top-8}" x2="{tick_x:.1f}" '
            f'y2="{height-72}" stroke="#ddd"/>'
        )
        body.append(
            f'<text x="{tick_x:.1f}" y="{height-48}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="10">{cycle}</text>'
        )
    for index, (when, label) in enumerate(markers):
        marker_x = x(when)
        label_y = top - 20 - (index % 2) * 14
        body.append(
            f'<line x1="{marker_x:.1f}" y1="{top-8}" '
            f'x2="{marker_x:.1f}" y2="{height-72}" '
            'stroke="#b3261e" stroke-width="1" stroke-dasharray="4 3"/>'
        )
        body.append(
            f'<text x="{marker_x+3:.1f}" y="{label_y}" '
            'font-family="sans-serif" font-size="9" fill="#8b1a14">'
            f'{html.escape(label)}</text>'
        )
    for index, (name, _kind, _pin) in enumerate(channels):
        base = top + index * lane_height
        high, low = base + 4, base + 25
        display_name = input_labels.get(name, name)
        body.append(
            f'<text x="8" y="{base+18}" font-family="sans-serif" '
            f'font-size="12">{html.escape(display_name)}</text>'
        )
        body.append(
            f'<line x1="{left}" y1="{low}" x2="{width-right}" y2="{low}" '
            'stroke="#eee"/>'
        )
        lane = events[name]
        if lane:
            start_cycle, start_value = lane[0][0], lane[0][1]
            points = [(x(0), high if start_value else low),
                      (x(start_cycle), high if start_value else low)]
            value = start_value
            for when, old, new in lane:
                if old != value:
                    value = old
                points.extend([
                    (x(when), high if value else low),
                    (x(when), high if new else low),
                ])
                value = new
            points.append((x(span), high if value else low))
            coords = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
            body.append(
                f'<polyline points="{coords}" fill="none" stroke="#145da0" '
                'stroke-width="2" stroke-linejoin="round"/>'
            )
        else:
            body.append(
                f'<line x1="{left}" y1="{low}" x2="{width-right}" y2="{low}" '
                'stroke="#145da0" stroke-width="2"/>'
            )
    body.append(
        f'<text x="{left + plot_width / 2:.1f}" y="{height-27}" '
        'text-anchor="middle" font-family="sans-serif" font-size="11">'
        'aclk cycles @70 MHz</text>'
    )
    footer_y = height - 8
    footer = f"source: {source.as_posix()} | sha256: {digest}"
    body.append(
        f'<text x="8" y="{footer_y}" font-family="monospace" font-size="9">'
        f'{html.escape(footer)}</text>'
    )
    body.append("</svg>")
    output.write_text("\n".join(body) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--kind", choices=sorted(CHANNELS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(args.source, args.output, args.kind)
    print(f"PASS {args.output}")


if __name__ == "__main__":
    main()
