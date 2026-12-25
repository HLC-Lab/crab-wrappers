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
# netgauge gives the pattern the options from "-x" up to "-m".
PATTERN_ARGS = re.compile(r"(?:^|\s)(?:-x|--comm_pattern)\s(.*?)(?=\s(?:-m|--mode)\s|$)", re.DOTALL)
DEFAULT_ROUNDS = 100  # ptrn_ebb_cmdline.c

def pattern_option(args, names):
    """The number given to an option of the ebb pattern, None when it is not there."""
    pattern_args = PATTERN_ARGS.search(args or "")
    value = pattern_args and re.search(rf"(?:^|\s)(?:{names})[\s=]*(\d+)(?=\s|$)", pattern_args.group(1))
    return int(value.group(1)) if value else None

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
        # With "-b 0" (no buckets) there is no summary, so the rounds are counted.
        has_summary = pattern_option(self.args, "-b|--buckets") != 0
        expected = pattern_option(self.args, "-r|--rounds")
        if expected is None and not has_summary:
            expected = DEFAULT_ROUNDS
        rows = []
        size = None  # the size whose rounds are being read
        seen = set()  # every size so far: netgauge measures each one once
        rounds = ranks = 0  # its rounds so far, and the sum of their "num"

        def check_rounds():
            if expected is not None and rounds != expected:
                raise ValueError(f"found {rounds} of {expected} rounds of size {size} (the run did not finish?)")

        def check_finished():
            if size is not None and has_summary:
                raise ValueError(f"no summary line after round {rounds - 1} of size {size} (the run did not finish?)")
            if size is not None:
                check_rounds()

        for line in self.stdout.splitlines():
            if match := ROUND.match(line):
                this_size, number, num = (int(match.group(i)) for i in (1, 2, 3))
                if this_size != size:
                    check_finished()
                    size, rounds, ranks = this_size, 0, 0
                    if size in seen:
                        raise ValueError(f"the netgauge rounds of size {size} are there twice")
                    seen.add(size)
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
                check_rounds()
                size = None
        if not rows:
            raise ValueError("no 'size: ..., round ...' lines in the netgauge output (the run did not finish?)")
        check_finished()
        return rows

    def get_bench_name(self):
        return "Netgauge - EBB"
    
    def get_bench_input(self):
        return ""
