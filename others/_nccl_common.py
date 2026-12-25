import os
import sys
sys.path.append(os.path.dirname(__file__))
from crab.wrappers.base import base, sizeof_fmt
from _numbers import finite

# The columns without optional ones. The header line names the columns of the run: `-I 1` adds four
# after each "#wrong", and other options add some at the end.
COLUMNS = "size count type redop root time algbw busbw #wrong time algbw busbw #wrong".split()


class Layout:
    """Where the values are in a result row, from the names of its columns."""

    def __init__(self, columns):
        self.columns = columns
        groups = [i for i, name in enumerate(columns) if name == "algbw"]
        # Each group is time (or cputime), algbw, busbw, #wrong: out-of-place, then in-place.
        if len(groups) != 2 or any(columns[i + 1:i + 3] != ["busbw", "#wrong"] for i in groups):
            raise ValueError(f"unknown nccl-tests result header: {' '.join(columns)!r}")
        self.values = [i + offset for i in groups for offset in (-1, 0, 1)]
        self.wrong = [i + 2 for i in groups]

    def fits(self, fields):
        # A timestamp is one column but two words; the tuning columns may hold several words each.
        last = self.columns[-1]
        expected = len(self.columns) + (last == "timestamp")
        if last in ("#wrong", "i_cv%"):
            return len(fields) == expected
        return len(fields) >= expected


class ncclbase(base):  
    keys = ['size']  # message size in bytes: one run may sweep several (-b, -e)
    metadata = [
        {'name': 'time-oop' , 'unit': 'us'  , 'conv': True }, # Runtime (out-of-place)
        {'name': 'algbw-oop', 'unit': 'GB/s', 'conv': False}, # Algorithmic Bandwidth (out-of-place)
        {'name': 'busbw-oop', 'unit': 'GB/s', 'conv': False}, # Bus Bandwidth (out-of-place)
        {'name': 'time-ip'  , 'unit': 'us'  , 'conv': True }, # Runtime (in-place)
        {'name': 'algbw-ip' , 'unit': 'GB/s', 'conv': False}, # Algorithmic Bandwidth (in-place)
        {'name': 'busbw-ip' , 'unit': 'GB/s', 'conv': False}  # Bus Bandwidth (in-place)
    ]

    def read_data(self):  # return rows: one dict per sample, keyed by metric name
        output = self.stdout
        names = [m['name'] for m in self.metadata]
        layout = Layout(COLUMNS)
        rows = []
        for l in output.split('\n'):
            fields = l.split()
            if fields[:3] == ["#", "size", "count"]:
                layout = Layout(fields[1:])
            # A result row starts with the message size; anything else is a comment or a log line.
            if not fields or not fields[0].isdigit():
                continue
            try:
                if not layout.fits(fields):
                    raise ValueError(f"{len(fields)} columns do not fit {' '.join(layout.columns)!r}")
                size = int(fields[0])
                values = [finite(fields[i]) for i in layout.values]
                # "#wrong" is N/A when data checking is off (-c 0).
                wrong = [0.0 if fields[i] == "N/A" else finite(fields[i]) for i in layout.wrong]
            except ValueError as exc:
                raise ValueError(f"malformed nccl-tests result row: {l.strip()!r} ({exc})") from exc
            if any(wrong):
                raise ValueError(f"nccl-tests found wrong elements (data corruption) at size {size}: {l.strip()!r}")
            rows.append({'size': size, **dict(zip(names, values))})

        if not rows:
            raise ValueError("no result rows in the nccl-tests output (the run did not finish?)")
        return rows

    def get_bench_input(self):
        if "-b" not in self.args or "-e" not in self.args:
            raise ValueError("No message size specified")
        else:
            args_values = self.args.split(" ") 
            lower = sizeof_fmt(int(args_values[args_values.index('-b') + 1]))
            upper = sizeof_fmt(int(args_values[args_values.index('-e') + 1]))
            if(lower != upper):
                raise ValueError("Benchmark was called with different lower and upper bounds (-b and -e)")
            return lower
