import os
import shutil
import sys
from abc import abstractmethod
from crab.wrappers.base import base

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _qe_binary import pw_from_receipt  # noqa: E402
from _qe_input import build_command, prepare_input, resolve_pseudo_dir  # noqa: E402
from _qe_output import read_pw  # noqa: E402


class pw_base(base):
    """Base class for all Quantum ESPRESSO PW versions."""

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
        # wall_time is the convergence metric; the rest are recorded for analysis. Values the
        # output does not hold are NaN (see _qe_output.read_pw).
        return [
            {"name": "wall_time", "unit": "seconds", "conv": True},
            {"name": "cpu_time", "unit": "seconds", "conv": False},
            {"name": "scf_iterations", "unit": "count", "conv": False},
            {"name": "converged", "unit": "flag", "conv": False},
            {"name": "total_energy", "unit": "Ry", "conv": False},
            {"name": "electrons_wall", "unit": "seconds", "conv": False},
            {"name": "c_bands_wall", "unit": "seconds", "conv": False},
            {"name": "h_psi_wall", "unit": "seconds", "conv": False},
            {"name": "fftw_wall", "unit": "seconds", "conv": False},
        ]

    def get_extra_artifacts(self) -> list:
        # The stdout read_data writes below: it is the run's only record of the clock table, and
        # it survives `retain_files: false`.
        return ["pw.out"]

    def read_data(self) -> list:
        content = str(self.stdout)
        run_dir = getattr(self, 'run_dir', os.getcwd())
        with open(os.path.join(run_dir, "pw.out"), "w") as f_out:
            f_out.write(content)

        return read_pw(content)

    def get_binary_path(self):
        return pw_from_receipt(self.get_receipt())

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

        with open(input_file, 'r') as f_in:
            source_text = f_in.read()
        modified_in = os.path.join(run_dir, "modified_input.in")
        with open(modified_in, 'w') as f_out:
            f_out.write(prepare_input(source_text, f"{sandbox_dir}/", pseudo_dir, "CONTROL"))

        # The binary the engine's pre-flight checked: the config's 'binary', else the receipt.
        binary = self.resolve_binary()
        return build_command(binary, self.args, modified_in)
