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
rm -rf dist
.venv/bin/python -m build
.venv/bin/python -m twine check dist/*
```

## TestPyPI

Upload to TestPyPI first:

```bash
.venv/bin/python -m twine upload --repository testpypi dist/*
```

Install from TestPyPI in a clean environment:

```bash
python3 -m venv /tmp/agentos-sdk-python-test
/tmp/agentos-sdk-python-test/bin/python -m pip install \
  --index-url https://test.pypi.org/simple/ \
  --extra-index-url https://pypi.org/simple/ \
  agentos-sdk-python
/tmp/agentos-sdk-python-test/bin/python -c "from agentos_sdk import AgentOSSDK; print(AgentOSSDK)"
```

## PyPI

Upload to PyPI:

```bash
.venv/bin/python -m twine upload dist/*
```

Tag the released commit:

```bash
git tag v1.1.0
git push origin v1.1.0
```

## Authentication

For manual uploads, use a project-scoped PyPI API token with `twine`.
For CI uploads, prefer PyPI Trusted Publishing when the GitLab instance is supported.
