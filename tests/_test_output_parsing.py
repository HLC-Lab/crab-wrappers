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


# --- dnn-proxies and netgauge

GPT3 = "GPT-3 DP-MP-PP runtime for each iteration = 1.5 s\n"


def test_dnn_proxy_finds_the_runtime_anywhere():
    app = _load("others/dnn-proxies-gpt3.py", "\n" + GPT3 + "a later message with 3 words\n\n\n")
    assert app.read_data() == [{"avg-iteration-runtime": 1.5}]


def test_dnn_proxy_refuses_several_runtimes():
    with pytest.raises(ValueError, match="expected 1"):
        _load("others/dnn-proxies-gpt3.py", GPT3 * 2).read_data()


def test_netgauge_reads_every_round_without_header_or_buckets():
    lines = _sample("others/samples/netgauge-synthetic").splitlines(True)
    rounds = "".join(line for line in lines if "round" in line)
    assert len(_load("others/netgauge.py", rounds).read_data()) == 3
    assert _load("others/netgauge.py", rounds).read_data() == _load("others/netgauge.py", "".join(lines)).read_data()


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
