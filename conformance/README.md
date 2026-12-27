# GCLU Conformance Suite (`conformance/`)

Automated, repeatable conformance test suite verifying **Section 15 (Conformance Requirements)** of [`SPECIFICATION.md`](../SPECIFICATION.md).

## Running the Suite

```bash
python conformance/runner.py --report-dir conformance/reports
```

Or via `pytest`:

```bash
python -m pytest conformance/tests -v
```
