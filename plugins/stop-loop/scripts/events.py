#!/usr/bin/env python3
"""기기 공통 이벤트 — 러너와 카드 차례 스크립트가 굵은 사건을 한 파일에 한 줄씩 남기고, 결과를 기다리는 세션이 그 파일을 따라 읽는다.

  python3 bin/events.py watch [--since <ISO 시각 또는 줄 번호>] [--card <이름>] [--kind <종류>]

파일은 `~/.stop-loop/events.jsonl` 이고 환경 변수 `STOP_LOOP_EVENTS` 로 바꾼다. 한 줄은 JSON 하나다 —
`at`(시각)·`device`(기기)·`project`·`card`·`kind`(종류)와 그 사건의 나머지 칸.

`watch` 는 새 줄이 생길 때마다 표준 출력에 그대로 한 줄씩 내고 끝나지 않는다. 파일이 아직 없어도 기다린다.
`--since` 가 없으면 띄운 뒤에 생긴 줄만, 줄 번호 N 이면 N 번째 줄 다음부터, ISO 시각이면 그 시각부터의 줄을 낸다.
"""
import argparse
import datetime as dt
import json
import os
import socket
import sys
import time

DEFAULT = os.path.expanduser("~/.stop-loop/events.jsonl")
POLL = 0.5


def path():
    return os.path.abspath(os.environ.get("STOP_LOOP_EVENTS") or DEFAULT)


def emit(kind, **fields):
    """사건 하나를 한 줄로 덧붙인다. 남기지 못해도 부른 쪽을 멈추지 않는다 — 표준 오류에 한 줄만 낸다."""
    record = {"at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
              "device": socket.gethostname(), "project": None, "card": None, "kind": kind}
    record.update(fields)
    line = (json.dumps(record, ensure_ascii=False, default=str) + "\n").encode("utf-8")
    try:
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        fd = os.open(path(), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except OSError as e:
        print("이벤트를 남기지 못했다 (%s): %s" % (path(), e), file=sys.stderr)


def read_from(file, offset):
    """`offset` 뒤에 끝까지 쓰인 줄들과 그다음 읽을 자리. 파일이 없으면 빈 목록."""
    try:
        with open(file, "rb") as f:
            f.seek(offset)
            chunk = f.read()
    except OSError:
        return [], offset
    end = chunk.rfind(b"\n") + 1
    return [b.decode("utf-8", "replace") for b in chunk[:end].split(b"\n")[:-1]], offset + end


def parse_since(value):
    """`--since` 값 → (건너뛸 줄 수, 이 시각부터 또는 None). 둘 다 아니면 ValueError."""
    if value.isdigit():
        return int(value), None
    return 0, dt.datetime.fromisoformat(value).astimezone()


def wanted(line, card, kind, after):
    try:
        record = json.loads(line)
        return ((not card or record.get("card") == card) and (not kind or record.get("kind") == kind)
                and (not after or dt.datetime.fromisoformat(record["at"]).astimezone() >= after))
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def watch(since=None, card=None, kind=None):
    file = path()
    skip, after = parse_since(since) if since else (0, None)
    offset = 0 if since or not os.path.exists(file) else os.path.getsize(file)
    while True:
        lines, offset = read_from(file, offset)
        for line in lines[skip:]:
            if wanted(line, card, kind, after):
                print(line, flush=True)
        skip = max(0, skip - len(lines))
        time.sleep(POLL)


def main(argv):
    ap = argparse.ArgumentParser(description="기기 공통 이벤트 파일(%s)을 따라 읽는다." % path())
    sub = ap.add_subparsers(dest="command", required=True)
    w = sub.add_parser("watch", help="새 줄이 생길 때마다 한 줄씩 낸다(끝나지 않는다)")
    w.add_argument("--since", help="ISO 시각(예: 2026-12-11T09:00:00+09:00)부터, 또는 줄 번호 N 다음부터. 없으면 지금부터")
    w.add_argument("--card", help="이 카드의 줄만")
    w.add_argument("--kind", help="이 종류의 줄만(예: runner.stopped)")
    a = ap.parse_args(argv)
    try:
        watch(a.since, a.card, a.kind)
    except ValueError:
        w.error("--since 는 ISO 시각(예: 2026-12-11T09:00:00+09:00)이나 줄 번호여야 한다: %r" % a.since)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
