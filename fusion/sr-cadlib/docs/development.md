# Development

**SR CADLib** is a Python library for agents driving Fusion. It lives in `fusion/sr-cadlib/` of the handbuilt-cad repo; branch, PR and check rules are handbuilt-cad's (`CONTRIBUTING.md`).

## Layout

| Path (under `fusion/sr-cadlib/`) | Role |
| --- | --- |
| `sr_cadlib/` | Package: `config.py`, `registry.py`, `fusion.py` |
| `examples/build_example.py` | Copy-paste agent sample |
| `dev/fusion_smoke.py` | Live Fusion smoke test (closes without saving) |
| `tests/` | Unit tests; Fusion is mocked |
| `tools/check.py` | Library check: tests, no secrets, no machine paths, no forbidden project names |

## Checks

```
python fusion/sr-cadlib/tools/check.py
```

handbuilt-cad's own test run calls the same check (`tests/test_sr_cadlib.py`), so CI covers it. Unit tests do not need Fusion. `tools/check.py` fails if the tree contains a forbidden project name, a machine home path, a secret, or a vendor CAD file.

## Coding notes

- handbuilt-cad is public. Do not commit secrets, tokens, or machine-specific paths.
- Keep the library generic. Do not add product or project names to the library, docs, examples, tests, or commit messages.
- Docs are for AI agents (Fusion MCP / script runner), not for people writing scripts by hand.
- No assembly instructions such as tightening torque or threadlocker notes.
- Live Fusion tests: take the `fusion-desktop` app lock first (`CAD-RULES.md` "App locks"), and never touch other open documents. `dev/fusion_smoke.py` closes its own design without saving.

## Contributing

1. Follow handbuilt-cad's `CONTRIBUTING.md` (branch, PR, checks).
2. Update `docs/` when behavior changes.
3. Run `python fusion/sr-cadlib/tools/check.py`.
