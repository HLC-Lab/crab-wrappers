"""The metrics of the pw.x wrappers (quantum-espresso/_qe_output.py `read_pw`) and cp.x's cpu_time.

The pure parser is tested on small synthetic outputs built here; the real samples are covered by
the strict sample test and by the pinned values for the real Leonardo run below.

The file name starts with `_` like the other tests here; pytest.ini collects `_test_*.py`.
Run with: python -m pytest tests
"""

import importlib.util
import math
import sys
from pathlib import Path

import pytest

QE_DIR = Path(__file__).resolve().parents[1] / "quantum-espresso"
SAMPLES = QE_DIR / "samples"
sys.path.insert(0, str(QE_DIR))
from _qe_output import read_pw, read_total_times  # noqa: E402

PW_METRICS = [
    "wall_time",
    "cpu_time",
    "scf_iterations",
    "converged",
    "total_energy",
    "electrons_wall",
    "c_bands_wall",
    "h_psi_wall",
    "fftw_wall",
]

HEADER = "     Program PWSCF v.7.4.1 starts on  1Dec2026 at 17:50:26 \n\n"
SCF = (
    "     iteration #  1     ecut=    40.00 Ry     beta=0.70\n"
    "     total energy              =   -1014.50000000 Ry\n"
    "\n"
    "!    total energy              =   -1014.57151647 Ry\n"
    "     estimated scf accuracy    <          1.6E-10 Ry\n"
    "\n"
    "     convergence has been achieved in  16 iterations\n"
)


def _clock(routines=None, total="    11.94s CPU     12.76s WALL"):
    """A clock section: `routines` maps a routine name to the `CPU ... WALL` text of its line."""
    routines = {
        "init_run": "     0.68s CPU      1.19s WALL",
        "electrons": "    11.19s CPU     11.40s WALL",
        "c_bands": "     9.22s CPU      9.35s WALL",
        "h_psi": "     5.92s CPU      6.16s WALL",
        "h_psi:pot": "     5.00s CPU      5.00s WALL",
        "fft": "     0.07s CPU      0.14s WALL",
        "fftw": "     5.34s CPU      5.73s WALL",
        "fft_scatter": "     0.01s CPU      0.04s WALL",
        **(routines or {}),
    }
    lines = ["\n"]
    for name, text in routines.items():
        if text is not None:
            lines.append(f"     {name:<13}:{text} (     195 calls)\n")
    lines.append(f"\n     PWSCF        :{total}\n\n")
    lines.append("   This run was terminated on:  17:50:38   1Dec2026\n\n   JOB DONE.\n")
    return "".join(lines)


def _output(scf=SCF, **clock):
    return HEADER + scf + _clock(**clock)


def _row(text):
    rows = read_pw(text)
    assert len(rows) == 1
    return rows[0]


# --- the real runs ------------------------------------------------------------------------------


def test_real_gpu_run_values_are_pinned():
    row = _row((SAMPLES / "pw-v7-leonardo-gpu" / "stdout.txt").read_text())
    assert row == {
        "wall_time": 16.7,
        "cpu_time": 15.8,
        "scf_iterations": 13,
        "converged": 1,
        "total_energy": -1014.59541655,
        "electrons_wall": 15.0,
        "c_bands_wall": 11.82,
        "h_psi_wall": 6.46,
        "fftw_wall": 5.19,
    }


def test_not_converged_sample_is_complete_and_recorded_as_not_converged():
    row = _row((SAMPLES / "pw-v7-not-converged" / "stdout.txt").read_text())
    assert row["converged"] == 0 and row["scf_iterations"] == 6
    assert row["wall_time"] == 0.29


def test_reference_run_has_every_metric():
    row = _row((SAMPLES / "pw-v7-reference" / "stdout.txt").read_text())
    assert list(row) == PW_METRICS
    assert row["wall_time"] == 0.29 and row["cpu_time"] == 0.25
    assert row["scf_iterations"] == 6 and row["converged"] == 1
    assert row["total_energy"] == -15.84452726
    assert row["electrons_wall"] == 0.12 and row["c_bands_wall"] == 0.09
    assert row["h_psi_wall"] == 0.07 and row["fftw_wall"] == 0.06


# --- each field ---------------------------------------------------------------------------------


def test_synthetic_output_gives_every_field():
    assert _row(_output()) == {
        "wall_time": 12.76,
        "cpu_time": 11.94,
        "scf_iterations": 16,
        "converged": 1,
        "total_energy": -1014.57151647,
        "electrons_wall": 11.4,
        "c_bands_wall": 9.35,
        "h_psi_wall": 6.16,
        "fftw_wall": 5.73,
    }


