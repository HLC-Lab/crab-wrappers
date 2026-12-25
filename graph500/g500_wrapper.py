import os
import re

# Clean import directly from the installed framework
from crab.wrappers.base import base

# Metric name -> the label graph500_reference_bfs prints it under (src/main.c, version 3).
LABELS = {
    "graph_generation": "graph_generation",
    "construction": "construction_time",
    "min_time": "bfs min_time",
    "q1_time": "bfs firstquartile_time",
    "median_time": "bfs median_time",
    "q3_time": "bfs thirdquartile_time",
    "max_time": "bfs max_time",
    "mean_time": "bfs mean_time",
    "stddev_time": "bfs stddev_time",
    "min_valid": "bfs min_validate",
    "q1_valid": "bfs firstquartile_validate",
    "median_valid": "bfs median_validate",
    "q3_valid": "bfs thirdquartile_validate",
    "max_valid": "bfs max_validate",
    "mean_valid": "bfs mean_validate",
    "stddev_valid": "bfs stddev_validate",
}

class app(base):
    metadata = [
        {'name': 'graph_generation'   , 'unit': 's', 'conv': True},
        {'name': 'construction'       , 'unit': 's', 'conv': True},
        {'name': 'min_time'           , 'unit': 's', 'conv': True},
        {'name': 'q1_time'            , 'unit': 's', 'conv': True},
        {'name': 'median_time'        , 'unit': 's', 'conv': True},
        {'name': 'q3_time'            , 'unit': 's', 'conv': True},
        {'name': 'max_time'           , 'unit': 's', 'conv': True},
        {'name': 'mean_time'          , 'unit': 's', 'conv': True},
        {'name': 'stddev_time'        , 'unit': 's', 'conv': True},
        {'name': 'min_valid'          , 'unit': 's', 'conv': True},
        {'name': 'q1_valid'           , 'unit': 's', 'conv': True},
        {'name': 'median_valid'       , 'unit': 's', 'conv': True},
        {'name': 'q3_valid'           , 'unit': 's', 'conv': True},
        {'name': 'max_valid'          , 'unit': 's', 'conv': True},
        {'name': 'mean_valid'         , 'unit': 's', 'conv': True},
        {'name': 'stddev_valid'       , 'unit': 's', 'conv': True},
    ]

    @property
    def benchmark_id(self) -> str:
        return "g500"

    def get_binary_path(self):
        # A module receipt holds the executable itself (a command name or a path); a source or
        # binary receipt holds the directory graph500_reference_bfs was built in.
        receipt = self.get_receipt()
        if not receipt:
            return None
        stored = receipt.get("binary_path", "")
        if not stored:
            return None
        if receipt.get("type", "source") == "module" or os.path.isfile(stored):
            return stored
        return os.path.join(stored, "graph500_reference_bfs")

    def read_data(self):
        # Each result line is "<label>:   <value>"; other lines (MPI or library messages) are ignored.
        found = {}
        for line in self.stdout.splitlines():
            match = re.match(r"\s*(\w+(?:\s+\w+)?):\s+(\S+)\s*$", line)
            if match:
                found[" ".join(match.group(1).split())] = match.group(2)
        missing = [label for label in LABELS.values() if label not in found]
        if missing:
            if "No results printed for invalid run" in self.stdout:
                raise ValueError("graph500 validation failed: no results printed for an invalid run")
            raise ValueError(f"graph500 output is missing: {', '.join(missing)} (the run did not finish?)")
        return [{name: float(found[label]) for name, label in LABELS.items()}]

    def get_bench_name(self):
        return "Graph500"
    
    def get_bench_input(self):
        return ""
