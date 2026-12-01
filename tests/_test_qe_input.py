"""The input handling the pw.x, cp.x and ph.x wrappers share (quantum-espresso/_qe_input.py).

The pure functions are tested on text; the three wrappers' run_app on a temporary run folder with a
fake input file and a config `binary`, so no QE install or receipt is needed.

The file name starts with `_` like the other tests here; pytest.ini collects `_test_*.py`.
Run with: python -m pytest tests
"""

import importlib.util
import sys
from pathlib import Path

import pytest

QE_DIR = Path(__file__).resolve().parents[1] / "quantum-espresso"
sys.path.insert(0, str(QE_DIR))
from _qe_input import build_command, prepare_input, resolve_pseudo_dir  # noqa: E402

PW_TEXT = "&CONTROL\n  calculation = 'scf'\n  outdir = './x',\n  pseudo_dir = './p'\n/\n"


# --- prepare_input ---------------------------------------------------------------------------


def test_outdir_and_pseudo_dir_values_are_replaced():
    text = prepare_input(PW_TEXT, "/run/scratch/", "/pseudos/", "CONTROL")
    assert "outdir = '/run/scratch/'," in text
    assert "pseudo_dir = '/pseudos/'\n" in text
    assert "calculation = 'scf'" in text
    assert "./x" not in text and "./p" not in text


def test_keys_sharing_a_line_keep_their_neighbours():
    src = "&CONTROL\n  prefix='si', outdir='./x', calculation='scf'\n  pseudo_dir='./p', verbosity='high'\n/\n"
    text = prepare_input(src, "/run/scratch/", "/pseudos/", "CONTROL")
    assert "  prefix='si', outdir='/run/scratch/', calculation='scf'\n" in text
    assert "  pseudo_dir='/pseudos/', verbosity='high'\n" in text


def test_double_quotes_and_upper_case_keys():
    src = '&CONTROL\n  OUTDIR = "./x"\n  Pseudo_Dir="./p"\n/\n'
    text = prepare_input(src, "/run/scratch/", "/pseudos/", "CONTROL")
    assert 'OUTDIR = "/run/scratch/"' in text
    assert 'Pseudo_Dir="/pseudos/"' in text


def test_a_commented_key_is_not_a_key():
    src = "&CONTROL\n  ! outdir = './old'\n  prefix = 'si' ! outdir = './other'\n/\n"
    text = prepare_input(src, "/run/scratch/", None, "CONTROL")
    assert "! outdir = './old'" in text
    assert "! outdir = './other'" in text
    assert "    outdir = '/run/scratch/'\n" in text


def test_missing_keys_are_inserted_after_the_namelist_header():
    src = "title\n&control\n  calculation = 'scf'\n/\n"
    text = prepare_input(src, "/run/scratch/", "/pseudos/", "CONTROL")
    assert text == (
        "title\n&control\n    outdir = '/run/scratch/'\n    pseudo_dir = '/pseudos/'\n  calculation = 'scf'\n/\n"
    )


def test_only_the_missing_key_is_inserted():
    src = "&CONTROL\n  outdir = './x'\n/\n"
    text = prepare_input(src, "/run/scratch/", "/pseudos/", "CONTROL")
    assert text == "&CONTROL\n    pseudo_dir = '/pseudos/'\n  outdir = '/run/scratch/'\n/\n"


def test_ph_header_is_inputph():
    src = "phonons\n&inputph\n  tr2_ph = 1.0d-14\n/\n0.0 0.0 0.0\n"
    text = prepare_input(src, "/run/scratch/", None, "INPUTPH")
    assert text == "phonons\n&inputph\n    outdir = '/run/scratch/'\n  tr2_ph = 1.0d-14\n/\n0.0 0.0 0.0\n"


def test_no_pseudo_dir_given_leaves_the_input_line_as_written():
    text = prepare_input(PW_TEXT, "/run/scratch/", None, "CONTROL")
    assert "pseudo_dir = './p'" in text
    assert "outdir = '/run/scratch/'," in text


def test_no_pseudo_dir_given_inserts_nothing():
    text = prepare_input("&CONTROL\n/\n", "/run/scratch/", None, "CONTROL")
    assert "pseudo_dir" not in text


def test_a_value_over_256_characters_is_refused():
    long_dir = "/" + "a" * 256 + "/"
    with pytest.raises(ValueError) as excinfo:
        prepare_input(PW_TEXT, long_dir, "/pseudos/", "CONTROL")
    message = str(excinfo.value)
    assert "outdir" in message and str(len(long_dir)) in message and "shorter" in message

    with pytest.raises(ValueError, match="pseudo_dir"):
        prepare_input(PW_TEXT, "/run/scratch/", long_dir, "CONTROL")


