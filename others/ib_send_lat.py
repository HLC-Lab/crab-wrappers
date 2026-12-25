import os
import re
import shlex
import sys
sys.path.append(os.path.dirname(__file__))
from crab.wrappers.base import base, sizeof_fmt
from _numbers import finite

# First TCP port for the per-device connections; device i uses FIRST_PORT + i.
FIRST_PORT = 18515
# Samples dropped at the start of each device's run.
WARMUP = 10


def ib_devices():
    """The InfiniBand devices to measure, from CRAB_IB_DEVICES (e.g. "mlx5_0#mlx5_1")."""
    devices = [d for d in os.environ.get("CRAB_IB_DEVICES", "").split("#") if d]
    if not devices:
        raise RuntimeError("CRAB_IB_DEVICES must name the IB devices to run ib_send_lat on, e.g. mlx5_0#mlx5_1")
    return devices


class app(base):
    # perftest's latency test, looked up on PATH unless the config gives a 'binary'.
    executable = "ib_send_lat"

    metadata = [
        {'name': 'time' , 'unit': 'us', 'conv': True},
    ]

    def run_app(self):
        # One ib_send_lat per device, all at once, each on its own port and writing every
        # sample (-U) to ib_send_lat<i> in the working directory (this run's run_dir).
        binary = shlex.quote(self.resolve_binary())
        launches = [
            f"({binary} --perform_warm_up --ib-dev={shlex.quote(dev)} --report_gbits -t 1 -F -U"
            f" -p {FIRST_PORT + i} {self.args} > ib_send_lat{i} 2>&1) & pids=\"$pids $!\";"
            for i, dev in enumerate(ib_devices())
        ]
        # A plain `wait` always returns 0: wait on each one, so a failed device fails the run.
        script = "pids=; " + " ".join(launches) + " rc=0; for p in $pids; do wait $p || rc=$?; done; exit $rc"
        return "bash -c " + shlex.quote(script)

    def read_data(self):  # return rows: one dict per sample, keyed by metric name
        devices = ib_devices()
        samples = [self._device_samples(f"ib_send_lat{i}") for i in range(len(devices))]
        counts = [len(values) for values in samples]
        if len(set(counts)) != 1:
            per_device = ", ".join(f"{dev}: {n}" for dev, n in zip(devices, counts))
            raise ValueError(f"the devices have different sample counts ({per_device}): one run did not finish?")

        # One row per iteration: the slowest device.
        return [{"time": max(row)} for row in zip(*samples)]

    def _device_samples(self, name):
        """The latencies in one device's output file, without the first WARMUP ones."""
        values = []
        started = False
        with open(os.path.join(self.run_dir, name)) as file:
            for line in file:
                line = line.strip()
                if line == "#, usec":
                    started = True
                elif line.startswith("---"):
                    started = False
                elif started and line:
                    match = re.fullmatch(r"(\d+),\s*(\S+)", line)
                    if not match:
                        raise ValueError(f"{name}: malformed sample line {line!r}")
                    # Numbered 1, 2, 3...: a lost one would shift this device against the others.
                    if int(match.group(1)) != len(values) + 1:
                        raise ValueError(f"{name}: sample {match.group(1)} found, expected sample {len(values) + 1}")
                    values.append(finite(match.group(2)))
        if len(values) <= WARMUP:
            raise ValueError(f"{name} has {len(values)} samples, expected more than {WARMUP} (the run did not finish?)")
        return values[WARMUP:]

    def get_bench_name(self):
        return "ib_send_lat"
    
    def get_bench_input(self):
        args_fields = self.args.split(" ")
        pos = args_fields.index("-s") + 1
        return sizeof_fmt(int(args_fields[pos]))
