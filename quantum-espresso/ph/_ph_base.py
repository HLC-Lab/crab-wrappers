import os
import shutil
import sys
from abc import abstractmethod
from crab.wrappers.base import base

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _qe_binary import ph_next_to, pw_from_receipt  # noqa: E402
from _qe_input import build_command, prepare_input, read_prefix  # noqa: E402
from _qe_output import read_wall_time  # noqa: E402


class ph_base(base):
    """Base class for all Quantum ESPRESSO PH (phonon) versions.

    ph.x continues a finished pw.x run: it needs the `<prefix>.save` folder that run wrote into
    its outdir. The config key `pw_outdir` names that outdir; the wrapper links the save folder
    into the run's scratch, where ph.x writes its own `_ph0/` (the pw.x run is not touched).
    Not verified on a real cluster yet: the samples are QE reference outputs.
    """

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
        return [{"name": "wall_time", "unit": "seconds", "conv": True}]

    def get_extra_artifacts(self) -> list:
        # The stdout read_data writes below: the run's only record of the clock table, and it
        # survives `retain_files: false`.
        return ["ph.out"]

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

        with open(input_file, 'r') as f_in:
            source_text = f_in.read()

        # Refuse before anything is written: ph.x cannot run without the pw.x save folder.
        save_source = self._pw_save_folder(read_prefix(source_text))

        run_dir = getattr(self, 'run_dir', os.getcwd())
        sandbox_dir = os.path.join(run_dir, "scratch")
        os.makedirs(sandbox_dir, exist_ok=True)

        shutil.copy(input_file, os.path.join(run_dir, "original_input.in"))

        # ph.x writes `_ph0/` into its outdir, the run's own scratch; the pw.x save folder is
        # linked in there, so the pw.x run stays as it was.
        link = os.path.join(sandbox_dir, os.path.basename(save_source))
        if os.path.islink(link):
            os.remove(link)
        os.symlink(save_source, link)

        # ph.x has no pseudo_dir: it reads the pseudopotentials pw.x saved in outdir.
        # ph.x uses the &INPUTPH namelist.
        modified_in = os.path.join(run_dir, "modified_input.in")
        with open(modified_in, 'w') as f_out:
            f_out.write(prepare_input(source_text, f"{sandbox_dir}/", None, "INPUTPH"))

        # The binary the engine's pre-flight checked: the config's 'binary', else the receipt.
        binary = self.resolve_binary()
        return build_command(binary, self.args, modified_in)

    def _pw_save_folder(self, prefix):
        """`<pw_outdir>/<prefix>.save` of the finished pw.x run, as an absolute path.

        Raises:
            FileNotFoundError: the config has no `pw_outdir`, or its folder lacks the save folder.
        """
        save_name = f"{prefix}.save"
        pw_outdir = getattr(self, 'pw_outdir', None)
        if not pw_outdir:
            raise FileNotFoundError(
                f"ph.x needs the {save_name} folder of a finished pw.x run, and the config has no "
                f"'pw_outdir'. Run pw.x first and set 'pw_outdir' to its outdir (the folder that "
                f"holds {save_name})."
            )
        outdir = os.path.abspath(os.path.expanduser(str(pw_outdir)))
        save = os.path.join(outdir, save_name)
        if not os.path.isdir(save):
            raise FileNotFoundError(
                f"ph.x needs the {save_name} folder of a finished pw.x run, but 'pw_outdir' "
                f"({pw_outdir}) has no {save_name}. Set 'pw_outdir' to the outdir of that pw.x run "
                f"(and check the input's prefix, {prefix!r})."
            )
        return save
