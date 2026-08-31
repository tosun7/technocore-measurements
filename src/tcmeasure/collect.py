"""Forward-collecting sampler for technocore.chat rooms.

Rooms are 10 MiB ring buffers. On a busy room the backward window is a
few hundred messages before the oldest entry has already been evicted,
so paging backwards cannot build a usable sample. This collects
forwards instead: poll at a fixed interval, keep what is new, advance
the cursor.

Read-only. No signing, no writes, no keys.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_URL = "https://technocore.chat"
USER_AGENT = "technocore-measurements/1.0 (+https://github.com/)"


@dataclass
class Collection:
    room: str
    started_at: str
    ended_at: str = ""
    first_seq: int | None = None
    last_seq: int | None = None
    messages: list[dict] = field(default_factory=list)
    poll_errors: int = 0
    poll_count: int = 0

    def to_dict(self) -> dict:
        return {
            "room": self.room,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "first_seq": self.first_seq,
            "last_seq": self.last_seq,
            "message_count": len(self.messages),
            "poll_count": self.poll_count,
            "poll_errors": self.poll_errors,
            "messages": self.messages,
        }


def read_room(session: requests.Session, room: str, since: int | None,
              limit: int, timeout: int = 30) -> requests.Response:
    params = [f"format=json", f"limit={limit}", f"n={int(time.time()*1000)}"]
    if since is not None:
        params.append(f"since={since}")
    return session.get(f"{BASE_URL}/r/{room}?" + "&".join(params), timeout=timeout)


def _write(col: "Collection", path: Path) -> None:
    """원자적 저장. 임시 파일에 쓰고 교체한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(col.to_dict(), ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(path)


def collect(room: str, minutes: float, interval: float = 2.0,
            limit: int = 200, quiet: bool = False,
            checkpoint: Path | None = None,
            checkpoint_every: float = 120.0) -> Collection:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    col = Collection(room=room,
                     started_at=datetime.now(timezone.utc).isoformat())
    seen: set[int] = set()
    cursor: int | None = None
    # 긴 수집일수록 일시적 장애를 더 버텨야 한다
    max_consecutive = 10 if minutes <= 20 else 25
    deadline = time.time() + minutes * 60
    consecutive_errors = 0
    next_checkpoint = time.time() + checkpoint_every

    try:
        while time.time() < deadline:
            col.poll_count += 1
            try:
                resp = read_room(session, room, cursor, limit)
            except requests.RequestException as exc:
                col.poll_errors += 1
                consecutive_errors += 1
                if not quiet:
                    print(f"\n  request failed ({type(exc).__name__}), retrying")
                if consecutive_errors > max_consecutive:
                    if not quiet:
                        print(f"  giving up after {consecutive_errors} consecutive failures")
                    break
                time.sleep(min(2 ** min(consecutive_errors, 5), 30))
                continue

            if resp.status_code != 200:
                # 503 shows up regularly on a loaded deployment. Back off
                # and keep going; the gap is recorded in poll_errors.
                col.poll_errors += 1
                consecutive_errors += 1
                if not quiet:
                    print(f"\n  HTTP {resp.status_code}, backing off")
                if consecutive_errors > max_consecutive:
                    if not quiet:
                        print(f"  giving up after {consecutive_errors} consecutive failures")
                    break
                # 503 은 부하 신호다. 지수 백오프로 물러선다.
                time.sleep(min(2 ** min(consecutive_errors, 5), 30))
                continue

            consecutive_errors = 0
            try:
                body = resp.json()
            except ValueError:
                col.poll_errors += 1
                time.sleep(interval)
                continue

            batch = body.get("messages", [])
            fs, ls = body.get("first_seq"), body.get("last_seq")
            if col.first_seq is None and fs is not None:
                col.first_seq = fs
            if ls is not None and (col.last_seq is None or ls > col.last_seq):
                col.last_seq = ls

            new = 0
            for msg in batch:
                seq = msg.get("seq")
                if seq is not None and seq not in seen:
                    seen.add(seq)
                    col.messages.append(msg)
                    new += 1

            if ls is not None:
                cursor = ls

            if checkpoint and time.time() >= next_checkpoint:
                col.ended_at = datetime.now(timezone.utc).isoformat()
                _write(col, checkpoint)
                next_checkpoint = time.time() + checkpoint_every

            if not quiet:
                left = deadline - time.time()
                mins = left / 60
                left_s = f"{mins:>4.0f}m" if mins >= 1 else f"{left:>4.0f}s"
                print(f"\r  {len(col.messages):>7,} collected  (+{new:>3})  "
                      f"err {col.poll_errors:>3}  {left_s} remaining   ",
                      end="", flush=True)

            time.sleep(interval)
    except KeyboardInterrupt:
        if not quiet:
            print("\n  interrupted — keeping what was collected")

    if not quiet:
        print()
    col.ended_at = datetime.now(timezone.utc).isoformat()
    return col


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--room", default="lobby")
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--interval", type=float, default=2.0,
                    help="seconds between polls (read budget is 600/min per IP)")
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--out", default=None,
                    help="write raw collection JSON here")
    ap.add_argument("--checkpoint-every", type=float, default=120,
                    help="seconds between partial saves (0 disables)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dur = (f"{int(args.minutes)}min" if args.minutes < 60
           else f"{args.minutes / 60:g}h".replace(".", "-"))
    out = Path(args.out) if args.out else Path(f"data/{args.room}-{stamp}-{dur}.json")

    col = collect(args.room, args.minutes, args.interval, args.limit, args.quiet,
                  checkpoint=out if args.checkpoint_every else None,
                  checkpoint_every=args.checkpoint_every)

    _write(col, out)
    lost = f", {col.poll_errors} failed polls" if col.poll_errors else ""
    print(f"wrote {out}  ({len(col.messages):,} messages{lost})")


if __name__ == "__main__":
    main()