def test_256_characters_is_accepted():
    outdir = "/" + "a" * 254 + "/"
    assert len(outdir) == 256
    assert outdir in prepare_input(PW_TEXT, outdir, None, "CONTROL")


def test_missing_namelist_header_is_an_error_only_when_a_key_must_be_inserted():
    with pytest.raises(ValueError, match="CONTROL"):
        prepare_input("calculation = 'scf'\n", "/run/scratch/", None, "CONTROL")
    assert "outdir = '/run/scratch/'" in prepare_input("outdir = './x'\n", "/run/scratch/", None, "CONTROL")


# --- resolve_pseudo_dir ------------------------------------------------------------------------


def test_pseudo_dir_unset_is_none():
    assert resolve_pseudo_dir(None) is None
    assert resolve_pseudo_dir("") is None


def test_pseudo_dir_is_absolute_with_a_trailing_slash(tmp_path):
    assert resolve_pseudo_dir(str(tmp_path)) == f"{tmp_path}/"


def test_missing_pseudo_dir_names_the_path(tmp_path):
    with pytest.raises(FileNotFoundError, match="no-such-pseudos"):
        resolve_pseudo_dir(str(tmp_path / "no-such-pseudos"))


# --- build_command -----------------------------------------------------------------------------


def test_args_go_before_the_redirect():
    assert build_command("pw.x", "-nk 2 -ndiag 4", "/run/in") == "pw.x -nk 2 -ndiag 4 < /run/in"


def test_empty_args_leave_no_double_space():
    assert build_command("pw.x", "", "/run/in") == "pw.x < /run/in"
    assert build_command("pw.x", None, "/run/in") == "pw.x < /run/in"
    assert build_command("pw.x", "  ", "/run/in") == "pw.x < /run/in"


def test_input_path_with_a_space_is_quoted():
    assert build_command("pw.x", "", "/my run/in") == "pw.x < '/my run/in'"


def test_binary_is_not_quoted():
    assert build_command("srun pw.x", "", "/run/in") == "srun pw.x < /run/in"


@pytest.mark.parametrize("flag", ["-i", "-in", "-inp", "-input", "-input_file"])
def test_args_that_set_the_input_are_refused(flag):
    with pytest.raises(ValueError, match="input"):
        build_command("pw.x", f"-nk 2 {flag} other.in", "/run/in")


def test_args_with_a_redirect_are_refused():
    with pytest.raises(ValueError, match="input"):
        build_command("pw.x", "-nk 2 < other.in", "/run/in")


def test_similar_flags_are_not_refused():
    assert build_command("pw.x", "-nimage 2 -pd .true.", "/run/in") == "pw.x -nimage 2 -pd .true. < /run/in"


# --- the three wrappers' run_app ----------------------------------------------------------------

WRAPPERS = {
    "pw": ("pw", "CONTROL"),
    "cp": ("cp", "CONTROL"),
    "ph": ("ph", "INPUTPH"),
}


