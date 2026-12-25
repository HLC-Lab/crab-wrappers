import os
import sys
sys.path.append(os.path.dirname(__file__))
from _dnn_common import dnnproxy

class app(dnnproxy):
    def get_binary_path(self):
        return os.environ["CRAB_ROOT"] + "/src/dnn-proxies/bin/gpt3_moe"

    def get_bench_name(self):
        return "GPT3 MOE Proxy"
