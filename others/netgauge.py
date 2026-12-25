import os
import re
from crab.wrappers.base import base

# One round of the ebb pattern: "size: 1024, round 0: num: 4 average: 12.5 us (78.1 MiB/s)".
ROUND_START = re.compile(r"\s*size:\s*\d+,")
ROUND = re.compile(ROUND_START.pattern + r"\s*round\s+\d+:\s*num:\s*\d+\s+average:\s*(\S+)\s+us\s+\((\S+)\s+MiB/s\)")

class app(base):
    metadata = [
        {'name': 'Avg-Duration', 'unit': 'us'   , 'conv': True },
        {'name': 'EBB'         , 'unit': 'MiBps', 'conv': False}
    ]

    def get_binary_path(self):
        return os.environ["CRAB_ROOT"] + "/src/netgauge-2.4.6/netgauge"
    
    # Returns rows: one dict per round, keyed by metric name. The header, the "bucket data"
    # section and its final average are not measurements.
    def read_data(self):
        rows = []
        for line in self.stdout.splitlines():
            match = ROUND.match(line)
            if match:
                rows.append({'Avg-Duration': float(match.group(1)), 'EBB': float(match.group(2))})
            elif ROUND_START.match(line):
                raise ValueError(f"malformed netgauge round line: {line.strip()!r}")
        if not rows:
            raise ValueError("no 'size: ..., round ...' lines in the netgauge output (the run did not finish?)")
        return rows

    def get_bench_name(self):
        return "Netgauge - EBB"
    
    def get_bench_input(self):
        return ""