def _load(kind: str):
    path = QE_DIR / kind / "v7.py"
    spec = importlib.util.spec_from_file_location(f"qe_input_{kind}_v7", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app(0, False, "")


def _app(kind, tmp_path, text, args="", pseudo_dir=None, input_name="in.in"):
    input_file = tmp_path / input_name
    input_file.write_text(text)
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    app = _load(kind)
    app.binary = f"/opt/qe/{kind}.x"
    app.input_file = str(input_file)
    app.run_dir = str(run_dir)
    app.args = args
    if pseudo_dir is not None:
        app.pseudo_dir = str(pseudo_dir)
    if kind == "ph":
        # ph.x needs the save folder of a pw.x run (see _test_qe_ph.py); these tests are about the input.
        pw_outdir = tmp_path / "pw-outdir"
        for prefix in ("pwscf", "si"):  # the default prefix, and the one test inputs here name
            (pw_outdir / f"{prefix}.save").mkdir(parents=True, exist_ok=True)
        app.pw_outdir = str(pw_outdir)
    return app, run_dir


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_passes_args_before_the_redirect(kind, tmp_path):
    app, run_dir = _app(kind, tmp_path, "&CONTROL\n&INPUTPH\n/\n", args="-nk 2")
    assert app.run_app() == f"/opt/qe/{kind}.x -nk 2 < {run_dir}/modified_input.in"


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_without_args_has_no_double_space(kind, tmp_path):
    app, run_dir = _app(kind, tmp_path, "&CONTROL\n&INPUTPH\n/\n")
    assert app.run_app() == f"/opt/qe/{kind}.x < {run_dir}/modified_input.in"


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_refuses_args_that_set_the_input(kind, tmp_path):
    app, _ = _app(kind, tmp_path, "&CONTROL\n&INPUTPH\n/\n", args="-i other.in")
    with pytest.raises(ValueError, match="input"):
        app.run_app()


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_quotes_an_input_path_with_a_space(kind, tmp_path):
    app, run_dir = _app(kind, tmp_path, "&CONTROL\n&INPUTPH\n/\n")
    app.run_dir = str(run_dir / "my run")
    (run_dir / "my run").mkdir()
    assert app.run_app() == f"/opt/qe/{kind}.x < '{run_dir}/my run/modified_input.in'"


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_writes_both_inputs_and_points_outdir_at_the_scratch_folder(kind, tmp_path):
    text = "&CONTROL\n  prefix='si', outdir='./x'\n&INPUTPH\n  outdir = './y'\n/\n"
    app, run_dir = _app(kind, tmp_path, text)
    app.run_app()
    assert (run_dir / "original_input.in").read_text() == text
    modified = (run_dir / "modified_input.in").read_text()
    assert f"outdir='{run_dir}/scratch/'" in modified or f"outdir = '{run_dir}/scratch/'" in modified
    assert (run_dir / "scratch").is_dir()


@pytest.mark.parametrize("kind", ["pw", "cp"])
def test_run_app_points_pseudo_dir_at_the_source_and_copies_nothing(kind, tmp_path):
    pseudos = tmp_path / "pseudos"
    pseudos.mkdir()
    (pseudos / "Si.UPF").write_text("upf")
    app, run_dir = _app(kind, tmp_path, PW_TEXT, pseudo_dir=pseudos)
    app.run_app()
    modified = (run_dir / "modified_input.in").read_text()
    assert f"pseudo_dir = '{pseudos}/'" in modified
    assert f"outdir = '{run_dir}/scratch/'" in modified
    assert not (run_dir / "scratch" / "pseudo").exists()
    assert list((run_dir / "scratch").iterdir()) == []


@pytest.mark.parametrize("kind", ["pw", "cp"])
def test_run_app_inserts_missing_keys(kind, tmp_path):
    pseudos = tmp_path / "pseudos"
    pseudos.mkdir()
    app, run_dir = _app(kind, tmp_path, "&CONTROL\n  calculation = 'scf'\n/\n", pseudo_dir=pseudos)
    app.run_app()
    modified = (run_dir / "modified_input.in").read_text()
    assert modified.startswith(f"&CONTROL\n    outdir = '{run_dir}/scratch/'\n    pseudo_dir = '{pseudos}/'\n")


@pytest.mark.parametrize("kind", ["pw", "cp"])
def test_run_app_without_a_pseudo_dir_config_leaves_the_input_line(kind, tmp_path):
    app, run_dir = _app(kind, tmp_path, PW_TEXT)
    app.run_app()
    modified = (run_dir / "modified_input.in").read_text()
    assert "pseudo_dir = './p'" in modified
    assert not (run_dir / "scratch" / "pseudo").exists()


@pytest.mark.parametrize("kind", ["pw", "cp"])
def test_run_app_with_a_missing_pseudo_source_is_a_loud_error(kind, tmp_path):
    app, _ = _app(kind, tmp_path, PW_TEXT, pseudo_dir=tmp_path / "no-such-pseudos")
    with pytest.raises(FileNotFoundError, match="no-such-pseudos"):
        app.run_app()


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_with_a_too_long_run_path_is_refused(kind, tmp_path):
    app, run_dir = _app(kind, tmp_path, "&CONTROL\n&INPUTPH\n/\n")
    long_run = run_dir / ("d" * 250)
    long_run.mkdir()
    app.run_dir = str(long_run)
    with pytest.raises(ValueError, match="outdir"):
        app.run_app()


def test_ph_ignores_a_pseudo_dir_config_and_copies_nothing(tmp_path):
    pseudos = tmp_path / "pseudos"
    pseudos.mkdir()
    (pseudos / "Si.UPF").write_text("upf")
    app, run_dir = _app("ph", tmp_path, "&INPUTPH\n  tr2_ph = 1.0d-14\n/\n", pseudo_dir=pseudos)
    app.run_app()
    modified = (run_dir / "modified_input.in").read_text()
    assert "pseudo_dir =" not in modified
    assert str(pseudos) not in modified
    assert not (run_dir / "scratch" / "pseudo").exists()


@pytest.mark.parametrize("kind", WRAPPERS)
def test_run_app_without_the_namelist_header_is_a_loud_error(kind, tmp_path):
    app, _ = _app(kind, tmp_path, "calculation = 'scf'\n")
    with pytest.raises(ValueError, match="namelist"):
        app.run_app()
