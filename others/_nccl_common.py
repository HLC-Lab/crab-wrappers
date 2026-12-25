from crab.wrappers.base import base, sizeof_fmt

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
        rows = []
        for l in output.split('\n'):
            if not l.strip() or l.strip().startswith('#'):
                continue
            fields = l.split()
            # A result row starts with the message size; anything else is a log line.
            if not fields[0].isdigit():
                continue
            try:
                size = int(fields[0])
                values = [float(fields[i]) for i in (5, 6, 7, 9, 10, 11)]
                # "#wrong" is N/A when data checking is off (-c 0).
                wrong = [0.0 if fields[i] == "N/A" else float(fields[i]) for i in (8, 12)]
            except (IndexError, ValueError) as exc:
                raise ValueError(f"malformed nccl-tests result row: {l.strip()!r}") from exc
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
