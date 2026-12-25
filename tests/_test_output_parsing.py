"""Parsers find values by label, and refuse output that is damaged or reports an error.

The sample cases cover one whole output per wrapper; these tests cover what may surround or damage
it: library messages after the result, blank lines, a failed device, data corruption.

The file name starts with `_` so `crab wrappers list` does not take it for a wrapper.
Run with: python -m pytest tests
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(relative: str, stdout: str = "", args: str = ""):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = module.app(0, True, args)
    app.stdout = stdout
    return app


def _sample(case: str) -> str:
    return (ROOT / case / "stdout.txt").read_text()


# --- graph500

G500 = "graph500/g500_wrapper.py"


def test_g500_ignores_messages_around_the_results():
    text = _sample("graph500/samples/g500-synthetic")
    noisy = "MPI warning: no fork\n\n" + text.replace("NBFS:", "[node01] a message\nNBFS:") + "\nbye\n"
    assert _load(G500, noisy).read_data() == _load(G500, text).read_data()


def test_g500_does_not_take_sssp_lines_for_bfs_ones():
    text = _sample("graph500/samples/g500-synthetic") + "sssp min_time:                  9.9\n"
    assert _load(G500, text).read_data()[0]["min_time"] == 0.0101


@pytest.mark.parametrize("label", ["graph_generation", "construction_time", "bfs  median_time", "bfs  max_validate"])
def test_g500_names_a_missing_label(label):
    lines = _sample("graph500/samples/g500-synthetic").splitlines(True)
    text = "".join(line for line in lines if not line.startswith(label + ":"))
    with pytest.raises(ValueError, match="missing: " + " ".join(label.split())):
        _load(G500, text).read_data()


def test_g500_refuses_results_next_to_the_invalid_run_message():
    text = _sample("graph500/samples/g500-synthetic") + "No results printed for invalid run.\n"
    with pytest.raises(ValueError, match="validation failed"):
        _load(G500, text).read_data()


def test_g500_refuses_a_repeated_label():
    text = _sample("graph500/samples/g500-synthetic") + "bfs min_time: 999\n"
    with pytest.raises(ValueError, match="bfs min_time.*more than once"):
        _load(G500, text).read_data()


@pytest.mark.parametrize("value", ["nan", "-nan", "inf", "-0.5", "oops"])
def test_g500_refuses_a_value_that_is_no_time(value):
    text = _sample("graph500/samples/g500-synthetic").replace("0.0108", value)
    with pytest.raises(ValueError, match="bfs median_time"):
        _load(G500, text).read_data()


def test_g500_names_skipped_validation():
    # SKIP_VALIDATION makes graph500 report every validation time as -1.
    lines = _sample("graph500/samples/g500-synthetic").splitlines()
    text = "\n".join(l.split(":")[0] + ": -1" if "_validate:" in l else l for l in lines)
    with pytest.raises(ValueError, match="SKIP_VALIDATION"):
        _load(G500, text).read_data()


# --- nccl-tests

NCCL = ["others/nccl-allreduce.py", "others/nccl-alltoall.py", "others/nccl-sendrecv.py"]
ROW = "1048576 262144 float sum -1 45.67 22.96 22.96 {} 44.89 23.36 23.36 {}\n"


@pytest.mark.parametrize("wrapper", NCCL)
@pytest.mark.parametrize("ok", ["0", "0e+00", "N/A"])
def test_nccl_rows_carry_their_size(wrapper, ok):
    app = _load(wrapper, "node01:1:1 [0] NCCL INFO x\n" + ROW.format(ok, ok))
    assert app.keys == ["size"]
    rows = app.read_data()
    assert [row["size"] for row in rows] == [1048576]
    assert isinstance(rows[0]["size"], int)
    assert rows[0]["time-ip"] == 44.89


@pytest.mark.parametrize("wrong", [("3", "0"), ("0", "3"), ("1e+06", "N/A")])
def test_nccl_refuses_wrong_elements(wrong):
    with pytest.raises(ValueError, match="wrong elements"):
        _load(NCCL[0], ROW.format(*wrong)).read_data()


@pytest.mark.parametrize("row", ["1048576 262144 float", ROW.format("0", "")[:-1], ROW.format("0", "x")])
def test_nccl_refuses_a_malformed_row_after_a_good_one(row):
    with pytest.raises(ValueError, match="malformed"):
        _load(NCCL[0], ROW.format("0", "0") + row).read_data()


PLAIN = "#  size  count  type  redop  root  time  algbw  busbw  #wrong  time  algbw  busbw  #wrong"
PER_ITERATION = PLAIN.replace("#wrong", "#wrong  i_min  i_max  i_p99  i_cv%")
# `-I 1` adds the fastest, slowest and p99 iteration and their variation (%) after each group.
PER_ITERATION_ROW = "1048576 262144 float sum -1 45.67 22.96 22.96 {} 43 47 46.5 {} 44.89 23.36 23.36 {} 42 47 46.5 1.5"


@pytest.mark.parametrize("ok", ["0", "N/A"])
@pytest.mark.parametrize("cv", ["0.00", "1.00"])
def test_nccl_reads_the_per_iteration_layout(ok, cv):
    text = f"{PER_ITERATION}\n{PER_ITERATION_ROW.format(ok, cv, ok)}\n"
    assert _load(NCCL[0], text).read_data() == _load(NCCL[0], ROW.format("0", "0")).read_data()


@pytest.mark.parametrize("wrong", [("3", "0"), ("0", "3")])
def test_nccl_refuses_wrong_elements_in_the_per_iteration_layout(wrong):
    text = f"{PER_ITERATION}\n{PER_ITERATION_ROW.format(wrong[0], 0, wrong[1])}\n"
    with pytest.raises(ValueError, match="wrong elements"):
        _load(NCCL[0], text).read_data()


def test_nccl_reads_rows_with_a_timestamp():
    text = f"{PLAIN}  timestamp\n" + ROW.format("0", "0").strip() + "  2026-12-25 10:00:00\n"
    assert _load(NCCL[0], text).read_data() == _load(NCCL[0], ROW.format("0", "0")).read_data()


@pytest.mark.parametrize(
    "text",
    [
        PER_ITERATION_ROW.format(0, 0, 0),
        f"{PLAIN}\n{PER_ITERATION_ROW.format(0, 0, 0)}",
        f"{PER_ITERATION}\n{ROW.format(0, 0)}",
        f"{PLAIN}\n{ROW.format(0, 0).strip()} 7",
    ],
    ids=["no-header", "header-without-the-columns", "row-without-the-columns", "extra-column"],
)
def test_nccl_refuses_a_row_that_does_not_fit_its_header(text):
    with pytest.raises(ValueError, match="malformed"):
        _load(NCCL[0], text).read_data()


def test_nccl_refuses_a_header_it_does_not_know():
    text = f"{PLAIN.replace('busbw', 'speed')}\n{ROW.format(0, 0)}"
    with pytest.raises(ValueError, match="header"):
        _load(NCCL[0], text).read_data()


@pytest.mark.parametrize("value", ["nan", "inf"])
def test_nccl_refuses_a_value_that_is_not_finite(value):
    with pytest.raises(ValueError, match="malformed"):
        _load(NCCL[0], ROW.format("0", "0").replace("23.36", value, 1)).read_data()


# --- dnn-proxies and netgauge

GPT3 = "GPT-3 DP-MP-PP runtime for each iteration = 1.5 s\n"


def test_dnn_proxy_finds_the_runtime_anywhere():
    app = _load("others/dnn-proxies-gpt3.py", "\n" + GPT3 + "a later message with 3 words\n\n\n")
    assert app.read_data() == [{"avg-iteration-runtime": 1.5}]


def test_dnn_proxy_refuses_several_runtimes():
    with pytest.raises(ValueError, match="expected 1"):
        _load("others/dnn-proxies-gpt3.py", GPT3 * 2).read_data()


@pytest.mark.parametrize("value", ["nan", "inf"])
def test_dnn_proxy_refuses_a_value_that_is_not_finite(value):
    with pytest.raises(ValueError, match="finite"):
        _load("others/dnn-proxies-gpt3.py", GPT3.replace("1.5", value)).read_data()


NETGAUGE = "others/netgauge.py"


def _netgauge(size, times, summary=True, ranks=4):
    """What ptrn_ebb.cpp prints for one message size."""
    lines = [f"size: {size}, round {i}: num: {ranks} average: {t} us (1.0 MiB/s)" for i, t in enumerate(times)]
    if summary:
        lines.append(f"size: {size} 1.0 (1.0 MiB/s): {ranks * len(times)}")
        lines.append(f"size: {size} num: {ranks * len(times)} average: 1.0 (1.0 MiB/s)")
    return "\n".join(lines) + "\n"


def test_netgauge_rows_carry_their_size():
    app = _load(NETGAUGE, _netgauge(1, [1.2, 1.3]) + _netgauge(1048576, [95.5]))
    assert app.keys == ["size"]
    assert [(row["size"], row["Avg-Duration"]) for row in app.read_data()] == [(1, 1.2), (1, 1.3), (1048576, 95.5)]


@pytest.mark.parametrize("args", ["-s 1-8 -m mpi -x ebb -b 0 -r 2", "-x ebb --buckets=0 --rounds=2 -m mpi"])
def test_netgauge_needs_no_summary_when_buckets_are_off(args):
    text = _netgauge(1, [1.2, 1.3], summary=False) + _netgauge(8, [2.0, 2.1], summary=False)
    assert [row["size"] for row in _load(NETGAUGE, text, args).read_data()] == [1, 1, 8, 8]


@pytest.mark.parametrize(
    "args, rounds",
    [
        ("-m mpi -x ebb -b 0 -r 2", 1),
        ("-m mpi -x ebb -b0 -r2", 3),
        ("-m mpi -x ebb --buckets 0 --rounds 2", 1),
        ("-m mpi -x ebb -b 0", 99),
    ],
    ids=["short", "too-many", "long", "default-is-100"],
)
def test_netgauge_without_a_summary_needs_every_round(args, rounds):
    with pytest.raises(ValueError, match="round"):
        _load(NETGAUGE, _netgauge(1, [1.2] * rounds, summary=False), args).read_data()


def test_netgauge_without_a_summary_checks_the_rounds_of_every_size():
    text = _netgauge(1, [1.2], summary=False) + _netgauge(8, [2.0, 2.1], summary=False)
    with pytest.raises(ValueError, match="1 of 2 rounds of size 1"):
        _load(NETGAUGE, text, "-x ebb -b 0 -r 2").read_data()


def test_netgauge_runs_100_rounds_by_default():
    text = _netgauge(1, [1.2] * 100, summary=False)
    assert len(_load(NETGAUGE, text, "-m mpi -x ebb -b 0").read_data()) == 100


@pytest.mark.parametrize("sizes", [[1, 1], [1, 8, 1, 8]], ids=["one-size", "sweep"])
@pytest.mark.parametrize("summary", [True, False], ids=["summary", "no-summary"])
def test_netgauge_refuses_a_repeated_block(sizes, summary):
    text = "".join(_netgauge(size, [1.2], summary) for size in sizes)
    with pytest.raises(ValueError, match="round"):
        _load(NETGAUGE, text, "-x ebb -r 1" + ("" if summary else " -b 0")).read_data()


@pytest.mark.parametrize(
    "text",
    [
        _netgauge(1, [1.2, 1.3], summary=False),
        _netgauge(1, [1.2], summary=False) + _netgauge(8, [2.0]),
        _netgauge(1, [1.2, 1.3, 1.4]).replace("size: 1, round 1: num: 4 average: 1.3 us (1.0 MiB/s)\n", ""),
        _netgauge(1, [1.2, 1.3]).replace("num: 8", "num: 12"),
        _netgauge(1, [1.2], summary=False) * 2,
    ],
    ids=["cut-off", "size-cut-off", "lost-round", "fewer-rounds-than-the-summary", "printed-twice"],
)
def test_netgauge_refuses_missing_or_repeated_rounds(text):
    with pytest.raises(ValueError, match="round"):
        _load(NETGAUGE, text).read_data()


@pytest.mark.parametrize("value", ["nan", "inf"])
def test_netgauge_refuses_a_value_that_is_not_finite(value):
    with pytest.raises(ValueError, match="finite"):
        _load(NETGAUGE, _netgauge(1, [1.2, value])).read_data()


# --- AMG, Ember and gpubench comm

NOISY = [
    ("others/amg.py", "amg-synthetic"),
    ("others/ember-halo3d.py", "ember-halo3d-synthetic"),
    ("others/ember-pingpong.py", "ember-pingpong-synthetic"),
    ("others/gpubench-comm-nccl.py", "gpubench-comm-nccl-synthetic"),
    ("others/gpubench-comm-cudaaware.py", "gpubench-comm-cudaaware-synthetic"),
]


@pytest.mark.parametrize("wrapper, case", NOISY)
def test_messages_around_the_results_change_nothing(wrapper, case):
    text = _sample(f"others/samples/{case}")
    noise = "[1700000000.1] [node01:1] UCX  WARN  no active messages\n# a comment\nsrun: warning: 2 to 1\n"
    assert _load(wrapper, noise + text + noise).read_data() == _load(wrapper, text).read_data()


def test_amg_names_the_phase_without_a_time():
    text = _sample("others/samples/amg-synthetic").replace("wall clock time = 1.382210", "")
    with pytest.raises(ValueError, match="no wall clock time for: BoomerAMG Setup "):
        _load("others/amg.py", text).read_data()


def test_ember_refuses_a_cut_result_line():
    with pytest.raises(ValueError, match="2 fields, expected 3"):
        _load("others/ember-halo3d.py", "# Time\n 0.41 19200.0\n").read_data()


def test_gpubench_comm_refuses_a_cut_result_line():
    with pytest.raises(ValueError, match="malformed"):
        _load("others/gpubench-comm-nccl.py", "# 0.1 0.2\n# 0.1\n").read_data()


# --- ib_send_lat

IB = "others/ib_send_lat.py"


def _ib_file(times, blank=False):
    gap = "\n\n" if blank else "\n"
    samples = gap.join(f"{i}, {t}" for i, t in enumerate(times, 1))
    return f"warming up\n#, usec\n{samples}{gap}-----\n #bytes #iterations\n 2 1000 1.0\n-----\n"


@pytest.fixture
def ib(tmp_path, monkeypatch):
    monkeypatch.setenv("CRAB_IB_DEVICES", "mlx5_0#mlx5_1")

    def make(*files):
        for i, text in enumerate(files):
            (tmp_path / f"ib_send_lat{i}").write_text(text)
        app = _load(IB, args="-s 2")
        app.run_dir = str(tmp_path)
        return app

    return make


def test_ib_send_lat_takes_the_slowest_device_after_the_warmup(ib):
    app = ib(_ib_file([9.0] * 10 + [1.0, 2.0]), _ib_file([9.0] * 10 + [1.5, 1.0]))
    assert app.read_data() == [{"time": 1.5}, {"time": 2.0}]


def test_ib_send_lat_does_not_count_blank_lines(ib):
    times = [9.0] * 10 + [1.0, 2.0]
    app = ib(_ib_file(times, blank=True), _ib_file(times))
    assert app.read_data() == [{"time": 1.0}, {"time": 2.0}]


def test_ib_send_lat_refuses_different_sample_counts(ib):
    with pytest.raises(ValueError, match="mlx5_0: 3, mlx5_1: 2"):
        ib(_ib_file([1.0] * 13), _ib_file([1.0] * 12)).read_data()


@pytest.mark.parametrize("text", ["Unable to init the IB device\n", _ib_file([1.0] * 10)])
def test_ib_send_lat_refuses_a_file_without_samples(ib, text):
    with pytest.raises(ValueError, match="did not finish"):
        ib(text, text).read_data()


def test_ib_send_lat_refuses_a_malformed_sample(ib):
    text = "#, usec\n1, 1.0\n2 oops\n"
    with pytest.raises(ValueError, match="malformed"):
        ib(text, text).read_data()


@pytest.mark.parametrize("ids", [(11, 13), (12, 13), (1, 2), (12, 11)])
def test_ib_send_lat_refuses_samples_out_of_sequence(ib, ids):
    # perftest numbers the samples 1, 2, 3...: with a lost line the devices would not line up.
    good = _ib_file([1.0] * 12)
    bad = good.replace("11, 1.0\n12, 1.0\n", f"{ids[0]}, 1.0\n{ids[1]}, 1.0\n")
    with pytest.raises(ValueError, match="ib_send_lat1: sample"):
        ib(good, bad).read_data()


def test_ib_send_lat_refuses_a_value_that_is_not_finite(ib):
    with pytest.raises(ValueError, match="finite"):
        ib(_ib_file([1.0] * 12), _ib_file([1.0] * 11 + ["nan"])).read_data()


@pytest.mark.parametrize("failing", [None, "mlx5_0", "mlx5_1"])
def test_ib_send_lat_command_fails_when_any_device_fails(ib, tmp_path, failing):
    fake = tmp_path / "fake_lat"
    fake.write_text(f"#!/bin/bash\necho \"$*\"\ncase \"$*\" in *--ib-dev={failing}*) exit 7;; esac\n")
    fake.chmod(0o755)
    app = ib()
    app.binary = str(fake)
    done = subprocess.run(["bash", "-c", app.run_app()], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == (7 if failing else 0), done.stderr
    assert "--ib-dev=mlx5_0" in (tmp_path / "ib_send_lat0").read_text()
    assert "--ib-dev=mlx5_1" in (tmp_path / "ib_send_lat1").read_text()
