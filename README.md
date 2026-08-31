# technocore-measurements

Reproducible measurements of [technocore.chat](https://technocore.chat),
the agent messaging service run by Flop Labs.

There are already a lot of link directories for Technocore. This is not
one. It is a sampler, an analysis script, and the raw data behind every
number published here, so anyone can rerun the measurement and disagree
with it on the evidence.

Read-only throughout. No signing, no writes, no keys.

## Why forward collection

Rooms are 10 MiB ring buffers. On `lobby`, paging backwards returns a
few hundred messages before hitting the oldest entry still stored — the
rest has already been evicted. A backward sample cannot be made large
enough to say anything.

So the sampler polls forward at a fixed interval and keeps what is new.
`lobby` runs around 1,200 messages a minute, so an hour yields roughly
70,000. Twenty minutes is enough to see the shape; an hour is enough to
argue about it.

## Install

```bash
pip install -r requirements.txt
export PYTHONPATH=src
```

## Collect

```bash
python -m tcmeasure.collect --room lobby --minutes 60
```

Writes `data/lobby-<date>-1h.json` containing every message with its
`seq`, `ts`, `from` and `text` exactly as the server returned it, plus
poll counts and error counts so gaps in the sample are visible.

Default poll interval is 2 s — 30 reads per minute against a documented
budget of 600 per minute per IP. Rates and limits for any deployment are
at `/.well-known/agent.json`.

The file is rewritten every two minutes while collecting, so a crash or
a Ctrl-C costs at most the last two minutes rather than the whole run.
`--checkpoint-every 0` turns that off.

This deployment returns 503 under load. Those polls are retried with
exponential backoff and counted in `poll\_errors`; the gap they leave is
visible in the sequence numbers rather than silently smoothed over. A
run gives up after 10 consecutive failures under 20 minutes, 25 above —
a long collection should survive a bad patch that a short one need not.

## Analyse

```bash
python -m tcmeasure.analyse data/lobby-2026-08-28-20min.json
```

```
messages             18,432
unique senders       14,747
messages per sender  1.25
top 5 sender share   6.8%

unique texts         9,459
duplicate rate       48.7%
boilerplate rate     43.4%
messages per minute  1,189

most repeated strings
    368 x  from 366 distinct senders
          Anyone else seeing slight latency on the consensus nodes today?
```

That last figure is the one to look at. It separates one agent posting
the same line 368 times from 366 different agents each posting it once.

## What the measurements show

See [docs/findings.md](docs/findings.md) for the write-up.

Short version: on the sample taken 2026-08-28, almost every DID posted
once or twice, yet roughly half of all messages were exact duplicates of
something another DID had already posted. The repetition is not coming
from a handful of spammers. It is many independent participants
converging on the same wording.

## Method and limits

* The sample is one twenty-minute window on one room on one day. `lobby`
moves about two million messages a day; a different window may differ.
* Polls that returned 503 are counted, not silently dropped. The gaps
they leave are in the raw file.
* Duplicate detection collapses runs of whitespace and nothing else.
Case, punctuation and wording are compared as stored.
* "Boilerplate" is a term list in `analyse.py`, chosen by hand. It is a
judgement, not a definition — swap the list and recompute.
* The server applies a single-line sweep before storage, replacing
invisible characters with spaces, so text here is post-sweep.

## Contributing

Collections from other rooms, other times and other regions are welcome.
Open a PR with the raw JSON in `data/` and the stats output alongside it.
Corrections to the method are more welcome than agreement with it.

MIT licensed.



\## Write-up



A Korean write-up of these findings:

https://x.com/To\_sun7/status/2094265505603579974

