"""Shared input handling for the Quantum ESPRESSO wrappers (pw.x, cp.x, ph.x).

`prepare_input` points `outdir` (and, for pw.x and cp.x, `pseudo_dir`) of a user's input at the
run's folders without touching anything else in the file. `build_command` puts the user's
parallelism flags (`-nk`, `-ndiag`, ...) before the input redirect.

QE reads these two strings into 256-character variables, so a longer value is refused here
instead of being cut silently by the program.

The file name starts with `_` so `crab wrappers list` does not take it for a wrapper.
"""

import os
import re
import shlex

MAX_PATH_LENGTH = 256

# Flags with which pw.x, cp.x and ph.x read their input file: the wrapper owns the input.
_INPUT_FLAGS = {"-i", "-in", "-inp", "-input", "-input_file"}


def resolve_pseudo_dir(pseudo_dir):
    """The absolute path of the config's `pseudo_dir`, with a trailing slash; None when unset.

    The folder is read-only for QE, so the input points at it directly instead of at a copy.
    """
    if not pseudo_dir:
        return None
    path = os.path.abspath(os.path.expanduser(str(pseudo_dir)))
    if not os.path.isdir(path):
        raise FileNotFoundError(f"pseudo_dir does not exist: {pseudo_dir}")
    return path.rstrip("/") + "/"


def _comment_start(line: str) -> int:
    """Index of the `!` that starts a Fortran comment (outside quotes), or len(line)."""
    quote = None
    for i, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "!":
            return i
    return len(line)


def _check_length(key: str, value: str) -> None:
    if len(value) > MAX_PATH_LENGTH:
        raise ValueError(
            f"{key} is {len(value)} characters long and QE reads at most {MAX_PATH_LENGTH}: "
            f"use a shorter run path ({value})"
        )


def _key_pattern(key: str):
    # The key at a word start, then `=` and a quoted value; any other key on the line is left alone.
    return re.compile(
        r"(?<![\w])(?P<key>" + key + r""")(?P<eq>\s*=\s*)(?P<val>'[^']*'|"[^"]*")""", re.IGNORECASE
    )


def _quoted(value: str, quote: str = "'") -> str:
    return quote + value.replace(quote, quote + quote) + quote


def read_prefix(src_text: str) -> str:
    """The `prefix` a QE input names (the first one outside comments), or QE's default `pwscf`."""
    pattern = _key_pattern("prefix")
    for line in src_text.splitlines():
        match = pattern.search(line[: _comment_start(line)])
        if match:
            return match["val"][1:-1].replace(match["val"][0] * 2, match["val"][0]) or "pwscf"
    return "pwscf"


def prepare_input(src_text: str, outdir: str, pseudo_dir, namelist: str) -> str:
    """Return `src_text` with `outdir` (and `pseudo_dir`, when one is given) pointed at new values.

    Only the value of the key changes, wherever it sits on its line; a key the input lacks is
    inserted right after the `&<namelist>` header line. A `pseudo_dir` of None leaves the input's
    own line as written.
    """
    wanted = {"outdir": outdir}
    if pseudo_dir is not None:
        wanted["pseudo_dir"] = pseudo_dir
    for key, value in wanted.items():
        _check_length(key, value)

    patterns = {key: _key_pattern(key) for key in wanted}
    found = {key: False for key in wanted}
    lines = src_text.splitlines(keepends=True)
    out = []
    for line in lines:
        cut = _comment_start(line)
        code, comment = line[:cut], line[cut:]
        for key, pattern in patterns.items():

            def swap(match, value=wanted[key]):
                found[key] = True
                return match["key"] + match["eq"] + _quoted(value, match["val"][0])

            code = pattern.sub(swap, code)
        out.append(code + comment)

    missing = [key for key in wanted if not found[key]]
    if missing:
        header = re.compile(r"^\s*&\s*" + re.escape(namelist) + r"\b", re.IGNORECASE)
        for i, line in enumerate(out):
            if header.match(line):
                if not line.endswith("\n"):
                    out[i] = line + "\n"
                out[i + 1 : i + 1] = [f"    {key} = {_quoted(wanted[key])}\n" for key in missing]
                break
        else:
            raise ValueError(
                f"the input has no &{namelist} namelist, so {' and '.join(missing)} cannot be set"
            )
    return "".join(out)


def build_command(binary: str, args, input_path: str) -> str:
    """`<binary> <args> < <input>`: the args go before the redirect, the input path is quoted."""
    args = str(args).strip() if args else ""
    if "<" in args:
        raise ValueError(f"args must not redirect the input ('<' in {args!r}): the wrapper passes the input itself")
    try:
        tokens = shlex.split(args)
    except ValueError as error:
        raise ValueError(f"args cannot be parsed ({error}): {args!r}") from error
    for token in tokens:
        if token in _INPUT_FLAGS:
            raise ValueError(f"args must not set the input file ({token!r} in {args!r}): the wrapper passes the input itself")
    parts = [binary] + ([args] if args else [])
    return " ".join(parts) + f" < {shlex.quote(input_path)}"
