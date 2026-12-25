import os
import re
import sys
sys.path.append(os.path.dirname(__file__))
from crab.wrappers.base import base
from _numbers import finite

# What the ebb pattern prints per message size (ptrn_ebb.cpp): one line per round,
# "size: 1024, round 0: num: 4 average: 12.5 us (78.1 MiB/s)", where num is the number of ranks,
# then the buckets and a summary, "size: 1024 num: 400 average: 12.5 (78.1 MiB/s)", where num
# counts the ranks of all rounds.
ROUND_START = re.compile(r"\s*size:\s*\d+,")
ROUND = re.compile(
    r"\s*size:\s*(\d+),\s*round\s+(\d+):\s*num:\s*(\d+)\s+average:\s*(\S+)\s+us\s+\((\S+)\s+MiB/s\)"
)
SUMMARY = re.compile(r"\s*size:\s*(\d+)\s+num:\s*(\d+)\s+average:.*MiB/s\)")
# With "-b 0" (no buckets) there is no summary.
NO_BUCKETS = re.compile(r"(?:^|\s)(?:-b|--buckets)[\s=]*0+(?=\s|$)")

class app(base):
    keys = ['size']  # message size in bytes: one run may sweep several (-s 1-1048576)
    metadata = [
        {'name': 'Avg-Duration', 'unit': 'us'   , 'conv': True },
        {'name': 'EBB'         , 'unit': 'MiBps', 'conv': False}
    ]

    def get_binary_path(self):
        return os.environ["CRAB_ROOT"] + "/src/netgauge-2.4.6/netgauge"
    
    # Returns rows: one dict per round, with the message size and the metrics. The header and the
    # buckets are not measurements; the summary only tells whether every round is there.
    def read_data(self):
        has_summary = not NO_BUCKETS.search(self.args or "")
        rows = []
        size = None  # the size whose rounds are being read
        rounds = ranks = 0  # its rounds so far, and the sum of their "num"

        def check_finished():
            if size is not None and has_summary:
                raise ValueError(f"no summary line after round {rounds - 1} of size {size} (the run did not finish?)")

        for line in self.stdout.splitlines():
            if match := ROUND.match(line):
                this_size, number, num = (int(match.group(i)) for i in (1, 2, 3))
                if this_size != size:
                    check_finished()
                    size, rounds, ranks = this_size, 0, 0
                if number != rounds:
                    raise ValueError(f"netgauge round {number} of size {size} found, expected round {rounds}")
                rounds += 1
                ranks += num
                rows.append({'size': size, 'Avg-Duration': finite(match.group(4)), 'EBB': finite(match.group(5))})
            elif ROUND_START.match(line):
                raise ValueError(f"malformed netgauge round line: {line.strip()!r}")
            elif match := SUMMARY.match(line):
                if (int(match.group(1)), int(match.group(2))) != (size, ranks):
                    raise ValueError(f"the netgauge summary does not match the {rounds} rounds before it: {line.strip()!r}")
                size = None
        if not rows:
            raise ValueError("no 'size: ..., round ...' lines in the netgauge output (the run did not finish?)")
        check_finished()
        return rows

    def get_bench_name(self):
        return "Netgauge - EBB"
    
    def get_bench_input(self):
        return ""
