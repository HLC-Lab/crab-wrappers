import re
from crab.wrappers.base import base

# "... runtime for each iteration = 0.123456 s" ("runtime per iteration" in the DLRM proxy).
RUNTIME = re.compile(r"\bruntime (?:for each|per) iteration\s*=\s*(\S+)\s+s\b")

class dnnproxy(base):
    metadata = [
        {'name': 'avg-iteration-runtime', 'unit': 's', 'conv': True},
    ]

    def read_data(self):  # return rows: one dict per sample, keyed by metric name
        values = RUNTIME.findall(self.stdout)
        if not values:
            raise ValueError("no 'runtime ... iteration' line in the output (the run did not finish?)")
        # Only rank 0 prints it: more lines mean the ranks did not join one MPI job.
        if len(values) > 1:
            raise ValueError(f"{len(values)} 'runtime ... iteration' lines in the output, expected 1")
        return [{'avg-iteration-runtime': float(values[0])}]

    def get_bench_input(self):
        return ""
