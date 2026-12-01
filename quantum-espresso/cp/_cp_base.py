import os
import shutil
import sys
from abc import abstractmethod
from crab.wrappers.base import base

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _qe_binary import cp_next_to, pw_from_receipt  # noqa: E402
from _qe_input import build_command, prepare_input, resolve_pseudo_dir  # noqa: E402
from _qe_output import read_total_times  # noqa: E402


class cp_base(base):
    """Base class for all Quantum ESPRESSO CP (Car-Parrinello) versions."""

    # QE builds often use an MPI without Slurm PMI support (Leonardo's QE module, HPC-X Open MPI,
    # aborts in MPI_Init under srun: "at least one MPI process is unreachable"); mpirun works.
    # A receipt's launcher_override or the experiment's `launcher` option can still choose srun.
    launcher_hint = "mpirun"

    @property
    @abstractmethod
    def benchmark_id(self) -> str:
        pass

    @property
    def metadata(self) -> list:
        return [
            {"name": "wall_time", "unit": "seconds", "conv": True},
            {"name": "cpu_time", "unit": "seconds", "conv": False},
        ]

    def get_extra_artifacts(self) -> list:
        # The stdout read_data writes below: the run's only record of the clock table, and it
        # survives `retain_files: false`.
        return ["cp.out"]

    def read_data(self) -> list:
        content = str(self.stdout)
        run_dir = getattr(self, 'run_dir', os.getcwd())
        with open(os.path.join(run_dir, "cp.out"), "w") as f_out:
            f_out.write(content)

        return read_total_times(content, "CP")

    def get_binary_path(self):
        # The receipt is shared with pw and points at pw.x; cp.x sits next to it.
        return cp_next_to(pw_from_receipt(self.get_receipt()), self.benchmark_id)

    def run_app(self):
        input_file = getattr(self, 'input_file', None)
        pseudo_dir_source = getattr(self, 'pseudo_dir', None)

        if not input_file or not os.path.exists(input_file):
            raise FileNotFoundError(f"Input file not found: {input_file}")

        run_dir = getattr(self, 'run_dir', os.getcwd())
        sandbox_dir = os.path.join(run_dir, "scratch")
        os.makedirs(sandbox_dir, exist_ok=True)

        shutil.copy(input_file, os.path.join(run_dir, "original_input.in"))

        # pseudo_dir is read-only for QE: the input points at the configured folder, no copy.
        pseudo_dir = resolve_pseudo_dir(pseudo_dir_source)

        # cp.x writes its restart folder into outdir: keep it inside the run folder
        with open(input_file, 'r') as f_in:
            source_text = f_in.read()
        modified_in = os.path.join(run_dir, "modified_input.in")
        with open(modified_in, 'w') as f_out:
            f_out.write(prepare_input(source_text, f"{sandbox_dir}/", pseudo_dir, "CONTROL"))

        # The binary the engine's pre-flight checked: the config's 'binary', else the receipt.
        binary = self.resolve_binary()
        return build_command(binary, self.args, modified_in)
