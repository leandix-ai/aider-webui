# Walkthrough: PyPI Package Restructure

## Changes Made

Restructured the project from flat scripts to a proper PyPI-publishable package `aider-webui`.

### New Directory Structure

```
LX_Aider/
├── pyproject.toml          # Package metadata & dependencies
├── README.md               # PyPI page
├── LICENSE                  # MIT
├── .gitignore              # Updated with dist/, build/, *.egg-info/
├── doc/                    # Unchanged
└── src/
    └── aider_webui/
        ├── __init__.py     # Version: 0.1.0
        ├── __main__.py     # python -m aider_webui support
        ├── main.py         # Entry point: run()
        ├── chat_parser.py
        ├── chat_poller.py
        ├── config_manager.py
        ├── file_picker.py
        ├── pty_manager.py
        ├── session_manager.py
        └── static/
            └── styles.css
```

### Key Changes

| Change | Details |
|--------|---------|
| **Imports** | Bare → relative (e.g. `from .chat_parser import ...`) |
| **CSS loading** | `Path("static/...")` → `Path(__file__).parent / "static" / ...` |
| **Entry point** | `ui.run()` wrapped in [run()](file:///d:/LX_Aider/src/aider_webui/main.py#540-550) function |
| **CLI** | `aider-webui` console command via `[project.scripts]` |
| **Deleted** | Root-level [.py](file:///d:/LX_Aider/main.py) files, [requirements.txt](file:///d:/LX_Aider/requirements.txt), [test_tree.py](file:///d:/LX_Aider/test_tree.py), old `static/` |

## Verification Results

| Test | Result |
|------|--------|
| `pip install -e .` | ✅ Installed `aider-webui-0.1.0` |
| `from aider_webui import __version__` | ✅ Returns `0.1.0` |
| `where aider-webui` | ✅ `Python312\Scripts\aider-webui.exe` |
| `python -m build` | ✅ Built `aider_webui-0.1.0.tar.gz` + `.whl` |
| Static files in wheel | ✅ [styles.css](file:///d:/LX_Aider/static/styles.css) included |

## Publishing to PyPI

When ready to publish:

```bash
# Install twine
pip install twine

# Upload to PyPI (requires PyPI account & API token)
python -m twine upload dist/*

# Or upload to TestPyPI first
python -m twine upload --repository testpypi dist/*
```

Users can then install with:
```bash
pip install aider-webui
```
