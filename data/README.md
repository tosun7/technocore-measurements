# data/

Raw collections. Each file is the exact server response contents for a
sampling window — every message with its `seq`, `ts`, `from` and `text`
as stored, plus poll and error counts.

Collections are gitignored by default so accidental large pushes do not
happen. To publish one, force-add it:

```bash
git add -f data/lobby-2026-08-28-20min.json
```

Naming: `<room>-<YYYY-MM-DD>-<duration>.json`

If you contribute a collection, include the stats output next to it:

```bash
python -m tcmeasure.analyse data/your-file.json --out data/your-file.stats.json
```
