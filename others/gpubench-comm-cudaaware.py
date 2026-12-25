import os
import sys
sys.path.append(os.path.dirname(__file__))
from crab.wrappers.base import sizeof_fmt
from _gpubench_common import gpubench

class app(gpubench):
    metadata = [
        {'name': 'init'    , 'unit': 's'   , 'conv': True},
        {'name': 'finalize', 'unit': 's'   , 'conv': False},
    ]

    def get_binary_path(self):
        return self.get_path("comm_CudaAware")

    def get_bench_name(self):
        return "gpubench comm CudaAware"
    
    def read_data(self):
        return self.read_comm_rows()

    def get_bench_input(self):
        return ""