def test_row_has_exactly_the_declared_metrics_in_order():
    assert list(_row(_output())) == PW_METRICS


def test_total_energy_is_the_last_bang_line():
    scf = SCF + "\n!    total energy              =   -1014.60000000 Ry\n"
    assert _row(_output(scf=scf))["total_energy"] == -1014.6


def test_energy_is_read_when_positive_or_unpadded():
    scf = "!    total energy              =       12.5 Ry\n     convergence has been achieved in   3 iterations\n"
    assert _row(_output(scf=scf))["total_energy"] == 12.5


def test_h_psi_does_not_read_the_h_psi_pot_line():
    row = _row(_output(routines={"h_psi": None}))
    # h_psi:pot is a different routine: with the h_psi line gone, the value is missing, not 5.0.
    assert math.isnan(row["h_psi_wall"])


def test_fftw_does_not_read_the_fft_or_fft_scatter_lines():
    row = _row(_output(routines={"fftw": None}))
    assert math.isnan(row["fftw_wall"])


def test_first_occurrence_of_a_routine_wins():
    text = _output().replace(
        "\n     PWSCF ",
        "\n     electrons    :     99.00s CPU     99.00s WALL (       1 calls)\n\n     PWSCF ",
    )
    assert _row(text)["electrons_wall"] == 11.4


def test_gpu_column_lines_are_not_routine_lines():
    gpu = "                                        6.16s GPU  (     195 calls)\n"
    text = _output().replace("(     195 calls)\n     h_psi:pot", "(     195 calls)\n" + gpu + "     h_psi:pot")
    assert _row(text)["h_psi_wall"] == 6.16


# --- time formats -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "clock_text, seconds",
    [
        ("    11.94s CPU     12.76s WALL", (11.94, 12.76)),
        ("  1m23.45s CPU   1m25.50s WALL", (83.45, 85.5)),
        ("  2m 3.05s CPU   2m 4.00s WALL", (123.05, 124.0)),
        ("     1h 2m CPU       1h 3m WALL", (3720.0, 3780.0)),
        ("  1d 3h 5m CPU    1d 3h 6m WALL", (97500.0, 97560.0)),
        ("   100000.25s CPU   100001.50s WALL", (100000.25, 100001.5)),
    ],
)
def test_total_line_formats_set_cpu_time_and_wall_time(clock_text, seconds):
    row = _row(_output(total=clock_text))
    assert (row["cpu_time"], row["wall_time"]) == seconds


@pytest.mark.parametrize(
    "wall_text, seconds",
    [
        ("     0.00s", 0.0),
        ("  1m23.45s", 83.45),
        ("  2m 3.05s", 123.05),
        ("     1h 2m", 3720.0),
        ("  1d 3h 5m", 97500.0),
    ],
)
def test_routine_line_formats(wall_text, seconds):
    routine = {name: f"     1.00s CPU {wall_text} WALL" for name in ("electrons", "c_bands", "h_psi", "fftw")}
    row = _row(_output(routines=routine))
    for name in ("electrons_wall", "c_bands_wall", "h_psi_wall", "fftw_wall"):
        assert row[name] == seconds


# --- a missing routine line ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "routine, metric",
    [
        ("electrons", "electrons_wall"),
        ("c_bands", "c_bands_wall"),
        ("h_psi", "h_psi_wall"),
        ("fftw", "fftw_wall"),
    ],
)
def test_a_missing_routine_line_is_nan_and_the_rest_is_read(routine, metric):
    row = _row(_output(routines={routine: None}))
    assert math.isnan(row[metric])
    assert row["wall_time"] == 12.76 and row["scf_iterations"] == 16
    assert list(row) == PW_METRICS


def test_a_missing_energy_line_is_nan():
    scf = "     convergence has been achieved in  16 iterations\n"
    assert math.isnan(_row(_output(scf=scf))["total_energy"])


def test_no_scf_convergence_line_gives_nan_counts():
    row = _row(_output(scf="!    total energy              =   -1.5 Ry\n"))
    assert math.isnan(row["scf_iterations"]) and math.isnan(row["converged"])
    assert row["total_energy"] == -1.5


# --- convergence --------------------------------------------------------------------------------


def test_not_converged_run_is_recorded_not_raised():
    scf = (
        "     total energy              =   -1014.50000000 Ry\n"
        "     estimated scf accuracy    <          3.2E-02 Ry\n"
        "\n"
        "     convergence NOT achieved after 100 iterations: stopping\n"
    )
    row = _row(_output(scf=scf))
    assert row["converged"] == 0 and row["scf_iterations"] == 100
    assert math.isnan(row["total_energy"])
    assert row["wall_time"] == 12.76


