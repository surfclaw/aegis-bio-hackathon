#!/usr/bin/env python3
"""Classify EQY partitions of a finished run by whether a name-matched input
is unused on one side. Usage: eqy_partition_classify.py <eqy work dir> <eqy log>"""
import collections, json, re, sys
work, log = sys.argv[1], open(sys.argv[2]).read()
sets = {"FAIL": set(re.findall(r"Failed to prove equivalence of partition (\S+)", log)),
        "PASS": set(re.findall(r"Successfully proved equivalence of partition (\S+)", log))}
for name, parts in sets.items():
    c = collections.Counter()
    for p in sorted(parts):
        j = json.load(open(f"{work}/partitions/{p}.json"))
        gate, gold = bool(j["gate_module"]["unused"]), bool(j["gold_module"]["unused"])
        c["gate_unused" if gate and not gold else "gold_unused" if gold and not gate
          else "both_unused" if gate else "no_unused_input"] += 1
    print(name, len(parts), dict(sorted(c.items())))
