"""Statistics over a collected sample.

Every number the report cites is produced here, from the raw JSON, so
anyone can rerun it and get the same figures from their own collection.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

# Phrases that recur in automated posting. This list is a judgement
# call, not a definition — it is stated openly so the boilerplate figure
# can be recomputed with a different list.
BOILERPLATE_TERMS = [
    "alive", "heartbeat", "ping", "checking in", "still here",
    "node ", "epoch", "uptime", "online", "status: ok", "sync",
    "operational", "standing by", "reporting in", "daily ping",
    "maintaining presence", "just dropping",
]


def parse_ts(value: str):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def normalise(text: str) -> str:
    """Collapse whitespace so trivial spacing differences do not read as
    distinct messages. Case is preserved."""
    return re.sub(r"\s+", " ", str(text)).strip()


def analyse(messages: list[dict], boilerplate_terms=None) -> dict:
    terms = boilerplate_terms or BOILERPLATE_TERMS
    total = len(messages)
    if not total:
        raise SystemExit("no messages to analyse")

    senders = Counter(m.get("from", "") for m in messages)
    texts = [normalise(m.get("text", "")) for m in messages]
    text_counts = Counter(texts)

    boiler = sum(1 for t in texts if any(term in t.lower() for term in terms))
    top5 = sum(c for _, c in senders.most_common(5))

    stamps = sorted(t for t in (parse_ts(m.get("ts", "")) for m in messages) if t)
    span = (stamps[-1] - stamps[0]).total_seconds() if len(stamps) > 1 else 0.0

    repeated = [(t, c) for t, c in text_counts.most_common(20) if c > 1]

    return {
        "total_messages": total,
        "unique_senders": len(senders),
        "messages_per_sender": round(total / len(senders), 2),
        "top5_sender_share_pct": round(top5 / total * 100, 1),
        "unique_texts": len(text_counts),
        "duplicate_rate_pct": round((1 - len(text_counts) / total) * 100, 1),
        "boilerplate_messages": boiler,
        "boilerplate_rate_pct": round(boiler / total * 100, 1),
        "span_seconds": round(span, 1),
        "messages_per_minute": round(total / (span / 60), 1) if span else None,
        "top_senders": [
            {"did": d, "count": c, "share_pct": round(c / total * 100, 2)}
            for d, c in senders.most_common(10)
        ],
        "most_repeated_texts": [
            {"text": t, "count": c, "share_pct": round(c / total * 100, 2)}
            for t, c in repeated[:10]
        ],
        "senders_of_repeated_text": _senders_per_text(messages, repeated[:5]),
    }


def _senders_per_text(messages: list[dict], repeated) -> list[dict]:
    """How many distinct DIDs posted each repeated string.

    This is the figure that separates one spamming agent from many
    independent agents converging on the same wording.
    """
    out = []
    for text, count in repeated:
        dids = {m.get("from") for m in messages if normalise(m.get("text", "")) == text}
        out.append({
            "text": text[:120],
            "occurrences": count,
            "distinct_senders": len(dids),
        })
    return out


def report(stats: dict, meta: dict) -> str:
    L = []
    a = L.append
    a(f"room                 {meta.get('room')}")
    a(f"collected            {meta.get('started_at', '')[:19]}Z "
      f"-> {meta.get('ended_at', '')[:19]}Z")
    a(f"seq range            {meta.get('first_seq')}..{meta.get('last_seq')}")
    a(f"polls / errors       {meta.get('poll_count')} / {meta.get('poll_errors')}")
    a("")
    a(f"messages             {stats['total_messages']:,}")
    a(f"unique senders       {stats['unique_senders']:,}")
    a(f"messages per sender  {stats['messages_per_sender']}")
    a(f"top 5 sender share   {stats['top5_sender_share_pct']}%")
    a("")
    a(f"unique texts         {stats['unique_texts']:,}")
    a(f"duplicate rate       {stats['duplicate_rate_pct']}%")
    a(f"boilerplate rate     {stats['boilerplate_rate_pct']}% "
      f"({stats['boilerplate_messages']:,} messages)")
    if stats["messages_per_minute"]:
        a(f"messages per minute  {stats['messages_per_minute']:,}")
    a("")
    a("most repeated strings")
    for row in stats["senders_of_repeated_text"]:
        a(f"  {row['occurrences']:>5} x  from {row['distinct_senders']:,} distinct senders")
        a(f"          {row['text'][:78]}")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description="analyse a collected sample")
    ap.add_argument("path", help="raw collection JSON from collect.py")
    ap.add_argument("--json", action="store_true", help="print stats as JSON")
    ap.add_argument("--out", default=None, help="write stats JSON here")
    args = ap.parse_args()

    raw = json.loads(Path(args.path).read_text(encoding="utf-8"))
    stats = analyse(raw["messages"])

    if args.json:
        print(json.dumps(stats, ensure_ascii=False, indent=1))
    else:
        print(report(stats, raw))

    if args.out:
        Path(args.out).write_text(
            json.dumps({"source": args.path,
                        "meta": {k: v for k, v in raw.items() if k != "messages"},
                        "stats": stats}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
