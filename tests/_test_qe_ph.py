"""The ph.x wrapper: the pw.x save folder it needs, and what it keeps besides the metric.

ph.x reads `<prefix>.save` from the outdir of an earlier pw.x run. The wrapper takes that run's
outdir from the config key `pw_outdir` and links the save folder into the run's own scratch, so
ph.x writes `_ph0/` there and never into the pw.x run. Without the key, or without the folder,
the wrapper refuses before ph.x starts.

The three QE bases (pw, cp, ph) also declare the launcher they need: mpirun.

The file name starts with `_` like the other tests here; pytest.ini collects `_test_*.py`.
Run with: python -m pytest tests
"""

import importlib.util
from pathlib import Path

import pytest

QE_DIR = Path(__file__).resolve().parents[1] / "quantum-espresso"
SAMPLES = QE_DIR / "samples"


def _load(kind: str, version: str = "v7"):
    spec = importlib.util.spec_from_file_location(f"qe_{kind}_{version}_ph_tests", QE_DIR / kind / f"{version}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app(0, False, "")


def _pw_outdir(tmp_path: Path, prefix: str = "pwscf") -> Path:
    """An outdir the way a finished pw.x run leaves it: `<prefix>.save` with a file inside."""
    outdir = tmp_path / "pw-run" / "scratch"
    save = outdir / f"{prefix}.save"
    save.mkdir(parents=True)
    (save / "data-file-schema.xml").write_text("<qes/>")
    return outdir


def _app(tmp_path: Path, text: str = "phonons\n&INPUTPH\n  tr2_ph = 1.0d-14\n/\n0.0 0.0 0.0\n", **config):
    input_file = tmp_path / "ph.in"
    input_file.write_text(text)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    app = _load("ph")
    app.binary = "/opt/qe/ph.x"
    app.input_file = str(input_file)
    app.run_dir = str(run_dir)
    for key, value in config.items():
        setattr(app, key, value)
    return app, run_dir


@pytest.mark.parametrize("kind, version", [("pw", "v6"), ("pw", "v7"), ("cp", "v7"), ("ph", "v6"), ("ph", "v7")])
def test_the_qe_bases_ask_for_mpirun(kind, version):
    assert _load(kind, version).launcher_hint == "mpirun"


def test_ph_links_the_pw_save_folder_into_its_scratch(tmp_path):
    outdir = _pw_outdir(tmp_path)
    app, run_dir = _app(tmp_path, pw_outdir=str(outdir))

    command = app.run_app()

    assert command == f"/opt/qe/ph.x < {run_dir}/modified_input.in"
    link = run_dir / "scratch" / "pwscf.save"
    assert link.is_symlink()
    assert link.resolve() == (outdir / "pwscf.save").resolve()
    assert (link / "data-file-schema.xml").read_text() == "<qes/>"
    assert f"outdir = '{run_dir}/scratch/'" in (run_dir / "modified_input.in").read_text()


def test_ph_reads_the_prefix_from_its_input(tmp_path):
    outdir = _pw_outdir(tmp_path, prefix="alas")
    text = "phonons\n&INPUTPH\n  prefix = 'alas',  ! the pw.x prefix\n  tr2_ph = 1.0d-14\n/\n0.0 0.0 0.0\n"
    app, run_dir = _app(tmp_path, text, pw_outdir=str(outdir))

    app.run_app()

    assert (run_dir / "scratch" / "alas.save").is_symlink()
    assert not (run_dir / "scratch" / "pwscf.save").exists()


def test_ph_links_again_when_the_run_folder_is_reused(tmp_path):
    outdir = _pw_outdir(tmp_path)
    app, run_dir = _app(tmp_path, pw_outdir=str(outdir))
    app.run_app()
    app.run_app()
    assert (run_dir / "scratch" / "pwscf.save").resolve() == (outdir / "pwscf.save").resolve()


def test_ph_without_pw_outdir_is_a_loud_error(tmp_path):
    app, run_dir = _app(tmp_path)
    with pytest.raises(FileNotFoundError) as excinfo:
        app.run_app()
    message = str(excinfo.value)
    assert "pw_outdir" in message
    assert "pw.x" in message
    assert ".save" in message
    assert not (run_dir / "modified_input.in").exists()


def test_ph_with_a_pw_outdir_that_lacks_the_save_folder_is_a_loud_error(tmp_path):
    outdir = tmp_path / "empty-outdir"
    outdir.mkdir()
    app, _ = _app(tmp_path, pw_outdir=str(outdir))
    with pytest.raises(FileNotFoundError) as excinfo:
        app.run_app()
    message = str(excinfo.value)
    assert "pw_outdir" in message
    assert "pwscf.save" in message
    assert str(outdir) in message


def test_ph_names_the_prefix_it_looked_for_in_the_error(tmp_path):
    outdir = _pw_outdir(tmp_path)  # holds pwscf.save only
    text = "phonons\n&INPUTPH\n  prefix = 'alas'\n/\n0.0 0.0 0.0\n"
    app, _ = _app(tmp_path, text, pw_outdir=str(outdir))
    with pytest.raises(FileNotFoundError, match=r"alas\.save"):
        app.run_app()


def test_ph_out_is_written_and_listed_as_artifact(tmp_path):
    app = _load("ph")
    app.run_dir = str(tmp_path)
    app.stdout = (SAMPLES / "ph-v7-reference" / "stdout.txt").read_text()
    assert app.read_data()
    assert app.get_extra_artifacts() == ["ph.out"]
    for name in app.get_extra_artifacts():
        assert (tmp_path / name).read_text() == app.stdout
