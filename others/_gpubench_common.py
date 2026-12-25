import os
from crab.wrappers.base import base, sizeof_fmt

class gpubench(base):
    metadata = [
        {'name': 'Transfer Time', 'unit': 's'   , 'conv': True},
        {'name': 'Bandwidth'    , 'unit': 'GB/s', 'conv': False}
    ]

    def get_path(self, name):
        p = ""
        # A preset variant (leonardo_gpu) uses the scripts of its cluster (leonardo).
        system = os.environ.get("CRAB_SYSTEM", "").split("_")[0]
        if "CudaAware" in name and (system == "alps" or system == "lumi"):
            p += os.environ["CRAB_ROOT"] + "/src/microbench-gpu/select_gpu_" + system + " "
        elif "CudaAware" in name and (system == "leonardo"):
            p += os.environ["CRAB_ROOT"] + "/src/microbench-gpu/select_nic_" + system + " "
        p += os.environ["CRAB_ROOT"] + "/src/microbench-gpu/bin/" + name
        return p
    
    def read_data(self):
        output = self.stdout
        lines = output.split('\n')
        lines = [x for x in lines if 'Iteration' in x and x.strip() != '' and not '[Average]' in x]
        if not lines:
            raise ValueError("no 'Iteration' lines in the output (the run did not finish?)")
        tmp_data = [[float(x.split(',')[1].split(':')[1]), float(x.split(',')[2].split(':')[1])] for x in lines]
        names = [m['name'] for m in self.metadata]
        return [dict(zip(names, row)) for row in tmp_data]

    def read_comm_rows(self):
        """The rows of the comm benchmarks: "# <seconds> <seconds>"; other "#" lines are messages."""
        names = [m['name'] for m in self.metadata]
        rows = []
        for line in self.stdout.splitlines():
            if not line.startswith("#"):
                continue
            fields = line[1:].split()
            try:
                first = float(fields[0])
            except (IndexError, ValueError):
                continue
            try:
                rows.append(dict(zip(names, [first, float(fields[1])])))
            except (IndexError, ValueError) as exc:
                raise ValueError(f"malformed result line: {line!r}") from exc
        if not rows:
            raise ValueError("no '#' result lines in the output (the run did not finish?)")
        return rows

    def get_bench_input(self):
        args_fields = self.args.split(" ")
        pos = args_fields.index("-x") + 1
        return sizeof_fmt(2**int(args_fields[pos]))
