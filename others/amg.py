import sys
import os
import re
sys.path.append(os.path.dirname(__file__))

from crab.wrappers.base import base

# The phases AMG times, in `metadata` order. Each title is followed by its "wall clock time" line.
PHASES = ("Spatial Operator", "IJ Vector Setup", "BoomerAMG Setup", "BoomerAMG Solve")


class app(base):  
    metadata = [
        {'name': 'spatial_operator', 'unit': 's', 'conv': False},
        {'name': 'IJ_vector_setup' , 'unit': 's', 'conv': False},
        {'name': 'AMG_setup'       , 'unit': 's', 'conv': False},
        {'name': 'AMG_solve'       , 'unit': 's', 'conv': False},
        {'name': 'total'           , 'unit': 's', 'conv': True}
    ]

    def get_binary_path(self):
        env_name = "CRAB_PATH_AMG"
        if env_name not in os.environ or os.environ[env_name] == "":
            return None
        else:
            return os.environ[env_name]

    def read_data(self):  # return rows: one dict per sample, keyed by metric name
        times = {}
        phase = None
        for line in self.stdout.splitlines():
            title = line.strip().removesuffix(":")
            if title in PHASES:
                phase = title
                continue
            match = re.match(r"\s*wall clock time\s*=\s*(\S+)\s+seconds\s*$", line)
            if match and phase:
                times[phase] = float(match.group(1))
                phase = None
        missing = [name for name in PHASES if name not in times]
        if missing:
            raise ValueError(f"AMG output has no wall clock time for: {', '.join(missing)} (the run did not finish?)")
        data = [times[name] for name in PHASES]
        data += [sum(data)]
        names = [m['name'] for m in self.metadata]
        return [dict(zip(names, data))]

    def get_bench_name(self):
        return "AMG"
    
    def get_bench_input(self):
        return ""