def test_scf_iterations_sum_over_the_cycles_of_a_relax():
    scf = (
        SCF
        + "\n     convergence has been achieved in   5 iterations\n"
        + "\n     convergence has been achieved in   2 iterations\n"
    )
    row = _row(_output(scf=scf))
    assert row["scf_iterations"] == 23 and row["converged"] == 1


def test_one_unconverged_cycle_makes_the_run_unconverged():
    scf = SCF + "\n     convergence NOT achieved after  40 iterations: stopping\n"
    row = _row(_output(scf=scf))
    assert row["converged"] == 0 and row["scf_iterations"] == 56


def test_the_convergence_threshold_lines_are_not_counted():
    scf = "     convergence threshold     =      1.0E-08\n     scf convergence threshold =      1.0E-08\n" + SCF
    assert _row(_output(scf=scf))["scf_iterations"] == 16


# --- a crashed run still raises -----------------------------------------------------------------


def test_missing_job_done_raises():
    with pytest.raises(ValueError, match="JOB DONE"):
        read_pw(_output().replace("JOB DONE.", ""))


def test_missing_pwscf_total_raises():
    text = _output().replace("PWSCF        :", "XXXXX        :")
    with pytest.raises(ValueError, match="PWSCF"):
        read_pw(text)


def test_truncated_real_samples_raise():
    for case in ("pw-v6-truncated", "pw-v7-truncated"):
        with pytest.raises(ValueError):
            read_pw((SAMPLES / case / "stdout.txt").read_text())


# --- the wrappers -------------------------------------------------------------------------------


def _load(folder: str, version: str):
    spec = importlib.util.spec_from_file_location(f"qe_{folder}_{version}_m", QE_DIR / folder / f"{version}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app(0, False, "")


@pytest.mark.parametrize("version", ["v6", "v7"])
def test_pw_metadata_matches_the_row_and_only_wall_time_converges(version):
    app = _load("pw", version)
    assert [m["name"] for m in app.metadata] == PW_METRICS
    assert [m["name"] for m in app.metadata if m["conv"] is True] == ["wall_time"]
    assert all(m["conv"] is False for m in app.metadata if m["name"] != "wall_time")
    assert {m["name"]: m["unit"] for m in app.metadata} == {
        "wall_time": "seconds",
        "cpu_time": "seconds",
        "scf_iterations": "count",
        "converged": "flag",
        "total_energy": "Ry",
        "electrons_wall": "seconds",
        "c_bands_wall": "seconds",
        "h_psi_wall": "seconds",
        "fftw_wall": "seconds",
    }


@pytest.mark.parametrize("version", ["v6", "v7"])
def test_pw_read_data_returns_one_row_of_the_declared_metrics(version, tmp_path):
    app = _load("pw", version)
    app.run_dir = str(tmp_path)
    app.stdout = (SAMPLES / "pw-v7-leonardo-gpu" / "stdout.txt").read_text()
    rows = app.read_data()
    assert [list(r) for r in rows] == [[m["name"] for m in app.metadata]]


@pytest.mark.parametrize("folder, version", [("pw", "v6"), ("pw", "v7"), ("cp", "v7"), ("ph", "v6"), ("ph", "v7")])
def test_only_wall_time_converges_and_conv_is_a_bool(folder, version):
    app = _load(folder, version)
    wall = [m for m in app.metadata if m["name"] == "wall_time"]
    assert len(wall) == 1 and wall[0]["conv"] is True
    assert all(isinstance(m["conv"], bool) for m in app.metadata)


# --- cp.x ---------------------------------------------------------------------------------------


def test_cp_total_line_gives_cpu_and_wall_time():
    text = (SAMPLES / "cp-v7-leonardo-gpu-si8" / "stdout.txt").read_text()
    assert read_total_times(text, "CP") == [{"wall_time": 1.72, "cpu_time": 1.2}]


def test_cp_read_data_has_cpu_time_and_declares_it_as_not_converging(tmp_path):
    app = _load("cp", "v7")
    app.run_dir = str(tmp_path)
    app.stdout = (SAMPLES / "cp-v7-leonardo-gpu-si128" / "stdout.txt").read_text()
    row = app.read_data()[0]
    assert list(row) == ["wall_time", "cpu_time"]
    assert [(m["name"], m["conv"]) for m in app.metadata] == [("wall_time", True), ("cpu_time", False)]


def test_cp_truncated_sample_still_raises():
    with pytest.raises(ValueError):
        read_total_times((SAMPLES / "cp-v7-truncated" / "stdout.txt").read_text(), "CP")
