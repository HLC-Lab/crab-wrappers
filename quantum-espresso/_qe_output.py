"""Shared parsing for Quantum ESPRESSO output: the program's total times and pw.x's metrics.

At the end of a run QE prints its first clock (labelled with the program name, `PWSCF`,
`PHONON` or `CP`) as a total line, then `JOB DONE.`. The wall part of that line is written by
`print_this_clock` in UtilXlib/clocks_handler.f90 (same in 6.x and 7.x) in one of these forms:

    (4X,F5.2,"s WALL")               under a minute       "    12.34s WALL"
    (1X,I2,"m",F5.2,"s WALL")         under an hour        "  1m23.45s WALL", "  2m 3.05s WALL"
    (4X,I2,"h",I2,"m WALL")           under a day          "     1h 2m WALL"  (no seconds)
    (1X,I2,"d",I2,"h",I2,"m WALL")    a day or more        "  1d 3h 5m WALL"  (no seconds)
    (F9.2,"s WALL")                   built with __CLOCK_SECONDS

ph.x prints the PHONON total several times while it runs; the last one is the final total. The
per-routine clock lines (`electrons    :     11.19s CPU     11.40s WALL (       1 calls)`) use the
same time formats; on a GPU build a routine's line is followed by an unlabelled `... s GPU` line,
which is not read.
"""

import math
import re

_TOTAL_LINE = r"^[ \t]*{label}[ \t]*:[ \t]*(?P<cpu>\S.*?)[ \t]+CPU[ \t]+(?P<wall>\S.*?)[ \t]+WALL[ \t]*$"
_DURATION = re.compile(
    r"^(?:(?P<d>\d+)d)?\s*(?:(?P<h>\d+)h)?\s*(?:(?P<m>\d+)m)?\s*(?:(?P<s>\d+(?:\.\d+)?)s)?$"
)
# `<routine> : <cpu> CPU <wall> WALL ( <n> calls)`. The time is matched by its characters, so
# `h_psi` does not read the `h_psi:pot` line, and the unlabelled GPU line has no `:`.
_ROUTINE_LINE = (
    r"^[ \t]*{routine}[ \t]*:[ \t]+[0-9dhms. ]+?[ \t]+CPU[ \t]+(?P<wall>[0-9dhms. ]+?)[ \t]+WALL[ \t]*\("
)
_ENERGY_LINE = re.compile(r"^![ \t]+total energy[ \t]*=[ \t]*(?P<energy>[-+]?\d+\.?\d*)[ \t]+Ry", re.MULTILINE)
_CONVERGED = re.compile(r"^[ \t]*convergence has been achieved in[ \t]+(?P<n>\d+)[ \t]+iterations", re.MULTILINE)
_NOT_CONVERGED = re.compile(r"^[ \t]*convergence NOT achieved after[ \t]+(?P<n>\d+)[ \t]+iterations", re.MULTILINE)
# pw.x metric name -> the clock routine whose wall time it is
_PW_ROUTINES = {
    "electrons_wall": "electrons",
    "c_bands_wall": "c_bands",
    "h_psi_wall": "h_psi",
    "fftw_wall": "fftw",
}


def _seconds(text):
    match = _DURATION.match(text.strip())
    if not match or not any(match.groupdict().values()):
        raise ValueError(f"cannot read the QE wall time {text.strip()!r}")
    d, h, m, s = (match.group(k) for k in ("d", "h", "m", "s"))
    return int(d or 0) * 86400 + int(h or 0) * 3600 + int(m or 0) * 60 + float(s or 0)


def _final_total(stdout, label):
    """The final `label` total as (cpu seconds, wall seconds).

    Raises:
        ValueError: if the run did not reach `JOB DONE.`, or no readable total line exists.
    """
    if "JOB DONE." not in stdout:
        raise ValueError(f"no 'JOB DONE.' in the output: the {label} run did not finish")
    totals = re.findall(_TOTAL_LINE.format(label=re.escape(label)), stdout, re.MULTILINE)
    if not totals:
        raise ValueError(f"no {label} total timing line ('{label} : ... CPU ... WALL') in the output")
    cpu, wall = totals[-1]
    return _seconds(cpu), _seconds(wall)


def read_wall_time(stdout, label):
    """The final `label` total wall time in `stdout`, in seconds, as one row.

    Raises:
        ValueError: if the run did not reach `JOB DONE.`, or no readable total line exists.
    """
    _cpu, wall = _final_total(stdout, label)
    return [{"wall_time": wall}]


def read_total_times(stdout, label):
    """The final `label` total wall and CPU time in `stdout`, in seconds, as one row.

    Raises:
        ValueError: if the run did not reach `JOB DONE.`, or no readable total line exists.
    """
    cpu, wall = _final_total(stdout, label)
    return [{"wall_time": wall, "cpu_time": cpu}]


def _routine_wall(stdout, routine):
    """The wall seconds of the first `routine` clock line, or NaN when this build prints none."""
    match = re.search(_ROUTINE_LINE.format(routine=re.escape(routine)), stdout, re.MULTILINE)
    return _seconds(match.group("wall")) if match else math.nan


def read_pw(stdout):
    """pw.x's metrics for one finished run, as one row.

    `wall_time` and `cpu_time` come from the final PWSCF total line, `electrons_wall`,
    `c_bands_wall`, `h_psi_wall` and `fftw_wall` from the first clock line of each routine,
    `total_energy` (Ry) from the last `!    total energy` line. `scf_iterations` is the sum of
    the iterations of every SCF cycle (a relax or vc-relax has several) and `converged` is 1 when
    every cycle converged, 0 when one printed `convergence NOT achieved`. A value this output does
    not hold (a routine this build does not clock, no `!` line, no SCF cycle) is NaN.

    Raises:
        ValueError: if the run did not reach `JOB DONE.`, or no readable PWSCF total line exists.
    """
    cpu, wall = _final_total(stdout, "PWSCF")
    energies = _ENERGY_LINE.findall(stdout)
    achieved = [int(n) for n in _CONVERGED.findall(stdout)]
    stopped = [int(n) for n in _NOT_CONVERGED.findall(stdout)]
    cycles = achieved + stopped
    row = {
        "wall_time": wall,
        "cpu_time": cpu,
        "scf_iterations": sum(cycles) if cycles else math.nan,
        "converged": (0 if stopped else 1) if cycles else math.nan,
        "total_energy": float(energies[-1]) if energies else math.nan,
    }
    for name, routine in _PW_ROUTINES.items():
        row[name] = _routine_wall(stdout, routine)
    return [row]
