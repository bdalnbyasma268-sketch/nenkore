# Contributing to NenKore

Thank you for contributing to **NenKore** (created by **Yusef Altony / يوسف التوني**)!

## Development Setup

```bash
git clone https://github.com/bdalnbyasma268-sketch/nenkore.git
cd nenkore
python3 -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Quality Gates Before Opening a PR

1. **Lint Python:** `ruff check .` (0 errors)
2. **Check Frontend JS:** `for f in src/tonytak_cc/web/static/js/*.js; do node --check "$f"; done`
3. **Run Full Test Suite:** `PYTHONPATH=src python3 -m unittest discover -s tests -v`
4. **Security Rules:**
   - Never use `shell=True` in `subprocess`.
   - Never inject unsanitized HTML (`innerHTML`); use safe DOM builders (`textContent`, `el(...)`).
   - Never log or serialize raw OAuth tokens (`ya29.*`, `1//*`) or credentials.
   - Never hardcode OS user paths (`/home/...` or `C:\Users\...`); always use `Path.home()` and XDG / platform directories.

## Pull Request Process

1. Fork the repository and create a feature branch (`git checkout -b feat/my-improvement`).
2. Write focused unit tests covering your changes.
3. Open a pull request against `main` using the PR template.
