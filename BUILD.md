Building and publishing
========================

This project is packaged with `setuptools` via `pyproject.toml`. The steps
below build the distribution artifacts and upload them to PyPI.

Prerequisites
--------------
```bash
pip install --upgrade build twine
```

Bump the version
-----------------
Update `version` in `pyproject.toml` before each release (PyPI rejects
re-uploads of an existing version).

Build
-----
From the project root:

```bash
rm -rf dist/ build/ *.egg-info
python -m build
```

This creates a source distribution (`.tar.gz`) and a wheel (`.whl`) in `dist/`.

Check the build
----------------
```bash
twine check dist/*
```

Test locally
------------
Install the built wheel into a fresh environment and confirm the CLI works:

```bash
pip install dist/*.whl
stratified-sample --help
```

Upload to TestPyPI (recommended first)
---------------------------------------
```bash
twine upload --repository testpypi dist/*
```

Then verify it installs correctly:

```bash
pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ spatial-stratified-sampling
```

Upload to PyPI
--------------
```bash
twine upload dist/*
```

Both `twine upload` commands prompt for PyPI credentials (or read from
`~/.pypirc` / a `TWINE_USERNAME` + `TWINE_PASSWORD`/API-token environment
variable pair).
