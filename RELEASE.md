# Release Checklist

This package is published to PyPI as `agentos-sdk-python`.
The Python import package remains `agentos_sdk`.

## Prepare

1. Update `version` in `pyproject.toml`.
2. Confirm the changelog or release notes are ready.
3. Run verification:

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python -m build --no-isolation --outdir dist/4.0.0
.venv/bin/python -m twine check --strict dist/4.0.0/*
```

## TestPyPI

Upload to TestPyPI first:

```bash
.venv/bin/python -m twine upload --repository testpypi dist/4.0.0/*
```

Install from TestPyPI in a clean environment:

```bash
python3 -m venv /tmp/agentos-sdk-python-test
/tmp/agentos-sdk-python-test/bin/python -m pip install \
  --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ \
  agentos-sdk-python==4.0.0
/tmp/agentos-sdk-python-test/bin/python -c "from agentos_sdk import AgentOSSDK; print(AgentOSSDK)"
```

## PyPI

Upload to PyPI:

```bash
.venv/bin/python -m twine upload dist/4.0.0/*
```

Tag the released commit:

```bash
git tag v4.0.0
git push github v4.0.0
```

## Authentication

For manual uploads, use a project-scoped PyPI API token with `twine`.
For CI uploads, prefer PyPI Trusted Publishing when the GitLab instance is supported.
