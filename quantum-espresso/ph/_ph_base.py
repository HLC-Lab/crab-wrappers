import os
import shutil
import sys
from abc import abstractmethod
from crab.wrappers.base import base

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _qe_binary import ph_next_to, pw_from_receipt  # noqa: E402
from _qe_input import build_command, prepare_input  # noqa: E402
from _qe_output import read_wall_time  # noqa: E402


class ph_base(base):
    """Base class for all Quantum ESPRESSO PH (phonon) versions."""

    @property
    @abstractmethod
    def benchmark_id(self) -> str:
        pass

    @property
    def metadata(self) -> list:
        return [{"name": "wall_time", "unit": "seconds", "conv": True}]

    def read_data(self) -> list:
        content = str(self.stdout)
        run_dir = getattr(self, 'run_dir', os.getcwd())
        with open(os.path.join(run_dir, "ph.out"), "w") as f_out:
            f_out.write(content)

        return read_wall_time(content, "PHONON")

    def get_binary_path(self):
        # The receipt is shared with pw and points at pw.x; ph.x sits next to it.
        return ph_next_to(pw_from_receipt(self.get_receipt()), self.benchmark_id)

    def run_app(self):
        input_file = getattr(self, 'input_file', None)

        if not input_file or not os.path.exists(input_file):
            raise FileNotFoundError(f"Input file not found: {input_file}")

        run_dir = getattr(self, 'run_dir', os.getcwd())
        sandbox_dir = os.path.join(run_dir, "scratch")
        os.makedirs(sandbox_dir, exist_ok=True)

        shutil.copy(input_file, os.path.join(run_dir, "original_input.in"))

        # ph.x has no pseudo_dir: it reads the pseudopotentials pw.x saved in outdir.
        # ph.x uses &INPUTPH namelist; outdir must match the pw.x scratch dir
        with open(input_file, 'r') as f_in:
            source_text = f_in.read()
        modified_in = os.path.join(run_dir, "modified_input.in")
        with open(modified_in, 'w') as f_out:
            f_out.write(prepare_input(source_text, f"{sandbox_dir}/", None, "INPUTPH"))

        # The binary the engine's pre-flight checked: the config's 'binary', else the receipt.
        binary = self.resolve_binary()
        return build_command(binary, self.args, modified_in)
