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
.venv/bin/python -m build --no-isolation --outdir dist/1.1.2
.venv/bin/python -m twine check dist/1.1.2/*
```

## TestPyPI

Upload to TestPyPI first:

```bash
.venv/bin/python -m twine upload --repository testpypi dist/1.1.2/*
```

Install from TestPyPI in a clean environment:

```bash
python3 -m venv /tmp/agentos-sdk-python-test
/tmp/agentos-sdk-python-test/bin/python -m pip install \
  --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ \
  agentos-sdk-python==1.1.2
/tmp/agentos-sdk-python-test/bin/python -c "from agentos_sdk import AgentOSSDK; print(AgentOSSDK)"
```

## PyPI

Upload to PyPI:

```bash
.venv/bin/python -m twine upload dist/1.1.2/*
```

Tag the released commit:

```bash
git tag v1.1.2
git push github v1.1.2
```

## Authentication

For manual uploads, use a project-scoped PyPI API token with `twine`.
For CI uploads, prefer PyPI Trusted Publishing when the GitLab instance is supported.
