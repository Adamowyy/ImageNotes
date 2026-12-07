# Contributing

A small, focused tool: one Python package and no dependencies beyond PySide6.

## Running from source

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/python.exe ImageNotes.pyw      # or: -m imagenotes
```

## Tests

Both suites run headless:

```bash
QT_QPA_PLATFORM=offscreen python tests/selftest.py --no-big   # fast
QT_QPA_PLATFORM=offscreen python tests/selftest.py            # + 12000x8000 perf test
python tests/visual_check.py                                  # real window, real fonts
```

`selftest.py` covers the annotation model, hit testing, panning and zooming,
autosave and the save queue, project management (rename, clone, delete, the clean
`base` copy that keeps notes editable after the original is gone, the eraser) and
the updater (release parsing, version comparison, verified download). The
`offscreen` backend has no font database on Windows, so text renders as empty
boxes there. For anything that depends on how text looks, use
`tests/visual_check.py`, which opens a real window and writes screenshots to
`tests/artifacts/`.

Neither suite touches the real `workspace/`; both redirect the `config` paths
into a temporary directory.

## Building the exe

```bash
python tools/build_exe.py            # single file + portable ZIP
python tools/build_exe.py --onedir   # folder with the exe, faster start
```

PyInstaller is a build-time dependency, not a runtime one: install it into the same
interpreter first (`uv pip install --python .venv/Scripts/python.exe pyinstaller`).
The generated entry point must not add the project directory to `sys.path`; an exe
that imports the sources from disk breaks as soon as the code changes, with a
`ModuleNotFoundError` from a module the archive never collected.

That produces `dist/ImageNotes.exe` and a ZIP to hand to someone who has no
Python.

## Releasing

```bash
python tools/publish_release.py        # build, upload exe + ZIP + .sha256 files
```

The tag defaults to `v<version>` from `imagenotes/config.py`, so bump `VERSION`
there (and in `imagenotes/__init__.py`) before publishing. The updater reads the
`ImageNotes.exe.sha256` asset next to the build; without it the swap still happens
but the checksum step is skipped.

## Style

- Comments and docstrings in English, short, and about *why*, not *what* the
  next line does.
- User-facing strings (labels, dialogs, tooltips) are Polish; there is no
  translation layer yet.
- No new dependencies: the app ships as a single file on purpose.

## Reporting a bug

Say what you did, what you expected and what happened, and mention the image you
used. Its size matters: the large-image path is the interesting one.
