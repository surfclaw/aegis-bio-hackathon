#!/usr/bin/env python3
# AEGIS-specific cobra-backed structural security rule:
# no DATA-pin writes inside firmware reject paths (control-plane DON/RDY only).
# Baseline: 0 violations on sw/aegis12_uart/main.c + sw/aegis12_spi/main.c.
# Negative control: injected TX_MASK leak in reject path detected at exact line.
import subprocess, re, sys
def cobra_lines(tok, f):
    out = subprocess.run(['/tmp/cobra/src/cobra','-pe',tok,f],capture_output=True,text=True).stdout
    return sorted(set(int(m.group(1)) for l in out.splitlines() if (m:=re.match(r'\s+(\d+)\s',l))))
CTRL = {'DON_MASK','RDY_MASK','CANCEL_MASK'}
def reject_regions(src):
    regions=[]
    for i,l in enumerate(src,1):
        if re.search(r'if\s*\(status\s*!=\s*AEGIS_ST_OK\)',l) or re.search(r'if\s*\(status\s*==\s*AEGIS_ST_ERR_BAD_MAGIC\)',l):
            depth=l.count('{')-l.count('}'); j=i
            while depth>0 and j<len(src):
                j+=1; depth+=src[j-1].count('{')-src[j-1].count('}')
            regions.append((i,j))
    return regions
def rule(f):
    src=open(f).read().splitlines()
    pin_lines=sorted(set(cobra_lines('pin_high',f))|set(cobra_lines('pin_low',f)))
    regs=reject_regions(src); viol=[]
    for ln in pin_lines:
        if any(a<=ln<=b for a,b in regs):
            arg=re.search(r'pin_(?:high|low)\((\w+)\)',src[ln-1])
            if arg and arg.group(1) not in CTRL: viol.append((ln,arg.group(1)))
    return viol
if __name__=='__main__':
    bad=False
    for f in sys.argv[1:]:
        v=rule(f)
        print(f, 'violations:', v or 'NONE')
        bad = bad or bool(v)
    sys.exit(1 if bad else 0)
