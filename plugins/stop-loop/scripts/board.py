#!/usr/bin/env python3
"""작업 보드 — `docs/backlog/*.md` 의 머리말을 읽어 칸반으로 보여준다.

  python3 bin/board.py [프로젝트 경로]          터미널에 칸을 찍고 board.html 을 쓴다
  python3 bin/board.py [프로젝트 경로] --따라가기  이 기계의 보드 주소를 알린다 (없으면 그 보드를 띄운다)
  python3 bin/board.py --상주                  모든 프로젝트를 보는 보드 서버 하나를 띄우고 사람 차례를 알린다
  python3 bin/board.py --상주-켜기 | --상주-끄기  로그인 때 --상주 가 뜨게 하는 항목을 쓰고 지운다
  python3 bin/board.py --테일넷-기기            같은 Tailscale 사용자의 기기와 고정 값을 찍는다(받을 기기 설정용, 아무것도 쓰지 않음)

보드 서버는 이 기계에 하나이고 고정 자리 127.0.0.1:8700 에 열린다 — 다른 번호로 옮기지 않는다.
목록 파일 맨 위 `"tailnet": {"열기": true, "받을 기기": [...]}` 이면 상주는 이 기기의 Tailscale IPv4 주소:8700 에서도 듣는다(아래 「테일넷」 절).
첫 화면(`/`)이 보는 목록(`~/.stop-loop/projects.json` 의 `"projects"` 와 `"보기"`)의 모든
프로젝트를 한 줄씩 보이고, 줄을 누르면 `/p/<이름>/board.html` 에 그 프로젝트 칸반이 열린다.

파일이 진실이다. 보드가 파일을 쓰는 길은 아홉뿐이다 — 「카드로 만들기」(개선 거리 화면, 새 아이디어 카드
파일 하나를 쓰고 원격 기준 가지에 올린다), 「대기로 올리기」(시나리오에 안 묶인 아이디어 카드의 `상태:` 줄만
대기로 — 승인된 시나리오(확정·구현 중)에 묶인 아이디어 카드도 — 그 자리에서 한 번 더 물은 뒤 그 파일 하나만 올린다), 「이 카드에 잇기」(개선 거리 화면, 이미 있는 카드 「## 배경」 끝에 출처 줄만
더하고 그 파일 하나만 올린다), 「답 보내고 이어받기」·「이어받기」·「보류로 두기」(내 할 일의 멈춘 카드)와
「고칠 점 보내고 이어받기」(PR 검토 화면의 검토 카드 — 돌던 기기가 07 부터 이어받는다) — 원격 끝에
`docs/backlog/_요청/<카드>.json` 요청 파일 하나만 올려, 그 카드를 돌던 기기의 상주 배차가 받는다. 그리고 「병합」(PR 검토 화면, 한 번 더 물은 뒤 프로젝트 설정 계정으로 `gh pr merge` 한 번)과 「완료 선언」(원격 끝에 시나리오 파일과 색인의 상태만 완료로 바꾼 커밋 하나),
회고 화면의 「넘김」·「지켜봄」(한 번 더 물은 뒤 hq 원격 끝의 회고 검토 기록 `docs/retro/reviewed.jsonl` 에 줄만 덧붙인 그 파일 하나를 올린다 — 판정한 묶음은 보관함으로 간다),
직접 할 일 카드의 「끝냄」·「미루기」·「할 일 취소」(내 할 일과 할 일 카드 화면, 한 번 더 물은 뒤 `docs/todo/<카드>` 의 상태·기한·결과 절만 고쳐 그 파일 하나를 올린다),
그리고 카드 상세의 「우선순위」 바꾸기(아이디어·대기·보류 카드, 한 번 더 물은 뒤 머리말 `우선:` 줄만 바꿔 그 파일 하나만 올린다).
모두 127.0.0.1 에서 이 기계의 보드 화면이 보낸 요청만 받는다 — 테일넷 자리로 온 요청은
받을 기기 목록 안의 같은 사용자 기기가 이 보드의 Tailscale 주소로 연 화면에서 보낸 것만 받는다.
상태를 바꾸려면 그 파일의 `상태:` 줄을 고친다(승격은 사람만 한다, `workflows/01-loop-design.md`).
러너는 실행 중에 같은 줄을 되쓴다.

머리말은 파일 맨 앞의 `---` 두 줄 사이에 있고, `열쇠: 값` 형식이다. YAML 라이브러리를
쓰지 않는 이유는 표준 라이브러리만으로 돌리기 위해서다(`bin/ledger.py` 와 같은 규율).
"""
import collections
import concurrent.futures
import contextlib
import copy
import datetime as dt
import glob
import hashlib
import html
import http.client
import http.server
import ipaddress
import itertools
import json
import math
import os
import pickle
import plistlib
import re
import shutil
import socket
import socketserver
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planmap  # noqa: E402 — 같은 폴더의 표준 라이브러리만 쓰는 순수 해석기(시나리오 문서·외부 대장). 공개 플러그인에도 함께 싣는다

# 엔진 상태(`stoploop.py` 의 STATES)와 1대1이고, 맨 앞 「아이디어」만 그 앞에 있다 —
# 승격 전이라 러너가 집어가지 않는다(`CLAUDE.md` §5, 기록 34 정정).
COLUMNS = ["아이디어", "대기", "진행", "검토", "보류", "완료"]

# 11개 스테이지를 다섯 국면으로 묶는다. 칸을 늘리지 않는 이유는 칸이 엔진 상태와
# 1대1이어야 하기 때문이다 — 국면은 「진행」 안의 위치일 뿐이라 카드가 보인다.
PHASES = ["분석", "설계", "구현", "검증", "인계"]
STAGE_PHASE = {"01": "분석", "02": "분석", "03": "분석", "03a": "분석", "04": "분석",
               "05": "설계", "05u": "설계", "06": "설계",
               "07": "구현",
               "08": "검증", "09": "검증",
               "10": "인계", "11": "인계",
               "01+03": "분석", "02+06": "설계"}   # 규모 S 의 묶인 세션(runner.MERGED_LABEL)


def phase_of(단계):
    """`단계:` 줄(예: 「08 품질 확인 · 2회차」)에서 국면을 뽑는다. 모르면 None."""
    head = 단계.split()[0] if 단계.strip() else ""
    return STAGE_PHASE.get(head)


def front_matter(path):
    """맨 앞 `---` 블록을 사전으로. 없으면 빈 사전."""
    out = {}
    with open(path, encoding="utf-8") as f:
        if f.readline().strip() != "---":
            return out
        for line in f:
            if line.strip() == "---":
                break
            _머리말_줄(line, out)
    return out


def _머리말_줄(line, out):
    """머리말 한 줄 `열쇠: 값` 을 사전에 담는다."""
    key, sep, value = line.partition(":")
    if sep:
        # 값 뒤 빈칸 둘 이상에 이어 나오는 `#` 부터는 설명이다 (runner.py 의 _head_value 와 같은 규칙)
        value = re.sub(r"\s{2,}#.*$", "", value)
        out[key.strip()] = value.strip().strip('"').strip("'")


def remote_front_matter(text):
    """원격에서 읽은 글의 머리말. 첫 줄이 `---` 가 아니거나 닫는 `---` 가 없으면 None(깨짐)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    out = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return out
        _머리말_줄(line, out)
    return None


def title(path):
    """첫 `# ` 제목. 없으면 파일 이름."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("# "):
                return line[2:].strip()
    return os.path.basename(path)


def elapsed(시작, 누적="", 상태="진행"):
    """진행한 시간을 사람 말로 — **멈춘 시간은 빼고** 센다.

    `누적` 은 끝난 진행 구간들의 합(분)이고, `시작` 은 지금 구간의 시작이다.
    진행 중이면 누적에 지금 구간을 더하고, 멈춰 있으면 누적만 보인다.
    """
    try:
        minutes = int(누적 or 0)
    except ValueError:
        minutes = 0
    읽음 = False
    if 상태 == "진행":
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
            try:
                began = dt.datetime.strptime(시작.strip(), fmt)
            except ValueError:
                continue
            minutes += max(0, int((dt.datetime.now() - began).total_seconds() // 60))
            읽음 = True
            break
    if not 읽음 and not str(누적).strip():
        return ""                      # 잴 근거가 없으면 아무것도 보이지 않는다
    word = "째" if 상태 == "진행" else " 진행 (멈춤 제외)"
    if minutes < 60:
        return "%d분%s" % (minutes, word)
    return "%d시간 %d분%s" % (minutes // 60, minutes % 60, word)


# 화면 이름 표 — 사이드바·제목·명령 팔레트·돌아가기 고리·빈 문구가 모두 여기서 읽는다(ISSUE-ui-11-terms-2026-11-23).
# 그리는 함수가 부를 때마다 읽는다. 주소(`/`·`/timeline`·`/signals`)와 읽는 열쇠는 이 표와 무관하다.
# 맨 위 메뉴의 다섯 화면(2026-12-09, 승인된 목업): home(`/`)·map(`/map`)·work(`/work`)·todo(`/todo`)·wf(`/workflow`). 옛 화면 주소는 그대로 열린다.
화면이름 = {"home": "전체 현황", "search": "검색", "timeline": "타임라인", "usage": "사용량·품질", "retro": "워크플로우 회고", "improve": "개선 후보",
         "todo": "내 할 일", "board": "보드", "cards": "카드 목록", "features": "기능 진척", "graph": "연관 지도", "scenario": "시나리오 상세",
         "map": "프로젝트 지도", "work": "작업", "wf": "워크플로우 개선"}
# 개선 종류의 보이는 글 — 산출물 절 제목을 읽는 열쇠(`IMPROVE_KINDS`)와 탭 주소 `k=` 값은 옛 글자 그대로이고 화면에 낼 때만 거친다.
개선_보임 = {"선택 사항": "권고", "이연 후보": "미룬 일", "사람 결정 미결": "결정 대기", "되풀이 신호": "반복 지적", "회고 몫": "회고 제안"}


def _종류_글(종류):
    return 개선_보임.get(종류, 종류)


def _기기_글(값):
    """기기 이름을 화면에 낼 때만 — 자료 값 「기기 모름」은 거르기·정렬이 비교하므로 그대로 두고 보이는 글만 바꾼다."""
    return str(값).replace("기기 모름", "기기 기록 없음")


def _화면들_채우기(page):
    """틀 안의 `@@NAMES@@` 자리(명령 팔레트 화면 목록)를 지금의 이름 표로 채운다."""
    return page.replace("@@NAMES@@", json.dumps(화면이름, ensure_ascii=False).replace("<", "\\u003c"))


# 러너가 도는 동안 한 줄씩 쌓는 폴더 (ISSUE-live-view-2026-09-20). 러너의 `LIVE_DIR` 과 같은
# 경로이고, 파일 이름은 「저장소 이름 두 밑줄 이슈 이름」이다. 시험이 임시 폴더로 바꿔 끼운다.
LIVE_DIR = os.path.expanduser("~/.stop-loop/live")


def last_live_line(backlog, file):
    """진행 카드의 실시간 줄 파일에서 맨 끝 한 줄. 없거나 못 읽으면 빈 문자열."""
    try:
        return _실시간_줄(os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(backlog)))), file)
    except TypeError:
        return ""


def _실시간_줄(repo, file):
    try:
        name = "%s__%s.log" % (repo, os.path.splitext(file)[0])
        with open(os.path.join(LIVE_DIR, name), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 8192))
            rows = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return ""
    return next((x.strip() for x in reversed(rows) if x.strip()), "")


# ── 멈춘 카드 경보 (ISSUE-sc02-e9-stalled-alarm-2026-11-20) ──
# 단계 상한은 `bin/runner.py:414-423` 과 같은 값이다 — 바꿀 때 두 곳을 함께 고친다(시험 S-01 이 러너 값과 같은지 본다).
SILENCE, HARD = 300, 1800
LIMITS = {"05": (600, 3600), "07": (600, 3600), "08": (900, 5400)}
MODELS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "workflows", "stop-loop", "models.json")


def _양의정수(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def stage_limit_table(project):
    """{단계 번호: (침묵 초, 시간 초)} — 러너 `load_models` 와 같은 두 파일·차례·거르기. 나중 파일의 유효한 표가 앞 표를 통째로 대신한다."""
    table = {}
    for src in (MODELS_FILE, None):
        try:
            if src is None:
                lim = _유효_설정(project).get("stageLimits")          # 원격 끝에서 읽은 설정이 있으면 그것, 없으면 사본
            else:
                with open(src, encoding="utf-8") as f:
                    lim = json.load(f).get("stageLimits")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(lim, dict):
            ok = {k: (v["silence"], v["hard"]) for k, v in lim.items()
                  if isinstance(v, dict) and all(_양의정수(v.get(x)) for x in ("silence", "hard"))}
            if ok:
                table = ok
    return table


def limits_for(table, 단계):
    """(번호 또는 None, 침묵, 시간, 단계 모름). `단계:` 앞 낱말(`01+03` 은 `+` 앞)이 번호. 모르면 표와 기본값 가운데 가장 긴 상한."""
    head = 단계.split()[0] if 단계.strip() else ""
    num = head.split("+")[0]
    if num in STAGE_PHASE:
        sil, hard = table.get(num) or LIMITS.get(num, (SILENCE, HARD))
        return num, sil, hard, False
    every = list(table.values()) + list(LIMITS.values()) + [(SILENCE, HARD)]
    return None, max(x[0] for x in every), max(x[1] for x in every), True


def live_last_time(backlog, file):
    """실행 기록 마지막 줄 맨 앞의 시각. 파일이 없거나 시각을 못 읽으면 None."""
    line = last_live_line(backlog, file)
    try:
        return dt.datetime.fromisoformat(line.split()[0])
    except (IndexError, ValueError):
        return None


def process_lines():
    """이 기계 프로세스 목록의 줄들. 읽지 못했거나 비면 None."""
    try:
        r = subprocess.run(["ps", "-A", "-o", "command="], capture_output=True, encoding="utf-8", errors="replace", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = r.stdout.splitlines() if r.returncode == 0 else []
    return lines or None


프로세스_기억 = {"줄": None, "때": None}     # 원격바퀴가 주기적으로 읽어 두는 이 기기 프로세스 목록 — 화면 요청은 `ps` 를 띄우지 않고 이것만 읽는다
PROCESS_FRESH_SEC = 180                     # 이보다 오래된 목록은 「아직 모름」이다(원격바퀴 주기 60초의 세 배)
_프로세스_잠금 = threading.Lock()


def 프로세스_새로(now=None):
    """이 기기 프로세스 목록을 다시 읽어 `프로세스_기억` 에 둔다 — 원격바퀴와 시험이 부른다. 화면 요청 길에서는 부르지 않는다."""
    줄 = process_lines()
    with _프로세스_잠금:
        프로세스_기억.update(줄=줄, 때=now or dt.datetime.now())


_요청길 = threading.local()     # 보드 서버의 요청 실(GET·POST)이 처리하는 동안 참 — `do_GET`·`do_POST` 가 걸고 푼다


def _요청_중():
    """지금 실이 보드 서버의 요청(화면 GET 이든 쓰기 POST 든)을 처리하는 중인가."""
    return bool(getattr(_요청길, "중", False))


def 프로세스_기억_읽기(now=None):
    """`(줄, 때)` — 읽은 지 `PROCESS_FRESH_SEC` 안이면 그 값, 아니면 `(None, None)`(아직 모름)."""
    now = now or dt.datetime.now()
    with _프로세스_잠금:
        줄, 때 = 프로세스_기억["줄"], 프로세스_기억["때"]
    if 때 is None or (now - 때).total_seconds() > PROCESS_FRESH_SEC:
        return None, None
    return 줄, 때


def runner_alive(lines, file):
    """그 카드의 러너가 살아 있나. 목록을 못 읽었으면 None. 러너 줄은 「파이썬 runner.py … 카드 파일」 모양이다 —
    `bin/dispatch.py:526`. claude 세션·셸 줄에 `runner.py` 글자가 들어 있어도 첫 낱말이 파이썬이 아니면 치지 않는다."""
    if not lines:
        return None
    for line in lines:
        w = line.split()
        if (len(w) >= 3 and os.path.basename(w[0]).lower().startswith("python") and os.path.basename(w[1]) == "runner.py"
                and any(os.path.basename(x) == file for x in w[2:])):
            return True
    return False


def _done_key(card):
    """완료 카드 정렬 열쇠(오름차순): 갱신 늦은 순 → 시작 늦은 순 → 파일 이름. 못 읽으면 각 단계의 맨 뒤."""
    try:
        d = dt.datetime.strptime(card["갱신"], "%Y-%m-%d")
    except ValueError:
        return (1, 0, 1, 0, card["file"])
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            s = dt.datetime.strptime(card["시작"], fmt)
        except ValueError:
            continue
        return (0, -d.timestamp(), 0, -s.timestamp(), card["file"])
    return (0, -d.timestamp(), 1, 0, card["file"])


def list_value(value):
    """머리말 값 하나를 목록으로. 쉼표로 나누고 빈칸을 떼며 `—`·`-`·빈 조각은 버린다."""
    return [x for x in (p.strip() for p in value.split(",")) if x and x not in ("—", "-")]


def _머리말_json(value, kind):
    """머리말 한 줄의 JSON 값. `kind`(list·dict) 모양이 아니거나 깨졌으면 그 종류의 빈 값."""
    try:
        got = json.loads(value) if value else None
    except ValueError:
        got = None
    return got if isinstance(got, kind) else kind()


def _카드_만들기(file, title, fm, 마지막줄="", 사람분=None):
    return {"file": file, "title": title,
            "상태": fm.get("상태", "대기"), "크기": fm.get("크기", ""),
            "갱신": fm.get("갱신", ""), "멈춘이유": fm.get("멈춘이유", ""),
            "단계": fm.get("단계", ""), "시작": fm.get("시작", ""), "차례": fm.get("차례", "").strip(),
            "누적": fm.get("누적", ""),
            "시나리오": fm.get("시나리오", "").strip(), "요소": list_value(fm.get("요소", "")),
            "인수조건": list_value(fm.get("인수조건", "")),
            "완료기준": list_value(fm.get("완료기준", "")), "선행": list_value(fm.get("선행", "")),
            "돈기계": fm.get("돈기계", ""), "기기": fm.get("기기", ""), "기능": list_value(fm.get("기능", "")),
            "멈춘종류": fm.get("멈춘종류", ""), "정할것": [x for x in _머리말_json(fm.get("정할것"), list) if isinstance(x, dict)], "요청결과": _머리말_json(fm.get("요청결과"), dict) or None,
            "마지막줄": 마지막줄, "사람분": 사람분}


def _줄_세우기(cards):
    """완료만 갱신 내림차순으로 줄 세운다. 다른 칸은 파일 이름 순 그대로 (이슈 ISSUE-board-done-order)."""
    cards = sorted(cards, key=lambda c: c["file"])
    return [c for c in cards if c["상태"] != "완료"] + sorted(
        (c for c in cards if c["상태"] == "완료"), key=_done_key)


def human_minutes(path):
    """본문 `## 사람이 하면` 절의 첫 비지 않은 줄이 아라비아 숫자 바로 뒤 「분」으로 시작할 때만 그 숫자. 아니면 None."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    return _사람분_줄들(lines)


def _사람분_줄들(lines):
    inside = False
    for l in lines:
        if l.startswith("## "):
            if inside:
                return None
            inside = l[3:].strip() == "사람이 하면"
        elif inside and l.strip():
            m = re.match(r"^(\d+)분", l.strip())
            return int(m.group(1)) if m else None
    return None


def 폴더_안(폴더, path):
    """`path` 를 심볼릭 링크까지 풀어도 `폴더` 안인가."""
    base = os.path.realpath(폴더)
    real = os.path.realpath(path)
    return real == base or real.startswith(base + os.sep)


def 카드_경로(project, 파일, 폴더="backlog"):
    """`docs/<폴더>/<파일>`(작업 카드는 backlog, 할 일 카드는 todo) — 카드 파일을 이름으로 여는 모든 길이 이것을 쓴다. 링크를 풀어 폴더 밖이면(바깥을 가리키는 링크·`..`)
    폴더 안의 없는 하위 폴더 자리를 돌려준다 — 읽기는 「없음」, 쓰기는 실패가 되어 바깥 파일을 읽지도 쓰지도 않는다."""
    폴더 = os.path.join(project, "docs", 폴더)
    path = os.path.join(폴더, 파일)
    return path if 폴더_안(폴더, path) else os.path.join(폴더, ".폴더-밖-링크-막음", os.path.basename(파일))


def read_cards(backlog):
    cards = []
    for path in sorted(glob.glob(os.path.join(backlog, "*.md"))):
        if os.path.basename(path).startswith("_"):
            continue            # `_템플릿.md` 처럼 밑줄로 시작하면 작업이 아니다
        if not 폴더_안(backlog, path):
            continue            # 폴더 밖을 가리키는 심볼릭 링크는 카드가 아니다 — 바깥 파일이 화면에 읽히지 않게
        fm = front_matter(path)
        cards.append(_카드_만들기(
            os.path.basename(path), title(path), fm,
            last_live_line(backlog, os.path.basename(path)) if fm.get("상태", "대기") == "진행" else "",
            human_minutes(path)))
    return _줄_세우기(cards)


_시나리오이름 = re.compile(r"^(SC-\d{2})-.*\.md$")
_시나리오상태 = ("초안", "확정", "구현 중", "완료")
_기준절 = ("인수 조건", "완료 기준")      # `bin/endreport.py` 의 `_절` 과 같은 목록 — 바꿀 때 두 곳을 함께 고친다


def read_scenarios(plan_dir):
    """`docs/plan/SC-nn-*.md` 마다 시나리오 하나. 폴더가 없으면 빈 목록. 못 읽으면 번호와 오류만 갖는다."""
    out = []
    for path in sorted(glob.glob(os.path.join(plan_dir, "SC-*.md"))):
        m = _시나리오이름.match(os.path.basename(path))
        if not m:
            continue
        s = _시나리오_빈것(m.group(1), os.path.basename(path))
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        except (OSError, UnicodeDecodeError):
            s["오류"] = "시나리오 파일을 읽지 못했다"
            out.append(s)
            continue
        _시나리오_풀기(s, lines)
        out.append(s)
    return sorted(out, key=lambda s: s["번호"])


_시나리오_저장 = {}                                    # {(프로젝트, 원격 끝): 시나리오 목록} — 끝이 같으면 거울을 다시 읽지 않는다


def _거울_시나리오(project):
    """거울 끝의 `docs/plan/SC-*.md` 로 만든 시나리오 목록. 거울에서 못 읽으면 None."""
    pic = REMOTE.get(os.path.abspath(project)) or {}
    mirror = _거울_경로(project)
    if pic.get("없음") or not pic.get("끝") or not os.path.isdir(mirror):
        return None
    열쇠 = (os.path.abspath(project), pic["끝"])
    if 열쇠 in _시나리오_저장:
        return copy.deepcopy(_시나리오_저장[열쇠])
    try:
        r = subprocess.run(["git", "-C", mirror, "-c", "core.quotepath=false", "ls-tree", "-z", "--name-only", pic["끝"], "--", "docs/plan/"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return None
        names = [n for n in sorted(os.path.basename(x) for x in r.stdout.split("\0") if x) if _시나리오이름.match(n)]
        글들 = _묶음_읽기(mirror, ["%s:docs/plan/%s" % (pic["끝"], n) for n in names])
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    out = []
    for n in names:
        s = _시나리오_빈것(_시나리오이름.match(n).group(1), n)
        text = 글들.get("%s:docs/plan/%s" % (pic["끝"], n))
        if text is None:
            s["오류"] = "시나리오 파일을 읽지 못했다"
        else:
            _시나리오_풀기(s, text.splitlines())
        out.append(s)
    out = sorted(out, key=lambda s: s["번호"])
    _시나리오_저장[열쇠] = copy.deepcopy(out)
    return out


def 시나리오들(project):
    """프로젝트의 시나리오 목록 — 그림에 끝이 있고 거울에서 읽히면 거울 끝의 것, 아니면 작업 사본 `docs/plan/` 의 것."""
    got = _거울_시나리오(project)
    return got if got is not None else read_scenarios(os.path.join(project, "docs", "plan"))


def _시나리오_빈것(번호, file):
    return {"번호": 번호, "이름": "", "상태": "상태 모름", "요소": set(), "카드아님": set(), "오류": "", "남은질문": [],
            "file": file, "완료기준": {}, "없어짐": set(), "요소이름": {}, "선행": {}}


def _시나리오_풀기(s, lines):
    """시나리오 글 줄들을 읽어 `s`(`_시나리오_빈것`)를 채운다 — 파일에서 읽든 거울에서 읽든 같은 사전이 된다."""
    head = next((l[2:].strip() for l in lines if l.startswith("# ")), "")
    s["이름"] = head[len(s["번호"]):].strip() if head.startswith(s["번호"] + " ") else head
    in_elements = ask = in_criteria = False
    pre_col = None                                  # 요소 표 머리에서 찾은 「선행」 칸 자리
    for i, l in enumerate(lines):
        if l.startswith("## "):
            in_elements = l[3:].strip() == "요소"
            in_criteria = l[3:].strip() in _기준절
            ask = l[3:].strip() == "확인 필요"
            continue
        if ask:     # 질문 = 표 데이터 줄(머리줄·구분줄·자리표시·빈 칸 줄 뺀 것)과 `- ` 목록 줄
            c = _칸(l) if l.strip().startswith("|") else []
            if l.startswith("- ") and l[2:].strip():
                s["남은질문"].append(l[2:].strip())
            elif (c and not _표_구분줄.match(l) and "{" not in l and any(c)
                  and not (i + 1 < len(lines) and _표_구분줄.match(lines[i + 1]))):
                s["남은질문"].append(" · ".join(x for x in c if x))
        cells = _칸(l) if l.strip().startswith("|") else []
        if len(cells) >= 2 and cells[0] == "상태":
            s["상태"] = next((w for w in _시나리오상태 if cells[1].startswith(w)), cells[1])
        elif in_elements and cells and "선행" in cells:
            pre_col = cells.index("선행")
        elif in_elements and cells and re.fullmatch(r"E-\d+", cells[0]):
            s["요소"].add(cells[0])
            s["요소이름"][cells[0]] = cells[1] if len(cells) > 1 else ""
            cell = cells[pre_col] if pre_col is not None and pre_col < len(cells) else ""
            s["선행"][cells[0]] = [(m.group(1), "겹침" if m.group(2) else "결과물")
                                  for m in re.finditer(r"(E-\d+)(\s*\(겹침\))?", cell)]
            if any("(카드 아님)" in x for x in cells[1:]):
                s["카드아님"].add(cells[0])
            if any(x.startswith("없어짐") for x in cells[1:]):
                s["없어짐"].add(cells[0])
        elif in_criteria and len(cells) >= 2 and re.fullmatch(r"AC-\d+", cells[0]):
            s["완료기준"][cells[0]] = cells[1]


def card_marks(cards, scenarios):
    """카드마다 잘못된 입력 표시 글 목록 `{file: [글, …]}`. 시나리오가 없는 카드는 빈 목록."""
    by_no = {s["번호"]: s for s in scenarios}
    marks = {c["file"]: [] for c in cards}
    for c in cards:
        no = c["시나리오"]
        if not no:
            continue
        mine = marks[c["file"]]
        s = by_no.get(no)
        if s is None:
            mine.append("가리키는 시나리오 없음 (%s)" % no)
            continue
        if not s["오류"]:
            mine += ["가리키는 시나리오 없음 — 요소 %s" % e for e in c["요소"] if e not in s["요소"]]
        if not c["요소"]:
            mine.append("요소 번호 없음")
        old, new = c["인수조건"], c.get("완료기준", [])
        if not s["오류"] and s.get("완료기준"):
            mine += ["가리키는 완료 기준이 시나리오에 없음 — %s" % a for a in (new or old) if a not in s["완료기준"]]
        if not any(re.fullmatch(r"AC-\d+", a) for a in new or old):
            mine.append("완료 기준 번호 없음")
        elif old and new and set(old) != set(new):
            mine.append("완료 기준 번호가 옛 열쇠와 다름 (옛 %s · 새 %s)" % (", ".join(old), ", ".join(new)))
        same = [x for x in cards if x["시나리오"] == no]
        for p in c["선행"]:
            if not any(p in x["요소"] for x in same):
                mine.append("앞선 카드 없음 — %s" % p)
    for no in {c["시나리오"] for c in cards if c["시나리오"] in by_no}:
        same = [c for c in cards if c["시나리오"] == no]
        nxt = {c["file"]: [x["file"] for x in same for p in c["선행"] if p in x["요소"]] for c in same}

        def reaches(start):
            seen, todo = set(), list(nxt[start])
            while todo:
                f = todo.pop()
                if f == start:
                    return True
                if f not in seen:
                    seen.add(f)
                    todo += nxt[f]
            return False
        for c in same:
            if reaches(c["file"]):
                marks[c["file"]].append("앞선 관계가 고리를 이룸")
    return marks


def precedence(project, cards, scenarios):
    """시나리오마다 선행 그림 자료 — 요소마다 그 카드와 표시 글, 카드 사이 화살표 `{"앞", "뒤", "종류"}`.

    화살표의 출처는 요소 표 선행 칸(종류 정본)과 카드 머리말 `선행:`(결과물). 같은 카드 안은 잇지 않는다."""
    marks = card_marks(cards, scenarios)
    out = []
    for s in scenarios:
        same = [c for c in cards if c["시나리오"] == s["번호"]]
        held = lambda e: [c for c in same if e in c["요소"]]        # noqa: E731
        edges = {}
        for e, pres in s.get("선행", {}).items():
            for p, kind in pres:
                for later in held(e):
                    for early in held(p):
                        if early["file"] != later["file"]:
                            pair = (early["file"], later["file"])
                            edges[pair] = "겹침" if "겹침" in (kind, edges.get(pair)) else "결과물"
        for c in same:
            for p in c["선행"]:
                for early in held(p):
                    if early["file"] != c["file"]:
                        edges.setdefault((early["file"], c["file"]), "결과물")
        els = []
        for e in sorted(s["요소"], key=lambda x: int(x[2:])):
            texts = []
            for c in held(e):
                texts += [t for t in marks[c["file"]] if t.startswith("앞선") and t not in texts]
            texts += ["없는 요소 — %s" % p for p, _ in s.get("선행", {}).get(e, []) if p not in s["요소"]]
            els.append({"번호": e, "이름": s["요소이름"].get(e, ""), "카드아님": e in s["카드아님"], "없어짐": e in s["없어짐"],
                        "카드": [{"file": c["file"], "title": c["title"], "상태": c["상태"]} for c in held(e)], "표시": texts})
        out.append({"프로젝트": project, "시나리오": s["번호"], "이름": s["이름"], "오류": s["오류"], "요소": els,
                    "화살표": [{"앞": a, "뒤": z, "종류": k} for (a, z), k in sorted(edges.items())]})
    return out


def _기기들(cards):
    """진행 카드가 돌고 있는 기기 이름, 겹침 없이 카드 순서대로. 기기 정보가 없으면 「기기 모름」."""
    out = []
    for c in cards:
        if c["상태"] == "진행":
            d = c.get("도는 기계") or c.get("돈기계") or c.get("기기") or "기기 모름"
            if d not in out:
                out.append(d)
    return out


def scenario_progress(cards, s):
    """시나리오 하나의 요소 진행. 「(카드 아님)」·「없어짐」은 뺀다. 요소마다 정확히 한 상태로 센다.

    한 요소의 카드가 모두 완료면 완료, 아니면 완료 아닌 카드 가운데 보류 > 진행 > 검토 > 대기 > 아이디어.
    「요소가 완료」 규칙은 `bin/dispatch.py` 의 `_ready` 와 같다 — 바꿀 때 두 곳을 함께 고친다."""
    mine = [c for c in cards if c["시나리오"] == s["번호"]]
    count = {st: 0 for st in COLUMNS}
    none = 0
    skip = set(s.get("카드아님", ())) | set(s.get("없어짐", ()))
    elements = [e for e in s["요소"] if e not in skip]
    for e in elements:
        states = [c["상태"] for c in mine if e in c["요소"]]
        if not states:
            none += 1
        elif all(x == "완료" for x in states):
            count["완료"] += 1
        else:
            count[next(x for x in ("보류", "진행", "검토", "대기", "아이디어") if x in states)] += 1
    return {"수": count, "카드 없음": none, "카드 아님": len(set(s.get("카드아님", ())) & s["요소"]),
            "분모": len(elements), "퍼센트": count["완료"] * 100 // len(elements) if elements else None,
            "기기": _기기들(mine)}


def criteria_rows(cards, s):
    """완료 기준마다 한 줄 `{번호, 문장, 카드: [(제목, 상태)], 모두 완료, 결과}`. 결과는 끝 보고가 없으면 None."""
    mine = [c for c in cards if c["시나리오"] == s["번호"]]
    end = s.get("끝보고")
    rows = []
    for no, text in s.get("완료기준", {}).items():
        have = [c for c in mine if no in (c.get("완료기준") or c.get("인수조건", []))]
        rows.append({"번호": no, "문장": text if len(text) <= 40 else text[:40] + "…",
                     "카드": [(c["title"], c["상태"]) for c in have],
                     "모두 완료": bool(have) and all(c["상태"] == "완료" for c in have),
                     "결과": None if end is None else end.get(no, "완료 보고서에 없음")})
    return rows


_칸_클래스 = {"완료": "done", "진행": "doing", "보류": "hold", "멈춤": "stop", "아이디어": "idea", "없음": "none"}
_칸_모양 = {"완료": "완료", "진행": "진행", "검토": "진행", "대기": "진행", "아이디어": "아이디어", "카드 없음": "없음"}


def 요소_칸(cards, s):
    """시나리오 하나의 요소 칸 — 「(카드 아님)」·「없어짐」을 뺀 요소마다 하나, `E-` 숫자 순서.

    상태는 `scenario_progress` 를 그 요소 하나만 든 시나리오로 불러 얻는다(요소 상태 규칙을 한 곳에만 둔다).
    모양은 완료·진행(진행·검토·대기)·보류·멈춤(러너가 멈춘 보류)·아이디어·없음. 읽지 못한 시나리오는 빈 목록."""
    if s["오류"]:
        return []
    mine = [c for c in cards if c["시나리오"] == s["번호"]]
    skip = set(s.get("카드아님", ())) | set(s.get("없어짐", ()))
    out = []
    for e in sorted((x for x in s["요소"] if x not in skip), key=lambda x: int(x[2:])):
        p = scenario_progress(cards, {**s, "요소": {e}})
        상태 = "카드 없음" if p["카드 없음"] else next(k for k, n in p["수"].items() if n)
        have = sorted((c for c in mine if e in c["요소"]), key=lambda c: c["file"])
        정한 = [c for c in have if 상태 == "완료" or c["상태"] == 상태]
        모양 = "멈춤" if 상태 == "보류" and any(러너가_멈춤(c) for c in have) else "보류" if 상태 == "보류" else _칸_모양[상태]
        까닭 = next((c["멈춘이유"].strip() for c in 정한 if c["멈춘이유"].strip()), "까닭 없음") if 상태 == "보류" else ""
        out.append({"요소": e, "이름": s["요소이름"].get(e, ""), "상태": 상태, "모양": 모양,
                    "카드": 정한[0] if 정한 else None, "카드들": have, "까닭": 까닭})
    return out


def waiting_rows(cards, s):
    """선행 때문에 기다리는 카드 `[(제목, ["E-3 완료를 기다림", …])]`. 완료가 아닌 카드만."""
    mine = [c for c in cards if c["시나리오"] == s["번호"]]

    def done(e):
        have = [c for c in mine if e in c["요소"]]
        return bool(have) and all(c["상태"] == "완료" for c in have)
    out = []
    for c in mine:
        if c["상태"] == "완료":
            continue
        wait = ["%s 완료를 기다림" % e for e in c["선행"] if not done(e)]
        if wait:
            out.append((c["title"], wait))
    return out


# ── 계획 대비 (ISSUE-sc02-e7-plan-vs-actual-2026-11-20) ──
def _시각들(text):
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def _숫자(text):
    t = str(text).strip()
    return int(t) if re.fullmatch(r"\d+", t) else None


def actual_minutes(card, now=None):
    """카드의 실제 진행 시간(분) — 누적 + (진행이면) 지금 구간. 멈춘 시간은 빠진다. `elapsed` 와 같은 셈이니 바꿀 때 두 곳을 함께 고친다."""
    # ponytail: elapsed 는 글을 내고 이쪽은 숫자를 낸다 — 합치지 않고 두 곳을 함께 고친다
    m = _숫자(card["누적"]) or 0
    if card["상태"] == "진행":
        began = _시각들(card["시작"])
        if began:
            m += max(0, int(((now or dt.datetime.now()) - began).total_seconds() // 60))
    return m


def size_estimate(cards, card):
    """같은 크기 완료 카드(자기 뺀)들의 누적 중앙값. `{"분", "표본", "뺀", "까닭"}`. 표본이 없으면 분이 None."""
    if card["크기"] not in ("S", "M", "L"):
        return {"분": None, "표본": 0, "뺀": 0, "까닭": "크기가 S·M·L 이 아님"}
    same = [c for c in cards if c["file"] != card["file"] and c["크기"] == card["크기"] and c["상태"] == "완료"]
    vals = [v for v in (_숫자(c["누적"]) for c in same) if v is not None]
    if not vals:
        return {"분": None, "표본": 0, "뺀": len(same), "까닭": "같은 크기 완료 카드 0장"}
    return {"분": int(statistics.median(vals) + 0.5), "표본": len(vals), "뺀": len(same) - len(vals), "까닭": ""}


def _분글(m):
    return "%d분" % m if m < 60 else "%d시간 %d분" % (m // 60, m % 60)


def _넘김(cards, c, now=None):
    e = size_estimate(cards, c)["분"]
    return c["상태"] == "진행" and e is not None and actual_minutes(c, now) >= e


_묶음이름 = ("오늘", "내일", "이번 주", "그 뒤", "예상치 없음")


def due_groups(cards, now=None):
    """진행 카드만 예상 완료 때(지금 + 크기 예상 − 실제)로 묶는다. `[(묶음, [(카드, 넘김)])]`. 넘김 카드는 「오늘」 맨 위."""
    now = now or dt.datetime.now()
    today = now.date()
    sunday = today + dt.timedelta(days=6 - today.weekday())
    out = {k: [] for k in _묶음이름}
    for c in cards:
        if c["상태"] != "진행":
            continue
        e = size_estimate(cards, c)["분"]
        if e is None:
            out["예상치 없음"].append((c, False))
            continue
        left = e - actual_minutes(c, now)
        d = (now + dt.timedelta(minutes=max(left, 0))).date()
        k = ("오늘" if left <= 0 or d == today else "내일" if d == today + dt.timedelta(days=1)
             else "이번 주" if d <= sunday else "그 뒤")
        out[k].append((c, left <= 0))
    out["오늘"].sort(key=lambda x: not x[1])
    return [(k, out[k]) for k in _묶음이름]


def plan_sums(cards, mine):
    """시나리오 조각의 합 줄 셋. 끝난 카드는 예상(또는 사람분)과 누적이 모두 있을 때만 두 합에 함께 든다."""
    done = [c for c in mine if c["상태"] == "완료"]
    est = [(size_estimate(cards, c)["분"], _숫자(c["누적"])) for c in done]
    est = [x for x in est if x[0] is not None and x[1] is not None]
    hum = [(c.get("사람분"), _숫자(c["누적"])) for c in done if c.get("사람분") is not None and _숫자(c["누적"]) is not None]
    tail = "(예상이나 누적이 없어 뺀 카드 %d장)"
    return ["끝난 카드 크기 예상 합 %s 대 실제 %s %s" % (_분글(sum(x for x, _ in est)), _분글(sum(y for _, y in est)), tail % (len(done) - len(est))),
            "사람이 하면 합 %s 대 실제 %s %s" % (_분글(sum(x for x, _ in hum)), _분글(sum(y for _, y in hum)), tail % (len(done) - len(hum))),
            remaining_text(cards, mine).replace("남은 시간(예상)", "남은 카드 크기 예상 합", 1).replace("—", "남은 카드 없음")]


def remaining_text(cards, mine):
    """남은(완료 아닌) 카드의 크기 예상 합 — 「남은 예상 N분 (예상 없는 카드 K장)」. 남은 카드가 없으면 「—」."""
    left = [c for c in mine if c["상태"] != "완료"]
    if not left:
        return "—"
    es = [size_estimate(cards, c)["분"] for c in left]
    return "남은 시간(예상) %s (예상 없는 카드 %d장)" % (_분글(sum(e for e in es if e is not None)), es.count(None))


def plan_line(cards, c, now=None):
    """카드 타일 계획 줄 글."""
    e, a = size_estimate(cards, c), actual_minutes(c, now)

    def diff(label, est):
        d = a - est
        return "%s %s" % (label, "예상과 같음" if d == 0 else "%s %s" % (_분글(abs(d)), "늦음" if d > 0 else "빠름"))
    if e["분"] is None:
        bits = ["크기 예상치 없음 — " + e["까닭"]]
    else:
        bits = ["크기 예상 %s (표본 %d장 · 중앙값%s)" % (_분글(e["분"]), e["표본"], " · 뺀 카드 %d장" % e["뺀"] if e["뺀"] else "")]
    bits += ["사람이 하면 %d분 (카드에 적힌 분 · 표본 1장)" % c.get("사람분") if c.get("사람분") is not None else "사람이 하면 예상치 없음",
             "실제 " + _분글(a)]
    if e["분"] is not None:
        bits.append(diff("크기 예상보다", e["분"]).replace("보다 예상과 같음", "과 같음"))
    if c.get("사람분") is not None:
        bits.append(diff("사람이 하면보다", c.get("사람분")).replace("보다 예상과 같음", "과 같음"))
    return " · ".join(bits)


def scenario_groups(cards, scenarios):
    """묶음 목록 `[(머리 글, [카드, …])]`. 시나리오마다 하나, 마지막은 묶이지 않은 카드."""
    known = {s["번호"] for s in scenarios}
    groups = []
    for s in scenarios:
        mine = [c for c in cards if c["시나리오"] == s["번호"]]
        head = "%s %s — %s · 완료 %d / %d" % (
            s["번호"], s["이름"], s["상태"], len([c for c in mine if c["상태"] == "완료"]), len(mine))
        head = head.replace("%s  —" % s["번호"], "%s —" % s["번호"])
        if s["오류"]:
            head += " · " + s["오류"]
        groups.append((head, mine))
    loose = [c for c in cards if c["시나리오"] not in known]
    groups.append(("시나리오에 묶이지 않은 카드 (%d)" % len(loose), loose))
    return groups

# ── 내가 할 일 — 옛 이름 사람 차례 (ISSUE-sc01-e5-human-turn-2026-10-02) ──
# 러너의 `STATUS_DIR` 과 같은 경로. HUMAN_DIR 은 따라가기가 직전 목록을 저장하는 자리다. 시험이 바꿔 끼운다.
STATUS_DIR = os.path.expanduser("~/.stop-loop/status")
HUMAN_DIR = os.path.expanduser("~/.stop-loop/human")
_모름 = "생긴 때 모름"


def _생긴때(project, card):
    """요약의 `updated` (요약 state 가 카드 상태와 맞을 때만) → 카드 갱신 → 「생긴 때 모름」."""
    want = {"검토": "review", "보류": "blocked"}.get(card["상태"])
    name = "%s__%s.json" % (os.path.basename(project), os.path.splitext(card["file"])[0])
    try:
        with open(os.path.join(STATUS_DIR, name), encoding="utf-8") as f:
            s = json.load(f)
        if s.get("state") == want and s.get("updated"):
            return str(s["updated"])
    except (OSError, ValueError, AttributeError):
        pass
    return card["갱신"] or _모름


END_REPORT = "끝보고-%s.md"      # `bin/endreport.py` 가 쓰고 여기서 읽는다. `SC-` 로 시작하지 않아 시나리오로 안 읽힌다
_다룬카드 = "다룬 카드:"


def end_report_cards(plan_dir, 번호):
    """끝 보고가 다룬 카드 파일 집합. 파일이 없거나 「다룬 카드:」 줄을 못 읽으면 None."""
    try:
        with open(os.path.join(plan_dir, END_REPORT % 번호), encoding="utf-8") as f:
            for l in f.read().splitlines():
                if l.startswith(_다룬카드):
                    return {x.strip() for x in l[len(_다룬카드):].split(",") if x.strip()}
    except (OSError, UnicodeDecodeError):
        pass
    return None


def end_report_results(plan_dir, 번호):
    """끝 보고 「## 완료 기준 확인」 표의 `{기준 번호: 결과 글}`. 파일이 없거나 못 읽으면 None."""
    try:
        with open(os.path.join(plan_dir, END_REPORT % 번호), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    out, on = {}, False
    for l in lines:
        if l.startswith("## "):
            on = l[3:].strip() == "완료 기준 확인"
        elif on and l.strip().startswith("|"):
            c = _칸(l)
            if len(c) >= 2 and re.fullmatch(r"AC-\d+", c[0]):
                out[c[0]] = c[1]
    return out


def _date(v):
    """`YYYY-MM-DD` 실재 날짜면 그 글자, 아니면 None. 형식 아닌 값은 조용히 무시한다."""
    try:
        return v if dt.datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d") == v else None
    except ValueError:
        return None


def _절_글(path, 제목):
    """`## <제목>` 절의 글 — HTML 주석을 빼고 앞뒤 공백을 걷은 것. 절이 없으면 빈 글."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"^## %s[ \t]*\n(.*?)(?=^## |\Z)" % re.escape(제목), text, re.S | re.M)
    return re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip() if m else ""


def 할일_조치_가능(c):
    """보드에서 끝냄·미루기·취소를 할 수 있는 할 일 카드인가 — 직접 할 일이고 아직 끝·취소가 아니다. 머리말 사전과 `read_todo_cards` 카드 모두 받는다."""
    return c.get("종류") == "직접" and c.get("상태") not in ("끝", "취소")


def read_todo_cards(todo_dir):
    """`docs/todo/*.md`(밑줄 시작은 틀이라 건너뜀)를 카드 사전 목록으로. 폴더가 없으면 빈 목록."""
    cards = []
    for path in sorted(glob.glob(os.path.join(todo_dir, "*.md"))):
        if os.path.basename(path).startswith("_"):
            continue
        try:
            fm = front_matter(path)
            empty = not _절_글(path, "답" if fm.get("종류") == "고객 답" else "결과")
            할일 = _절_글(path, "할 일") if fm.get("종류") == "직접" else ""
            t = title(path)
        except (OSError, UnicodeDecodeError):
            continue            # 읽을 수 없는 파일은 그 카드만 건너뛴다
        cards.append({"file": os.path.basename(path), "title": t, "종류": fm.get("종류", ""),
                      "상태": fm.get("상태", ""), "담당": fm.get("담당", ""), "기한": fm.get("기한", ""),
                      "다음 확인": fm.get("다음 확인", ""), "막는 것": list_value(fm.get("막는 것", "")),
                      "갱신": fm.get("갱신", ""), "결과 빔": empty, "할 일": 할일})
    return cards


def todo_turns(cards, today, project):
    """할 일 카드 중 조건에 걸린 것을 「내가 할 일」 항목으로. 걸린 조건은 한 줄에 쉼표로 잇는다."""
    name = os.path.basename(os.path.abspath(project))
    out = []
    for c in cards:
        기한, 확인 = _date(c["기한"]), _date(c["다음 확인"])
        why = []
        if c["종류"] == "직접" and c["상태"] in ("할 일", "진행"):
            why.append("직접 · %s" % c["상태"])
        if c["종류"] == "고객 답" and c["상태"] == "기다림" and 확인 and 확인 <= today:
            why.append("답 확인일 도래")
        if 기한 and 기한 < today and c["상태"] not in ("끝", "취소"):
            why.append("기한 지남")
        if 기한 and 기한 < today and c["결과 빔"]:
            why.append("결과 빔")
        if why:
            out.append({"열쇠": "%s:%s" % (c["종류"], c["file"]), "종류": c["종류"], "프로젝트": name, "시나리오": "",
                        "제목": c["title"], "기다리는 것": ", ".join(why), "생긴 때": c["갱신"] or _모름,
                        "열어 볼 곳": "../todo/" + c["file"], "알림": None, "할 일": c["할 일"], "조치": 할일_조치_가능(c)})
    return out


def todo_warnings(cards, backlog_dir):
    """`막는 것` 값 중 작업 카드(`docs/backlog/<값>.md`)도 관문 모양(`G7`)도 아닌 것이 있는 카드마다 경고 한 줄."""
    out = []
    for c in cards:
        gone = [v for v in c["막는 것"]
                if not re.match(r"^[A-Z]\d+$", v) and not os.path.isfile(os.path.join(backlog_dir, v + ".md"))]
        if gone:
            out.append("경고: 할 일 카드 %s 의 막는 것 %s 에 맞는 작업 카드가 없다" % (c["file"], ", ".join(gone)))
    return out


def 선언_조건(project, cards, sc):
    """내 할 일이 시나리오를 「완료 선언」으로 띄우는 조건 — 확정·구현 중이고 묶인 카드가 모두 완료이며 끝 보고가 그 카드들을 다룬다. 시나리오 화면의 단추도 같은 조건이다."""
    mine = [c for c in cards if c["시나리오"] == sc["번호"]]
    return bool(sc["상태"] in ("확정", "구현 중") and mine and all(c["상태"] == "완료" for c in mine)
                and end_report_cards(os.path.join(project, "docs", "plan"), sc["번호"]) == {c["file"] for c in mine})


def 미확인_기준(cards, sc):
    """확인 안 된 완료 기준 `[(번호, 글)]` — 시나리오 화면 완료 기준 표에서 판정이 「확인됨」이 아닌 것."""
    return [(r["번호"], sc["완료기준"].get(r["번호"], r["문장"])) for r in criteria_rows(cards, sc) if not r["모두 완료"]]


def 선언_폼(name, 번호, 이름, 미확인):
    """「완료 선언」 폼(그 자리에서 한 번 더 묻는다) — 시나리오 화면과 내 할 일 칸이 같은 값으로 그린다."""
    목록 = " / ".join("%s %s" % x for x in 미확인) or "확인 안 된 완료 기준 없음"
    물음 = "「%s」 시나리오를 완료로 선언한다 — 원격 저장소의 시나리오 문서 상태만 바꾼다. 확인 안 된 완료 기준: %s. 선언하겠습니까?" % (이름, 목록)
    return ('%s<input type="hidden" name="scenario" value="%s">%s</form>'
            % (_확인_폼("/p/%s/declare" % urllib.parse.quote(name, safe="")), html.escape(번호, quote=True), _확인_단추("완료 선언", 물음, "선언하기")))


검토요약 = {}               # {(프로젝트 절대 경로, 카드 파일): 요약} — 원격바퀴가 채운다. 파일로 남기지 않는다
요청_못올림 = {}             # {(프로젝트 절대 경로, 카드 파일): {"까닭", "때"}} — 단추로 보낸 요청을 원격에 못 올린 마지막 한 번. 올리면 지운다


def 보낸_요청(project, 카드, 돈기계=""):
    """그 카드에 대해 원격 끝에 있는 요청 파일(`요청`), 이 보드가 올리지 못한 마지막 요청(`요청실패`), 요청이 있으면 받을 기기(`돈기계`)의 배차 한 줄(`배차소식`)
    — 없는 것은 싣지 않는다. git 도 파일도 읽지 않고 메모리만 본다."""
    key = os.path.abspath(project)
    out = {"요청": ((REMOTE.get(key) or {}).get("요청") or {}).get(카드), "요청실패": 요청_못올림.get((key, 카드))}
    if out["요청"]:
        out["배차소식"] = 받는_배차_글(돈기계)
    return {k: v for k, v in out.items() if v}


def 받는_배차_판단(돈기계, now=None):
    """요청을 받을 기기의 배차 — `(막힘, 줄)`. 「저절로 이어받는다/받기를 기다린다」를 두고 볼지(`_시스템_넘김`)와 화면의 배차 한 줄(`받는_배차_글`)이
    이 한 판단에서 나온다 — 막힘이면 그 항목은 정할 것으로 올라가 시스템 칸에 「처리되지 않는다」가 찍히지 않는다.
    막힘은 그 기기의 배차가 꺼짐·멈춤·소식 없음인 것을 아는 때만 빈 글이 아니다:
    - 이 기기 — 메모리의 이 기기 상태(`이기기`), 아직 못 모았으면 배차 파일(`dispatch_lines` 첫 줄)
    - 다른 기기 — 테일넷으로 받은 그 기기 상태가 「동작 중」이고 낡지 않았으며 배차가 꺼짐·멈춤일 때만.
      「켜져 있으나 응답 없음」·「꺼져 있음」이거나 값이 없거나 낡았으면 모른다(막힘 아님 — 30분 기한만 걸린다)
    받을 기기를 모르면 `("", "")`. git 을 부르지 않는다."""
    이름 = _기기_이름(돈기계)
    if not 이름:
        return "", ""
    if 이기기.get("기기") and 이름 == _기기_이름(이기기["기기"]):
        글 = 배차_소식_글(이기기, now)
        if 글.startswith("소식 없음"):
            return "이 기기의 배차 " + 글, "이 기기의 배차 " + 글
        상태 = (이기기.get("배차") or {}).get("상태")
        if 상태 in ("꺼짐", "멈춤"):
            말 = "이 기기의 배차가 %s 있습니다" % ("꺼져" if 상태 == "꺼짐" else "멈춰")
            return 말, 말.replace(" 있습니다", " 있어 처리되지 않습니다")
        return "", "이 기기의 " + 글
    if not 이기기.get("기기") and 이름 == _기기_이름(this_machine_read()):
        첫 = dispatch_lines([], [], now)[0][0]
        말 = ("이 기기의 배차가 꺼져 있습니다" if 첫.startswith("배차 꺼짐") else "이 기기의 배차가 멈춰 있습니다" if "멈춤 파일" in 첫
             else "이 기기의 배차 상태를 못 읽었습니다" if "못 읽음" in 첫 else "")
        return 말, (말.replace(" 있습니다", " 있어 처리되지 않습니다") if 말 else "이 기기의 " + 첫)
    return _다른_기기_판단(이름, now)


def 받는_배차_글(돈기계, now=None):
    """요청을 받을 기기의 배차 한 줄(`받는_배차_판단` 의 줄). 받을 기기를 모르면 빈 글."""
    return 받는_배차_판단(돈기계, now)[1]


def _다른_기기_판단(이름, now=None):
    """다른 기기의 배차 `(막힘, 줄)` — 테일넷으로 받아 온 값이 「동작 중」이고 낡지 않았으면 그 값으로, 아니면 모른다고(아는 연결 상태를 덧붙여)."""
    상태 = next((v for k, v in 기기_전체_상태().items() if _기기_이름(k) == 이름 and v.get("연결")), None)
    모름 = "그 기기(%s)의 배차 상태는 아직 알 수 없음" % 이름
    if not 상태:
        return "", 모름
    연결 = 상태["연결"].get("상태")
    글 = 배차_소식_글(상태, now)
    if 연결 != "동작 중" or 글.startswith("소식 없음"):
        return "", "%s — %s" % (모름, 연결 if 연결 != "동작 중" else 글)
    배차 = (상태.get("배차") or {}).get("상태")
    if 배차 in ("꺼짐", "멈춤"):
        말 = "그 기기(%s)의 배차가 %s 있습니다" % (이름, "꺼져" if 배차 == "꺼짐" else "멈춰")
        return 말, 말.replace(" 있습니다", " 있어 처리되지 않습니다")
    return "", "그 기기(%s)의 %s" % (이름, 글)


def _다른_기기_배차_글(이름, now=None):
    """다른 기기의 배차 한 줄(`_다른_기기_판단` 의 줄)."""
    return _다른_기기_판단(이름, now)[1]


def 요청_기다림(요청, 결과):
    """보낸 요청을 받는 기기가 아직 처리하지 않았는가 — 요청 파일이 있고, 카드 `요청결과` 번호가 그 번호가 아니며 요청보다 늦게 쓰인 결과도 아닐 때.
    배차는 처리한 요청 파일을 지우지 않으므로 번호로 가른다. 때는 둘 다 `YYYY-MM-DDTHH:MM:SS` 라 글자 비교가 곧 시간 비교다."""
    if not 요청:
        return False
    결과 = 결과 or {}
    return 결과.get("번호") != 요청.get("번호") and str(결과.get("때") or "") < str(요청.get("때") or "")


def human_turns(cards, scenarios, project, todo=(), today=None):
    """사람이 움직여야 일이 가는 항목. 보류=멈춤, 검토=사람이 병합할 PR, 그리고 완료 선언 대기. 오래된 것이 위."""
    name = os.path.basename(os.path.abspath(project))
    out = []

    def add(종류, 시나리오, 제목, 기다림, 때, 곳, key, **더):
        out.append({"열쇠": "%s:%s" % (종류, key), "종류": 종류, "프로젝트": name, "시나리오": 시나리오,
                    "제목": 제목, "기다리는 것": 기다림, "생긴 때": 때, "열어 볼 곳": 곳, "알림": None, **더})

    for c in cards:
        if c.get("차례") == "러너":
            continue            # 러너가 움직일 차례(기준 가지를 기다림·자동 병합) — 칸반엔 남고 사람 차례만 아니다
        if c["상태"] == "보류":
            add("멈춤", c["시나리오"], c["title"], c["멈춘이유"] or "까닭을 읽지 못한 멈춤",
                _생긴때(project, c), "board.html" if c.get("원격만") else c["file"], c["file"],
                정할것=c.get("정할것") or [], 돈기계=c.get("돈기계", ""), 멈춘종류=c.get("멈춘종류", ""),
                요청결과=c.get("요청결과"), 단추=단추_종류(c), **보낸_요청(project, c["file"], c.get("돈기계", "")))
        elif c["상태"] == "검토":
            add("사람이 병합할 PR", c["시나리오"], c["title"], "PR 을 보고 병합한다",
                _생긴때(project, c), "board.html" if c.get("원격만") else c["file"], c["file"],
                검토="/p/%s/review?card=%s" % (urllib.parse.quote(name, safe=""), urllib.parse.quote(c["file"], safe="")),
                요약=검토요약.get((os.path.abspath(project), c["file"])), 요청결과=c.get("요청결과"), 돈기계=c.get("돈기계", ""),
                **보낸_요청(project, c["file"], c.get("돈기계", "")))
        elif c["상태"] == "아이디어" and not c["시나리오"] and not c.get("원격만"):
            add("올리기", "", c["title"], "대기로 올리면 배차가 집는다", _생긴때(project, c), c["file"], c["file"],
                크기=c["크기"], 기기=c["기기"])
    for sc in scenarios:
        mine = [c for c in cards if c["시나리오"] == sc["번호"]]
        if 선언_조건(project, cards, sc):
            때 = max((c["갱신"] for c in mine if c["갱신"]), default=_모름)
            기준 = criteria_rows(cards, sc)
            p = scenario_progress(cards, sc)
            add("완료 선언", sc["번호"], ("%s %s" % (sc["번호"], sc["이름"])).strip(),
                "완료 보고서를 보고 완료를 선언한다(시나리오 상태를 완료로)", 때, "../plan/" + END_REPORT % sc["번호"], sc["번호"],
                요소=(p["수"]["완료"], p["분모"]), 기준=(sum(1 for r in 기준 if r["모두 완료"]), len(기준)),
                **{"확인 안 됨": 미확인_기준(cards, sc), "시나리오 화면": "/p/%s/plan/%s" % (urllib.parse.quote(name, safe=""), urllib.parse.quote(sc["file"], safe=""))})
    out += todo_turns(todo, today or dt.date.today().isoformat(), project)
    # 생긴 때를 모르는 것은 맨 아래. 날짜 글자는 사전순이 곧 시간순이다.
    return sorted(out, key=lambda t: (t["종류"] == "올리기", t["생긴 때"] == _모름, t["생긴 때"]))


def render_turns_text(turns):
    if not turns:
        return "내가 할 일 없음"
    lines = ["내가 할 일 (%d)" % len(turns)]
    for t in turns:
        tail = " · 알림 못 띄움" if t.get("알림") is False else ""
        lines.append("  · %s · %s · %s — %s · %s · %s%s" % (
            t["프로젝트"], t["종류"], t["제목"], t["기다리는 것"], t["생긴 때"], t["열어 볼 곳"], tail))
    return "\n".join(lines)


def notify(title, body):
    """맥 알림 한 번. 제목·본문은 스크립트 글에 끼우지 않고 인자로 넘긴다. 실패는 예외 없이 False."""
    try:
        r = subprocess.run(["osascript", "-e", "on run argv",
                            "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
                            "-e", "end run", title, body], capture_output=True, timeout=10)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def record_resolved(project, turn, 자리=None):
    """해소된 항목 한 줄을 `사람손-<SC-nn>.md` 끝에 덧붙인다. `자리` 가 없으면 사본 `docs/plan/`(배차가 부르는 모양), 있으면 그 폴더. 실패하면 OSError."""
    plan = 자리 or os.path.join(project, "docs", "plan")
    os.makedirs(plan, exist_ok=True)
    path = os.path.join(plan, "사람손-%s.md" % turn["시나리오"])
    head = ""
    if not os.path.exists(path):
        head = ("# %s 사람 손 기록\n\n사람이 해야만 일이 간 행동을 한 줄씩 덧붙인다. 보드가 사라짐을 알아챈 때를 적는다.\n\n"
                % turn["시나리오"])
    셈 = turn.get("셈", "사람 손")
    if turn["종류"] == "완료 선언":      # 선언했을 때만 끝. 고치러 간 것(확정 그대로·카드가 늘어 내려감)은 사람 손
        now = [s for s in 시나리오들(project) if s["번호"] == turn["시나리오"]]
        셈 = "끝" if now and now[0]["상태"] == "완료" else "사람 손"
    what = turn["열어 볼 곳"] if turn["종류"] != "완료 선언" else turn["시나리오"]
    row = "- %s · %s · %s · %s — %s · 생긴 때 %s\n" % (
        dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), 셈, turn["종류"], what, turn["기다리는 것"], turn["생긴 때"])
    with open(path, "a", encoding="utf-8") as f:
        f.write(head + row)


def sync_turns(project, turns, 조용히=False, 기록=True):
    """직전 저장 목록과 비교한다. 새 열쇠는 알리고, 사라진 열쇠는 기록한다. 지금 목록에 알림 결과를 붙여 돌려준다.

    다른 기계 항목(`원격`)은 사라져도 이 기계 사람 손 기록에 쓰지 않고, 저장 파일이 없거나 `조용히` 인 바퀴에는 알리지 않고 기록만 한다.
    `기록` 이 거짓이면(보기 전용 프로젝트 사본) 사라진 항목도 사본에 쓰지 않는다 — 알림·저장 목록은 그대로."""
    path = os.path.join(HUMAN_DIR, os.path.basename(os.path.abspath(project)) + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if not isinstance(old, dict):
            old = {}
    except (OSError, ValueError):
        old = {}
        조용히 = True if not os.path.exists(path) else 조용히
    keep = {}
    for k, t in old.items():
        if k in {x["열쇠"] for x in turns}:
            continue
        try:
            if 기록 and t.get("시나리오") and not t.get("원격"):
                record_resolved(project, t, os.path.join(RESOLVED_DIR, _폴더이름(project)))   # 보드는 사본에 쓰지 않는다
        except OSError as e:
            print("사람 손 기록 실패 (다음 바퀴에 다시): %s" % e)
            keep[k] = t
    now = {}
    for t in turns:
        if t["열쇠"] in old:
            t["알림"] = old[t["열쇠"]].get("알림")
        elif t.get("원격") and 조용히:
            t["알림"] = None
        else:
            t["알림"] = notify("내가 할 일 — %s" % t["프로젝트"],
                              "%s · %s — %s" % (t["종류"], t["제목"], t["기다리는 것"]))
        now[t["열쇠"]] = t
    try:
        os.makedirs(HUMAN_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({**keep, **now}, f, ensure_ascii=False)
    except OSError as e:
        print("내가 할 일 저장 실패: %s" % e)
    return turns


def _막대(pct):
    """진행률 막대 `<span class="bar">` 안 인라인 너비 — 바깥 파일 없이 같은 HTML 안에서만 그린다."""
    return '<span class="bar"><span style="width:%d%%"></span></span> %s' % (
        pct or 0, "%d%%" % pct if pct is not None else "—")


def _표(head, rows):
    return ('<div class="progress"><table><tr>%s</tr>%s</table></div>\n'
            % ("".join("<th>%s</th>" % h for h in head), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % x for x in r) for r in rows)))


def render_text(cards, scenarios=()):
    lines = []
    for col in COLUMNS:
        mine = [c for c in cards if c["상태"] == col]
        lines.append("%s (%d)" % (col, len(mine)))
        for c in mine:
            mark = "  (규모 %s)" % c["크기"] if c["크기"] else ""
            why = "  — %s" % c["멈춘이유"] if c["멈춘이유"] else ""
            lines.append("  · %s%s%s" % (c["title"], mark, why))
            here = phase_of(c["단계"])
            if here:
                strip = " › ".join("[%s]" % p if p == here else p for p in PHASES)
                tail = [c["단계"]] + [x for x in (elapsed(c["시작"], c["누적"], c["상태"]),) if x]
                lines.append("      %s   %s" % (strip, " · ".join(tail)))
            elif c["단계"]:
                lines.append("      %s" % c["단계"])
            if c["마지막줄"]:
                lines.append("      %s" % c["마지막줄"])
        lines.append("")
    unknown = [c for c in cards if c["상태"] not in COLUMNS]
    for c in unknown:
        lines.append("! 모르는 상태 「%s」 — %s" % (c["상태"], c["file"]))
    if unknown:
        lines.append("")
    marks = card_marks(cards, scenarios)
    for head, mine in scenario_groups(cards, scenarios):
        lines.append(head)
        for c in mine:
            lines.append("  · %s  [%s]" % (c["title"], c["상태"]))
            lines += ["      ! %s" % m for m in marks[c["file"]]]
    return "\n".join(lines)


def 승격_폼(project, c, scenarios=None, cards=None):
    """「대기로 올리기」 폼(그 자리에서 한 번 더 묻는다) — 시나리오 없는 아이디어 카드, 그리고 승인된 시나리오(확정·구현 중)에 묶인 아이디어 카드. 카드 링크 `<a>` 안에는 폼을 못 넣으므로 밖에 둔다.
    `scenarios` 가 없으면 시나리오에 묶인 카드는 승인 여부를 몰라 그리지 않는다. 앞선 요소 카드(`선행:`)가 완료가 아니면 묻는 글에 경고 한 줄을 더한다 — 막지 않는다."""
    if c["상태"] != "아이디어" or c.get("원격만"):       # 이 기기 사본에 파일이 없는 카드(다른 기기가 만든 것)는 단추가 고칠 파일이 없다
        return ""
    경고 = ""
    if c["시나리오"]:
        s = next((x for x in (scenarios or []) if x["번호"] == c["시나리오"]), None)
        if s is None or s["오류"] or s["상태"] not in ("확정", "구현 중"):
            return ""
        for e in c.get("선행") or []:
            앞 = [x for x in (cards or []) if x["시나리오"] == c["시나리오"] and e in x["요소"]]
            if not 앞 or any(x["상태"] != "완료" for x in 앞):
                경고 += " 앞선 요소 %s 가 아직 완료가 아니다 — 배차는 순서대로 올린다." % e
    물음 = "「%s」 카드를 %s 프로젝트의 대기로 올린다.%s 올리겠습니까?" % (c["title"], project, 경고)
    return ('%s<input type="hidden" name="card" value="%s">%s</form>'
            % (_확인_폼("/p/%s/promote" % urllib.parse.quote(project, safe="")), html.escape(c["file"], quote=True), _확인_단추("대기로 올리기", 물음, "올리기")))


우선_값 = ("긴급", "높음", "보통", "낮음")       # 카드 상세에서 고르는 우선순위 — 머리말에는 보통을 빈 값으로 적는다
우선_상태 = ("아이디어", "대기", "보류")       # 우선순위를 고를 수 있는 카드 상태 — 진행은 러너가 머리말을 쓰고, 검토·완료는 집지 않는다


def 우선_폼(project, c, 지금):
    """카드 상세의 「우선순위」 폼(그 자리에서 한 번 더 묻는다). `지금` = 머리말 `우선:` 값. 고를 수 없는 상태거나 이 기기에 파일이 없는 카드면 빈 글."""
    if c["상태"] not in 우선_상태 or c.get("원격만"):
        return ""
    지금 = 지금.strip() if 지금.strip() in 우선_값 else "보통"
    고르개 = "".join('<option value="%s"%s>%s</option>' % (v, " selected" if v == 지금 else "", v) for v in 우선_값)
    물음 = "「%s」 카드의 우선순위를 %s 프로젝트에서 바꿉니다. 바꾸겠습니까?" % (c["title"], project)
    return ('%s<input type="hidden" name="card" value="%s"><label>우선순위 <select name="우선">%s</select></label> %s</form>'
            % (_확인_폼("/p/%s/priority" % urllib.parse.quote(project, safe="")), html.escape(c["file"], quote=True),
               고르개, _확인_단추("바꾸기", 물음, "바꾸기")))


앞면_최대 = 120      # 카드 앞면 아래 줄에 싣는 글자 수 — 넘으면 「실패한 검사 — 자세히」


def _한줄(cards, c, 누구, now):
    """멈춘 까닭 → 기다리는 것 → 예상 차이 → 「—」 가운데 첫 번째. (글, 갈래). `누구` = {카드 파일: 사람 차례}."""
    if c["멈춘이유"]:
        return c["멈춘이유"], "warn"
    if c["file"] in 누구:
        return 누구[c["file"]]["기다리는 것"], "warn"
    e = size_estimate(cards, c)["분"]
    if e is not None and c["상태"] not in ("대기", "아이디어"):
        d = actual_minutes(c, now) - e
        if d == 0:
            return "예상과 같음", ""
        return "예상보다 %s %s" % (_분글(abs(d)), "늦음" if d > 0 else "빠름"), "late" if d > 0 else "fast"
    return "—", ""


def _보드_고리(qs, **바꿈):
    """프로젝트 보드 주소 인자 `qs`(parse_qs 결과) 사본에 `바꿈` 을 넣은 `?…` 고리. 값이 빈 글이면 그 인자를 뺀다 — 다른 인자(보기·기간·다른 칩)는 그대로 싣는다."""
    q = {k: list(v) for k, v in qs.items()}
    for k, v in 바꿈.items():
        if v:
            q[k] = [v]
        else:
            q.pop(k, None)
    return "?" + urllib.parse.urlencode(q, doseq=True)


def _프로젝트_탭(name, 현재):
    """프로젝트 화면 넷의 머리 탭. `현재` 는 `board`·`features`·`graph`·`improve` 중 지금 화면 — 그 탭만 선택 표시.
    사이드바 `render_shell` 의 `sub` 가 같은 넷을 같은 순서·주소로 그린다. 바꿀 때 두 곳을 함께 고친다."""
    return '<div class="vt" role="tablist" aria-label="프로젝트 화면">%s</div>' % "".join(
        '<a role="tab" href="%s" aria-selected="%s"%s>%s</a>' % (
            html.escape(_주소(name) + 끝, quote=True), "true" if 키 == 현재 else "false", ' aria-current="page"' if 키 == 현재 else "", html.escape(화면이름[키]))
        for 키, 끝 in (("board", ""), ("features", "features"), ("graph", "graph"), ("improve", "improve")))


def render_html(cards, project, every=0, scenarios=(), turns=(), plan_dir=None, alarms=(), 단추=False, 거르개=None):
    """프로젝트 보드 화면 한 장(ISSUE-ui-2). `plan_dir` 는 끝 보고를 읽던 옛 시나리오 조각이 빠져 쓰이지 않지만 부르는 곳을 건드리지 않으려고 남긴다.
    칸 안 카드는 `<a class="card">` 바로 뒤에 `<template class="pk">`(엿보기 자료)가 붙는다 — 아래 TEMPLATE 의 스크립트가 이 순서를 안다. 바꿀 때 두 곳을 함께 고친다.

    `거르개` 는 서버 화면(`단추=True`)의 탭·필터 양식이 읽는 `{"qs": parse_qs 결과, "반려된": 파일 이름 집합 또는 None, "까닭": 글}` 이다. 정적 화면은 탭·필터 줄이 없고 거르지 않는다. 내 할 일 띠는 `turns` 와 `alarms` 를 `my_turns` 로 합쳐 한 줄로 그린다(ISSUE-ui-14)."""
    marks = card_marks(cards, scenarios)
    now = dt.datetime.now()
    esc = html.escape
    누구 = {}
    for t in turns:
        누구.setdefault(t["열어 볼 곳"], t)

    def 기계(c):
        return c.get("도는 기계") or c.get("돈기계") or c.get("기기") or "—"

    한줄 = lambda c: _한줄(cards, c, 누구, now)      # noqa: E731

    def card(c):
        stop = (bool(c["멈춘이유"]) or c["상태"] == "보류") and c["상태"] not in ("완료", "아이디어")
        here = phase_of(c["단계"])
        if c["상태"] in ("완료", "검토"):
            켜짐, 갈래, 이름 = len(PHASES), " done", c["상태"]
        elif c["상태"] in ("진행", "보류") and here:
            켜짐, 갈래, 이름 = PHASES.index(here) + 1, " stop" if stop else "", here + " 단계"
        else:
            켜짐, 갈래, 이름 = 0, "", c["상태"]
        pips = '<p class="pips%s" aria-label="%s">%s</p>' % (갈래, esc(이름), '<i class="on"></i>' * 켜짐 + "<i></i>" * (len(PHASES) - 켜짐))
        tag = "%s %s" % (c["시나리오"], ", ".join(c["요소"])) if c["시나리오"] else "시나리오 밖"
        if c["상태"] == "완료":                          # 완료: 갱신 날짜 · 기기뿐 — 멈춘이유·예상 대비는 상세에서
            글, 종류 = c["갱신"] or "—", ""
        elif c["상태"] == "보류":                        # 보류: 까닭 한 줄 — 「기다리는 것」·예상 대비는 붙지 않는다
            글, 종류 = c["멈춘이유"] or "까닭 없음 — 적어 주세요", "hold"
        else:
            글, 종류 = 한줄(c)
        if len(글) > 앞면_최대:                          # 명령줄·긴 출력은 앞면에 싣지 않는다 — 카드 전체가 상세로 가는 고리다
            글 = "실패한 검사 — 자세히"
        if c["상태"] == "아이디어":                      # 아이디어: 시나리오 표시 · 크기 · 제목뿐
            pips = 아래 = ""
        else:
            if c["상태"] == "보류":                      # 보류: 까닭이 한 줄 전체 폭, 기기는 그 아래 줄
                아래 = '<p class="ln wide"><span class="d %s">%s</span></p><p class="ln wide">%s</p>' % (종류, esc(글), esc(_기기_글(기계(c))))
            else:
                아래 = '<p class="ln"><span class="d %s">%s</span><span>%s</span></p>' % (종류, esc(글), esc(_기기_글(기계(c))))
        front = ('<a class="card" href="%s"%s><p class="tg"><span>%s</span><span>%s</span></p><h3>%s</h3>%s%s</a>'
                 % (esc(c["file"], quote=True), " data-stop" if stop else "", esc(tag.strip()), esc(c["크기"]), esc(_취소선_뺌(c["title"])),
                    pips, 아래))
        # 엿보기 자료 — 앞면에서 빠진 정보
        strip = ""
        if here:
            strip = '<p class="phases">%s</p>' % "".join(
                '<span class="%s">%s</span>' % ("on" if p == here else "off", p) for p in PHASES)
        bits = [x for x in (c["단계"], elapsed(c["시작"], c["누적"], c["상태"]),
                            "규모 %s" % c["크기"] if c["크기"] else "",
                            "갱신 %s" % c["갱신"] if c["갱신"] else "") if x]
        meta = '<p class="meta">%s</p>' % " · ".join(esc(x) for x in bits) if bits else ""
        e = size_estimate(cards, c)["분"]
        배지 = '<span class="badge b-gray">%s</span>' % esc(c["상태"])
        if c["멈춘이유"]:
            배지 += '<span class="badge b-orange">%s</span>' % esc(c["멈춘이유"])
        if c["크기"]:
            배지 += '<span class="badge b-gray">%s</span>' % esc(c["크기"])
        배지 += '<span class="badge b-gray">%s</span>' % esc(_기기_글(기계(c)))
        기다림 = 누구[c["file"]]["기다리는 것"] if c["file"] in 누구 else "—"
        why = "".join('<p class="why">%s</p>' % esc(m) for m in marks[c["file"]] + list(c.get("원격표시", [])))
        if _넘김(cards, c, now):
            why += '<p class="why">예상 넘김</p>'
        소식 = c.get("소식때")
        소식글 = " · 마지막 소식 %d분 전" % max(0, int((now - 소식).total_seconds() // 60)) if 소식 else ""    # 다른 기기가 돌리는 진행 카드 — 원격 머리말이 마지막으로 바뀐 때
        src = ('<p class="meta">실행 기기 %s · %s 기록%s</p>' % (esc(_기기_글(c["도는 기계"])), esc(c["출처"].replace("이 기계", "이 기기")), esc(소식글)) if "출처" in c else "")
        live = ('<p class="live">%s</p>' % esc(c["마지막줄"])) if c["마지막줄"] else ""
        pk = ('<template class="pk"><h2>%s</h2><p class="bg">%s</p><dl><dt>걸린 시간</dt><dd>%s · 예상 %s</dd><dt>비용</dt><dd>—</dd>'
              '<dt>기다리는 것</dt><dd>%s</dd><dt>고치는 파일</dt><dd>—</dd></dl>%s%s%s%s%s<a class="open" href="%s">상세 열기</a></template>'
              % (esc(_취소선_뺌(c["title"])), 배지, _분글(actual_minutes(c, now)), _분글(e) if e is not None else "—", esc(기다림),
                 strip, meta, src, why, live, esc(c["file"], quote=True)))
        return front + pk

    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday())

    def 이번주(c):
        try:
            return dt.datetime.strptime(c["갱신"], "%Y-%m-%d").date() >= monday
        except ValueError:
            return False

    거 = 거르개 or {}
    qs = 거.get("qs") or {}
    g1 = lambda k: (qs.get(k) or [""])[0].strip()      # noqa: E731
    보기 = g1("보기") if 단추 and g1("보기") in ("목록", "시나리오") else "보드"
    기계값, 시나리오값 = [], sorted({s["번호"] for s in scenarios} | {c["시나리오"] for c in cards if c["시나리오"]})
    for c in cards:
        if 기계(c) not in ("—", "기기 모름") and 기계(c) not in 기계값:
            기계값.append(기계(c))
    반려된 = 거.get("반려된")
    켜진 = 단추 and bool(g1("기계") or g1("시나리오") or g1("반려") == "1" or g1("찾기"))

    def 맞나(c):
        return ((not g1("기계") or 기계(c) == g1("기계"))
                and (not g1("시나리오") or c["시나리오"] == (g1("시나리오") if g1("시나리오") != "시나리오 밖" else ""))
                and (g1("반려") != "1" or 반려된 is None or c["file"] in 반려된)
                and (not g1("찾기") or g1("찾기").lower() in c["title"].lower() or g1("찾기").lower() in c["file"].lower()))
    보임 = [c for c in cards if 맞나(c)] if 단추 else cards

    cols = ""
    for col in ("아이디어", "대기", "진행", "검토", "완료", "보류"):
        mine = [c for c in 보임 if c["상태"] == col]
        if not mine:
            cols += '<section class="col c-%s"><h2>%s <span>0</span></h2></section>' % (col, col)
            continue
        shown = "".join(card(c) for c in mine[:4] if col == "완료") if col == "완료" else "".join(card(c) for c in mine)
        if col == "완료" and len(mine) > 4:
            shown += ('<details class="more"><summary>%d장 더 보기 · 이번 주 %d</summary>%s</details>'
                      % (len(mine) - 4, len([c for c in mine if 이번주(c)]), "".join(card(c) for c in mine[4:])))
        cols += '<section class="col c-%s"><h2>%s <span>%d</span></h2>%s</section>' % (col, col, len(mine), shown)

    def 띠(s):
        여는 = '<a class="sx" href="plan/%s">' % esc(s["file"], quote=True) if 단추 else '<div class="sx">'
        닫는 = "</a>" if 단추 else "</div>"
        if s["오류"]:
            return '%s<span class="sid">%s</span><span class="sn">%s</span><span class="why">%s</span>%s' % (
                여는, esc(s["번호"]), esc(_취소선_뺌(s["이름"])), esc(s["오류"]), 닫는)
        p = scenario_progress(cards, s)
        pct = p["퍼센트"] or 0
        return ('%s<span class="sid">%s</span><span class="sn">%s</span>'
                '<div class="tr2"><i%s style="width:%d%%"></i></div><span class="sf">%d/%d</span>%s'
                % (여는, esc(s["번호"]), esc(_취소선_뺌(s["이름"])), ' class="full"' if pct == 100 else "", pct, p["수"]["완료"], p["분모"], 닫는))

    strip = '<div class="strip">%s</div>' % ("".join(띠(s) for s in scenarios) or '<p class="meta">시나리오 없음</p>')
    if 단추 and g1("반려") == "1" and 반려된 is None and 거.get("까닭"):
        strip = '<p class="why">%s</p>' % esc(거["까닭"]) + strip
    if 보기 == "목록" and 보임:
        cols = '<div class="lv">%s</div>' % _표(["상태", "제목", "크기", "걸린 시간", "기기"], [
            [esc(c["상태"]), '<a href="%s">%s</a>' % (esc(c["file"], quote=True), esc(c["title"])), esc(c["크기"]),
             _분글(actual_minutes(c, now)), esc(_기기_글(기계(c)))] for c in 보임])
    elif 보기 == "시나리오" and 보임:
        번호들 = {s["번호"] for s in scenarios}
        묶음 = "".join('<section class="sg">%s%s</section>' % (띠(s), "".join(card(c) for c in 보임 if c["시나리오"] == s["번호"]))
                     for s in scenarios if not g1("시나리오") or s["번호"] == g1("시나리오"))
        낱장 = [c for c in 보임 if c["시나리오"] not in 번호들]
        cols = 묶음 + ('<section class="sg"><h2>시나리오 밖 카드</h2>%s</section>' % "".join(card(c) for c in 낱장) if 낱장 else "")
        strip = ""
    if 단추 and not 보임 and (켜진 or cards):
        cols = '<p class="meta lv">%s</p>' % ('필터에 맞는 카드 없음 · <a href="%s">필터 풀기</a>' % esc(_보드_고리(qs, 기계="", 시나리오="", 반려="", 찾기=""), quote=True)
                                              if 켜진 else "카드 없음")
        strip = "" if 보기 == "시나리오" else strip

    행 = [{"name": project, "카드": cards, "경보": [{**a, "프로젝트": project, "열어 볼 곳": a["file"]} for a in alarms]}]
    내것 = my_turns(행, [{**t, "프로젝트": project} for t in turns])      # UI-12 정의 — 미룬 보류는 빠지고 멈춘 카드 경보가 합쳐진다

    def 띠_항목(t):
        why = '<p class="why">알림 못 띄움</p>' if t.get("알림") is False else ""
        return '<li><a href="%s">%s</a> — %s%s</li>' % (esc(t["열어 볼 곳"], quote=True), esc(t["제목"]), esc(t["기다리는 것"]), why)

    if 내것:
        box = ('<div class="tb"><h2>%s (%d)</h2>%s%s<details><summary>까닭 보기</summary><ul>%s</ul></details></div>\n' % (
            esc(화면이름["todo"]), len(내것),
            "".join('<a href="%s">%s</a>' % (esc(t["열어 볼 곳"], quote=True), esc(t["제목"])) for t in 내것[:NOW_MAX]),
            "<span>외 %d건</span>" % (len(내것) - NOW_MAX) if len(내것) > NOW_MAX else "",
            "".join(띠_항목(t) for t in 내것)))
    else:
        box = '<div class="tb"><h2>%s 없음</h2></div>\n' % esc(화면이름["todo"])

    def 탭(글, 값):
        return '<a role="tab" href="%s" aria-selected="%s">%s</a>' % (esc(_보드_고리(qs, 보기=값), quote=True), "true" if 보기 == (값 or "보드") else "false", 글)
    p = esc(project)
    def 고르개(이름, 글, 값들, 지금, 보임글=lambda v: v):
        옵션 = '<option value="">전체</option>' + "".join(
            '<option value="%s"%s>%s</option>' % (esc(v, quote=True), " selected" if v == 지금 else "", esc(보임글(v))) for v in 값들)
        return '<label>%s <select name="%s" onchange="this.form.submit()">%s</select></label>' % (글, 이름, 옵션)

    조작 = ""
    if 단추:
        밖 = "시나리오 밖" if any(not c["시나리오"] for c in cards) or g1("시나리오") == "시나리오 밖" else None
        모름 = "기기 모름" if any(기계(c) == "기기 모름" for c in cards) or g1("기계") == "기기 모름" else None
        숨은 = "".join('<input type="hidden" name="%s" value="%s">' % (esc(k, quote=True), esc(v, quote=True))
                     for k, vs in qs.items() if k not in ("시나리오", "기계", "반려", "찾기", "빈칸") for v in vs)      # 빈칸 은 없어진 인자 — 싣지 않는다
        조작 = (_프로젝트_탭(project, "board") + '<div class="vt" role="tablist" aria-label="보기">%s%s</div>'
              '<form method="get" class="flt" aria-label="필터">%s%s%s%s<input type="search" name="찾기" value="%s" aria-label="이 보드에서 찾기" placeholder="이 보드에서 찾기"></form>' % (
                  탭("보드", ""), 탭("목록", "목록"),
                  고르개("시나리오", "시나리오", 시나리오값 + ([밖] if 밖 else []), g1("시나리오")),
                  고르개("기계", "기기", 기계값 + ([모름] if 모름 else []), g1("기계"), _기기_글),
                  '<label><input type="checkbox" name="반려" value="1"%s onchange="this.form.submit()">반려 있었던 것만</label>' % (
                      " checked" if g1("반려") == "1" else ""),
                  숨은, esc(g1("찾기"), quote=True)))
    head = '%s<h1>%s</h1><span class="cnt">시나리오 %d · 카드 %d</span>%s' % (
        '<a href="/">%s</a><span aria-hidden="true">/</span>' % esc(화면이름["home"]) if 단추 else "", p, len(scenarios), len(cards), 조작)
    return _화면들_채우기(TEMPLATE) % {"project": p, "head": head, "cols": cols, "strip": strip,
                       "turns": box,
                       "now": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                       "refresh": 새로고침(every)}


# 좁은 화면(휴대폰 세로·가로, 좁은 창) — 이 폭에서는 사이드바가 본문 위 얇은 머리 줄 + 화면 아래 고정 다섯 칸 탭 + 접힌 「더 보기」가 된다.
# THEME 의 미디어 규칙과 `_더보기_스크립트` 가 이 한 글을 함께 쓴다. 900px 은 넓은 배치(사이드바 232px + 본문 640px)가 한 줄에 서지 못하는 폭이다.
좁은_화면 = "(max-width:900px), (max-height:480px) and (pointer:coarse)"      # 높이 조건은 손가락으로 누르는 기기만 — 키가 낮은 데스크톱 창은 넓은 배치 그대로


# ── 색·글꼴·모서리와 공통 틀 규칙 (ISSUE-ui-1-shell-home-2026-11-22) ──
# 색 글자(16진수 색·rgba 함수)는 이 덩이 안에만 적는다 — 시험(test_board_shell S-01)이 이 파일에서 센다. 화면 틀 셋의 `<style>` 머리에 그대로 들어가므로 `%` 글자를 쓰지 않는다.
THEME = """:root {
  --bg:#f7f7f5; --panel:#fff; --line:#e6e6e3; --fg:#1a1a1a; --dim:#5f6368;
  --blue:#2f5bd3; --orange:#c2410c; --teal:#0f766e; --gray:#8a8f98;
  --pj-0:#7c4dbd; --pj-1:#c0398a; --pj-2:#27337a; --pj-3:#6b7a1f;
  --side:#fbfbfa; --soft:#ececea; --line2:#efefed; --ink2:#333;
  --ochre:#b08a2e; --ochre-bg:#fbf3dc; --ochre-ink:#6b531a;
  --blue-bg:#eaf0fd; --orange-bg:#fdf0e8; --teal-bg:#e7f4f2; --gray-bg:#f2f2f0; --orange-line:#f1c6ad; --orange-soft:#fffaf6;
  --card:var(--panel); --off:#e3e3e0; --dash:#dcdcd8;
  --st-아이디어:var(--gray); --st-대기:var(--blue); --st-진행:var(--blue); --st-검토:var(--blue); --st-보류:var(--ochre); --st-완료:var(--teal);
  --overlay:rgba(0,0,0,.35); --today:#c0392b;
  --ph-분석:#9db5ef; --ph-설계:#5f84e0; --ph-멈춤:#b0b3b8; --lane-head:#f3f3f1;
  --wt-검토:#d9a38a; --wt-멈춤:#8a8f98; --wt-오류:#b3261e; --wt-일시:#f3d9cc;
  --sans:'Noto Sans KR', system-ui, -apple-system, 'Apple SD Gothic Neo', sans-serif;
  --mono:'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  --r-panel:12px; --r-card:10px; --r-pill:999px; }
@media (prefers-color-scheme: dark) { :root {
  --bg:#171614; --panel:#201f1c; --line:#302e2a; --fg:#eceae6; --dim:#9a958d;
  --blue:#8aa4e8; --orange:#e8895f; --teal:#4fb3a8; --gray:#8a8f98;
  --pj-0:#b197e0; --pj-1:#e58bb8; --pj-2:#7a86d6; --pj-3:#a9b552;
  --side:#1b1a18; --soft:#2a2926; --line2:#2a2926; --ink2:#d6d3cd;
  --ochre:#d1a94a; --ochre-bg:#352d1c; --ochre-ink:#e0c27a;
  --blue-bg:#232b3f; --orange-bg:#3a2a22; --teal-bg:#1f3330; --gray-bg:#2a2926; --orange-line:#6b3f2c; --orange-soft:#2e231d;
  --off:#33312d; --dash:#3a3834;
  --ph-분석:#5a6f9e; --ph-설계:#6f8fdc; --ph-멈춤:#5c5f64; --lane-head:#25241f;
  --wt-검토:#a9694d; --wt-멈춤:#6b6f76; --wt-오류:#e5736a; --wt-일시:#4a3329; } }
* { box-sizing: border-box; }
body.with-side { padding:0; }
.shell { display:flex; flex-wrap:wrap; min-height:100vh; }
.page { flex:999 1 640px; min-width:0; padding:24px 24px 48px; }
nav.side { flex:1 1 232px; max-width:260px; padding:20px 14px; border-right:1px solid var(--line); background:var(--side);
  display:flex; flex-direction:column; gap:22px; font-size:14px; line-height:1.5; }
nav.side .brand { display:flex; align-items:center; gap:10px; padding:0 6px; }
nav.side .logo { width:26px; height:26px; border-radius:6px; background:var(--fg); color:var(--panel); display:flex;
  align-items:center; justify-content:center; font-size:12px; font-weight:700; }
nav.side .brand b { display:block; font-weight:600; }
nav.side .brand small { display:block; font-size:12px; color:var(--dim); }
nav.side button#pk { display:flex; align-items:center; gap:8px; min-height:36px; padding:0 10px; border:1px solid var(--line);
  border-radius:8px; background:var(--panel); color:var(--dim); font:inherit; font-size:13px; cursor:pointer; text-align:left; }
nav.side button#pk span { flex-grow:1; }
nav.side button#pk kbd { font:11px var(--mono); border:1px solid var(--line); border-radius:4px; padding:1px 5px; }
nav.side .grp { display:flex; flex-direction:column; gap:2px; }
nav.side .gh { font-size:11px; font-weight:600; letter-spacing:.04em; color:var(--dim); padding:0 10px 6px; }
nav.side a, nav.side .nolink { display:flex; align-items:center; gap:10px; min-height:36px; padding:0 10px; border-radius:8px;
  color:var(--ink2); text-decoration:none; font-size:14px; }
nav.side .nolink { color:var(--dim); }
nav.side a:hover { background:var(--soft); }
nav.side a[aria-current="page"] { background:var(--soft); color:var(--fg); font-weight:600; }
nav.side .n { margin-left:auto; font-size:12px; color:var(--dim); font-weight:400; }
nav.side .n.hot { color:var(--orange); font-weight:600; }
nav.side .pn { flex-grow:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
nav.side .sbox { margin-top:auto; padding:10px; border:1px solid var(--line); border-radius:8px; background:var(--panel);
  font-size:12px; color:var(--dim); display:flex; flex-direction:column; gap:4px; }
nav.side .sbox .warn { color:var(--orange); font-weight:600; }
.dot-orange, .dot-blue, .dot-gray, .dot-teal, .dot-ochre { display:inline-block; width:8px; height:8px; flex-shrink:0; border-radius:var(--r-pill); }
.dot-orange { background:var(--orange); } .dot-blue { background:var(--blue); } .dot-gray { background:var(--gray); } .dot-teal { background:var(--teal); } .dot-ochre { background:var(--ochre); }
nav.side .sub { display:flex; flex-direction:column; gap:2px; padding-left:18px; }
nav.side .sub a { min-height:32px; font-size:13px; }
.top h1 { margin:0; font-size:22px; font-weight:700; color:var(--fg); }
.top p { margin:4px 0 0; color:var(--dim); font-size:13px; }
.tiles { display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:24px 0; }
.tile { display:flex; flex-direction:column; gap:6px; padding:16px 18px; border:1px solid var(--line); border-radius:var(--r-panel);
  background:var(--panel); color:var(--fg); text-decoration:none; }
.tile:hover { text-decoration:none; border-color:var(--dim); }
.tile .lb, .tile .sub { font-size:12px; color:var(--dim); }
.tile .v { font-size:28px; font-weight:700; line-height:1.1; }
.tile.risk { border-color:var(--orange-line); }
.tile.risk .v { color:var(--orange); }
.tile.good .v { color:var(--teal); }
.panel { background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); margin:0 0 24px; min-width:0; }
.ph { display:flex; flex-wrap:wrap; align-items:center; gap:12px; padding:14px 18px; border-bottom:1px solid var(--line2); }
.ph h2 { display:block; margin:0; font-size:15px; font-weight:600; color:var(--fg); flex-grow:1; }
.ph .hint { font-size:12px; color:var(--dim); }
.progress table { color:var(--ink2); }
.progress th { padding:10px 12px; font-weight:500; font-size:12px; color:var(--dim); text-align:left; border:0; white-space:nowrap; }
.progress td { padding:12px; border:0; border-top:1px solid var(--line2); vertical-align:middle; white-space:normal; }
.progress td.pn { padding-left:18px; }
.progress td a.pl { color:var(--fg); font-weight:600; }
.progress .sub { font-size:12px; color:var(--dim); }
.badge { display:inline-flex; align-items:center; gap:6px; font-size:12px; padding:2px 8px; border-radius:var(--r-pill); white-space:nowrap; }
.b-orange { background:var(--orange-bg); color:var(--orange); } .b-blue { background:var(--blue-bg); color:var(--blue); }
.b-ochre { background:var(--ochre-bg); color:var(--ochre-ink); }
.b-teal { background:var(--teal-bg); color:var(--teal); } .b-gray { background:var(--gray-bg); color:var(--dim); }
.pbar { display:flex; align-items:center; gap:10px; min-width:160px; }
.pbar .tr { flex-grow:1; height:6px; border-radius:3px; background:var(--soft); overflow:hidden; }
.pbar .tr i { display:block; height:6px; background:var(--blue); }
.pbar .tr i.full { background:var(--teal); } .pbar .tr i.zero { background:var(--gray); }
.pbar span { font:12px var(--mono); color:var(--dim); }
.pbar .pb2 { display:flex; flex-grow:1; height:6px; border-radius:3px; background:var(--soft); overflow:hidden; }
.pb2 .seg { display:block; height:6px; }
.seg-done { background:var(--teal); } .seg-doing { background:var(--blue); } .seg-hold { background:var(--ochre); }
.seg-stop { background:var(--orange); } .seg-idea { background:var(--gray); opacity:.5; } .seg-none { background:var(--line); }
.progress .fl { font-size:12px; }
.duo { display:flex; flex-wrap:wrap; gap:24px; align-items:flex-start; }
.duo > .panel { margin:0 0 24px; }
.duo > .turnp { flex:3 1 520px; } .duo > .feedp { flex:2 1 340px; }
.tabs { display:flex; gap:4px; margin-left:auto; }
.tabs a { min-height:32px; display:inline-flex; align-items:center; padding:0 12px; border-radius:6px; font-size:12px; color:var(--dim); }
.tabs a.on { background:var(--soft); color:var(--fg); font-weight:600; }
.tlist, .flist { list-style:none; margin:0; padding:4px 0; }
.turn { display:flex; flex-wrap:wrap; align-items:center; gap:14px; padding:12px 18px; border-top:1px solid var(--line2); }
.turn:first-child { border-top:0; }
.treq { display:flex; flex-direction:column; gap:8px; min-width:0; }
.tq { display:flex; flex-direction:column; gap:6px; margin:4px 0 10px; min-width:0; }
.tq-q { margin:0; font-weight:600; overflow-wrap:anywhere; }
.opt { display:flex; align-items:flex-start; gap:8px; padding:6px 10px; border:1px solid var(--line2); border-radius:8px; overflow-wrap:anywhere; cursor:pointer; }
.opt input { margin-top:4px; flex-shrink:0; } .opt span { min-width:0; }
.opt .rec { flex-shrink:0; margin-left:auto; font-size:11px; font-weight:700; padding:0 6px; border-radius:var(--r-pill); background:var(--teal-bg); color:var(--teal); }
.tq > input { min-width:0; padding:6px 8px; border:1px solid var(--line); border-radius:6px; font:inherit; background:var(--panel); color:var(--fg); }
details.ask > summary { display:inline-flex; align-items:center; min-height:32px; padding:0 14px; border:1px solid var(--line); border-radius:8px;
  background:var(--panel); color:var(--fg); font-size:13px; cursor:pointer; list-style:none; }
details.ask > summary::-webkit-details-marker { display:none; }
details.ask[open] > summary { display:none; }
.ask-b { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:10px 12px; border:1px solid var(--orange-line); border-radius:8px; background:var(--orange-soft); }
.ask-q { flex:1 1 100vw; margin:0; font-size:13px; overflow-wrap:anywhere; }
.ask-b button { min-height:32px; padding:0 14px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--fg); font:inherit; font-size:13px; cursor:pointer; }
.ask-b button[type="submit"] { background:var(--fg); border-color:var(--fg); color:var(--panel); }
form.sending .ask-b button { opacity:.5; pointer-events:none; }
form.sending .ask-b::after { content:"보내는 중…"; font-size:12px; color:var(--dim); }
details.again > summary { font-size:12px; color:var(--dim); cursor:pointer; }
.rq-wait { color:var(--blue); font-weight:600; } .rq-bad { color:var(--orange); font-weight:600; }
.flash { margin:0 0 16px; padding:10px 14px; border:1px solid var(--line); border-radius:8px; background:var(--panel); font-size:13px; overflow-wrap:anywhere; }
.kind { min-width:84px; font-size:11px; font-weight:600; padding:3px 8px; border-radius:6px; text-align:center; }
.k-orange { background:var(--orange-bg); color:var(--orange); } .k-blue { background:var(--blue-bg); color:var(--blue); }
.k-teal { background:var(--teal-bg); color:var(--teal); } .k-gray { background:var(--gray-bg); color:var(--ink2); }
.tbody { flex-grow:1; min-width:0; }
.tt { font-weight:500; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.tm { font-size:12px; color:var(--dim); }
.tact { flex-shrink:0; min-height:32px; display:inline-flex; align-items:center; padding:0 12px; border:1px solid var(--line);
  border-radius:8px; font-size:12px; color:var(--fg); }
.more { padding:10px 18px 14px; font-size:12px; color:var(--dim); }
.act { display:flex; gap:12px; padding:8px 18px; font-size:13px; }
.fd { flex-shrink:0; width:8px; height:8px; margin-top:7px; border-radius:var(--r-pill); }
.fd-teal { background:var(--teal); } .fd-orange { background:var(--orange); } .fd-blue { background:var(--blue); }
.mach { display:flex; flex-wrap:wrap; gap:18px; align-items:center; padding:14px 18px; }
.mach h2 { margin:0; display:block; font-size:15px; font-weight:600; color:var(--fg); }
.pill { display:flex; align-items:center; gap:10px; padding:8px 12px; border:1px solid var(--line2); border-radius:var(--r-card); }
.pill b { font-weight:600; } .pill .tm { font-size:12px; }
.mach .why { flex-basis:100vw; }
.unp { padding:14px 18px; overflow-wrap:anywhere; } .unp h2 { margin:0 0 6px; font-size:15px; font-weight:600; } .unp summary { font-size:13px; cursor:pointer; }
.unp ul { margin:4px 0 8px; padding-left:20px; font-size:12px; color:var(--dim); }
@media (max-width:700px) {
  nav.side { max-width:none; flex-basis:100vw; border-right:0; border-bottom:1px solid var(--line); }
  .page { padding:16px 14px 40px; }
  .tiles { grid-template-columns:repeat(2, minmax(0, 1fr)); }
  .pill { display:grid; grid-template-columns:auto minmax(0, 1fr); } .pill .tm { grid-column:1 / -1; }
}
details.smore { display:flex; flex-direction:column; flex-grow:1; }
details.smore > summary { display:none; }
.smb { display:flex; flex-direction:column; gap:22px; flex-grow:1; }"""


# 좁은 화면 규칙 — 화면 틀 셋의 `<style>` 맨 끝에 붙는다(틀 CSS 보다 뒤라 같은 무게의 규칙을 덮는다). 색 글자를 쓰지 않는다(색은 THEME 토큰). `%` 를 쓰지 않는다.
좁은_CSS = """@media @@NARROW@@ {
  .shell { display:block; min-height:0; }
  nav.side { position:relative; max-width:none; flex-direction:row; flex-wrap:wrap; align-items:center; gap:8px; min-height:56px;
    padding:6px max(12px, env(safe-area-inset-right)) 6px max(12px, env(safe-area-inset-left)); border-right:0; border-bottom:1px solid var(--line); }
  nav.side .brand { flex:1 1 0; min-width:0; padding:0; }
  nav.side .brand > div { min-width:0; }
  nav.side .brand small { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  nav.side button#pk { min-height:44px; margin-right:92px; padding:0 12px; font-size:14px; }
  nav.side button#pk kbd { display:none; }
  details.smore { flex:1 1 100vw; }
  details.smore > summary { display:flex; align-items:center; position:absolute; top:6px; right:max(12px, env(safe-area-inset-right)); min-height:44px;
    padding:0 14px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--fg); font-size:14px; cursor:pointer; list-style:none; }
  details.smore > summary::-webkit-details-marker { display:none; }
  details.smore[open] > summary { background:var(--soft); font-weight:600; }
  details.smore[open] > .smb { padding:10px 0 12px; }
  nav.side .smb a, nav.side .smb .nolink { min-height:44px; }
  nav.side .sub a { min-height:44px; }
  nav.side > .grp { position:fixed; left:0; right:0; bottom:0; z-index:50; display:grid; grid-template-columns:repeat(5, minmax(0, 1fr)); gap:2px;
    padding:4px max(4px, env(safe-area-inset-right)) calc(4px + env(safe-area-inset-bottom)) max(4px, env(safe-area-inset-left));
    background:var(--panel); border-top:1px solid var(--line); }
  nav.side > .grp a { position:relative; flex-direction:column; justify-content:center; gap:0; min-height:48px; padding:4px 2px; font-size:12px;
    line-height:1.25; text-align:center; word-break:keep-all; overflow-wrap:anywhere; }
  nav.side > .grp .n { margin:2px 0 0; min-width:20px; height:20px; padding:0 6px; border-radius:var(--r-pill);
    background:var(--orange); color:var(--panel); font-size:11px; line-height:20px; font-weight:700; text-align:center; }
  nav.side > .grp .n:not(.hot) { display:none; }
  html { scroll-padding-bottom:calc(84px + env(safe-area-inset-bottom)); }
  .page { padding:16px max(14px, env(safe-area-inset-right)) calc(88px + env(safe-area-inset-bottom)) max(14px, env(safe-area-inset-left)); }
  html body input:not([type=radio]):not([type=checkbox]):not([type=hidden]), html body select, html body textarea, html body #pq { font-size:16px !important; }
  body { font-size:15px; }
  .dmeta, .tm, .ctx, .sub2, .meta, .hint, .pg2 .lab, .pn2 .pw, .r2 .w, .r2 .t small, .why2, .meta2, .legend2, .sl .tag { font-size:13px; }
  .dwhy, .ask-q, .opt, .sl, .r2, .wk, .note2 { font-size:15px; }
  .page details.ask > summary, .ask-b button, .page a.pri, .tact, .chip2, .vt a, .tabs a, .sr-chip, .cd .btn, .flt select, .flt input[type="search"],
  .page .opt, .page input:not([type=radio]):not([type=checkbox]):not([type=hidden]), .page select, .page button, .page label,
  html body .page .tl-pg a, html body .page .sg-pg a, html body .page .tl-aside a, html body .page select { min-height:44px; }
  .page label:not(.opt) { display:inline-flex; align-items:center; gap:6px; }
  .page details.ask > summary, .ask-b button, .page a.pri { font-size:15px; padding:0 16px; }
  .ask-b { gap:12px; }
  .cd .btn { display:inline-flex; align-items:center; }
  .ask-b button[type="button"] { margin-left:auto; }
  .opt { align-items:center; padding:8px 12px; } .opt input { margin-top:0; width:20px; height:20px; }
  .page details > summary, .tb summary {
    min-height:44px; padding-top:12px; padding-bottom:12px; box-sizing:border-box; font-size:14px; }
  .sl > a, .treq > a, .ctx a, .pn2 a.pl, .cv a, .ph a, .r2 a, .tb > a, .cd .crumb a, .fnd a, .bh a { display:inline-flex; align-items:center; min-height:44px; }
  .machines .progress { overflow-x:auto; }
  .top h1 { font-size:20px; } .sub2 { margin-bottom:12px; } .ph { padding:10px 16px; } .dl { padding:12px 16px; } .tq { margin-bottom:6px; }
}
@media (max-height:480px) and (pointer:coarse) {
  nav.side > .grp a { flex-direction:row; gap:6px; min-height:44px; }
  nav.side > .grp .n { margin:0; }
}""".replace("@@NARROW@@", 좁은_화면)


def 새로고침(초):
    """`초` 마다 화면을 다시 불러오는 `<script>` 조각(0 이면 빈 글) — 첫 화면과 프로젝트 보드가 쓴다. 그때마다 폼 칸이 처음 값과 다르거나(고른 것·쓴 글),
    폼 안에 초점이 있거나, 확인 칸·「다시 보내기」·사람이 펼치는 접힌 구역(`details.stay`)을 펼쳤거나, 보내는 중이면 건너뛴다 — 다시 그려 입력을 지우지 않는다. 처음 값으로 돌리면 다시 부른다.
    휴대폰에서 화면을 밀거나 만진 지 4초가 안 됐거나 좁은 화면에서 「더 보기」를 펼쳐 두었어도 건너뛴다 — 미는 도중 다시 그려 자리가 튀지 않게."""
    if not 초:
        return ""
    return ('\n<script>(function () { function 바뀜(e) {'
            ' if (e.type === "checkbox" || e.type === "radio") return e.checked !== e.defaultChecked;'
            ' if (e.tagName === "SELECT") return [].some.call(e.options, function (o) { return o.selected !== o.defaultSelected; });'
            ' return e.type !== "hidden" && e.value !== e.defaultValue; }'
            ' var 민때 = 0; function 움직임() { 민때 = Date.now(); }'
            ' ["scroll", "touchstart", "touchmove"].forEach(function (k) { addEventListener(k, 움직임, {passive: true}); });'
            ' setInterval(function () { var a = document.activeElement, 더 = document.getElementById("smore");'
            ' if (Date.now() - 민때 < 4000 || (더 && 더.open && matchMedia("%s").matches)) return;'
            ' if ((a && a.form) || document.querySelector("form details[open], details.again[open], details.stay[open], form.sending")'
            ' || [].some.call(document.querySelectorAll("form input, form textarea, form select"), 바뀜)) return; location.reload(); }, %d); })();</script>' % (좁은_화면, 초 * 1000))


FILE_TEMPLATE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-title" content="작업 보드">
<title>%(name)s</title>
<style>
@@THEME@@
body { margin:0; padding:24px 16px 64px; background:var(--bg); color:var(--fg);
  font:15px/1.6 var(--sans); }
main { max-width:820px; margin:0 auto; }
a { color:var(--dim); font-size:13px; text-decoration:none; }
a:hover { color:var(--fg); }
.vt { display:flex; flex-wrap:wrap; gap:2px; margin:0 0 12px; padding:2px; width:fit-content; max-width:100%%; border-radius:8px; background:var(--soft); }
.vt a[role="tab"] { display:inline-flex; align-items:center; min-height:30px; padding:0 12px; border-radius:6px; font-size:12px; color:var(--dim); }
.vt a[aria-selected="true"] { background:var(--panel); color:var(--fg); font-weight:600; }
h1 { font-size:15px; margin:12px 0 16px; color:var(--dim); font-weight:600; }
pre { white-space:pre-wrap; word-break:break-word; margin:0 0 16px; padding:16px;
  border:1px solid var(--line); border-radius:var(--r-card);
  font:13px/1.7 var(--mono); }
.md h1, .md h2, .md h3, .md h4, .md h5, .md h6 { color:var(--fg); margin:24px 0 8px; line-height:1.35; }
.md h1 { font-size:22px; } .md h2 { font-size:18px; } .md h3 { font-size:16px; }
.md h4, .md h5, .md h6 { font-size:15px; }
.md p { margin:0 0 12px; }
.md ul, .md ol { margin:0 0 12px; padding-left:24px; }
.md table { border-collapse:collapse; margin:0 0 16px; font-size:14px; display:block; max-width:100%%; overflow-x:auto; }
.md th, .md td { border:1px solid var(--line); padding:6px 10px; text-align:left; vertical-align:top; }
.md th { color:var(--dim); font-weight:600; }
main.cd { max-width:1200px; overflow-wrap:anywhere; }
.cd .crumb { margin:0 0 8px; font-size:12px; color:var(--dim); }
.cd .badges, .cd .btns { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 8px; }
.cd .btns { margin:8px 0 16px; }
.cd h1 { font-size:22px; font-weight:700; color:var(--fg); margin:4px 0; }
.cd .sub { margin:0; font-size:13px; color:var(--dim); }
.cd .btn { font-size:12px; padding:4px 10px; border:1px solid var(--line); border-radius:var(--r-pill); background:var(--panel); color:var(--fg); }
.cd .badge { display:inline-flex; font-size:12px; padding:2px 8px; border-radius:var(--r-pill); white-space:nowrap; }
.cd .b-orange { background:var(--orange-bg); color:var(--orange); } .cd .b-blue { background:var(--blue-bg); color:var(--blue); }
.cd .b-teal { background:var(--teal-bg); color:var(--teal); } .cd .b-gray { background:var(--gray-bg); color:var(--dim); }
.cd .tiles { display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px; margin:16px 0; }
.cd .tile { display:flex; flex-direction:column; gap:4px; padding:12px 16px; border:1px solid var(--line); border-radius:var(--r-panel); background:var(--panel); }
.cd .tile .lb, .cd .tile .sub { font-size:12px; color:var(--dim); }
.cd .tile .v { font-size:24px; font-weight:700; line-height:1.1; }
.cd .tile.risk { border-color:var(--orange-line); } .cd .tile.risk .v { color:var(--orange); }
.cd .panel { background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); margin:0 0 16px; min-width:0; }
.cd .ph { display:flex; flex-wrap:wrap; align-items:center; gap:12px; padding:12px 18px; border-bottom:1px solid var(--line2); }
.cd .ph h2 { margin:0; font-size:15px; font-weight:600; flex-grow:1; }
.cd .hint, .cd .more { font-size:12px; color:var(--dim); }
.cd .more { padding:12px 18px; margin:0; }
.cd .rail { display:flex; gap:10px; padding:14px 18px; overflow-x:auto; }
.cd .stg { flex:1 0 96px; display:flex; flex-direction:column; gap:6px; padding:10px; border:1px solid var(--line); border-radius:var(--r-card); }
.cd .stg.rej { border-color:var(--orange-line); background:var(--orange-soft); }
.cd .stg .hd { display:flex; gap:6px; font-size:12px; } .cd .stg .no { font-weight:700; } .cd .stg .nm { color:var(--dim); }
.cd .stg .trk { position:relative; height:6px; border-radius:3px; background:var(--soft); }
.cd .stg .bar { display:block; height:100%%; border-radius:3px; background:var(--blue); } .cd .stg.rej .bar { background:var(--orange); }
.cd .stg .md { position:absolute; top:-3px; bottom:-3px; width:2px; background:var(--fg); }
.cd .stg .tm { font-size:13px; font-weight:600; } .cd .stg .memo { font-size:12px; color:var(--dim); }
.cd .stg.rej .memo { color:var(--orange); }
.cd .cols { display:grid; grid-template-columns:minmax(0, 2fr) minmax(0, 1fr); gap:16px; }
.cd .flist { margin:0; padding:8px 18px; font-size:13px; }
.cd .flist > div { display:flex; flex-wrap:wrap; gap:8px; align-items:baseline; padding:6px 0; border-top:1px solid var(--line2); }
.cd .flist > div:first-child { border-top:0; }
.cd .wh { font:12px var(--mono); color:var(--dim); }
.sr-box { display:flex; align-items:center; gap:10px; min-height:44px; padding:0 14px; margin:0 0 12px; border:1px solid var(--line2); border-radius:var(--r-panel); background:var(--panel); }
.sr-box input { flex-grow:1; min-width:0; border:0; outline:0; font:inherit; font-size:15px; background:transparent; color:var(--fg); }
.sr-cnt { font-size:12px; color:var(--dim); white-space:nowrap; }
.sr-sub { position:absolute; left:-9999px; }
.sr-chips { display:flex; flex-wrap:wrap; gap:6px; margin:0 0 12px; }
.sr-chip { display:inline-flex; align-items:center; min-height:32px; padding:0 12px; box-sizing:border-box; border:1px solid var(--line); border-radius:var(--r-pill); background:var(--panel); color:var(--ink2); font-size:12px; cursor:pointer; list-style:none; }
.sr-chip.on { background:var(--fg); border-color:var(--fg); color:var(--bg); }
.sr-d[open] { flex-basis:100%%; } .sr-d label { display:inline-block; margin:8px 12px 0 0; font-size:12px; color:var(--dim); }
.sr-flt { margin:0 0 12px; font-size:12px; color:var(--dim); }
.sr-g { background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); margin:0 0 14px; min-width:0; }
.sr-h { display:flex; align-items:center; gap:8px; padding:10px 16px; border-bottom:1px solid var(--line2); font-size:12px; }
.sr-h b { font-weight:600; } .sr-n { color:var(--dim); } .sr-more { margin-left:auto; font-size:12px; }
.sr-r { display:flex; flex-direction:column; gap:4px; padding:10px 16px; border-top:1px solid var(--line2); color:var(--fg); font-size:14px; overflow-wrap:anywhere; }
.sr-h + .sr-r { border-top:0; }
.sr-meta { display:flex; align-items:center; gap:8px; font-size:12px; color:var(--dim); }
.sr-b { padding:1px 6px; border-radius:4px; background:var(--gray-bg); color:var(--ink2); }
.sr-t { font-weight:500; }
.sr-l { font:12px var(--mono); color:var(--ink2); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.sr-g mark { background:var(--orange-bg); color:inherit; border-radius:2px; padding:0 1px; }
@media (max-width:700px) { .cd .tiles { grid-template-columns:repeat(2, minmax(0, 1fr)); } .cd .cols { grid-template-columns:minmax(0, 1fr); } }
</style></head><body><main>
<a href="board.html">← 보드</a>
<h1>%(name)s</h1>
<div class="md">%(body)s</div>
</main></body></html>
"""

HOME_TEMPLATE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-title" content="작업 보드">%(refresh)s
<title>%(title)s — 작업 보드</title>
<style>
@@THEME@@
body { margin:0; padding:24px 16px 48px; background:var(--bg); color:var(--fg); font:14px/1.5 var(--sans); }
a { color:var(--blue); text-decoration:none; }
a:hover { text-decoration:underline; }
.progress { overflow:auto; max-height:520px; }   /* 줄이 몇이든 첫 화면 900px 안에서 끝나게 — 넘친 줄은 상자 안에서 민다 */
.why { margin:6px 0 0; font-size:12px; color:var(--orange); }
.meta { margin:6px 0 0; font-size:12px; color:var(--dim); }
.top .q { margin:2px 0 0; font-size:13px; color:var(--dim); }
.ans { margin:12px 0 4px; font-size:21px; line-height:1.45; font-weight:700; color:var(--fg); overflow-wrap:anywhere; }
.sub2 { margin:0 0 20px; font-size:13px; color:var(--dim); overflow-wrap:anywhere; }
.st { display:inline-flex; align-items:center; font-size:12px; font-weight:700; padding:0 8px; line-height:22px; border-left:4px solid var(--gray);
  background:var(--gray-bg); color:var(--ink2); white-space:nowrap; }
.st-ok { border-color:var(--teal); background:var(--teal-bg); color:var(--teal); }
.st-warn { border-color:var(--ochre); background:var(--ochre-bg); color:var(--ochre-ink); }
.st-stop { border-color:var(--orange); background:var(--orange-bg); color:var(--orange); }
.st-rest { border-color:var(--gray); background:var(--gray-bg); color:var(--dim); }
.prow { display:grid; grid-template-columns:minmax(0, 1.5fr) minmax(0, 1.5fr) 84px 92px; gap:6px 18px; align-items:center;
  padding:12px 18px; border-top:1px solid var(--line2); }
.prow:first-child { border-top:0; }
.prow.head { padding-block:8px; font-size:12px; color:var(--dim); position:sticky; top:0; background:var(--panel); }
.pn2 { display:flex; flex-direction:column; gap:3px; min-width:0; }
.pn2 .t { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.pn2 a.pl { color:var(--fg); font-weight:600; overflow-wrap:anywhere; }
.pn2 .pw { font-size:12px; color:var(--ink2); overflow-wrap:anywhere; }
.pg2 { display:flex; flex-direction:column; gap:4px; min-width:0; }
.pg2 .lab { font-size:12px; color:var(--dim); overflow-wrap:anywhere; }
.bar4 { display:flex; gap:1px; height:8px; border-radius:3px; background:var(--soft); overflow:hidden; }
.bar4 i { display:block; height:100%%; }
.bar4 .b4-done { background:var(--teal); } .bar4 .b4-run { background:var(--blue); } .bar4 .b4-wait { background:var(--gray); opacity:.55; } .bar4 .b4-stop { background:var(--orange); } .bar4 .b4-hold { background:var(--ochre); }
.cv { font-size:12px; color:var(--dim); min-width:0; }
.cv .k { display:none; font-size:11px; }
.cv b { font:600 18px var(--mono); color:var(--fg); }
.cv a b { color:var(--blue); }
details.fold { background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); margin:0 0 24px; }
details.fold > summary { cursor:pointer; padding:12px 18px; font-size:14px; font-weight:500; }
details.fold[open] > summary { border-bottom:1px solid var(--line2); }
details.fold > .panel, details.fold > section { margin:0; border:0; }
.dlist, .slist { list-style:none; margin:0; padding:0; }
.dl { display:flex; flex-direction:column; gap:8px; padding:14px 18px; border-top:1px solid var(--line2); min-width:0; }
.dl:first-child { border-top:0; }
.dmeta { display:flex; flex-wrap:wrap; align-items:center; gap:4px 10px; font-size:12px; color:var(--dim); }
.dmeta .pj { font-weight:600; color:var(--ink2); }
.blk { color:var(--orange); font-weight:600; }
.dq { margin:0; font-size:15px; font-weight:600; line-height:1.5; overflow-wrap:anywhere; }
.dwhy { margin:0; font-size:13px; color:var(--ink2); overflow-wrap:anywhere; }
a.pri { align-self:flex-start; display:inline-flex; align-items:center; min-height:32px; padding:0 14px; border-radius:8px;
  background:var(--fg); color:var(--panel); font-size:13px; }
details.stay > summary { font-size:12px; color:var(--dim); cursor:pointer; max-width:100%%; }
details.stay[open] > summary { margin-bottom:6px; }
.ctx { font-size:12px; color:var(--dim); overflow-wrap:anywhere; }
.ctx p { margin:2px 0; }
.sl { display:flex; flex-direction:column; gap:4px; padding:10px 18px; border-top:1px solid var(--line2); font-size:13px; min-width:0; overflow-wrap:anywhere; }
.sl:first-child { border-top:0; }
.sl .tag { font-size:11px; font-weight:600; color:var(--blue); }
.none { padding:12px 18px; margin:0; font-size:13px; color:var(--dim); }
.done-l { padding:8px 18px; border-top:1px solid var(--line2); font-size:13px; overflow-wrap:anywhere; }
@media (max-width:700px) {
  .prow { grid-template-columns:minmax(0, 1fr) minmax(0, 1fr); gap:8px 14px; }
  .prow .pn2, .prow .pg2 { grid-column:1/-1; }
  .prow.head { display:none; }
  .cv .k { display:block; }
  .ans { font-size:18px; }
}
</style></head><body>
<header class="top"><h1>%(title)s</h1><p class="q">%(question)s</p>%(err)s</header>
<h2 class="ans">%(answer)s</h2><p class="sub2">%(sub)s</p>
%(body)s
</body></html>
"""

TEMPLATE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-title" content="작업 보드">%(refresh)s
<title>작업 보드 — %(project)s</title>
<style>
@@THEME@@
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.6 var(--sans); }
.bh { display:flex; flex-wrap:wrap; align-items:center; gap:12px; padding:16px 20px; border-bottom:1px solid var(--line); background:var(--panel); }
.bh h1 { font-size:18px; margin:0; font-weight:700; }
.bh a { font-size:13px; color:var(--dim); text-decoration:none; }
.cnt { font-size:12px; color:var(--dim); }
.vt { display:flex; flex-wrap:wrap; gap:2px; margin-left:12px; padding:2px; border-radius:8px; background:var(--soft); }
.vt button { min-height:30px; padding:0 12px; border:0; border-radius:6px; background:transparent; font:inherit; font-size:12px; color:var(--dim); }
.vt a { display:inline-flex; align-items:center; min-height:30px; padding:0 12px; border-radius:6px; font-size:12px; color:var(--dim); }
.vt button[aria-selected="true"], .vt a[aria-selected="true"] { background:var(--panel); color:var(--fg); font-weight:600; }
.sg { flex:0 0 300px; min-width:0; display:flex; flex-direction:column; gap:8px; }
.lv { flex:1 1 auto; min-width:0; }
.note { margin:8px 20px 0; font-size:12px; color:var(--dim); }
.bd { display:flex; flex-wrap:wrap; align-items:flex-start; }
.bm { flex:999 1 720px; min-width:0; padding:16px 20px; display:flex; flex-direction:column; gap:16px; }
#peek { flex:1 1 340px; max-width:380px; padding:20px 22px; border-left:1px solid var(--line); background:var(--panel);
  display:flex; flex-direction:column; gap:14px; }
#peek[hidden] { display:none; }
.pkh { display:flex; align-items:center; gap:8px; font-size:12px; color:var(--dim); }
.pkh button { margin-left:auto; width:32px; height:32px; border:0; border-radius:6px; background:var(--soft); color:var(--fg); font:inherit; }
#pkb h2 { display:block; margin:0 0 12px; font-size:16px; color:var(--fg); }
#pkb .bg { display:flex; flex-wrap:wrap; gap:6px; margin:0 0 12px; }
#pkb dl { display:grid; grid-template-columns:96px 1fr; gap:8px 12px; margin:0 0 12px; font-size:13px; }
#pkb dt { color:var(--dim); } #pkb dd { margin:0; }
#pkb .open { display:inline-flex; align-items:center; min-height:36px; padding:0 14px; border-radius:8px; background:var(--fg); color:var(--panel);
  font-size:13px; font-weight:500; text-decoration:none; }
.strip { display:flex; flex-wrap:wrap; gap:12px; }
.sx { color:inherit; text-decoration:none; flex:1 1 280px; min-width:0; display:flex; align-items:center; gap:12px; padding:12px 14px; border:1px solid var(--line);
  border-radius:var(--r-card); background:var(--panel); }
.sid { font:12px var(--mono); color:var(--dim); }
.sn { flex-grow:1; min-width:0; font-weight:500; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.tr2 { width:90px; height:6px; border-radius:3px; background:var(--soft); overflow:hidden; }
.tr2 i { display:block; height:6px; background:var(--blue); } .tr2 i.full { background:var(--teal); }
.sf { font:12px var(--mono); color:var(--dim); }
main { display:flex; gap:12px; align-items:flex-start; overflow-x:auto; padding-bottom:8px; }
.col { flex:1 1 0; min-width:170px; display:flex; flex-direction:column; gap:8px; }
.col h2 { display:flex; justify-content:flex-start; align-items:center; gap:8px; margin:0; padding:0 4px 4px; font-size:14px; color:var(--fg); font-weight:600; }
.col h2::before { content:""; width:8px; height:8px; border-radius:50%%; background:var(--gray); }
.col h2 span { font-size:12px; color:var(--dim); font-weight:400; }
.c-아이디어 h2::before { background:var(--st-아이디어); } .c-대기 h2::before { background:var(--st-대기); }
.c-진행 h2::before { background:var(--st-진행); } .c-검토 h2::before { background:var(--st-검토); }
.c-보류 h2::before { background:var(--st-보류); } .c-완료 h2::before { background:var(--st-완료); }
.tb { position:relative; display:flex; flex-wrap:nowrap; align-items:center; gap:10px; padding:8px 12px; border:1px solid var(--line);
  border-radius:var(--r-card); background:var(--panel); white-space:nowrap; font-size:13px; }
.tb h2 { font-size:13px; margin:0; color:var(--dim); font-weight:600; }
.tb > a { min-width:0; max-width:16em; overflow:hidden; text-overflow:ellipsis; color:var(--fg); text-decoration:none; padding:2px 8px; border-radius:var(--r-pill); background:var(--soft); }
.tb > span { color:var(--dim); font-size:12px; }
.tb details { margin-left:auto; }
.tb summary { cursor:pointer; color:var(--dim); font-size:12px; }
.tb details ul { position:absolute; right:0; top:100%%; z-index:5; margin:4px 0 0; padding:10px 14px 10px 28px; min-width:320px; max-width:90vw;
  white-space:normal; border:1px solid var(--line); border-radius:var(--r-card); background:var(--panel); }
.flt { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-left:auto; font-size:12px; color:var(--ink2); }
.flt select, .flt input[type="search"] { min-height:32px; border:1px solid var(--line); border-radius:var(--r-pill); background:var(--panel); font:inherit; font-size:12px; color:var(--ink2); padding:0 10px; }
.card { display:flex; flex-direction:column; gap:8px; background:var(--card); border:1px solid var(--line);
  border-radius:var(--r-card); padding:12px; margin:0; text-decoration:none; color:inherit; }
.card:hover { border-color:var(--dim); }
.card[data-stop] { border-color:var(--orange-line); }
.c-보류 .card { background:var(--ochre-bg); border-color:var(--ochre); }
.d.hold { color:var(--ochre-ink); }
.card h3 { font-size:13px; margin:0; font-weight:500; line-height:1.45; }
.tg, .ln { display:flex; gap:8px; margin:0; font-size:12px; color:var(--dim); }
.tg { font-size:11px; align-items:center; } .tg span:first-child { font-family:var(--mono); }
.tg span:last-child, .ln span:last-child { margin-left:auto; }
.ln.wide { display:block; } .ln.wide span:last-child { margin-left:0; } .ln.wide .d { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.d.warn, .d.late { color:var(--orange); font-weight:500; } .d.fast { color:var(--teal); font-weight:500; }
.pips { display:flex; gap:3px; margin:0; }
.pips i { flex:1; height:4px; border-radius:2px; background:var(--off); }
.pips i.on { background:var(--blue); } .pips.stop i.on { background:var(--orange); } .pips.done i.on { background:var(--teal); }
.col .more { padding:0; font-size:12px; color:var(--dim); display:flex; flex-direction:column; gap:8px; }
.more summary { min-height:36px; display:flex; align-items:center; justify-content:center; border:1px dashed var(--dash); border-radius:var(--r-card); cursor:pointer; margin-bottom:8px; }
.more[open] summary { margin-bottom:0; }
.col form { margin:0; }
.phases { display:flex; gap:3px; margin:8px 0 0; }
.phases span { flex:1; font-size:10px; text-align:center; padding:3px 0; border-radius:4px;
  border:1px solid var(--line); color:var(--dim); }
.phases .on { background:var(--fg); border-color:var(--fg); color:var(--bg); font-weight:600; }
.meta, .why { margin:6px 0 0; font-size:12px; color:var(--dim); }
.why { color:var(--orange); }
.live { margin:6px 0 0; font-size:12px; color:var(--dim); white-space:nowrap;
  overflow:hidden; text-overflow:ellipsis; }
details.extra { margin:16px 20px 24px; padding:10px 14px; border:1px solid var(--line); border-radius:var(--r-card); background:var(--panel); }
details.extra summary { cursor:pointer; font-size:13px; color:var(--dim); }
@media (max-width:700px) { .bh { padding:12px 14px; } .bm { padding:12px 14px; } #peek { max-width:none; border-left:0; border-top:1px solid var(--line); } }
</style></head><body>
<header class="bh">%(head)s</header>
<div class="bd"><div class="bm">%(turns)s%(strip)s<main>%(cols)s</main></div>
<aside id="peek" aria-label="미리 보기" hidden><div class="pkh"><span>미리 보기</span><button type="button" id="pkx" aria-label="닫기">×</button></div><div id="pkb"></div></aside></div>
<details class="note"><summary>도움말</summary><p>파일이 진실이다. 상태를 바꾸려면 그 파일의 「상태:」 줄을 고친다. 만든 시각 %(now)s</p></details>
<script>
(function () {
  // 엿보기 — 카드(a.card) 바로 뒤 형제 template.pk 를 패널로 옮긴다. 순서를 바꾸면 render_html 의 card() 와 함께 고친다.
  var peek = document.getElementById('peek'), body = document.getElementById('pkb'), main = document.querySelector('main'), cur = null;
  var K = 'pk:' + location.pathname;
  function close() { peek.hidden = true; cur = null; try { sessionStorage.removeItem(K); } catch (x) {} }
  function show(a, t) {
    body.innerHTML = '';
    body.appendChild(t.content.cloneNode(true));
    cur = a;
    peek.hidden = false;
  }
  main.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('a.card') : null;
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    var t = a.nextElementSibling;
    if (!t || t.className !== 'pk') return;
    e.preventDefault();
    if (cur === a) { close(); return; }
    show(a, t);
    try { sessionStorage.setItem(K, a.getAttribute('href')); } catch (x) {}
  });
  // 10초 새로 그리기로 화면을 다시 받아도 열어 둔 카드를 다시 연다(탭 저장소)
  try {
    var h = sessionStorage.getItem(K);
    if (h) Array.prototype.some.call(document.querySelectorAll('main a.card'), function (a) {
      var t = a.nextElementSibling;
      if (a.getAttribute('href') !== h || !t || t.className !== 'pk') return false;
      show(a, t);
      return true;
    });
  } catch (x) {}
  document.getElementById('pkx').addEventListener('click', close);
})();
</script>
</body></html>
"""

# ── 명령 팔레트 (ISSUE-sc02-e6-search-2026-11-20) ──
# 화면 틀 셋의 `</body>` 앞에 끼우는 인라인 조각 하나 — 바깥 파일을 부르지 않는다. 틀은 `%` 서식이라 끼울 때 `%` 를 겹친다.
# 주소 글자열에 `board.html` 을 쓰지 않는다(기존 시험이 화면에서 `board.html"` 의 첫 자리를 센다).
PALETTE = """<div id="palette" hidden><div id="pbox"><div id="prow"><input id="pq" type="text" autocomplete="off" placeholder="명령이나 검색어"><kbd id="pesc">Esc</kbd></div><div id="plist"></div><div id="pfoot">↑↓ 고르기 · ↵ 열기 · Esc 닫기</div></div></div>
<style>
#palette { position:fixed; top:0; left:0; right:0; bottom:0; z-index:99; background:var(--overlay);
  display:flex; justify-content:center; align-items:flex-start; padding-top:12vh; }
#palette[hidden] { display:none; }
#pbox { width:min(640px, 92vw); max-height:70vh; overflow:auto; background:var(--bg); color:var(--fg);
  border:1px solid var(--line); border-radius:12px; padding:10px; }
#prow { display:flex; align-items:center; gap:10px; }
#pq { flex-grow:1; min-width:0; box-sizing:border-box; padding:8px 10px; font:15px sans-serif; color:var(--fg); background:var(--bg);
  border:1px solid var(--line); border-radius:8px; }
#pesc { font:11px var(--mono); border:1px solid var(--line); border-radius:4px; padding:1px 6px; color:var(--dim); }
#pfoot { margin-top:8px; padding-top:8px; border-top:1px solid var(--line2); font-size:11px; color:var(--dim); }
.ph { margin:10px 0 4px; font-size:12px; color:var(--dim); font-weight:600; }
.pm { margin:2px 0; padding:4px 8px; font-size:13px; color:var(--dim); }
.pi { display:flex; flex-wrap:wrap; align-items:center; padding:6px 8px; border-radius:6px; font-size:14px; cursor:pointer; }
.pi.on { background:var(--line); }
.pi small { flex-basis:100%; color:var(--dim); font-size:12px; }
.pi .pr { margin-left:auto; font-size:12px; color:var(--dim); }
</style>
<script>
(function () {
  var KEY = 'stoploop.recent', P = document.getElementById('palette'), Q = document.getElementById('pq');
  var L = document.getElementById('plist'), online = location.protocol !== 'file:';
  var rows = [], sel = 0, seq = 0, found = null, st = 'ok', proj = [];
  function recent() {
    try { var r = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(r) ? r : []; } catch (e) { return []; }
  }
  if (/^\\/p\\/[^\\/]+\\/[^\\/]+\\.md$/.test(location.pathname) && document.title !== '그런 카드 없음') {
    try {
      var rs = recent().filter(function (x) { return x.href !== location.pathname; });
      rs.unshift({title: document.title, href: location.pathname});
      localStorage.setItem(KEY, JSON.stringify(rs.slice(0, 10)));
    } catch (e) {}
  }
  function el(cls, text, sub) {
    var d = document.createElement('div'); d.className = cls; d.textContent = text;
    if (sub) { var s = document.createElement('small'); s.textContent = sub; d.appendChild(s); }
    L.appendChild(d); return d;
  }
  function hit(t) { var q = Q.value.trim().toLowerCase(); return !q || String(t).toLowerCase().indexOf(q) >= 0; }
  function item(t, h, sub, hint) {
    var i = rows.length, d = el(i === sel ? 'pi on' : 'pi', t, sub); rows.push(h);
    if (hint) { var r = document.createElement('span'); r.className = 'pr'; r.textContent = hint; d.insertBefore(r, d.querySelector('small')); }
    d.onclick = function () { location.href = h; };
  }
  // 입력이 화면 이름에 들면([이름, 주소]) 그 화면 하나 — 이름이 입력으로 시작하는 것이 먼저, 그다음 목록 순서
  function screenMatch(q, list) {
    var t = String(q).trim().toLowerCase(), best = null;
    if (!t) return null;
    list.forEach(function (x) {
      var n = String(x[0]).toLowerCase();
      if (n.indexOf(t) < 0) return;
      if (!best || (n.indexOf(t) === 0 && String(best[0]).toLowerCase().indexOf(t) !== 0)) best = x;
    });
    return best;
  }
  function draw() {
    L.textContent = ''; rows = [];
    var q = Q.value.trim(), pm = /^\\/p\\/([^\\/]+)\\//.exec(location.pathname), cmds = [];
    var rc = recent().filter(function (x) { return hit(x.title); });
    var names = (pm ? [decodeURIComponent(pm[1])] : proj.map(function (p) { return p['name']; }))
      .filter(function (n) { return hit('카드로 만들기 — ' + n); });
    names.forEach(function (n) { cmds.push(['카드로 만들기 — ' + n, '/p/' + encodeURIComponent(n) + '/improve?made=0#고르기', '동작']); });
    if (pm) {
      var mine = proj.filter(function (p) { return p['name'] === decodeURIComponent(pm[1]); })[0];
      if (mine && hit('대기로 올리기…')) cmds.push(['대기로 올리기…', mine['href'], '아이디어 카드']);
    }
    var NM = @@NAMES@@;
    var screens = [[NM['home'], '/'], [NM['map'], '/map'], [NM['work'], '/work'], [NM['todo'], '/todo'], [NM['wf'], '/workflow'], [NM['search'], '/search'], [NM['timeline'], '/timeline'], [NM['usage'], '/signals'], [NM['retro'], '/retro'], [NM['cards'], '/cards?보기=진행']]
      .concat(proj.map(function (p) { return [p['name'] + ' ' + NM['board'], p['href']]; }))
      .concat(proj.map(function (p) { return [NM['improve'] + ' — ' + p['name'], '/p/' + encodeURIComponent(p['name']) + '/improve']; }))
      .concat(proj.map(function (p) { return [NM['features'] + ' — ' + p['name'], '/p/' + encodeURIComponent(p['name']) + '/features']; }))
      .concat(proj.map(function (p) { return [NM['graph'] + ' — ' + p['name'], '/p/' + encodeURIComponent(p['name']) + '/graph']; }));
    screens.filter(function (x) { return hit(x[0]); }).forEach(function (x) { cmds.push([x[0], x[1], '화면 이동']); });
    el('ph', '가장 맞는 것');
    var sm = q && online && st !== 'err' ? screenMatch(q, screens) : null;
    if (sm) item(sm[0], sm[1], '', '화면 이동');
    if (!online || st === 'err') el('pm', '서버에서만 됩니다');
    else if (q) {
      if (st === 'load') el('pm', '찾는 중…');
      else if (found) item(found['title'], found['href'], found['프로젝트'] + (found['줄'] ? ' · ' + found['줄'] : ''));
      else if (!cmds.length && !rc.length) {
        el('pm', '찾은 것 없음');
        item('검색 화면에서 필터와 함께 찾기', '/search?q=' + encodeURIComponent(q));
      } else el('pm', '찾은 것 없음');
    }
    if (q) cmds.push(['검색 화면에서 모두 보기 — ' + q, '/search?q=' + encodeURIComponent(q), '검색']);
    el('ph', '명령');
    cmds.forEach(function (c) { item(c[0], c[1], '', c[2]); });
    el('ph', '최근 연 카드');
    if (!rc.length) el('pm', '아직 연 카드 없음');
    rc.forEach(function (x) { item(x.title, x.href); });
  }
  function ask() {
    var my = ++seq, q = Q.value.trim(); found = null; st = q ? 'load' : 'ok'; draw();
    if (!online) return;
    fetch('/search?as=json&q=' + encodeURIComponent(q)).then(function (r) { return r.json(); }).then(function (d) {
      if (my !== seq) return; found = d['가장 맞는 것']; proj = d['프로젝트'] || []; st = 'ok'; draw();
    }).catch(function () { if (my === seq) { st = 'err'; draw(); } });
  }
  function open() { P.hidden = false; Q.value = ''; sel = 0; ask(); Q.focus(); }
  function close() { P.hidden = true; }
  var PK = document.getElementById('pk'); if (PK) PK.addEventListener('click', open);
  Q.addEventListener('input', function () { sel = 0; ask(); });
  P.addEventListener('mousedown', function (e) { if (e.target === P) close(); });
  document.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && String(e.key).toLowerCase() === 'k') { e.preventDefault(); if (P.hidden) open(); else close(); return; }
    if (P.hidden) return;
    if (e.key === 'Escape') { close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(sel + 1, rows.length - 1); draw(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(sel - 1, 0); draw(); }
    else if (e.key === 'Enter' && rows[sel]) { location.href = rows[sel]; }
  });
  addEventListener('pageshow', function (e) { if (e.persisted) document.querySelectorAll('form.sending').forEach(function (f) { f.classList.remove('sending'); }); });
})();
</script>
"""
FILE_TEMPLATE = FILE_TEMPLATE.replace("</body>", PALETTE.replace("%", "%%") + "</body>").replace("@@THEME@@", THEME).replace("</style></head>", 좁은_CSS + "\n</style></head>", 1)
# 카드 상세 틀 — 같은 틀에서 윗부분(`<a>`·`<h1>`)만 `%(head)s` 로 바꿨다. 상세 전용 CSS 는 위 FILE_TEMPLATE 의 `<style>` 에 있다.
CARD_TEMPLATE = FILE_TEMPLATE.replace('<main>\n<a href="board.html">← 보드</a>\n<h1>%(name)s</h1>', '<main class="cd">\n%(head)s')
HOME_TEMPLATE = HOME_TEMPLATE.replace("</body>", PALETTE.replace("%", "%%") + "</body>").replace("@@THEME@@", THEME).replace("</style></head>", 좁은_CSS + "\n</style></head>", 1)
TEMPLATE = TEMPLATE.replace("</body>", PALETTE.replace("%", "%%") + "</body>").replace("@@THEME@@", THEME).replace("</style></head>", 좁은_CSS + "\n</style></head>", 1)


_표_구분줄 =re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
_제목줄 = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_목록줄 = re.compile(r"^([-*]|\d+\.)\s+(.*)$")


def _칸(line):
    """표 한 줄을 칸으로 나눈다. 바깥 막대는 뗀다."""
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def _표_시작(lines, i):
    return ("|" in lines[i] and i + 1 < len(lines) and "|" in lines[i + 1]
            and bool(_표_구분줄.match(lines[i + 1])))


def _블록_시작(lines, i):
    line = lines[i]
    return (line.strip().startswith("```") or bool(_제목줄.match(line))
            or bool(_목록줄.match(line)) or _표_시작(lines, i))


def 본문_그리기(text):
    """작업 파일 글을 화면 본문 HTML 로 바꾼다. 제목·표·목록·코드 블록 넷만 그린다.

    모든 글자는 태그를 붙이기 전에 html.escape 를 거친다 — 파일 안의 태그는
    글자로만 남고, 링크·이미지처럼 파일 내용으로 태그 속성을 만드는 모양은 없다.
    실패하면 예외를 그대로 올린다. 잡아서 원문으로 돌아가는 것은 부르는 쪽이다.
    """
    esc = html.escape
    lines = text.split("\n")
    out, i = [], 0
    if lines and lines[0].strip() == "---":               # 머리말은 원문 그대로
        end = next((j for j in range(1, len(lines)) if lines[j].strip() == "---"), None)
        if end is not None:
            out.append("<pre>%s</pre>" % esc("\n".join(lines[:end + 1])))
            i = end + 1
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.strip().startswith("```"):              # 닫히지 않으면 끝까지 코드다
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            out.append("<pre>%s</pre>" % esc("\n".join(code)))
        elif _제목줄.match(line):
            m = _제목줄.match(line)
            out.append("<h%d>%s</h%d>" % (len(m.group(1)), esc(m.group(2)), len(m.group(1))))
            i += 1
        elif _표_시작(lines, i):
            head = "".join("<th>%s</th>" % esc(c) for c in _칸(line))
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(c) for c in _칸(lines[i])))
                i += 1
            out.append("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
                       % (head, "".join(rows)))
        elif _목록줄.match(line):
            tag = "ol" if line[0].isdigit() else "ul"
            items = []
            while i < len(lines):
                m = _목록줄.match(lines[i])
                if m and ("ol" if m.group(1)[0].isdigit() else "ul") == tag:
                    items.append(m.group(2))
                elif m or not lines[i].strip() or not lines[i][0].isspace():
                    break                                # 다른 목록·빈 줄·들여쓰기 없는 글에서 끝
                else:
                    items[-1] += "\n" + lines[i].strip() # 들여 쓴 줄은 앞 항목에 붙는다
                i += 1
            out.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % esc(t) for t in items), tag))
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not (para and _블록_시작(lines, i)):
                para.append(lines[i].strip())
                i += 1
            out.append("<p>%s</p>" % esc("\n".join(para)))
    return "\n".join(out)


PORT_BASE = 8700          # 고정 자리 — 이 기계의 보드 서버는 여기 하나다


class 작업파일서버(http.server.SimpleHTTPRequestHandler):
    """작업 파일(`.md`)은 브라우저가 읽을 수 있게 감싸서 내보낸다.

    그냥 두면 브라우저가 `.md` 를 내려받기로 처리해 내용이 안 보인다. 제목·표·목록·
    코드 블록 넷만 그리는 작은 변환기(`본문_그리기`)를 두고, 그리다 실패하면 원문을
    글자 그대로 보인다. 보드로 돌아가는 줄은 어느 쪽이든 있다.
    """

    def log_message(self, *args, **kw):
        pass                                            # 접속 기록은 안 찍는다

    def _폴더_안(self, path):
        """`path` 를 심볼릭 링크까지 풀어도 내주는 폴더(`self.directory`) 안인가 — 폴더 안 링크로 바깥 파일이 읽히는 길을 막는다."""
        return 폴더_안(self.directory, path)

    def send_head(self):
        if not self._폴더_안(self.translate_path(self.path)):
            self.send_error(404, "File not found")
            return None
        return super().send_head()

    def do_GET(self):
        path = self.translate_path(self.path)           # 폴더 밖으로 못 나간다
        if path.endswith(".md") and os.path.isfile(path) and self._폴더_안(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                body = f.read()
            try:
                shown = 본문_그리기(body)
            except Exception:                            # 그리기가 무엇으로 실패하든 원문이 보인다
                shown = "<pre>%s</pre>" % html.escape(body)
            page = (_화면들_채우기(FILE_TEMPLATE) % {"name": html.escape(os.path.basename(path)),
                                     "body": shown}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        return http.server.SimpleHTTPRequestHandler.do_GET(self)


# ── 이 기계의 보드 하나 (ISSUE-sc02-e1-machine-board-2026-11-20) ──
# 보는 목록 파일 — 배차의 `dispatch.PROJECTS_JSON` 과 같은 파일이다(보드는 배차를 가져오지 않는다).
# 등록 목록은 `"projects"`, 보기 목록은 새 열쇠 `"보기"` — 배차는 `"projects"` 만 읽으므로 보기만 한 프로젝트는 안 집는다.
LIST_FILE = os.path.expanduser("~/.stop-loop/projects.json")
BOARD_HEADER = "X-Stop-Loop-Board"
LAUNCH_DIR = os.path.expanduser("~/Library/LaunchAgents")
LAUNCH_LABEL = "dawn-island.stop-loop.board"
등록_시도 = 10          # 상주 켜기의 `bootstrap` 횟수 — 앞 서비스가 다 내려가기 전에는 오류 5 다
등록_간격 = 1.0         # 초. 모두 9초를 기다린다 — launchd 가 강제로 끝내는 상한(exit timeout 5초)보다 길다


def watched_projects():
    """(보는 목록, 오류 글). 항목은 {name, path, 표시, 기기, 보기}. `보기` 는 `"보기"` 목록에서만 온 항목이면 참(`"projects"` 에도 있으면 거짓). 같은 이름은 앞의 것 하나, 목록 파일은 부를 때마다 다시 읽는다."""
    try:
        with open(LIST_FILE, encoding="utf-8") as f:
            data = json.load(f)
        raw = [(k, x) for k in ("projects", "보기") for x in (data.get(k) or [])]
    except FileNotFoundError:
        return [], ""
    except (OSError, ValueError, AttributeError, TypeError) as e:
        return [], "목록 파일을 읽지 못했다 — %s: %s" % (LIST_FILE, e)
    out = {}
    for k, x in raw:
        if not isinstance(x, dict) or not x.get("name") or not x.get("path"):
            continue
        name, path = str(x["name"]), os.path.expanduser(str(x["path"]))
        if name in out:
            if os.path.abspath(out[name]["path"]) != os.path.abspath(path):
                out[name]["표시"].append("같은 이름이 다른 경로로도 있다: %s" % path)
            continue
        out[name] = {"name": name, "path": path, "표시": [] if os.path.isdir(path) else ["경로 없음"],
                     "기기": str(x.get("기기") or ""), "보기": k == "보기"}
    return list(out.values()), ""


def 목록_올리기(경로, 기기="", 배차=False):
    """보는 목록 파일에 프로젝트 하나를 올린다(기본 `"보기"`, 배차면 `"projects"`). (바꿨나, 알림 한 줄).
    같은 경로가 어느 열쇠에든 있으면·같은 이름이 다른 경로로 있으면·목록 파일이 깨졌으면 파일을 쓰지 않는다. 쓸 때는 임시 파일에 쓰고 바꿔 끼운다."""
    경로 = os.path.abspath(os.path.expanduser(경로))
    이름 = os.path.basename(경로.rstrip(os.sep)) or 경로
    깨짐 = lambda why: (False, "목록 파일을 읽지 못했다 — %s: %s — 쓰지 않았다" % (LIST_FILE, why))  # noqa: E731
    try:
        with open(LIST_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return 깨짐("가장 바깥이 객체가 아니다")
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as e:
        return 깨짐(e)
    for k in ("projects", "보기"):
        if not isinstance(data.get(k) or [], list):
            return 깨짐("%s 가 목록이 아니다" % k)
        for x in data.get(k) or []:
            if not isinstance(x, dict) or not x.get("name") or not x.get("path"):
                continue
            if os.path.abspath(os.path.expanduser(str(x["path"]))) == 경로:
                return False, "이미 보는 목록에 있다 — %s · %s — 바꾸지 않았다" % (k, x["name"])
            if str(x["name"]) == 이름:
                return False, "같은 이름 %s 이 다른 경로로 보는 목록에 있다(%s) — 쓰지 않았다" % (이름, x["path"])
    열쇠 = "projects" if 배차 else "보기"
    항목 = {"name": 이름, "path": 경로}
    if 기기:
        항목["기기"] = 기기
    data[열쇠] = list(data.get(열쇠) or []) + [항목]
    tmp = LIST_FILE + ".쓰는중"
    try:
        os.makedirs(os.path.dirname(LIST_FILE), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, LIST_FILE)
    except OSError as e:
        return False, "목록 파일을 쓰지 못했다 — %s: %s" % (LIST_FILE, e)
    return True, "보는 목록에 올렸다 — %s · %s · %s" % (열쇠, 이름, 경로)


def 연결(경로, 기기="", 배차=False):
    """`--연결` — 그 프로젝트의 원격을 한 번 읽어 연결 확인을 찍고, 보는 목록에 올린다. 프로젝트 파일은 쓰지 않는다. 종료 값을 돌려준다."""
    경로 = os.path.abspath(os.path.expanduser(경로))
    if not os.path.isdir(경로):
        print("폴더가 아니다: %s" % 경로)
        return 1
    확인 = read_remote(경로).get("확인") or []
    for x in 확인:
        print("연결 확인 — %s — 고칠 값: %s" % (x["까닭"], x["고칠"]))
    이름없음 = not this_machine_read()
    if 이름없음:
        print('연결 확인 — 이 기기 이름이 없어 카드에 호스트 이름이 찍힘 — 고칠 값: "이 기계": "<기기 이름>" 넣기 (%s)' % LIST_FILE)
    if not 확인 and not 이름없음:
        print("연결 확인 — 문제 없음")
    바뀜, 말 = 목록_올리기(경로, 기기, 배차)
    print(말)
    return 0 if 바뀜 or 말.startswith("이미") else 1


def _이름(project):
    """프로젝트 경로의 보는 목록 이름. 목록에 없으면 폴더 이름."""
    for p in watched_projects()[0]:
        if os.path.abspath(p["path"]) == os.path.abspath(project):
            return p["name"]
    return os.path.basename(os.path.abspath(project))


def _보는목록(extra=None):
    items, err = watched_projects()
    if extra and extra["name"] not in {p["name"] for p in items}:
        items.append(extra)
    return items, err


# ── 다른 기계의 진행 (ISSUE-sc02-e3-merge-machines-2026-11-20) ──
# 원격 기준 가지의 카드 머리말을 읽어 이 기계 카드와 합쳐 보인다. 읽기는 상주의 `원격바퀴` 실이 하고,
# 화면 요청은 그 실이 메모리에 둔 그림(`REMOTE`)만 쓴다. 작업 사본의 파일·색인·참조는 건드리지 않는다.
REMOTE_EVERY = 60          # 원격바퀴의 주기(초)
REMOTE_GIT_TIMEOUT = 20    # 원격 git 호출 한 번의 상한(초) — 러너 `CARD_GIT_TIMEOUT` 과 같다
REMOTE_FETCH_TIMEOUT = 90  # 읽기(`read_remote`)의 `fetch` 한 줄만의 상한(초). 큰 저장소는 20초를 넘긴다. 쓰기 경로는 20 그대로
CARD_PUSH_DIR = os.path.expanduser("~/.stop-loop/card-push")   # 러너가 올리기 결과를 쓰는 폴더. 보드는 읽기만 한다
REMOTE = {}                # {프로젝트 절대 경로: 그림}
REMOTE_STALE_SEC = 300     # 마지막 성공 때가 이보다 오래면 사이드바가 「5분 넘게 못 받음」 경고를 낸다
REMOTE_CLONE_TIMEOUT = 900  # 거울을 처음 만드는 `clone` 의 상한(초) — 사본 객체를 복사하므로 큰 저장소도 내려받지는 않는다

# ── 보드의 원격 출처: 거울 · 그림 파일 · 사람 손 기록 자리 (ISSUE-board-remote-b-mirror-2026-11-26) ──
# 거울 = 프로젝트마다 보드 전용 bare 저장소. 원격 기준 가지를 `refs/remotes/origin/<가지>` 로 받아 둔다. 작업 사본에는 쓰지 않는다.
# 그림 파일 = `REMOTE` 의 그림을 프로젝트마다 파일로 남긴 것 — 다시 띄우면 첫 원격 확인 전에도 이것으로 시작한다.
# 이름은 프로젝트 폴더 이름(basename)이다 — `HUMAN_DIR` 저장 이름과 같은 규칙이라 보는 목록 안에서 겹치지 않는다고 본다.
MIRROR_DIR = os.path.expanduser("~/.stop-loop/mirrors")
CACHE_DIR = os.path.expanduser("~/.stop-loop/board-cache")
RESOLVED_DIR = os.path.expanduser("~/.stop-loop/human-resolved")


def _폴더이름(project):
    return os.path.basename(os.path.abspath(project))


def _거울_경로(project):
    return os.path.join(MIRROR_DIR, _폴더이름(project) + ".git")


def _끝_있음(project):
    """원격 그림에 끝이 있는 프로젝트(한 번이라도 읽었거나 그림 파일에서 불러옴) — 카드·시나리오·이력의 출처가 거울이다."""
    return bool((REMOTE.get(os.path.abspath(project)) or {}).get("끝"))


def _읽을_저장소(project):
    """이력을 읽는 git 의 대상 — 그림에 끝이 있고 거울이 있으면 거울, 아니면 작업 사본. 거울 자신을 넘기면 그대로 돌려준다."""
    return _거울_경로(project) if _끝_있음(project) and os.path.isdir(_거울_경로(project)) else project

# ── 읽기 계산을 잠깐 저장한다 (ISSUE-ui-0-server-threads-2026-11-22) ──
# 열쇠 = 화면 종류 + 인자 + 보는 프로젝트마다 판(`_판` — 원격 끝과, 거울에서 읽지 않으면 작업 사본 참조 해시). 하나라도 바뀌면 다시 계산한다.
# 판을 못 읽으면 저장도 재사용도 하지 않는다. 프로세스 메모리뿐 — 만료·상한 없음(커지면 그때 건다).
_저장소 = {}               # {열쇠: 결과}

# ── 한 번의 계산 안에서만 같은 git 읽기를 나눠 쓴다 (ISSUE-board-analysis-speed-2026-12-05) ──
# `read_signals`·`read_retro` 한 번이 도는 동안 그 실(스레드)에만 있는 기억 — 카드 이력 나눔표·소각 로그.
# 계산이 끝나면(예외여도) 버리고, 실패한 읽기는 담지 않는다. 계산 밖(카드 상세·찾기)에서 부르면 지금처럼 매번 읽는다.
_한번 = threading.local()


@contextlib.contextmanager
def _한번_읽기():
    if getattr(_한번, "이력", None) is not None:      # 이미 계산 안이면 바깥 기억을 그대로 쓴다
        yield
        return
    _한번.이력, _한번.소각 = {}, {}
    try:
        yield
    finally:
        _한번.이력 = _한번.소각 = None


def 저장_비우기():
    _저장소.clear()


def _git_폴더(project):
    """`(이 작업 사본의 git 폴더, 공용 git 폴더)` — 작업 트리(`.git` 이 파일)면 그 파일이 가리키는 곳과 `commondir`. git 저장소가 아니면 None."""
    gitdir = os.path.join(project, ".git")
    if os.path.isfile(gitdir):
        try:
            with open(gitdir, encoding="utf-8") as f:
                줄 = f.read().strip()
        except (OSError, UnicodeDecodeError):
            return None
        if not 줄.startswith("gitdir:"):
            return None
        gitdir = os.path.join(project, 줄[len("gitdir:"):].strip())
    if not os.path.isdir(gitdir):
        return None
    try:
        with open(os.path.join(gitdir, "commondir"), encoding="utf-8") as f:
            return gitdir, os.path.normpath(os.path.join(gitdir, f.read().strip()))
    except (OSError, UnicodeDecodeError):
        return gitdir, gitdir


def _참조_해시(project):
    """작업 사본 참조의 지금 상태 — `HEAD`·`FETCH_HEAD`·`packed-refs`·`refs/` 아래 파일과 다른 작업 트리 `HEAD` 의 글을 모은 해시.
    `git rev-parse --all` 이 바뀌면 이것도 바뀐다. git 을 띄우지 않는다. git 저장소가 아니면 None."""
    폴더 = _git_폴더(project)
    if 폴더 is None:
        return None
    gitdir, common = 폴더
    paths = [os.path.join(gitdir, "HEAD"), os.path.join(gitdir, "FETCH_HEAD"), os.path.join(common, "packed-refs")]
    for root, dirs, files in os.walk(os.path.join(common, "refs")):
        dirs.sort()
        paths += [os.path.join(root, f) for f in sorted(files)]
    try:
        paths += [os.path.join(common, "worktrees", w, "HEAD") for w in sorted(os.listdir(os.path.join(common, "worktrees")))]
    except OSError:
        pass
    h = hashlib.sha1()
    for p in paths:
        try:
            with open(p, "rb") as f:
                글 = f.read()
        except OSError:
            글 = b"-"
        h.update(p.encode("utf-8") + b"\0" + 글 + b"\0")
    return h.hexdigest()


def _판(project):
    """프로젝트 이력 읽기가 보는 저장소의 지금 상태 — `(원격 끝·오류·없음, 작업 사본 참조 해시)`. 거울에서 읽으면 해시 자리는 빈 글이다.
    git 을 띄우지 않는다. 거울에서 읽지 않는데 작업 사본이 git 저장소가 아니면 None."""
    그림 = REMOTE.get(os.path.abspath(project)) or {}
    끝 = (그림.get("끝") or "", 그림.get("오류") or "", bool(그림.get("없음")))
    if 그림.get("끝") and os.path.isdir(_거울_경로(project)):
        return 끝, ""
    해시 = _참조_해시(project)
    return None if 해시 is None else (끝, 해시)


def _파일판(project):
    """git 에 안 잡히는 화면 입력의 지금 상태 — 작업 사본의 작업목록·할 일·계획 파일, 회고 변경표·검토 기록, 이 기기의 실행 상태·신호 파일,
    보는 목록 파일마다 (경로, 크기, 수정 시각)을 모은 해시. git 을 띄우지 않는다(`os.stat` 만)."""
    폴더명 = _폴더이름(project)
    out = []
    for d, 앞 in ((os.path.join(project, "docs", "backlog"), ""), (os.path.join(project, "docs", "todo"), ""),
                 (os.path.join(project, "docs", "plan"), ""), (STATUS_DIR, 폴더명 + "__")):
        try:
            with os.scandir(d) as 들:
                for e in 들:
                    if e.name.startswith(앞) and e.is_file():
                        st = e.stat()
                        out.append((e.path, st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((d, None, None))
    for path in (os.path.join(project, _변경표_경로), os.path.join(project, 검토_경로),
                 os.path.join(SIGNALS_DIR, 폴더명 + "__options.md"), os.path.join(SIGNALS_DIR, 폴더명 + "__trend.jsonl"), LIST_FILE):
        try:
            st = os.stat(path)
            out.append((path, st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((path, None, None))
    return hashlib.sha1(repr(sorted(out, key=repr)).encode("utf-8")).hexdigest()


def _판들(items, 파일=False):
    """보는 프로젝트마다 `_판` — `파일` 이면 `_파일판` 을 곁들인다. 하나라도 None 이면 None."""
    판들 = tuple(_판(i["path"]) for i in items)
    if not items or None in 판들:
        return None
    return tuple((v, _파일판(i["path"])) for v, i in zip(판들, items)) if 파일 else 판들


def _열쇠(이름, items, 인자):
    판들 = _판들(items)
    if 판들 is None:
        return None
    return (이름, repr(sorted(인자.items())), tuple((i["path"],) + 판 for i, 판 in zip(items, 판들)))


def _잠깐저장(이름, items, 인자, 계산):
    """같은 열쇠면 앞서 계산한 결과의 사본을, 아니면 `계산()` 의 결과를 저장하고 그 사본을 돌려준다. 예외는 저장 없이 그대로 올린다."""
    열쇠 = _열쇠(이름, items, 인자)
    if 열쇠 is None:
        return 계산()
    if 열쇠 in _저장소:
        return copy.deepcopy(_저장소[열쇠])
    with 뒤_살핌() as 모은:
        값 = 계산()
    if not 모은:                                       # 뒤 계산의 지난 값이나 처음 계산 중인 것으로 만든 결과는 담지 않는다
        _저장소[열쇠] = copy.deepcopy(값)
    return 값


# ── 화면 자료를 뒤에서 계산해 둔다 (2026-12-08 직접 수정 — 결정 화면은 요청 안에서 git 을 띄우지 않는다) ──
# 열쇠마다 마지막으로 계산한 값과 그때의 판. 요청은 판이 같으면 그 값을 쓰고, 다르면 뒤 일꾼에게 계산을 맡긴 뒤 `뒤_기다림` 초만
# 기다린다 — 그 안에 안 끝나면 지난 값을 낸다. 값은 `CACHE_DIR/뒤계산-<코드 판>/` 에도 남아 다시 띄워도 지난 값으로 시작한다.
# 원격바퀴가 원격을 새로 읽을 때마다 `데우기` 가 판이 바뀐 것을 미리 맡긴다 — 요청이 올 때는 대개 새 값이 있다.
뒤_기다림 = 0.5
뒤_보관_초 = 86400           # 이보다 오래 요청이 없던 화면 자료는 데우기가 다시 계산하지 않는다
뒤_파일_보관_초 = 7 * 86400   # 이보다 오래 쓰지 않은 뒤계산 파일은 데우기가 지운다
_뒤 = {}                    # {열쇠: {"열쇠", "판", "값", "때", "차례"}}
_뒤_일 = {}                 # {열쇠: (판, Future, 차례)}
_뒤_길 = {}                 # {열쇠: (판 함수, 계산, 마지막 요청 monotonic)} — 데우기가 다시 맡길 화면 자료
_뒤_실패 = {}               # {열쇠: (판, 까닭, 때)} — 마지막 새 계산이 실패한 까닭. 지난 값과 함께 보인다
_뒤_차례 = itertools.count(1)  # 맡긴 차례 — 늦게 끝난 옛 판의 계산이 새 값을 덮지 않게
_뒤_잠금 = threading.Lock()
_마감 = threading.local()     # 요청 하나가 뒤 계산을 기다릴 수 있는 끝 시각(monotonic) — 재료 여럿을 기다려도 합이 `뒤_기다림` 을 넘지 않는다
_살핌 = threading.local()     # `뒤_살핌` 이 모으는 구역의 사정
_뒤_일꾼 = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="뒤계산")
with open(os.path.abspath(__file__), "rb") as _f:
    코드판 = hashlib.sha1(_f.read()).hexdigest()[:12]   # 이 board.py 의 글 — 코드가 바뀌면 디스크에 남은 옛 계산 값을 쓰지 않는다


class 계산중(Exception):
    """뒤 계산이 아직 한 번도 끝나지 않아 보일 값이 없다."""

    def __str__(self):
        return 처음_계산중


지난값 = collections.namedtuple("지난값", "때 실패")    # 지난 값을 낼 때 — 그 값을 계산한 때와 마지막 새 계산이 실패한 까닭(없으면 빈 글)


def _뒤_폴더():
    return os.path.join(CACHE_DIR, "뒤계산-" + 코드판)


def 뒤_옛폴더_지우기():
    """다른 코드 판이 남긴 뒤계산 폴더를 지운다 — 상주를 띄울 때 부른다."""
    try:
        for n in os.listdir(CACHE_DIR):
            if n.startswith("뒤계산") and os.path.join(CACHE_DIR, n) != _뒤_폴더():
                shutil.rmtree(os.path.join(CACHE_DIR, n), ignore_errors=True)
    except OSError:
        pass


def _뒤_파일(열쇠):
    return os.path.join(_뒤_폴더(), hashlib.sha1(repr(열쇠).encode("utf-8")).hexdigest() + ".pickle")


def _뒤_불러오기(열쇠):
    try:
        with open(_뒤_파일(열쇠), "rb") as f:
            rec = pickle.load(f)          # 이 보드만 쓰고 읽는 `~/.stop-loop/board-cache/` 아래 파일이다
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError, ImportError, IndexError, TypeError, ValueError):
        return None
    if not isinstance(rec, dict) or rec.get("열쇠") != 열쇠:
        return None
    rec["차례"] = 0
    _뒤[열쇠] = rec
    return rec


def _뒤_돌리기(열쇠, 판, 계산, 알림, 차례):
    시작 = time.monotonic()
    try:
        값 = 계산()
    except Exception as e:
        with _뒤_잠금:
            _뒤_실패[열쇠] = (판, str(e) or type(e).__name__, dt.datetime.now())
        raise
    rec = {"열쇠": 열쇠, "판": 판, "값": 값, "때": dt.datetime.now(), "차례": 차례}
    if 알림:
        print("뒤 계산 끝 — %s (%.1f초)" % (열쇠[0], time.monotonic() - 시작), flush=True)
    with _뒤_잠금:
        if (_뒤.get(열쇠) or {}).get("차례", 0) > 차례:
            return rec
        _뒤[열쇠] = rec
        _뒤_실패.pop(열쇠, None)
    path = _뒤_파일(열쇠)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".쓰는중")
        with os.fdopen(fd, "wb") as f:
            pickle.dump(rec, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
    except (OSError, pickle.PicklingError, TypeError, AttributeError) as e:
        print("뒤 계산 저장 실패 (메모리에는 있다): %s" % e, flush=True)
    return rec


def _뒤_알림(사정):
    목록 = getattr(_살핌, "목록", None)
    if 목록 is not None:
        목록.append(사정)


def 뒤값(열쇠, 판함수, 계산, 기다림=None, 되풀이=True):
    """`(값, 낡음)` — 지금 판으로 계산한 값이면 낡음이 None, 새로 계산하는 동안(또는 새 계산이 실패해) 지난 값을 낸 것이면 `지난값(때, 실패)`.
    판이 None 이거나 뒤 일꾼 안에서 부르면 저장 없이 그 자리에서 계산한다. 보일 값이 하나도 없으면 `계산중`,
    지난 값도 없이 새 계산이 실패하면 그 예외. 돌려준 값은 여러 요청이 함께 쓰므로 고치지 않는다.
    `되풀이` 면 데우기가 판이 바뀔 때마다 이 열쇠를 다시 맡긴다 — 계산이 부른 때의 인자를 붙잡는 것(원격 끝 등)은 False 로 부른다.
    `뒤_살핌` 안에서 부르면 지난 값·처음 계산 중인 사정을 그 구역에 모은다."""
    판 = 판함수()
    if 판 is None or threading.current_thread().name.startswith("뒤계산"):
        return 계산(), None
    with _뒤_잠금:
        if 되풀이:
            _뒤_길[열쇠] = (판함수, 계산, time.monotonic())
        rec = _뒤.get(열쇠) or _뒤_불러오기(열쇠)
        if rec and rec["판"] == 판:
            return rec["값"], None
        일 = _뒤_일.get(열쇠)
        if 일 is None or 일[0] != 판 or (일[1].done() and 일[1].exception() is not None):
            if 일 is not None:
                일[1].cancel()
            차례 = next(_뒤_차례)
            일 = (판, _뒤_일꾼.submit(_뒤_돌리기, 열쇠, 판, 계산, 되풀이, 차례), 차례)
            _뒤_일[열쇠] = 일
    기다림 = 뒤_기다림 if 기다림 is None else 기다림
    마감 = getattr(_마감, "때", None)
    if 마감 is not None:
        기다림 = min(기다림, max(0.0, 마감 - time.monotonic()))
    try:
        return 일[1].result(timeout=기다림)["값"], None
    except concurrent.futures.TimeoutError:
        if not rec:
            _뒤_알림(("처음", 열쇠))
            raise 계산중() from None
    except concurrent.futures.CancelledError:
        if not rec:
            _뒤_알림(("처음", 열쇠))
            raise 계산중() from None
    except Exception:
        if not rec:
            raise
    실패 = _뒤_실패.get(열쇠)
    지난 = 지난값(rec["때"], 실패[1] if 실패 and 실패[0] == 판 else "")
    _뒤_알림(("낡음", 열쇠, 지난))
    return rec["값"], 지난


def _뒤_맡기기(열쇠, 판함수, 계산):
    """기다리지 않고 맡기기만 한다 — 데우기용. 계산의 예외는 삼킨다(요청이 다시 맡기며 그때 올린다)."""
    try:
        뒤값(열쇠, 판함수, 계산, 기다림=0)
    except Exception:                                # noqa: BLE001
        pass


def _열쇠_프로젝트들(열쇠):
    """화면 자료 열쇠가 담은 프로젝트 경로들 — `(이름, 인자, (경로…))` 또는 `(이름, 경로)`."""
    return set(열쇠[2]) if len(열쇠) > 2 else {열쇠[1]}


def 뒤_다시_기다림(이름, 상한, project=None):
    """요청된 적 있는 `이름` 화면 자료(`project` 를 주면 그 프로젝트가 든 것만)를 지금 판으로 다시 맡기고 모두 끝나기를 `상한` 초까지 기다린다 —
    쓰기 직후 돌아갈 화면이 옛 값을 내지 않게. 판이 같은 것은 다시 계산하지 않는다. 모두 끝났으면 True."""
    곳 = os.path.abspath(project) if project else None
    with _뒤_잠금:
        길 = [(k, v[0], v[1]) for k, v in _뒤_길.items() if k[0] == 이름 and (곳 is None or 곳 in {os.path.abspath(x) for x in _열쇠_프로젝트들(k)})]
    for 열쇠, 판함수, 계산 in 길:
        _뒤_맡기기(열쇠, 판함수, 계산)
    일들 = [x[1] for k, _, _ in 길 for x in [_뒤_일.get(k)] if x]
    return not concurrent.futures.wait(일들, timeout=상한).not_done


@contextlib.contextmanager
def 뒤_살핌():
    """이 안에서 부른 `뒤값` 이 지난 값을 냈거나 아직 처음 계산 중이면 그 사정을 모은 목록을 준다 — 화면 구역마다 한 줄로 보이려고."""
    앞 = getattr(_살핌, "목록", None)
    _살핌.목록 = []
    try:
        yield _살핌.목록
    finally:
        모은 = _살핌.목록
        _살핌.목록 = 앞
        if 앞 is not None:
            앞.extend(모은)


def 낡음_글(지난):
    """지난 값을 낼 때 화면 위에 싣는 한 줄. 새 값이면 빈 글."""
    if 지난 is None:
        return ""
    글 = "새로 계산 중 — 아래는 %s 에 계산한 값이다. 잠시 뒤 다시 열면 새 값이 보인다." % 지난.때.strftime("%H:%M")
    return 글 + (" 마지막 새 계산은 실패했다 — %s" % 지난.실패 if 지난.실패 else "")


처음_계산중 = "처음 계산하는 중 — 잠시 뒤 다시 열면 보인다"


def 살핌_글(모은):
    """`뒤_살핌` 이 모은 사정을 한 줄 글로 — 처음 계산 중인 것이 있으면 그것, 아니면 가장 오래된 지난 값의 때와 실패 까닭. 없으면 빈 글."""
    if not 모은:
        return ""
    if any(x[0] == "처음" for x in 모은):
        return 처음_계산중
    지난 = min((x[2] for x in 모은), key=lambda v: v.때)
    return 낡음_글(지난값(지난.때, next((x[2].실패 for x in 모은 if x[2].실패), "")))


def 살핌_줄(모은):
    """`살핌_글` 을 구역 위 한 줄 HTML 로. 없으면 빈 글."""
    글 = 살핌_글(모은)
    return '<p class="sg-hint" data-k="계산중">%s</p>' % html.escape(글) if 글 else ""


def _토큰(account):
    """`gh auth token --user <계정>` 의 토큰. 못 얻으면 None (`runner.gh_token` 과 같다 — 보드는 runner 를 가져오지 못한다)."""
    try:
        env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
        res = subprocess.run(["gh", "auth", "token", "--user", account], capture_output=True, text=True, env=env)
    except OSError:
        return None
    return (res.stdout.strip() or None) if res.returncode == 0 else None


def _원격_git(project, *args, env=None, timeout=None):
    """보드가 원격 git 을 부르는 자리(읽기와 카드 올리기). 묻는 창을 띄우지 않고, 시간 넘김·실행 불가도 실패한 결과로 돌려준다.
    `timeout` 이 없으면 REMOTE_GIT_TIMEOUT."""
    e = dict(os.environ if env is None else env)
    e["GIT_TERMINAL_PROMPT"] = "0"
    try:
        return subprocess.run(["git", *args], cwd=project, env=e, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=REMOTE_GIT_TIMEOUT if timeout is None else timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "시간 초과")
    except OSError as err:
        return subprocess.CompletedProcess(args, 127, "", str(err))


def _끝줄(r):
    rows = [x.strip() for x in ((r.stderr or "") or (r.stdout or "")).strip().splitlines() if x.strip()]
    return rows[-1] if rows else "git 이 실패했다 (종료 %s)" % r.returncode


def _프로젝트_설정(project):
    try:
        with open(os.path.join(project, "stop-loop.config.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _유효_설정(project):
    """보드가 쓰는 프로젝트 설정 — 그 프로젝트 그림에 원격 끝에서 읽은 설정(dict, 깨졌으면 `{}`)이 있으면 그것, 없으면 작업 사본의 것. git 을 부르지 않는다."""
    설정 = (REMOTE.get(os.path.abspath(project)) or {}).get("설정")
    return 설정 if isinstance(설정, dict) else _프로젝트_설정(project)


def _그림_없음():
    return {"없음": True, "때": None, "카드": {}, "오류": ""}


def _그림_실패(why):
    return {"없음": False, "때": None, "카드": {}, "오류": why, "시도": dt.datetime.now()}


# 오프라인·서버 장애처럼 설정 문제가 아닌 `ls-remote` 실패의 오류 글 조각 — git 은 이때도 인증 실패와 같은 종료 128 을 낸다
_네트워크_실패_조각 = ("Could not resolve host", "Couldn't connect to server", "Connection refused", "The requested URL returned error: 5")


def 연결_확인(주소, 설정, 막힘="", 계정="", 종료=0, 글=""):
    """프로젝트 연결 확인 — `[{"까닭", "고칠"}]`, 문제없으면 `[]`. 계산만 한다(git·gh 를 부르지 않고 예외도 내지 않는다).
    막힘은 원격 읽기가 어디서 막혔는지: `""`·`"토큰"`·`"gh 없음"`·`"ls-remote"`. 종료·글은 막힘이 `"ls-remote"` 일 때 그 종료 값과 오류 글 전체."""
    if not 주소:
        return [{"까닭": "원격(origin)이 없어 다른 기기에서 상태가 안 보임", "고칠": "git remote add origin <주소>"}]
    설정 = 설정 if isinstance(설정, dict) else {}
    out = []
    if not 계정:
        a = 설정.get("githubAccount")
        계정 = a.strip() if isinstance(a, str) else ""
    github = bool(re.match(r"(?:git@github\.com:|https://github\.com/)", 주소))
    if 막힘 == "토큰":
        out.append({"까닭": "GitHub 계정 %s 의 토큰을 얻지 못함" % 계정,
                    "고칠": 'gh auth login 으로 %s 로그인 또는 "githubAccount": "<계정>" 넣기' % 계정})
    elif 막힘 == "ls-remote" and 종료 not in (124, 127) and not any(x in (글 or "") for x in _네트워크_실패_조각):
        if not github:
            out.append({"까닭": "원격을 못 읽음", "고칠": "origin 주소와 읽기 권한 확인 — git ls-remote origin"})
        elif 계정:
            out.append({"까닭": "GitHub 계정 %s 의 토큰으로 원격을 못 읽음" % 계정, "고칠": '"githubAccount": "<원격을 읽을 수 있는 계정>" 넣기'})
        else:
            out.append({"까닭": "GitHub 계정이 없어 원격을 못 읽음", "고칠": '"githubAccount": "<계정>" 넣기'})
    return out


def _거울_만들기(project, url, base, env):
    """거울(`MIRROR_DIR/<이름>.git`)이 없을 때 만든다 — 사본 객체를 참조해 복사하고(`--reference` + `--dissociate`) 모자란 것만 원격에서 받는다.
    끝나면 거울이 사본을 가리키는 연결(alternates)은 남지 않는다. 실패하면 반쯤 만든 폴더를 지우고 까닭을 돌려준다(성공이면 빈 글)."""
    mirror = _거울_경로(project)
    tmp = mirror + ".만드는중"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        os.makedirs(MIRROR_DIR, exist_ok=True)
        r = _원격_git(project, "clone", "-q", "--bare", "--single-branch", "--branch", base, "--reference", project,
                     "--dissociate", url, tmp, env=env, timeout=REMOTE_CLONE_TIMEOUT)
        if r.returncode != 0:
            return _끝줄(r)
        os.replace(tmp, mirror)
        return ""
    except OSError as e:
        return str(e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _거울_끝(mirror, base):
    """거울 이름표 `refs/remotes/origin/<가지>` 의 끝. 없으면 빈 글."""
    if not os.path.isdir(mirror):
        return ""
    r = _원격_git(mirror, "rev-parse", "--verify", "-q", "refs/remotes/origin/" + base)
    return r.stdout.strip() if r.returncode == 0 else ""


def _사본이_참(project, cfg, base, tip):
    """handoff local 이고 작업 사본의 기준 가지가 원격 끝을 품었는가 — 이 기기가 돌리는 사본이라 원격보다 새롭거나 같다.
    올리는 local 프로젝트를 다른 기기에서 보면 사본이 원격 끝을 못 품었으니 원격을 읽는다."""
    return cfg.get("handoff") == "local" and _원격_git(project, "merge-base", "--is-ancestor", tip, "refs/heads/" + base).returncode == 0


def read_remote(project):
    """프로젝트 원격(origin)의 기준 가지에 있는 `docs/backlog/*.md` 의 머리말과 제목 — 그림 하나. 예외를 내지 않는다.

    원격 끝(`ls-remote` 한 번)이 앞서 읽은 그림·거울 이름표의 끝과 같으면 아무것도 받지도 읽지도 않고 때만 새로 한다.
    다르면 보드 전용 거울로 받는다(`fetch <주소> +refs/heads/<가지>:refs/remotes/origin/<가지>`). 작업 사본은 거울을 처음 만들 때
    객체를 참조해 복사할 뿐 파일·색인·참조·객체를 바꾸지 않는다."""
    url = ""
    try:
        if not os.path.exists(os.path.join(project, ".git")):
            return {**_그림_없음(), "확인": 연결_확인("", _유효_설정(project))}
        got = _원격_git(project, "remote", "get-url", "origin")
        url = got.stdout.strip() if got.returncode == 0 else ""
        if not url:
            return {**_그림_없음(), "확인": 연결_확인("", _유효_설정(project))}
        cfg = _유효_설정(project)                    # 앞 바퀴에 원격 끝에서 읽은 설정이 있으면 그것 — 처음에는 사본
        싣기 = lambda pic, **막힘: {**pic, "확인": 연결_확인(url, cfg, **막힘)}  # noqa: E731
        env = dict(os.environ)
        account = cfg.get("githubAccount")
        if isinstance(account, str) and account.strip():
            token = _토큰(account.strip())
            if not token:
                if shutil.which("gh") is None:
                    return 싣기(_그림_실패("gh 를 찾지 못함 — `--상주-켜기` 를 다시 하라"), 막힘="gh 없음", 계정=account.strip())
                return 싣기(_그림_실패("GitHub 계정 %s 의 토큰을 얻지 못함" % account.strip()), 막힘="토큰", 계정=account.strip())
            env["GH_TOKEN"] = token
        r = _원격_git(project, "ls-remote", "--heads", url, env=env)
        if r.returncode != 0:
            return 싣기(_그림_실패(_끝줄(r)), 막힘="ls-remote", 종료=r.returncode, 글=(r.stderr or "") + (r.stdout or ""))
        heads = {}
        for line in r.stdout.splitlines():
            sha, _, ref = line.partition("\t")
            if ref.startswith("refs/heads/"):
                heads[ref[len("refs/heads/"):]] = sha.strip()
        base = next((x for x in ("develop", "main", "master") if x in heads), None)
        if base is None:
            return 싣기(_그림_실패("원격에 기준 가지가 없다"))
        tip = heads[base]
        mirror = _거울_경로(project)
        old = REMOTE.get(os.path.abspath(project))
        if (old and "설정" in old and (old.get("설정끝") if old.get("없음") else old.get("끝")) == tip and old.get("가지") == base
                and _거울_끝(mirror, base) == tip and _사본이_참(project, cfg, base, tip) == bool(old.get("없음"))):
            return 싣기({**{k: v for k, v in old.items() if k != "시도"}, "때": old["때"] if old.get("없음") else dt.datetime.now(), "오류": ""})   # 끝이 같다 — 받기·설정·카드 읽기·커밋 때 읽기를 하지 않는다
        if not os.path.isdir(mirror):
            why = _거울_만들기(project, url, base, env)
            if why:
                return 싣기(_그림_실패(why))
        r = _원격_git(mirror, "fetch", "-q", "--no-write-fetch-head", url, "+refs/heads/%s:refs/remotes/origin/%s" % (base, base),
                     env=env, timeout=REMOTE_FETCH_TIMEOUT)
        if r.returncode != 0:
            return 싣기(_그림_실패(_끝줄(r)))
        설정 = None                                   # 원격 끝의 설정 — 파일이 없으면 None, 깨졌으면 `{}`. 거울에서 로컬로 읽는다
        r = _원격_git(mirror, "cat-file", "blob", "%s:stop-loop.config.json" % tip)
        if r.returncode == 0:
            try:
                설정 = json.loads(r.stdout)
            except ValueError:
                설정 = {}
            if not isinstance(설정, dict):
                설정 = {}
        cfg = 설정 if isinstance(설정, dict) else _프로젝트_설정(project)
        if _사본이_참(project, cfg, base, tip):
            # 「없음」 그림은 `끝` 을 담지 않는다 — `끝` 이 있으면 이력·열쇠·묶음 읽기가 출처를 거울로 바꾼다. 읽은 끝은 `설정끝` 에 둔다
            return 싣기({**_그림_없음(), "설정끝": tip, "가지": base, "설정": 설정})
        r = _원격_git(mirror, "ls-tree", "-z", "--name-only", tip, "--", "docs/backlog/", "docs/backlog/_요청/")
        if r.returncode != 0:
            return 싣기(_그림_실패(_끝줄(r)))
        paths = [x for x in r.stdout.split("\0") if x]
        names = [n for n in sorted(os.path.basename(x) for x in paths if x.count("/") == 2) if n.endswith(".md") and not n.startswith("_")]
        요청들 = ["%s:%s" % (tip, x) for x in paths if x.startswith("docs/backlog/_요청/") and x.endswith(".json")]
        글들 = _묶음_읽기(mirror, ["%s:docs/backlog/%s" % (tip, n) for n in names] + 요청들)
        cards = {}
        for name in names:
            text = 글들.get("%s:docs/backlog/%s" % (tip, name))
            if text is None:
                cards[name] = {"머리말": None, "title": name, "사람분": None, "커밋때": None}
                continue
            head = next((x[2:].strip() for x in text.splitlines() if x.startswith("# ")), name)
            fm = remote_front_matter(text)
            cards[name] = {"머리말": fm, "title": head, "사람분": _사람분_줄들(text.splitlines()),
                           "커밋때": _커밋때(mirror, tip, name) if fm and fm.get("상태") == "진행" else None}
        return {"없음": False, "때": dt.datetime.now(), "카드": cards, "오류": "", "끝": tip, "가지": base, "설정": 설정,
                "끝때": _커밋때(mirror, tip, None), "저장소": _폴더이름(project), "확인": 연결_확인(url, cfg),
                "호스트이름표": 호스트_이름표(mirror, tip), "요청": _요청_풀기(글들.get(k) for k in 요청들)}
    except Exception as e:                           # 읽기가 무엇으로 실패하든 화면은 이 기계 것을 보인다
        return {**_그림_실패(str(e) or type(e).__name__), "확인": []}


def _요청_풀기(글들):
    """원격 끝의 `docs/backlog/_요청/*.json` 글들 → `{카드 파일: 요청}`. 보드가 올린 요청이고 받는 기기의 배차가 처리해도 지우지 않는다. 못 읽은 글은 뺀다."""
    out = {}
    for 글 in 글들:
        try:
            요청 = json.loads(글 or "")
        except ValueError:
            continue
        if isinstance(요청, dict) and isinstance(요청.get("카드"), str):
            out[요청["카드"]] = 요청
    return out


HOST_LOG_MAX = 500          # `호스트_이름표` 가 읽는 최근 커밋 수의 상한
_러너_머리말_제목 = re.compile(r"^작업목록: \S+ 머리말 — (.*, )?돈기계(, .*)?$")


def 호스트_이름표(저장소, 끝):
    """`{호스트 이름: 그 호스트가 돈기계로 쓴 이름 또는 ""}` — 러너가 카드의 `돈기계` 를 직접 쓴 머리말 커밋(제목 `작업목록: <카드> 머리말 — …돈기계…`)만 읽는다.

    호스트는 `Loop-Card-Host` 꼬리표. 보드 단추 커밋도 같은 꼬리표를 싣지만 거기서 호스트는 보드를 본 기기이고 `돈기계` 는 카드를 돌린 다른 기기라 읽지 않는다.
    어느 호스트 이름과도 다른 `돈기계` 값이 하나뿐인 호스트만 그 이름, 둘 이상이거나 없으면 "". 읽기 전용, 못 읽으면 빈 표."""
    try:
        r = _원격_git(저장소, "log", "-%d" % HOST_LOG_MAX, "--format=\x1e%H\x1f%s\x1f%(trailers:key=Loop-Card,valueonly)\x1f%(trailers:key=Loop-Card-Host,valueonly)", 끝)
        if r.returncode != 0:
            return {}
        커밋들, 호스트들 = [], set()
        for rec in r.stdout.split("\x1e")[1:]:
            sha, _, rest = rec.partition("\x1f")
            제목, _, rest = rest.partition("\x1f")
            카드, _, 호스트 = rest.partition("\x1f")
            카드, 호스트 = 카드.strip(), 호스트.strip()
            if not 호스트:
                continue
            호스트들.add(호스트)
            if 카드 and _러너_머리말_제목.match(제목.strip()):
                커밋들.append((sha, 카드, 호스트))
        글들 = _묶음_읽기(저장소, ["%s:docs/backlog/%s.md" % (sha, 카드) for sha, 카드, _ in 커밋들])
        표, 이름들 = {}, {}
        for sha, 카드, 호스트 in 커밋들:
            표.setdefault(호스트, "")
            글 = 글들.get("%s:docs/backlog/%s.md" % (sha, 카드))
            fm = remote_front_matter(글) if 글 is not None else None
            이름 = _기기_이름((fm or {}).get("돈기계"))
            if 이름 and 이름 not in 호스트들:
                이름들.setdefault(호스트, set()).add(이름)
        for 호스트, 모음 in 이름들.items():
            if len(모음) == 1:
                표[호스트] = next(iter(모음))
        return 표
    except Exception:
        return {}


def _커밋때(project, tip, name):
    """원격 기준 가지 끝에서 그 카드 파일을 마지막으로 고친 커밋의 때(`name` 이 None 이면 끝 커밋 자신의 때). 못 읽으면 None."""
    r = _원격_git(project, "log", "-1", "--format=%ct", tip, *(("--", "docs/backlog/" + name) if name else ()))
    try:
        return dt.datetime.fromtimestamp(int(r.stdout.strip())) if r.returncode == 0 else None
    except ValueError:
        return None


def refresh_remote(items):
    """보는 목록 항목마다 원격을 읽어 `REMOTE` 의 그림을 갈아 끼운다. 실패하면 앞서 읽은 카드와 때는 두고 까닭만 바꾼다."""
    for item in items:
        key = os.path.abspath(item["path"])
        try:
            pic = read_remote(item["path"])
        except Exception as e:                       # 한 프로젝트의 실패가 다른 프로젝트 읽기를 막지 않는다
            pic = _그림_실패(str(e) or type(e).__name__)
        old = REMOTE.get(key)
        if pic["오류"] and old and not old["없음"]:
            pic = {**old, "오류": pic["오류"], "시도": pic.get("시도"), "확인": pic.get("확인") or []}       # `앞카드수` 도 old 에서 이어진다
        elif not pic["오류"] and not pic["없음"] and not pic["카드"]:
            # 오류 없이 0장이면 앞서 읽은 카드 수를 남겨 「원격 카드를 읽지 못함」 경고의 근거로 쓴다. 카드가 읽히면 새 그림에 이 키가 없어 경고가 풀린다
            pic = {**pic, "앞카드수": len((old or {}).get("카드") or {}) or (old or {}).get("앞카드수", 0)}
        REMOTE[key] = pic
        _그림_저장(item["path"], pic)


# ── 기기가 직접 말하는 상태 (2026-12-08) ──
# 이 기기 것은 원격바퀴가 `bin/machine_state.py` 를 따로 띄워 모아 메모리(`이기기`)와 `CACHE_DIR/machine-state.json` 에 둔다 —
# 보드는 표준 라이브러리만 가져온다. 다시 띄우면 그 파일에서 한 번 불러온다. 화면은 메모리만 읽는다.
MACHINE_STATE_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "machine_state.py")
MACHINE_STATE_TIMEOUT = 30
MACHINE_SILENT_SEC = 600     # 마지막 소식이 이보다 오래면 「소식 없음」
이기기 = {}


def 이_기기_이름(items):
    """`"이 기계"` → 보는 목록 `기기` 가 하나뿐이면 그것 → 호스트 이름. `machine_state.기기_이름` 과 같은 규칙이다."""
    names = {_기기_이름(i.get("기기")) for i in items} - {""}
    return this_machine_read() or (next(iter(names)) if len(names) == 1 else socket.gethostname())


def 이기기_모으기(items):
    """이 기기의 상태 한 덩이 — 보는 목록 프로젝트마다의 작업 사본 상태를 싣는다. 스크립트를 띄우지 못했거나 답을 못 읽으면 None."""
    try:
        r = subprocess.run([sys.executable, MACHINE_STATE_PY, *[i["path"] for i in items]], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=MACHINE_STATE_TIMEOUT)
        상태 = json.loads(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(상태, dict):
        return None
    경로별 = {p.get("경로"): p for p in (상태.get("프로젝트들") or {}).values() if isinstance(p, dict)}
    return {**상태, "기기": 이_기기_이름(items),
            "프로젝트들": {i["name"]: 경로별[os.path.abspath(i["path"])] for i in items if os.path.abspath(i["path"]) in 경로별}}


def _이기기_파일():
    return os.path.join(CACHE_DIR, "machine-state.json")


def 이기기_새로(items):
    """이 기기 상태를 다시 모아 메모리와 파일에 둔다. 모으지 못하면 앞의 것을 둔다."""
    global 이기기
    상태 = 이기기_모으기(items)
    if 상태 is None:
        return
    이기기 = 상태
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_이기기_파일() + ".쓰는중", "w", encoding="utf-8") as f:
            json.dump(상태, f, ensure_ascii=False)
        os.replace(_이기기_파일() + ".쓰는중", _이기기_파일())
    except OSError as e:
        print("이 기기 상태 파일 저장 실패 (다음 바퀴에 다시): %s" % e, flush=True)


def 이기기_불러오기():
    """보드를 띄울 때 한 번 — 메모리가 비었으면 마지막으로 남긴 이 기기 상태를 읽는다. 없거나 깨졌으면 비워 둔다."""
    global 이기기
    if 이기기:
        return
    try:
        with open(_이기기_파일(), encoding="utf-8") as f:
            상태 = json.load(f)
    except (OSError, ValueError):
        return
    if isinstance(상태, dict):
        이기기 = 상태


# ── 테일넷: 다른 기기에서 이 보드 보기와 보드끼리 기기 상태 주고받기 (2026-12-09) ──
# 목록 파일 맨 위 `"tailnet": {"열기": true, "받을 기기": ["<기기 고정 값>", ...]}` 이 있을 때만 — 없으면 지금처럼 127.0.0.1 만.
# 받을 기기는 허용 목록이다 — Tailscale 의 바뀌지 않는 기기 식별자(status 의 `ID` = whois 의 `Node.StableID`)로 적는다.
# 이름은 기기가 바꿀 수 있으므로 판정에 쓰지 않고 화면에만 쓴다. 사용자도 로그인 글자 대신 사용자 식별자(`UserID`·`Node.User`)로 가린다.
# Tailscale CLI 는 `_테일스케일` 한 곳에서만 부르고(시험이 바꿔 끼운다) 테일넷 바퀴가 부른다. 요청 길은 메모리만 본다 —
# 처음 보는 Tailscale 대역 주소의 whois 한 번만 예외다(시간 상한, 실패하면 거절).
테일넷_대역 = ipaddress.ip_network("100.64.0.0/10")   # Tailscale 이 나눠 주는 IPv4 — 이 밖의 주소(0.0.0.0·LAN)에는 열지 않고, 이 밖에서 온 요청은 묻지 않고 거절한다
TAILSCALE_CLI = ("tailscale", "/opt/homebrew/bin/tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
TAILSCALE_TIMEOUT = 5
WHOIS_TIMEOUT = 3
PEER_TIMEOUT = 6             # 다른 기기 보드 한 곳을 읽는 전체 시간 상한(초) — 연결부터 마지막 바이트까지
PEER_MAX_BYTES = 256 * 1024  # 받은 기기 상태의 크기 상한
PEER_HEAD_MAX = 8 * 1024     # 답 머리(상태 줄·머리) 크기 상한
TAILNET_CHECK_SEC = 5        # 테일넷 바퀴가 설정을 다시 읽는 주기 — 끄면 이 안에 닫는다
누구_보관_초 = 120            # 확인한 신원을 믿는 시간 — 테일넷 바퀴(60초)가 다시 채운다
누구_실패_보관_초 = 5          # 확인 못 한 주소를 다시 묻지 않는 시간
기기값_글_상한 = 500
기기값_목록_상한 = 100
테일넷 = {}                   # {"주소", "이름"(MagicDNS 이름), "소유자"(이 기기 사용자 식별자), "고정"(이 기기 고정 값)} — 테일넷 바퀴가 채운다
다른기기 = {}                 # {기기 고정 값: {"기기"(보일 이름), "ts이름", "연결", "받은때", "본때", "값"}} — 테일넷 바퀴가 채운다
_누구 = {}                    # {보낸 쪽 주소: (신원 또는 None, 만료 monotonic)}
_누구_잠금 = threading.Lock()
_테일넷_서버 = {}              # {"주소", "httpd"} — Tailscale 주소에서 듣는 두 번째 서버
_테일넷_서버_잠금 = threading.Lock()
연결_셋 = ("동작 중", "켜져 있으나 응답 없음", "꺼져 있음")


def 테일넷_설정():
    """목록 파일 맨 위 `"tailnet"` — `{"열기", "받을 기기"(고정 값 집합)}`. 없으면 꺼짐.
    `받을 기기` 가 없거나 비었거나 글 목록이 아니면 받을 기기를 정하지 않은 것이라 꺼짐과 같다."""
    꺼짐 = {"열기": False, "받을 기기": frozenset()}
    try:
        with open(LIST_FILE, encoding="utf-8") as f:
            v = json.load(f).get("tailnet")
    except (OSError, ValueError, AttributeError):
        return 꺼짐
    if not isinstance(v, dict) or v.get("열기") is not True:
        return 꺼짐
    받을 = v.get("받을 기기")
    if not isinstance(받을, list) or not all(isinstance(x, str) for x in 받을):
        return 꺼짐
    받을 = frozenset(x.strip() for x in 받을 if x.strip())
    return {"열기": True, "받을 기기": 받을} if 받을 else 꺼짐


def _테일스케일(args, 시간):
    """Tailscale CLI 한 번 — 성공하면 표준 출력 글, CLI 가 없거나 실패하거나 시간을 넘기면 None. 시험이 바꿔 끼운다."""
    cli = next((c for c in (shutil.which(c) or c for c in TAILSCALE_CLI) if os.path.isabs(c) and os.access(c, os.X_OK)), None)
    if not cli:
        return None
    try:
        # 앱에 든 실행 파일(/Applications/Tailscale.app/…)은 터미널 밖(로그인 자동 실행)에서 이 값이 없으면 CLI 로 돌지 않고 「GUI failed to start」를 종료 코드 0 으로 낸다
        r = subprocess.run([cli, *args], capture_output=True, encoding="utf-8", errors="replace", timeout=시간, stdin=subprocess.DEVNULL,
                           env=dict(os.environ, TAILSCALE_BE_CLI="1"))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _사용자_값(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def _신원(사용자, 고정, 태그, 이름):
    """판정에 쓰는 신원 — 사용자 식별자·기기 고정 값·태그 여부. 이름은 화면용. 사용자나 고정 값이 없으면 None."""
    사용자 = _사용자_값(사용자)
    if 사용자 is None or not isinstance(고정, str) or not 고정:
        return None
    return {"사용자": 사용자, "고정": 고정, "태그": bool(태그), "이름": 이름 if isinstance(이름, str) else ""}


def _ts이름(dns):
    return (dns if isinstance(dns, str) else "").strip().rstrip(".").split(".")[0].lower()


def _신원_whois(글):
    """`tailscale whois --json` 의 답에서 신원 — 노드의 사용자(`Node.User`)와 `UserProfile.ID` 가 같아야 하고, 고정 값은 `Node.StableID`."""
    try:
        d = json.loads(글)
        node = d["Node"]
        if _사용자_값(node.get("User")) is None or node.get("User") != d["UserProfile"]["ID"]:
            return None
        return _신원(node["User"], node.get("StableID"), node.get("Tags"), _ts이름(node.get("Name")))
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def 신원_판정(신원, 설정, 소유자):
    """(받음, 까닭) — 열기가 켜져 있고, 신원을 알고, 태그 기기가 아니고, 사용자 식별자가 이 기기 소유자와 같고, 받을 기기 목록에 있을 때만 받는다."""
    if not 설정["열기"]:
        return False, "테일넷 열기가 꺼져 있다"
    if not 신원:
        return False, "보낸 쪽이 누구인지 확인하지 못했다"
    if 신원["태그"]:
        return False, "태그가 붙은 기기다 — 사람 사용자의 기기가 아니다"
    if not 소유자 or 신원["사용자"] != 소유자:
        return False, "이 기기 소유자의 기기가 아니다"
    if 신원["고정"] not in 설정["받을 기기"]:
        return False, "받을 기기 목록에 없는 기기다"
    return True, ""


def _누구인가(주소):
    """보낸 쪽 주소의 신원 — 메모리에 있으면 그것, 없으면 whois 한 번(한 번에 하나, 시간 상한). Tailscale 대역 밖이거나 모르면 None."""
    if not _테일넷_주소(주소):
        return None
    v = _누구.get(주소)
    if v and v[1] > time.monotonic():
        return v[0]
    with _누구_잠금:
        v = _누구.get(주소)
        if v and v[1] > time.monotonic():
            return v[0]
        글 = _테일스케일(["whois", "--json", 주소], WHOIS_TIMEOUT)
        신원 = _신원_whois(글) if 글 else None
        지금 = time.monotonic()
        for k in [k for k, x in _누구.items() if x[1] <= 지금]:
            del _누구[k]
        _누구[주소] = (신원, 지금 + (누구_보관_초 if 신원 else 누구_실패_보관_초))
        return 신원


def 테일넷_허락(보낸쪽, 머리, 호스트들):
    """Tailscale 자리로 들어온 요청(읽기·쓰기 모두)을 받아도 되는가 — (받음, 까닭).
    `Host` 가 이 보드의 Tailscale 주소·MagicDNS 이름이어야 한다(다른 이름을 이 주소로 돌린 DNS 재결합을 막는다).
    보낸 쪽이 Tailscale 대역 밖이면 묻지 않고 거절, 그다음 `신원_판정`."""
    if (머리.get("Host") or "").lower() not in 호스트들:
        return False, "Host 가 이 보드의 Tailscale 자리가 아니다"
    설정 = 테일넷_설정()
    if not 설정["열기"]:
        return False, "테일넷 열기가 꺼져 있다"
    if not _테일넷_주소(보낸쪽):
        return False, "보낸 쪽이 Tailscale 주소가 아니다"
    return 신원_판정(_누구인가(보낸쪽), 설정, 테일넷.get("소유자"))


def _테일넷_주소(v):
    """Tailscale 대역의 IPv4 글이면 그 글, 아니면 None."""
    try:
        a = ipaddress.IPv4Address(v)
    except (ValueError, TypeError):
        return None
    return str(a) if a in 테일넷_대역 else None


def _테일넷_호스트들(주소, 이름, 자리):
    return frozenset("%s:%d" % (h.lower(), 자리) for h in (주소, 이름) if h)


def 테일넷_듣기(httpd, 주소, 이름):
    """`httpd`(127.0.0.1 보드)와 같은 처리기로 `주소:같은 번호` 에서도 듣는다. 주소가 Tailscale 대역이 아니면 열지 않는다.
    같은 주소로 이미 열려 있으면 받을 Host 만 고치고, 주소가 바뀌었으면 닫고 다시 연다. 열지 못하면 다음 바퀴에 다시."""
    주소 = _테일넷_주소(주소)
    if not 주소:
        테일넷_닫기()
        return None
    자리 = httpd.server_address[1]
    with _테일넷_서버_잠금:
        있음 = _테일넷_서버.get("httpd")
        if 있음 and _테일넷_서버.get("주소") == 주소:
            있음.테일넷_호스트 = _테일넷_호스트들(주소, 이름, 자리)
            return 있음
    테일넷_닫기()
    새 = _서버_열기(주소, 자리, httpd.RequestHandlerClass)
    if not 새:
        print("Tailscale 주소 %s:%d 에서 듣지 못했다 (다음 바퀴에 다시)" % (주소, 자리), flush=True)
        return None
    새.테일넷_호스트 = _테일넷_호스트들(주소, 이름, 자리)
    threading.Thread(target=새.serve_forever, name="테일넷서버", daemon=True).start()
    with _테일넷_서버_잠금:
        _테일넷_서버.update(주소=주소, httpd=새)
    return 새


def 테일넷_닫기():
    with _테일넷_서버_잠금:
        s = _테일넷_서버.pop("httpd", None)
        _테일넷_서버.clear()
    if s:
        s.shutdown()
        s.server_close()


def _글(v, 없어도=False):
    if v is None and 없어도:
        return True
    return isinstance(v, str) and len(v) <= 기기값_글_상한


def _수_꼴(v, 없어도=True):
    if v is None and 없어도:
        return True
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10 ** 9


_몫_꼴 = {"경로": _글, "가지": _글, "앞섬": _수_꼴, "뒤처짐": _수_꼴, "추적때": lambda v: _글(v, True), "고친": _수_꼴, "새": _수_꼴,
        "올리지않은가지": _수_꼴, "작업폴더": _수_꼴, "까닭": _글,
        "고친경로": lambda v: isinstance(v, list) and len(v) <= 기기값_목록_상한 and all(_글(x) for x in v),
        "가지들": lambda v: isinstance(v, list) and len(v) <= 기기값_목록_상한 and all(
            isinstance(g, dict) and _글(g.get("이름")) and _수_꼴(g.get("앞섬")) and isinstance(g.get("원격에", False), bool) for g in v)}
_배차_꼴 = {"상태": _글, "때": _글, "바퀴": _수_꼴, "판바뀜": _글,
          "건너뜀": lambda v: isinstance(v, dict) and len(v) <= 기기값_목록_상한 and all(_글(k) and _글(x) for k, x in v.items())}


def _꼴_맞추기(d, 꼴):
    """`d` 에서 `꼴` 의 열쇠만 남긴 새 사전 — 하나라도 꼴이 틀리면 None. 모르는 열쇠는 버린다."""
    if not isinstance(d, dict):
        return None
    out = {}
    for k, 검사 in 꼴.items():
        if k in d:
            if not 검사(d[k]):
                return None
            out[k] = d[k]
    return out


def 기기값_검사(raw):
    """다른 기기 보드가 보낸 `/machine-state.json` 을 믿지 않고 고른다 — 예상한 열쇠만, 글·수·None(·가지의 원격에 참거짓)만,
    길이·개수 상한. 꼴이 틀리면 통째로 None. 화면에 넣을 때는 늘 이스케이프한다(그리는 함수들이 한다)."""
    if not isinstance(raw, dict) or not _글(raw.get("기기")) or not raw["기기"].strip():
        return None
    out = {"기기": raw["기기"].strip()}
    for k in ("때", "플러그인", "까닭"):
        if k in raw:
            if not _글(raw[k], True):
                return None
            out[k] = raw[k]
    if "배차" in raw:
        out["배차"] = _꼴_맞추기(raw["배차"], _배차_꼴)
        if out["배차"] is None:
            return None
    카드 = raw.get("카드", [])
    if not isinstance(카드, list) or len(카드) > 기기값_목록_상한 or not all(isinstance(c, dict) and _글(c.get("프로젝트")) and _글(c.get("카드")) for c in 카드):
        return None
    out["카드"] = [{"프로젝트": c["프로젝트"], "카드": c["카드"]} for c in 카드]
    몫들 = raw.get("프로젝트들", {})
    if not isinstance(몫들, dict) or len(몫들) > 기기값_목록_상한:
        return None
    out["프로젝트들"] = {}
    for k, p in 몫들.items():
        몫 = _꼴_맞추기(p, _몫_꼴)
        if not _글(k) or 몫 is None:
            return None
        if "가지들" in 몫:
            몫["가지들"] = [{"이름": g["이름"], "앞섬": g.get("앞섬"), "원격에": g.get("원격에", False)} for g in 몫["가지들"]]
        out["프로젝트들"][k] = 몫
    return out


def _마감_읽기(주소, 자리, 끝):
    """`GET /machine-state.json` 을 소켓으로 직접 보내고 상대가 닫을 때까지 받은 바이트 — 연결·보내기·받기마다 남은 시간으로 시간 상한을 다시 건다.
    마감을 넘기면 TimeoutError, 머리+본문 상한을 넘기면 None. HTTP/1.0 에 `Connection: close` 라 상대가 닫으면 끝이다."""
    def 남은():
        t = 끝 - time.monotonic()
        if t <= 0:
            raise TimeoutError("마감")
        return t
    with socket.create_connection((주소, 자리), timeout=남은()) as s:
        s.settimeout(남은())
        s.sendall(("GET /machine-state.json HTTP/1.0\r\nHost: %s:%d\r\nAccept: application/json\r\nConnection: close\r\n\r\n"
                   % (주소, 자리)).encode("ascii"))
        글 = bytearray()
        while len(글) <= PEER_MAX_BYTES + PEER_HEAD_MAX:
            s.settimeout(남은())
            조각 = s.recv(64 * 1024)
            if not 조각:
                return bytes(글)
            글 += 조각
    return None


def 기기값_받기(주소, 자리=None):
    """다른 기기 보드의 `GET /machine-state.json` 을 전체 마감(PEER_TIMEOUT)·크기 상한 안에서 읽고 `기기값_검사` 를 거친 값.
    200 이 아니면(리다이렉트 포함 — 따라가지 않는다), 보드 표시 머리가 없으면, 늦거나 크거나 틀리면 None."""
    자리 = 자리 or PORT_BASE
    try:
        글 = _마감_읽기(주소, 자리, time.monotonic() + PEER_TIMEOUT)
    except (OSError, ValueError):
        return None
    if 글 is None:
        return None
    머리, 사이, 본문 = 글.partition(b"\r\n\r\n")
    if not 사이 or len(머리) > PEER_HEAD_MAX or len(본문) > PEER_MAX_BYTES:
        return None
    줄들 = 머리.decode("latin-1").split("\r\n")
    if not re.fullmatch(r"HTTP/1\.[01] 200( .*)?", 줄들[0]):
        return None
    머리들 = {}
    for 줄 in 줄들[1:]:
        k, _, v = 줄.partition(":")
        머리들.setdefault(k.strip().lower(), v.strip())
    if 머리들.get(BOARD_HEADER.lower()) != "1" or "transfer-encoding" in 머리들:
        return None
    try:
        return 기기값_검사(json.loads(본문.decode("utf-8")))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None


def 연결_상태(온라인, 받음):
    """셋 중 하나 — Tailscale 오프라인이면 「꺼져 있음」, 온라인인데 보드가 답하지 않으면 「켜져 있으나 응답 없음」, 답하면 「동작 중」."""
    return 연결_셋[2] if not 온라인 else 연결_셋[0] if 받음 else 연결_셋[1]


def _첫_주소(ips):
    return next((a for a in (_테일넷_주소(x) for x in (ips if isinstance(ips, list) else [])) if a), None)


def _테일넷_상태():
    """`tailscale status --json` 을 풀어 `(이 기기 노드, [다른 노드])` — Tailscale 이 꺼져 있거나 이 기기에 주소가 없으면 None."""
    try:
        상태 = json.loads(_테일스케일(["status", "--json"], TAILSCALE_TIMEOUT) or "null")
        나 = 상태["Self"]
        if 상태.get("BackendState") != "Running" or not isinstance(나, dict) or not _첫_주소(나.get("TailscaleIPs")):
            return None
        return 나, [x for x in (상태.get("Peer") or {}).values() if isinstance(x, dict)]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _노드_신원(p):
    return _신원(p.get("UserID"), p.get("ID"), p.get("Tags"), _ts이름(p.get("DNSName")))


def _보일_이름들(항목들, 이기기이름):
    """`{고정: 보일 이름}` — 그 기기가 말한 `기기` 이름은 다른 기기의 Tailscale 이름·이 기기 이름과 겹치지 않고 그 이름을 말한 기기가 하나뿐일 때만 쓴다.
    아니면 Tailscale 이 알려 준 이름. 한 기기가 다른 기기 이름을 대어 그 자리(받는 기기 배차 줄)를 차지하지 못하게 한다."""
    ts = {x["ts이름"] for x in 항목들.values()}
    말한 = {k: _기기_이름((x["값"] or {}).get("기기")) for k, x in 항목들.items()}
    수 = collections.Counter(v for v in 말한.values() if v)
    return {k: 말한[k] if 말한[k] and 수[말한[k]] == 1 and 말한[k] not in ts and 말한[k] != 이기기이름 else 항목들[k]["ts이름"] or k
            for k in 항목들}


def 테일넷_새로(httpd=None, now=None):
    """테일넷 바퀴 한 번 — 설정을 읽고, `tailscale status --json` 으로 이 기기 주소·소유자와 다른 기기를 알고,
    `httpd` 가 있으면 Tailscale 주소에서도 듣게 하고, 받을 기기 목록 안의 같은 사용자 맥(자기 자신 제외) 보드에서 기기 상태를 받아 온다.
    설정이 꺼져 있으면 듣기를 닫고 받아 온 것을 비운다. Tailscale 이 없거나 꺼져 있거나 이 기기가 태그 기기면 듣기만 닫는다(받아 온 것은 남아 낡아 간다)."""
    now = now or dt.datetime.now()
    설정 = 테일넷_설정()
    if not 설정["열기"]:
        테일넷_닫기()
        테일넷.clear()
        다른기기.clear()
        return
    풀림 = _테일넷_상태()
    나신원 = _노드_신원(풀림[0]) if 풀림 else None
    if not 나신원 or 나신원["태그"]:
        테일넷_닫기()
        테일넷.clear()
        return
    나, 남들 = 풀림
    주소, 이름 = _첫_주소(나.get("TailscaleIPs")), str(나.get("DNSName") or "").rstrip(".").lower()
    테일넷.update(주소=주소, 이름=이름, 소유자=나신원["사용자"], 고정=나신원["고정"])
    만료 = time.monotonic() + 누구_보관_초
    후보 = []
    for p in [나] + 남들:
        신원 = _노드_신원(p)
        with _누구_잠금:                                   # whois 와 같은 데몬의 같은 망 지도 — 요청 길에서 whois 를 부르지 않게 미리 채운다
            for ip in p.get("TailscaleIPs") or []:
                if isinstance(ip, str):
                    _누구[ip] = (신원, 만료)
        if p is not 나 and p.get("OS") == "macOS" and 신원_판정(신원, 설정, 나신원["사용자"])[0] and 신원["고정"] != 나신원["고정"]:
            ip = _첫_주소(p.get("TailscaleIPs"))
            if ip and ip != 주소:
                후보.append((신원["고정"], 신원["이름"], ip, p))
    if httpd is not None:
        테일넷_듣기(httpd, 주소, 이름)
    새 = {}
    for 고정, ts이름, ip, p in sorted(후보, key=lambda x: x[0]):
        옛 = 다른기기.get(고정) or {}
        온라인 = p.get("Online") is True
        값 = 기기값_받기(ip) if 온라인 else None
        새[고정] = {"기기": ts이름, "ts이름": ts이름, "연결": 연결_상태(온라인, 값 is not None), "받은때": 옛.get("받은때"),
                  "본때": None if 온라인 else p.get("LastSeen"), "값": 값 or 옛.get("값")}
        if 값 is not None:
            새[고정]["받은때"] = now.strftime("%Y-%m-%dT%H:%M:%S")
    for 고정, 보일 in _보일_이름들(새, _기기_이름(이기기.get("기기")) or this_machine_read()).items():
        새[고정]["기기"] = 보일
    if not 테일넷_설정()["열기"]:                         # 받는 사이 설정을 껐으면 남기지 않는다
        return
    다른기기.clear()
    다른기기.update(새)
    _다른기기_저장()


def 테일넷바퀴(stop, httpd=None):
    """`stop` 이 서기 전까지 — TAILNET_CHECK_SEC 마다 설정을 다시 읽어 꺼졌으면 곧바로 닫고, REMOTE_EVERY 마다(또는 막 켜졌을 때) `테일넷_새로`.
    원격 저장소 읽기(`원격바퀴`)와 다른 실이라 한쪽이 느려도 다른 쪽이 돈다."""
    마지막 = None
    while True:
        try:
            if not 테일넷_설정()["열기"]:
                if 마지막 is not None or _테일넷_서버 or 다른기기:
                    테일넷_새로(httpd)                       # 닫고 비운다
                마지막 = None
            elif 마지막 is None or time.monotonic() - 마지막 >= REMOTE_EVERY:
                마지막 = time.monotonic()
                테일넷_새로(httpd)
        except Exception as e:                       # noqa: BLE001 — 테일넷이 상주를 죽이지 않는다
            print("테일넷 바퀴 실패 (다음 바퀴에 다시): %s" % e, flush=True)
        if stop.wait(TAILNET_CHECK_SEC):
            return


def 테일넷_기기_목록():
    """`--테일넷-기기` — 이 기기와 같은 사용자의 기기를 「이름 · 운영체제 · 고정 값 · 온라인 여부」로 찍고 설정 조각 예를 보인다. 아무것도 쓰지 않는다."""
    풀림 = _테일넷_상태()
    나신원 = _노드_신원(풀림[0]) if 풀림 else None
    if not 나신원:
        print("Tailscale 이 없거나 꺼져 있어 기기를 읽지 못했다")
        return 1
    나, 남들 = 풀림
    줄들 = []
    for p in [나] + 남들:
        신원 = _노드_신원(p)
        if not 신원 or 신원["사용자"] != 나신원["사용자"] or 신원["태그"]:
            continue
        줄들.append((p is not 나, 신원["이름"] or str(p.get("HostName") or ""), str(p.get("OS") or "?"), 신원["고정"],
                   "이 기기" if p is 나 else "온라인" if p.get("Online") is True else "오프라인"))
    줄들.sort()
    for _, 이름, 운영체제, 고정, 온 in 줄들:
        print("%s · %s · %s · %s" % (이름, 운영체제, 고정, 온))
    if 나신원["태그"]:
        print("이 기기는 태그 기기라 테일넷 보드를 열지 않는다")
    print("\n받을 기기만 남겨 목록 파일(%s) 맨 위에 넣는다 — 예:" % LIST_FILE)
    print(json.dumps({"tailnet": {"열기": True, "받을 기기": [x[3] for x in 줄들]}}, ensure_ascii=False))
    return 0


def _다른기기_파일():
    return os.path.join(CACHE_DIR, "other-machines.json")


def _다른기기_저장():
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_다른기기_파일() + ".쓰는중", "w", encoding="utf-8") as f:
            json.dump(다른기기, f, ensure_ascii=False)
        os.replace(_다른기기_파일() + ".쓰는중", _다른기기_파일())
    except OSError as e:
        print("다른 기기 상태 파일 저장 실패 (다음 바퀴에 다시): %s" % e, flush=True)


def 다른기기_불러오기():
    """보드를 띄울 때 한 번 — 테일넷이 켜져 있으면 마지막으로 받아 둔 다른 기기 상태를 읽는다. 값은 다시 검사하고, 틀린 항목은 버린다."""
    if 다른기기 or not 테일넷_설정()["열기"]:
        return
    try:
        with open(_다른기기_파일(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    for 열쇠, x in (data.items() if isinstance(data, dict) else []):
        if not (isinstance(x, dict) and _글(열쇠) and _글(x.get("기기")) and _글(x.get("ts이름")) and x.get("연결") in 연결_셋
                and _글(x.get("받은때"), True) and _글(x.get("본때"), True)):
            continue
        값 = 기기값_검사(x.get("값")) if x.get("값") is not None else None
        다른기기[열쇠] = {"기기": x["기기"], "ts이름": x["ts이름"], "연결": x["연결"], "받은때": x.get("받은때"), "본때": x.get("본때"), "값": 값}


def 기기_전체_상태():
    """`{기기: 그 기기 전체 상태}` — 이 기기 것과 테일넷으로 받아 온 다른 기기 것. 받아 온 것에는 `연결`(상태 셋 중 하나·받은 때·본 때)이 붙는다.
    메모리만 읽는다. 이름이 겹치면 이 기기 것이 이긴다."""
    out = {}
    for x in 다른기기.values():
        out[x["기기"]] = {**(x["값"] or {}), "기기": x["기기"],
                         "연결": {"상태": x["연결"], "받은때": x["받은때"], "본때": x["본때"], "ts이름": x.get("ts이름")}}
    if 이기기.get("기기"):
        out[이기기["기기"]] = 이기기
    return out


def _프로젝트_몫(상태, 이름, 경로):
    """기기 전체 상태에서 한 프로젝트 몫 — 이름이 같거나 폴더 이름이 같은 프로젝트. 없으면 None."""
    폴더 = os.path.basename(os.path.abspath(경로))
    for k, p in (상태.get("프로젝트들") or {}).items():
        if isinstance(p, dict) and (k == 이름 or os.path.basename(str(p.get("경로") or "")) == 폴더):
            배차 = dict(상태.get("배차") or {})
            건너뜀 = 배차.get("건너뜀") if isinstance(배차.get("건너뜀"), dict) else {}
            배차["건너뜀"] = 건너뜀.get(k, "")
            return {"기기": 상태.get("기기"), "때": 상태.get("때"), "플러그인": 상태.get("플러그인"), "배차": 배차, "연결": 상태.get("연결"),
                    "카드": [c.get("카드") for c in 상태.get("카드") or [] if isinstance(c, dict) and c.get("프로젝트") == k], "작업": p}
    return None


def 기기_상태(project, 이름=None):
    """`{기기: 상태}` — 그 프로젝트를 가진 기기마다 그 프로젝트 몫. git 을 부르지 않는다."""
    out = {}
    for 기기, 상태 in 기기_전체_상태().items():
        몫 = _프로젝트_몫(상태, 이름 or os.path.basename(os.path.abspath(project)), project)
        if 몫:
            out[기기] = 몫
    return out


def _지난_글(초):
    분 = max(0, int(초 // 60))
    return "%d분 전" % 분 if 분 < 60 else "%d시간 전" % (분 // 60) if 분 < 60 * 24 else "%d일 전" % (분 // (60 * 24))


def 배차_소식_글(상태, now=None):
    """「배차 켜짐 · 2분 전」 — 마지막 소식이 MACHINE_SILENT_SEC 보다 오래면 배차 상태를 믿지 않고 「소식 없음 · 마지막 소식 …」."""
    now = now or dt.datetime.now()
    try:
        때 = dt.datetime.fromisoformat(상태["때"])
    except (KeyError, TypeError, ValueError):
        return "소식 없음"
    초 = (now - 때).total_seconds()
    if 초 > MACHINE_SILENT_SEC:
        return "소식 없음 · 마지막 소식 %s" % _지난_글(초)
    return "배차 %s · %s" % ((상태.get("배차") or {}).get("상태") or "모름", _지난_글(초))


def _기기별_상태(items):
    """`{기기: [(프로젝트 이름, 그 프로젝트 몫)]}` — 이 기기는 보는 목록 프로젝트마다, 테일넷으로 받아 온 기기는 그 기기의 사본 모두."""
    out = {}
    for item in items:
        for 기기, 몫 in 기기_상태(item["path"], item["name"]).items():
            if not 몫.get("연결"):
                out.setdefault(기기, []).append((item["name"], 몫))
    for 기기, 상태 in 기기_전체_상태().items():
        if 상태.get("연결"):
            for k, p in (상태.get("프로젝트들") or {}).items():
                몫 = _프로젝트_몫(상태, k, str(p.get("경로") or k))
                if 몫:
                    out.setdefault(기기, []).append((k, 몫))
    return out


def 연결_글(연결, now=None, 이름=None):
    """받아 온 기기의 「동작 중 · 받은 때 2분 전」 — 꺼져 있으면 마지막으로 본 때, 받은 적 없으면 그렇다고. 연결이 없으면(이 기기) 빈 글."""
    if not 연결:
        return ""
    now = now or dt.datetime.now()

    def 전(v):
        try:
            t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            return None
        if t.tzinfo:
            t = t.astimezone().replace(tzinfo=None)
        return None if t.year < 2000 else _지난_글((now - t).total_seconds())
    조각 = [연결.get("상태") or "모름"]
    if 연결.get("ts이름") and 연결["ts이름"] != 이름:          # 기기가 스스로 말한 이름 옆에 Tailscale 이 알려 준 이름을 함께
        조각.insert(0, "Tailscale 이름 " + 연결["ts이름"])
    if 연결.get("상태") == "꺼져 있음" and 전(연결.get("본때")):
        조각.append("마지막으로 본 때 " + 전(연결["본때"]))
    조각.append("받은 때 " + 전(연결["받은때"]) if 연결.get("받은때") and 전(연결["받은때"]) else "받은 적 없음")
    return " · ".join(조각)


def _올리지_않은_작업(작업):
    return bool(작업.get("까닭") or 작업.get("앞섬") or 작업.get("고친") or 작업.get("새") or 작업.get("가지들"))


def render_unpushed(items):
    """홈의 「올리지 않은 작업」 칸 — 기기·프로젝트마다 한 줄, 펼치면 경로와 가지. 상태를 못 읽은 몫은 「상태 모름: 까닭」 한 줄.
    올리지 않은 것도 못 읽은 것도 없으면 빈 글."""
    esc = html.escape
    줄들 = []
    for 기기, 모음 in sorted(_기기별_상태(items).items()):
        for 이름, 상태 in sorted(모음, key=lambda x: x[0]):
            작업 = 상태.get("작업") or {}
            if not _올리지_않은_작업(작업):
                continue
            조각 = ["상태 모름: %s" % 작업["까닭"]] if 작업.get("까닭") else []
            조각 += ["고친 파일 %d" % 작업["고친"]] if 작업.get("고친") else []
            조각 += ["새 파일 %d" % 작업["새"]] if 작업.get("새") else []
            조각 += ["올리지 않은 커밋 %s" % format(작업["앞섬"], ",")] if 작업.get("앞섬") else []
            조각 += ["원격보다 %s 뒤처짐" % format(작업["뒤처짐"], ",")] if 작업.get("뒤처짐") else []
            if 작업.get("앞섬") or 작업.get("뒤처짐"):
                조각.append("원격 받은 때 %s" % 작업["추적때"] if 작업.get("추적때") else "원격 받은 적 없음")
            조각 += ["올리지 않은 가지 %d" % (작업.get("올리지않은가지") or len(작업["가지들"]))] if 작업.get("가지들") else []
            조각 += ["작업 폴더 %d" % 작업["작업폴더"]] if 작업.get("작업폴더") else []
            경로들 = 작업.get("고친경로") or []
            속 = ["<li>%s</li>" % esc(p) for p in 경로들]
            if (작업.get("고친") or 0) > len(경로들):
                속.append("<li>… 외 %d</li>" % (작업["고친"] - len(경로들)))
            속 += ["<li>가지 %s — 앞선 커밋 %s%s</li>" % (esc(g["이름"]), "모름" if g.get("앞섬") is None else g["앞섬"], "" if g.get("원격에") else " · 원격에 없음")
                  for g in 작업.get("가지들") or []]
            덧 = 연결_글(상태.get("연결"), 이름=기기)
            줄들.append('<details><summary>%s · %s — %s <span class="meta">(%s)</span></summary><ul>%s</ul></details>'
                      % (esc(_기기_글(기기)), esc(이름), esc(" · ".join(조각)), esc(" · ".join(x for x in (덧, 배차_소식_글(상태)) if x)), "".join(속)))
    if not 줄들:
        return ""
    return '<section class="panel unp" aria-labelledby="h-unp"><h2 id="h-unp">올리지 않은 작업</h2>%s</section>' % "".join(줄들)


def _시각_글(t):
    return t.isoformat(timespec="seconds") if isinstance(t, dt.datetime) else None


def _시각_풀기(v):
    return dt.datetime.fromisoformat(v) if isinstance(v, str) and v else None


def _그림_파일(project):
    return os.path.join(CACHE_DIR, _폴더이름(project) + ".json")


def _그림_저장(project, pic):
    """그림을 `CACHE_DIR/<이름>.json` 에 남긴다 — 끝을 한 번이라도 읽은 프로젝트만. 쓰기 실패는 화면에 영향이 없고 다음 바퀴에 다시 쓴다."""
    if not (pic.get("설정끝") if pic.get("없음") else pic.get("끝")):
        return
    if pic.get("없음"):
        data = {"없음": True, "설정끝": pic["설정끝"], "가지": pic.get("가지", ""), "설정": pic.get("설정")}
    else:
        data = _그림_글(pic)
    _그림_쓰기(project, data)


def _그림_글(pic):
    data = {"끝": pic["끝"], "가지": pic.get("가지", ""), "끝때": _시각_글(pic.get("끝때")), "때": _시각_글(pic.get("때")),
            "시도": _시각_글(pic.get("시도") or pic.get("때")), "오류": pic.get("오류", ""), "앞카드수": pic.get("앞카드수", 0),
            "카드": {n: {"머리말": c.get("머리말"), "title": c.get("title", n), "사람분": c.get("사람분"), "커밋때": _시각_글(c.get("커밋때"))}
                   for n, c in (pic.get("카드") or {}).items()}}
    if "설정" in pic:
        data["설정"] = pic["설정"]
    if pic.get("호스트이름표"):
        data["호스트이름표"] = pic["호스트이름표"]
    if pic.get("요청"):
        data["요청"] = pic["요청"]
    return data


def _그림_쓰기(project, data):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        path = _그림_파일(project)
        with open(path + ".쓰는중", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(path + ".쓰는중", path)
    except OSError as e:
        print("원격 그림 파일 저장 실패 (다음 바퀴에 다시): %s" % e, flush=True)


def _그림_풀기(data, 저장소=""):
    if data.get("없음") is True:                      # 「없음」 그림 — `끝` 없이 푼다(출처가 사본이다)
        if not isinstance(data["설정끝"], str) or not data["설정끝"]:
            raise ValueError("설정끝")
        설정 = data["설정"]
        if 설정 is not None and not isinstance(설정, dict):
            raise ValueError("설정")
        return {**_그림_없음(), "설정끝": data["설정끝"], "가지": str(data.get("가지", "")), "설정": 설정}
    cards = {}
    for n, c in data["카드"].items():
        fm = c.get("머리말")
        if fm is not None and not isinstance(fm, dict):
            raise ValueError("머리말")
        cards[n] = {"머리말": fm, "title": str(c.get("title", n)), "사람분": c.get("사람분"), "커밋때": _시각_풀기(c.get("커밋때"))}
    if not isinstance(data["끝"], str) or not data["끝"]:
        raise ValueError("끝")
    pic = {"없음": False, "때": _시각_풀기(data.get("때")), "카드": cards, "오류": str(data.get("오류", "")), "끝": data["끝"],
           "가지": str(data.get("가지", "")), "끝때": _시각_풀기(data.get("끝때")), "앞카드수": int(data.get("앞카드수", 0) or 0), "저장소": 저장소}
    시도 = _시각_풀기(data.get("시도"))
    if 시도:
        pic["시도"] = 시도
    if isinstance(data.get("설정"), dict) or ("설정" in data and data["설정"] is None):
        pic["설정"] = data["설정"]
    표 = data.get("호스트이름표")
    if isinstance(표, dict):
        pic["호스트이름표"] = {str(k): str(v) for k, v in 표.items()}
    요청 = data.get("요청")
    if isinstance(요청, dict):
        pic["요청"] = {k: v for k, v in 요청.items() if isinstance(v, dict)}
    return pic


def 원격_불러오기(items):
    """보는 목록 프로젝트마다 그림 파일을 읽어 `REMOTE` 에 아직 없는 프로젝트만 채운다. git 을 부르지 않고 예외도 내지 않는다.
    파일이 없거나 깨졌으면 그 프로젝트는 비워 둔다(「원격 읽는 중」)."""
    for item in items:
        key = os.path.abspath(item["path"])
        if key in REMOTE:
            continue
        try:
            with open(_그림_파일(item["path"]), encoding="utf-8") as f:
                REMOTE[key] = _그림_풀기(json.load(f), _폴더이름(item["path"]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue


def _비용품질_인자(qs):
    """`/signals` 요청이 인자를 채우는 방식 그대로 — period 가 이기고, 아무것도 없으면 이번 주를 날짜로 풀어 넣는다(저장 열쇠에 날짜가 든다). 요청과 데우기가 같은 열쇠를 만들려고 한 곳에 둔다."""
    qs = {k: list(v) for k, v in qs.items()}
    g = lambda k: (qs.get(k) or [""])[0].strip()          # noqa: E731
    if g("period") or not (g("from") or g("to")):
        qs["period"] = [g("period") or "week"]
        qs["from"], qs["to"] = ([x] for x in signals_기간(g("period"), "", "", dt.date.today())[:2])
    return qs


_비용품질_열쇠인자 = ("period", "from", "to", "p", "q", "sc", "fn", "dev", "rej", "kind", "cmin", "cmax")   # 읽기(`_조건`·기간)가 쓰는 인자 — `show`·`보기`·`판정` 처럼 그리기만 쓰는 것은 열쇠에 넣지 않는다


def _비용품질_길(이름, items, qs):
    """`/signals`·`/retro` 화면 자료의 `(열쇠, 판 함수, 계산)` — 요청과 데우기가 같은 열쇠를 쓰게 한 곳에 둔다."""
    읽기 = {"signals": read_signals, "retro": read_retro}[이름]
    열쇠qs = {k: v for k, v in qs.items() if k in _비용품질_열쇠인자}
    return (이름, repr(sorted(열쇠qs.items())), tuple(i["path"] for i in items)), lambda: _판들(items, 파일=True), lambda: 읽기(items, 열쇠qs)


def _비용품질(이름, items, qs, 기다림=None):
    """`/signals`·`/retro` 의 `((결과, 까닭), 낡음)` — 화면 인자와 보는 프로젝트마다 판이 같으면 저장한 것. 보일 값이 없으면 `계산중`."""
    return 뒤값(*_비용품질_길(이름, items, qs), 기다림)


def 데우기(items):
    """원격을 새로 읽은 뒤 판이 바뀐 화면 자료를 뒤 일꾼에게 맡긴다 — 기다리지 않고 예외를 삼킨다.
    프로젝트마다 홈·프로젝트 보드의 git 재료·시나리오·원격 카드 글, 비용·품질과 회고의 기본 기간, 최근 `뒤_보관_초` 안에 요청된 화면 자료."""
    for item in items:
        try:
            _뒤_맡기기(("지도", os.path.abspath(item["path"])), *지도_길(item["path"]))     # 지도·작업 화면이 함께 쓴다 — 문서만 읽어 가볍다
        except Exception:                            # noqa: BLE001
            pass
        try:
            시나리오들(item["path"])
            그림 = REMOTE.get(os.path.abspath(item["path"])) or {}
            if 그림.get("끝") and not 그림.get("없음"):
                _카드_내용들(item["path"], [(그림["끝"], n) for n in 그림.get("카드") or {}])
        except Exception:                            # noqa: BLE001 — 한 프로젝트가 실패해도 나머지는 맡긴다
            pass
        끝 = (REMOTE.get(os.path.abspath(item["path"])) or {}).get("끝")
        for 이름, 읽기 in _홈_재료:
            if 이름 == "병합" and not 끝:
                continue
            try:
                _재료(이름, item["path"], 끝, 읽기, 기다림=0)
            except Exception:                        # noqa: BLE001
                pass
    지금 = time.monotonic()
    with _뒤_잠금:
        길 = {k: v[:2] for k, v in _뒤_길.items() if 지금 - v[2] <= 뒤_보관_초}
        for k in [k for k in _뒤_길 if k not in 길]:
            del _뒤_길[k]
    qs = _비용품질_인자({})
    for 이름 in ("signals", "retro"):
        열쇠, 판함수, 계산 = _비용품질_길(이름, items, qs)
        길[열쇠] = (판함수, 계산)
    for 열쇠, (판함수, 계산) in 길.items():
        _뒤_맡기기(열쇠, 판함수, 계산)
    폴더 = _뒤_폴더()
    try:
        for n in os.listdir(폴더):
            p = os.path.join(폴더, n)
            if time.time() - os.path.getmtime(p) > 뒤_파일_보관_초:
                os.remove(p)
    except OSError:
        pass


def 원격바퀴(extra, stop):
    """`stop` 이 서기 전까지 REMOTE_EVERY 초마다 보는 목록의 원격을 읽는다. 기다림은 Event 로 — 상주가 끝나면 곧 멈춘다.
    테일넷 몫은 따로 도는 `테일넷바퀴` 가 한다."""
    while True:
        try:
            items = _보는목록(extra)[0]
            프로세스_새로()                                 # 화면 요청이 `ps` 를 띄우지 않게 — 멈춘 카드 경보가 이 값을 읽는다
            이기기_새로(items)
            refresh_remote(items)
            threading.Thread(target=데우기, args=(items,), name="데우기", daemon=True).start()   # 바퀴는 기다리지 않는다
            threading.Thread(target=검토요약_갱신, args=(items,), name="검토요약", daemon=True).start()
        except Exception:                            # noqa: BLE001 — 원격 읽기가 상주를 죽이지 않는다
            pass
        if stop.wait(REMOTE_EVERY):
            return


def _기기_이름(v):
    v = (v or "").strip()
    return "" if v in ("—", "-") else v


def merge_cards(cards, 그림, 이기계):
    """이 기계 카드(`read_cards`)와 원격 그림을 합친 카드 목록. 카드마다 `도는 기계`·`출처`·`원격만`·`원격표시` 가 붙는다.

    도는 기계 = 원격 돈기계 → 이 기계 돈기계 → 원격 기기 → 이 기계 기기 → 「기기 모름」. 이 기계 이름과 도는 기계를 둘 다 알면
    같을 때 이 기계 기록, 다를 때 원격 기록. 하나라도 모르면 상태가 「대기」가 아닌 쪽이 하나뿐일 때 그쪽, 아니면 이 기계 기록."""
    remote = {} if not 그림 or 그림.get("없음") else 그림.get("카드") or {}
    이기계 = _기기_이름(이기계)
    표 = (그림 or {}).get("호스트이름표") or {}

    def 묶기(run):                                   # 호스트 이름이 표에 있고 이름이 있으면 그 이름, 이름이 없으면 그대로 두고 못 묶은 호스트로 센다
        return (표[run], "") if 표.get(run) else (run, run if run in 표 else "")
    mine = {c["file"]: c for c in cards}
    if remote and 그림.get("끝"):                      # 거울에서 읽은 그림 — 카드 상태의 출처는 원격 하나다. 사본 카드는 상태를 못 바꾼다
        out = []
        for name in sorted(remote):
            rem = remote[name]
            fm = rem["머리말"]
            run = next((v for v in (_기기_이름(x) for x in ((fm or {}).get("돈기계"), (fm or {}).get("기기"))) if v), "")
            run, 남음 = 묶기(run)
            c = _카드_만들기(name, rem["title"], fm or {}, 사람분=rem.get("사람분"))
            if c["상태"] == "진행" and run and 이기계 and run == 이기계:    # 이 기기가 돌리는 카드만 이 기기의 실시간 줄을 붙인다
                c["마지막줄"] = _실시간_줄(그림.get("저장소", ""), name)
            이기기 = c["상태"] == "진행" and run and 이기계 and run == 이기계
            out.append({**c, "소식때": rem.get("커밋때") if c["상태"] == "진행" and not 이기기 else None,
                        "도는 기계": run or "기기 모름", "출처": "원격", "이기기돌림": bool(이기기), "원격만": name not in mine,
                        "원격표시": ["원격 머리말 읽지 못함"] if fm is None else [], "호스트이름남음": 남음})
        return _줄_세우기(out)
    if 그림 and not 그림.get("없음") and 그림.get("끝") and 그림.get("저장소"):    # 거울에서 읽었는데 원격에 카드가 0장 — 사본 카드로 돌아가지 않는다. 「저장소」는 읽은 그림만 갖는 표시다(끝만 적은 자리표시는 사본을 쓴다)
        return []
    out = []
    for name in sorted(set(mine) | set(remote)):
        local, rem = mine.get(name), remote.get(name)
        fm = rem["머리말"] if rem else None
        broken = bool(rem) and fm is None
        rcard = _카드_만들기(name, rem["title"], fm or {}) if rem else None
        run = next((v for v in (_기기_이름(x) for x in (
            (fm or {}).get("돈기계"), local and local["돈기계"], (fm or {}).get("기기"), local and local["기기"])) if v), "")
        run, 남음 = 묶기(run)
        if rem is None or broken:
            chosen = local or rcard
        elif local is None:
            chosen = rcard
        elif run and 이기계:
            chosen = local if run == 이기계 else rcard
        else:
            live = [x for x in (local, rcard) if x["상태"] != "대기"]
            chosen = live[0] if len(live) == 1 else local
        out.append({**chosen, "사람분": local.get("사람분") if local else None, "도는 기계": run or "기기 모름", "출처": "이 기계" if chosen is local else "원격",
                    "원격만": local is None, "원격표시": ["원격 머리말 읽지 못함"] if broken else [], "호스트이름남음": 남음})
    return _줄_세우기(out)


def _올리기_결과(item, cards):
    """이 기계 러너의 올리기 결과 가운데 이 작업목록 카드의 것 — (밀림 수, 거부 있음)."""
    repo = os.path.basename(os.path.abspath(item["path"]))
    밀림, 거부 = 0, False
    for c in cards:
        if c.get("원격만"):
            continue
        try:
            with open(os.path.join(CARD_PUSH_DIR, "%s__%s.json" % (repo, os.path.splitext(c["file"])[0])),
                      encoding="utf-8") as f:
                kind = json.load(f).get("결과")
        except (OSError, ValueError, AttributeError):
            continue
        밀림 += kind == "밀림"
        거부 = 거부 or kind == "거부"
    return 밀림, 거부


def _원격_문구(item, cards):
    pic = REMOTE.get(os.path.abspath(item["path"]))
    if pic is None:
        out = ["원격 읽는 중" if os.path.exists(os.path.join(item["path"], ".git"))
               else "원격 없음 — 다른 기기에서 보이지 않음"]
    elif pic["없음"]:
        out = ["원격 없음 — 다른 기기에서 보이지 않음"]
    else:
        when = pic["때"]
        읽음 = ("원격 읽음 " + when.strftime("%H:%M" if when.date() == dt.date.today() else "%Y-%m-%d %H:%M")) if when else ""
        if not pic["오류"]:
            out = [읽음]
        elif when:
            out = ["원격 저장소를 아직 못 읽음 — " + pic["오류"], 읽음]
        else:
            out = ["원격 저장소를 아직 못 읽음 — 이 기기 것만 — " + pic["오류"]]
            시도 = pic.get("시도")
            if 시도:
                out.append("읽은 적 없음 · 마지막 시도 " + 시도.strftime("%H:%M" if 시도.date() == dt.date.today() else "%Y-%m-%d %H:%M"))
        if when:                                     # 마지막으로 받은 때 — 실패해도 그 때로 센다. 오래되면(상주 바퀴가 멈춘 경우도) 경고
            초 = (dt.datetime.now() - when).total_seconds()
            out.append("원격 기준 %d분 전" % max(0, int(초 // 60)) + (" — 5분 넘게 못 받음" if 초 > REMOTE_STALE_SEC else ""))
        if not pic["오류"] and not pic["카드"] and (any(c.get("출처") != "원격" for c in cards) or pic.get("앞카드수", 0) > 0):
            out.append("원격 카드를 읽지 못함 — 원격 카드 0장" if pic.get("끝") else "원격 카드를 읽지 못함 — 이 기기 사본 기준으로 보임")
    for x in (pic or {}).get("확인") or []:
        out.append("연결 확인 — %s — %s" % (x["까닭"], x["고칠"]))
    밀림, 거부 = _올리기_결과(item, cards)
    if 밀림:
        out.append("올리지 못한 고침 있음 (%d장)" % 밀림)
    if 거부:
        out.append("진행이 다른 기기에 보이지 않음 — 올리기 거부")
    return out


def _원격_경고줄(x):
    """사이드바 원격 줄 가운데 경고색으로 그릴 것 — 받기 실패·5분 초과·원격 0장."""
    return x.startswith(("원격 저장소를 아직 못 읽음", "읽은 적 없음", "연결 확인")) or "5분 넘게 못 받음" in x or x.startswith("원격 카드를 읽지 못함")


def _읽기(item, 합치기=False):
    """(카드, 시나리오, 할 일 카드, 사람 차례) — 작업목록 폴더를 못 읽으면 OSError. 합치기면 카드에 원격 그림을 합친다."""
    backlog = os.path.join(item["path"], "docs", "backlog")
    if not os.path.isdir(backlog):
        raise OSError("작업목록 폴더를 읽지 못했다: %s" % backlog)
    cards = read_cards(backlog)
    if 합치기:
        cards = merge_cards(cards, REMOTE.get(os.path.abspath(item["path"])), item.get("기기", ""))
    scenarios = 시나리오들(item["path"])
    todo = read_todo_cards(os.path.join(item["path"], "docs", "todo"))
    return cards, scenarios, todo, human_turns(cards, scenarios, item["path"], todo)


_미읽음 = object()


def stalled_alarms(item, cards, 그림=None, now=None, lines=_미읽음):
    """한 프로젝트의 진행 카드마다 경보 0개 이상. `cards` 는 `merge_cards` 를 거친 카드(도는 기계·출처가 붙은 것).

    이 기기가 돌리는 카드(도는 기계가 보는 목록 `기기` 와 같음 — 출처와 상관없음)는 러너가 살아 있는지·실행 기록이 침묵 상한보다 조용한지,
    다른 기기가 돌리는 카드(출처 원격)는 원격 머리말 커밋이 시간 상한보다 오래돼 「소식 끊김」인지를 본다. 도는 기계나 이 기계 이름을 모르면 판단하지 않는다.
    `lines` 는 프로세스 목록(None 이면 못 읽음) — 주지 않으면 이 기계 카드가 있을 때 한 번 얻는다. 화면 요청 안에서는 `ps` 를 띄우지 않고
    원격바퀴가 읽어 둔 목록(`프로세스_기억_읽기`)만 쓴다 — 목록이 없거나 낡았거나 카드가 시작한 뒤에 읽은 것이 아니면 러너가 살아 있는지 판단하지 않고
    「아직 모름」으로 둔다(`실행_확인_모름` 이 내 할 일 시스템 칸에 알린다)."""
    now = now or dt.datetime.now()
    기억때 = None
    mine = _기기_이름(item.get("기기"))
    table = stage_limit_table(item["path"])
    backlog = os.path.join(item["path"], "docs", "backlog")
    out = []
    for c in cards:
        if c["상태"] != "진행":
            continue
        num, sil, hard, 모름 = limits_for(table, c["단계"])
        label = "%s " % num if num else "단계 모름 · "

        def add(종류, 근거):
            out.append({"프로젝트": item["name"], "file": c["file"], "title": c["title"], "종류": 종류, "근거": 근거,
                        "열어 볼 곳": _주소(item["name"]) + urllib.parse.quote(c["file"])})

        if mine and _기기_이름(c.get("도는 기계")) == mine:      # 이 기기가 돌리는 카드 — 카드가 거울에서 왔어도 러너·실행 기록을 본다
            if lines is _미읽음:
                lines, 기억때 = 프로세스_기억_읽기(now) if _요청_중() else (process_lines(), None)
            try:
                시작 = dt.datetime.strptime(c.get("시작") or "", "%Y-%m-%d %H:%M")
            except ValueError:
                시작 = None
            낡음 = 기억때 is not None and 시작 is not None and 기억때 < 시작 + dt.timedelta(minutes=1)   # 카드가 시작하기 전에 읽은 목록으로는 판단하지 않는다(시작은 분 단위)
            if not 낡음 and runner_alive(lines, c["file"]) is False:
                add("실행이 살아 있지 않음", "프로세스 목록에 %s 의 러너 줄이 없음" % c["file"])
            last = live_last_time(backlog, c["file"])
            if last and (now - last).total_seconds() > sil:
                add("%d분째 조용함 — 상한 %d분" % ((now - last).total_seconds() // 60, sil // 60),
                    "실행 기록 마지막 줄 %s · %s침묵 상한 %d분" % (last.strftime("%H:%M"), label, sil // 60))
        elif c.get("출처") == "원격" and 그림:
            때 = ((그림.get("카드") or {}).get(c["file"]) or {}).get("커밋때")
            if 때 and (now - 때).total_seconds() > hard:
                add("소식 끊김 — 돌던 기기 확인",
                    "원격 머리말 마지막 커밋 %s(%d분째 바뀌지 않음) · %s시간 상한 %d분" % (때.strftime("%H:%M"), (now - 때).total_seconds() // 60, label, hard // 60))
    return out


def 러너가_멈춤(c):
    """보류 카드가 러너가 실행하다 멈춘 것인가 — 러너는 단계마다 `단계` 를 쓰고 보류로 바꿀 때 지우지 않는다. `단계` 가 빈 보류는 사람이 일부러 미룬 것.
    보류를 이 둘로 가르는 유일한 자리다."""
    return c["상태"] == "보류" and c.get("단계", "").strip() != ""


def 보류_화면이름(c):
    """카드 줄에 보이는 상태 이름 — 보류는 러너가 멈춘 것은 「멈춤」, 일부러 미룬 것은 「미룸」. 다른 상태는 그대로."""
    if c["상태"] != "보류":
        return c["상태"]
    return "멈춤" if 러너가_멈춤(c) else "미룸"


이어받기_종류 = ("일시적 실패", "시간 초과")   # 「이어받기」 단추를 붙이는 멈춘종류 — `runner.AUTO_RESUME_KINDS` 의 사본(같은지는 bin/test_stop_less.py 가 본다)


def 단추_종류(c):
    """멈춘 카드에 붙일 단추 종류 — 「돌던 기기를 모름」·「답하기」·「이어받기」·「보류로 두기」, 러너가 멈춘 보류가 아니면 None.
    화면 그리기와 `POST card-request` 검사가 이 한 판정을 쓴다."""
    if not 러너가_멈춤(c):
        return None
    if not (c.get("돈기계") or "").strip():
        return "돌던 기기를 모름"
    if c.get("정할것"):
        return "답하기"
    return "이어받기" if c.get("멈춘종류") in 이어받기_종류 else "보류로 두기"


def _칸_고름(rows):
    """숫자 칸과 카드 목록이 함께 쓰는 고르기 — `{진행: [(줄, 카드)], 대기: [...], 멈춤: [(줄, 카드, 갈래)], 보류: [(줄, 카드)]}`.
    멈춤은 카드 한 장이 한 번만 나온다(러너가 멈춤 → 경보 → 예상 넘김 가운데 앞선 갈래). 일부러 미룬 보류는 멈춤이 아니라 보류 열쇠에 담는다.
    카드 목록에 없는 경보·넘김 파일은 센 적이 없다."""
    out = {"진행": [], "대기": [], "멈춤": [], "보류": []}
    for r in rows:
        cards = {c["file"]: c for c in r.get("카드") or []}
        stop = {}
        for c in cards.values():
            if c["상태"] == "진행":
                out["진행"].append((r, c))
            elif c["상태"] == "대기":
                out["대기"].append((r, c))
            elif c["상태"] == "보류":
                if 러너가_멈춤(c):
                    stop[c["file"]] = "러너가 멈춤"
                else:
                    out["보류"].append((r, c))
        for 갈래, files in (("경보", {a["file"] for a in r.get("경보") or []}), ("예상 넘김", set(r.get("예상 넘김") or []))):
            for f in sorted(files):
                if f in cards:
                    stop.setdefault(f, 갈래)
        out["멈춤"] += [(r, cards[f], g) for f, g in stop.items()]
    return out


def home_numbers(rows, today, 병합=None):
    """첫 화면 숫자 네 칸 — 보는 목록 모든 프로젝트의 합친 카드로 센다. 칸마다 `/cards?보기=…` 목록이 있고 줄 수가 칸 수와 같다.
    칸 = {이름, 수, 설명, 카드: [(프로젝트, 제목, 주소)], 위험, 고리}. `병합` 은 `week_merges` 결과(없으면 None → 수 「—」)."""
    고름 = _칸_고름(rows)
    ref = lambda r, c: (r["name"], c["title"], _주소(r["name"]) + urllib.parse.quote(c["file"]))  # noqa: E731
    run = [ref(r, c) for r, c in 고름["진행"]]
    wait = [ref(r, c) for r, c in 고름["대기"]]
    stop = [ref(r, c) for r, c, _ in 고름["멈춤"]]
    remote = sum(c.get("출처") == "원격" and not c.get("이기기돌림") for _, c in 고름["진행"])     # 출처는 거울에서 온 카드면 늘 원격이다 — 다른 기기 카드는 이 기기가 돌리는 카드를 뺀 것
    over = sum(g == "예상 넘김" for _, _, g in 고름["멈춤"])     # 설명의 두 수는 카드 한 장 한 갈래에서 센다 — 합이 칸 수와 같다
    if 병합 is None:
        수, 설명 = "—", "원격 저장소를 아직 못 읽음"
    elif 병합.get("없음"):
        수, 설명 = "—", 병합["계산"]
    else:
        수 = 병합["자동"] + 병합["사람"]
        설명 = "자동 병합 %d · 사람 병합 %d" % (병합["자동"], 병합["사람"]) + (" · 원격 모름 %d곳" % 병합["모름"] if 병합["모름"] else "")
        설명 += " · 이번 주 월요일부터의 병합 커밋 수"
        설명 += " · " + 병합["계산"] if 병합.get("계산") else ""
    고리 = lambda 보기: "/cards?보기=" + urllib.parse.quote(보기)  # noqa: E731
    연결 = sum(any(x.startswith("연결 확인") for x in r.get("원격") or []) for r in rows)
    호스트들 = list(dict.fromkeys(c["호스트이름남음"] for r in rows for c in r.get("카드") or []
                              if c.get("상태") in ("진행", "검토", "보류") and c.get("호스트이름남음")))
    return [
        {"이름": "진행 중", "수": len(run), "설명": "이 중 %d장 다른 기기" % remote, "카드": run, "위험": False, "고리": 고리("진행")},
        {"이름": "대기", "수": len(wait), "설명": "프로젝트 %d곳" % len({x[0] for x in wait}), "카드": wait, "위험": False, "고리": 고리("대기")},
        {"이름": "이번 주 완료", "수": 수, "설명": 설명, "카드": [], "위험": False, "고리": 고리("병합")},
        {"이름": "손볼 것", "수": len(stop), "설명": "멈춘 실행 %d · 예상 초과 %d" % (len(stop) - over, over) + (" · 연결 확인 %d곳" % 연결 if 연결 else ""),
         "카드": stop, "위험": len(stop) >= 1, "고리": 고리("멈춤"),
         "글줄": ['기기 이름 없음 — %s 의 목록 파일에 "이 기계" 넣기' % h for h in 호스트들]}]


def _사람손_파일들(project):
    """사람 손 기록 파일 — 보드가 새로 쓰는 자리(`RESOLVED_DIR/<이름>`)와 옛 기록·배차가 쓰는 사본 `docs/plan/` 두 자리 모두."""
    return (sorted(glob.glob(os.path.join(RESOLVED_DIR, _폴더이름(project), "사람손-*.md")))
            + sorted(glob.glob(os.path.join(project, "docs", "plan", "사람손-*.md"))))


def read_resolved(items):
    """보는 목록 프로젝트의 `docs/plan/사람손-*.md` 기록 줄들 — [{프로젝트, 때, 글}], 때가 늦은 것이 위. 못 읽은 파일은 때가 빈 한 줄."""
    out = []
    for item in items:
        for path in _사람손_파일들(item["path"]):
            try:
                with open(path, encoding="utf-8") as f:
                    lines = f.read().splitlines()
            except (OSError, UnicodeDecodeError):
                out.append({"프로젝트": item["name"], "때": "", "글": "%s — 처리 기록 못 읽음" % item["name"]})
                continue
            for line in lines:
                if line.startswith("- "):
                    때, _, 글 = line[2:].partition(" · ")
                    out.append({"프로젝트": item["name"], "때": 때.strip(), "글": 글.strip()})
    return sorted(out, key=lambda x: x["때"], reverse=True)


def _진행_상태(mine):
    return "멈춤" if any(러너가_멈춤(c) for c in mine) else "진행" if any(c["상태"] in ("진행", "검토") for c in mine) else "쉼"


def _시나리오_배지(cards, s):
    """시나리오 하나의 배지 글 — 「완료」(시나리오 상태가 완료일 때만)·「완료 선언 대기」·「멈춤」·「보류 n으로 남음」·「진행」·「쉼」."""
    if s["상태"] == "완료":
        return "완료"
    mine = [c for c in cards if c["시나리오"] == s["번호"]]
    p = scenario_progress(cards, s)
    return ("완료 선언 대기" if p["분모"] and p["수"]["완료"] == p["분모"] else "멈춤" if any(러너가_멈춤(c) for c in mine)
            else "보류 %d으로 남음" % p["수"]["보류"] if p["수"]["보류"] and p["수"]["완료"] + p["수"]["보류"] == p["분모"] else _진행_상태(mine))


def _시나리오_줄(cards, scenarios):
    """첫 화면 진행 표의 줄 — 완료 아닌 시나리오마다 하나, 시나리오 없는 완료 아닌 카드가 있으면 「낱장 카드 n」, 아무것도 없으면 「열린 일 없음」."""
    상태 = _진행_상태
    out = []
    known = {s["번호"] for s in scenarios}
    for s in scenarios:
        if s["상태"] == "완료":
            continue
        mine = [c for c in cards if c["시나리오"] == s["번호"]]
        p = scenario_progress(cards, s)
        배지 = _시나리오_배지(cards, s)
        out.append({"시나리오": ("%s %s" % (s["번호"], s["이름"])).strip(), "상태": 배지, "완료": p["수"]["완료"], "분모": p["분모"],
                    "퍼센트": p["퍼센트"], "남은 예상": remaining_text(cards, mine), "기계": " · ".join(p["기기"]) or "—"})
    낱장 = [c for c in cards if c["시나리오"] not in known and c["상태"] != "완료"]
    if 낱장:
        out.append({"시나리오": "시나리오 밖 카드 %d" % len(낱장), "상태": 상태(낱장), "완료": None, "분모": None, "퍼센트": None,
                    "남은 예상": remaining_text(cards, 낱장), "기계": " · ".join(_기기들(낱장)) or "—"})
    return out or [{"시나리오": "열린 일 없음", "상태": "쉼", "완료": None, "분모": None, "퍼센트": None, "남은 예상": "—", "기계": "—"}]


def project_row(item):
    """첫 화면의 프로젝트 한 줄. 못 읽으면 그 줄의 「까닭」에만 적는다."""
    row = {"name": item["name"], "수": {c: 0 for c in COLUMNS[1:5]}, "도는 카드": [], "차례 수": 0,
           "마지막 움직임": "없음", "까닭": "", "표시": list(item["표시"]), "원격": [], "남은 예상": "—",
           "상태수": {c: 0 for c in COLUMNS}, "배지": "", "진행률": None, "기기": [], "위험": [],
           "경보": [], "카드": [], "예상 넘김": [], "시나리오 줄": [], "요소 칸 수": {"완료": 0, "진행": 0, "보류": 0, "멈춤": 0, "아이디어": 0, "없음": 0}}
    try:
        cards, scenarios, _, turns = _읽기(item, 합치기=True)
    except Exception as e:                           # 한 프로젝트의 실패가 다른 줄을 막지 않는다
        row["까닭"] = str(e)
        return row
    for c in cards:
        if c["상태"] in row["수"]:
            row["수"][c["상태"]] += 1
    for c in cards:
        if c["상태"] in row["상태수"]:
            row["상태수"][c["상태"]] += 1
    st = row["상태수"]
    row["배지"] = "멈춤 있음" if st["보류"] else "진행 중" if st["진행"] else "쉼"
    ps = [scenario_progress(cards, s) for s in scenarios]
    total = sum(p["분모"] for p in ps)
    row["진행률"] = sum(p["수"]["완료"] for p in ps) * 100 // total if total else None
    row["기기"] = _기기들(cards)
    row["위험"] = ["보류 카드 %d장" % st["보류"]] if st["보류"] else []
    over = [c["file"] for c in cards if _넘김(cards, c)]
    if over:
        row["위험"].append("예상 넘김 카드 %d장" % len(over))
    row["예상 넘김"], row["카드"] = over, cards
    row["경보"] = 경보_알림결과(item["path"], stalled_alarms(item, cards, REMOTE.get(os.path.abspath(item["path"]))))
    if row["경보"]:
        row["위험"].append("멈춘 카드 경보 %d장" % len({a["file"] for a in row["경보"]}))
    known = {s["번호"] for s in scenarios}
    row["남은 예상"] = remaining_text(cards, [c for c in cards if c["시나리오"] in known])
    row["시나리오 줄"] = _시나리오_줄(cards, scenarios)
    row["시나리오들"] = scenarios                      # 내 할 일이 막는 뒤 카드 수를 셀 때 쓴다(`_뒤_카드_수`)
    for s in scenarios:
        for k in 요소_칸(cards, s):
            row["요소 칸 수"][k["모양"]] += 1
    row["도는 카드"] = [(c["title"], c["단계"]) for c in cards if c["상태"] == "진행"]
    row["차례 수"] = len(turns)
    row["원격"] = _원격_문구(item, cards)
    backlog = os.path.join(item["path"], "docs", "backlog")
    그림 = REMOTE.get(os.path.abspath(item["path"])) or {}
    if 그림.get("끝") and 그림.get("끝때"):            # 거울에서 읽는 프로젝트 — 원격 끝 커밋 때
        row["마지막 움직임"] = 그림["끝때"].strftime("%Y-%m-%d %H:%M")
        return row
    try:
        last = max(os.path.getmtime(os.path.join(backlog, c["file"])) for c in cards if not c.get("원격만"))
        row["마지막 움직임"] = dt.datetime.fromtimestamp(last).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError):
        pass
    return row


def _주소(name):
    return "/p/%s/" % urllib.parse.quote(name, safe="")


_원격_빔 = set()      # 원격 그림이 비어 있거나 못 읽은 채로 본 프로젝트 경로 — 그 뒤 처음 채워진 바퀴는 조용히 기록만 한다


def _원격_처음_채움(project):
    """이 바퀴가 「비어 있던 원격 그림이 처음 채워진 바퀴」인가. 읽은 적 없는 오류 그림(때 없음)은 비어 있는 것으로 센다.
    앞서 읽은 카드를 두고 오류만 붙은 그림은 비어 있지 않다 — 회복 바퀴를 처음 채워진 바퀴로 오인하지 않는다."""
    key = os.path.abspath(project)
    pic = REMOTE.get(key)
    if not pic or pic.get("없음") or (pic.get("오류") and not pic.get("때")):
        _원격_빔.add(key)
        return False
    if key in _원격_빔:
        _원격_빔.discard(key)
        return True
    return False


def _서버_고리(x):
    """서버 화면에서 끝 보고·할 일 카드 고리 `../plan/<x>`·`../todo/<x>` 를 `plan/<x>`·`todo/<x>` 로 — 서버는 `docs/plan/`·`docs/todo/` 를 `/p/<이름>/` 아래에 낸다.
    정적 board.html 은 이 풀이를 안 거친다."""
    for 폴더 in ("plan", "todo"):
        if x.startswith("../%s/" % 폴더):
            return x[len("../"):]
    return x


def all_turns(projects, sync=False):
    """보는 목록 모든 프로젝트의 사람 차례 한 목록 — 오래 기다린 것이 위. 못 읽은 프로젝트는 맨 위 한 줄.

    sync=True 면 프로젝트마다 `sync_turns` 로 새 항목을 알리고 사라진 항목을 기록한다."""
    bad, out = [], []
    for item in projects:
        try:
            cards, _, _, turns = _읽기(item, 합치기=True)
            if sync:
                mine = {t["열쇠"] for t in _읽기(item, 합치기=False)[3]}
                for t in turns:
                    t["원격"] = t["열쇠"] not in mine
                그림 = REMOTE.get(os.path.abspath(item["path"]))
                조용히 = _원격_처음_채움(item["path"])
                turns = sync_turns(item["path"], turns, 조용히, 기록=not item.get("보기"))
                remote_files = {c["file"] for c in cards if c.get("출처") == "원격" and not c.get("이기기돌림")}
                alarms = [{**a, "원격": a["file"] in remote_files} for a in stalled_alarms(item, cards, 그림)]
                sync_alarms(item, alarms, 조용히)
            else:
                turns = _알림결과(item["path"], turns)
        except Exception as e:                       # 한 프로젝트가 실패해도 나머지는 계속 돈다
            bad.append({"열쇠": "못 읽음:" + item["name"], "종류": "못 읽음", "프로젝트": item["name"], "시나리오": "",
                        "제목": "%s — 이 프로젝트 사람 차례 못 읽음" % item["name"], "기다리는 것": str(e),
                        "생긴 때": "", "열어 볼 곳": _주소(item["name"]) + "board.html", "알림": None})
            continue
        out += [{**t, "프로젝트": item["name"], "열어 볼 곳": _주소(item["name"]) + _서버_고리(t["열어 볼 곳"])} for t in turns]
    return bad + sorted(out, key=lambda t: (t["생긴 때"] == _모름, t["생긴 때"]))


def _경보_파일(project):
    return os.path.join(HUMAN_DIR, os.path.basename(os.path.abspath(project)) + ".경보.json")


def _경보_열쇠(a):
    return "경보:%s:%s:%s" % (a["프로젝트"], a["file"], re.sub(r"\d+분째", "분째", a["종류"]))


def sync_alarms(item, alarms, 조용히=False):
    """경보 저장 목록(`<폴더명>.경보.json`)과 비교해 새 경보를 맥 알림 한 번으로 알린다. 사라진 경보는 지운다.
    저장 파일이 없거나 `조용히` 이거나 다른 기계 경보(`원격`)가 조용히 바퀴면 알리지 않고 기록만 한다. 알림 결과를 붙인 목록을 돌려준다."""
    path = _경보_파일(item["path"])
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if not isinstance(old, dict):
            old = {}
    except (OSError, ValueError):
        old = {}
        조용히 = True if not os.path.exists(path) else 조용히
    now = {}
    for a in alarms:
        k = _경보_열쇠(a)
        if k in old:
            a["알림"] = old[k].get("알림")
        elif 조용히 and (a.get("원격") or not os.path.exists(path)):
            a["알림"] = None
        else:
            a["알림"] = notify("멈춘 카드 경보 — %s" % a["프로젝트"], "%s — %s" % (a["종류"], a["title"]))
        now[k] = {"알림": a["알림"]}
    try:
        os.makedirs(HUMAN_DIR, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(now, f, ensure_ascii=False)
    except OSError as e:
        print("경보 저장 실패: %s" % e)
    return alarms


def 경보_알림결과(project, alarms):
    """저장 목록의 알림 결과만 경보에 붙인다 (쓰지 않는다)."""
    try:
        with open(_경보_파일(project), encoding="utf-8") as f:
            old = json.load(f)
        for a in alarms:
            a["알림"] = old.get(_경보_열쇠(a), {}).get("알림")
    except (OSError, ValueError, AttributeError):
        pass
    return alarms


# ── 공통 사이드바 (ISSUE-ui-1-shell-home-2026-11-22) ──
# 서버가 그리는 모든 화면의 본문 왼쪽에 `보드서버._그리기` 한 곳에서 씌운다. 정적 board.html(file://)에는 붙지 않는다.
# 사이드바에는 `<section`·`<h2`·`class="card"`·`<script`·`board.html"` 글자를 쓰지 않는다 — 화면에서 그 글자를 세는 시험이 있다.
CAP_기본 = 4                # 배차의 `CAP`(bin/dispatch.py)과 같다 — 보드는 표준 라이브러리만 가져와 다시 적고, 같은지는 시험이 대조한다
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def max_parallel_read():
    """이 기계의 동시 상한 — 목록 파일 맨 위 `maxParallel`(1 이상 정수, 참·거짓 값 아님), 없거나 잘못이면 `CAP_기본`. 알리지 않는다."""
    try:
        with open(LIST_FILE, encoding="utf-8") as f:
            v = json.load(f).get("maxParallel", CAP_기본)
    except (OSError, ValueError, AttributeError):
        return CAP_기본
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else CAP_기본


def this_machine_read():
    """이 기계의 이름 — 목록 파일 맨 위 `"이 기계"`(비지 않은 글), 없거나 잘못이면 빈 값. 알리지 않는다. 배차·러너에도 같은 읽기가 있다(보드는 표준 라이브러리만)."""
    try:
        with open(LIST_FILE, encoding="utf-8") as f:
            v = json.load(f).get("이 기계")
    except (OSError, ValueError, AttributeError):
        return ""
    return v.strip() if isinstance(v, str) else ""


def plugin_version_read():
    """보드 뿌리의 `.claude-plugin/plugin.json` 의 `version` 글, 못 읽으면 None."""
    try:
        with open(os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            v = json.load(f).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return v if isinstance(v, str) and v else None


_사이드바_머리 = ('<div class="brand"><span class="logo">SL</span><div><b>작업 보드</b>'
              '<small>이 기기 · %s</small></div></div>'
              '<button type="button" id="pk"><span>검색·이동</span><kbd>⌘K</kbd></button>')


def _사이드바_고리(href, 글, 현재, 배지="", 뜨거움=False):
    return '<a href="%s"%s>%s%s</a>' % (html.escape(href, quote=True), ' aria-current="page"' if 현재 else "", 글,
                                       '<span class="n%s">%s</span>' % (" hot" if 뜨거움 else "", 배지) if 배지 != "" else "")


DISPATCH_STALE_SEC = 300     # 이보다 오래 쓰지 않은 `dispatch.json` 은 「배차 꺼짐」 — 바퀴(60초)보다 길고 원격 낡음 경고와 같은 값


def _pid_살아있나(pid):
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (ProcessLookupError, OSError, OverflowError):
        return False
    return True


def dispatch_lines(items, rows, now=None):
    """사이드바 상자에 더할 배차 줄 `[(글, 경고인가)]`. 이 기기는 `STATUS_DIR/dispatch.json`, 다른 기기는 원격 카드 머리말로 추정한다.
    보드는 배차를 가져오지 않는다 — 파일 이름과 꺼짐 판단을 여기서 따로 안다."""
    now = now or dt.datetime.now()
    out, this = [], ""
    try:
        with open(os.path.join(STATUS_DIR, "dispatch.json"), encoding="utf-8") as f:
            data = json.load(f)
        때 = dt.datetime.strptime(data["때"], "%Y-%m-%dT%H:%M:%S")
        pid = int(data["pid"])
        this = _기기_이름(data.get("기기"))
        분 = max(0, int((now - 때).total_seconds() // 60))
        if (now - 때).total_seconds() <= DISPATCH_STALE_SEC and _pid_살아있나(pid):
            글, 경고 = "배차 켜짐 · 마지막 바퀴 %d분 전" % 분, False
            if data.get("멈춤"):
                글 += " · 멈춤 파일 있음"
            if data.get("판바뀜"):
                글 += " · 판 바뀜 %s — 새 판에서 --상주-켜기 해야 새 카드를 집음" % data["판바뀜"]
                경고 = True
            out.append((글, 경고))
        else:
            out.append(("배차 꺼짐", False))
    except FileNotFoundError:
        out.append(("배차 꺼짐", False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        out.append(("배차 상태 못 읽음", True))
    이름들, 소식 = {_기기_이름(i.get("기기")) for i in items}, {}
    for i in items:
        for c in ((REMOTE.get(os.path.abspath(i["path"])) or {}).get("카드") or {}).values():
            fm = c.get("머리말") or {}
            기계 = _기기_이름(fm.get("돈기계"))
            if fm.get("상태") == "진행" and 기계:
                이름들.add(기계)
                if c.get("커밋때") and (기계 not in 소식 or c["커밋때"] > 소식[기계]):
                    소식[기계] = c["커밋때"]
    기기들 = 기기_전체_상태()
    for 이름 in sorted((이름들 | set(기기들)) - {"", this or 이_기기_이름(items)}):
        if 이름 in 기기들:
            글 = "%s · %s" % (이름, 배차_소식_글(기기들[이름], now))
            out.append((글, 글.startswith(이름 + " · 소식 없음")))
            continue
        글 = "%s · 배차 원격으로 모름" % 이름
        if 이름 in 소식:
            글 += " · 마지막 카드 소식 %d분 전" % max(0, int((now - 소식[이름]).total_seconds() // 60))
        out.append((글, False))
    return out


def render_shell(items, rows, turns, path):
    """모든 서버 화면 왼쪽의 `<nav class="side">`. `rows` 는 `items` 와 같은 순서의 `project_row`, `turns` 는 `my_turns` 결과, `path` 는 요청 경로.
    어떤 예외가 나도 최소 사이드바(고리 넷)를 돌려준다 — 화면 본문은 사이드바 때문에 막히지 않는다."""
    try:
        esc = html.escape
        names = {_기기_이름(i.get("기기")) for i in items} - {""}
        이기계 = next(iter(names)) if len(names) == 1 else ""
        러너 = (str(sum(1 for r in rows for c in r["카드"] if c["상태"] == "진행" and _기기_이름(c.get("도는 기계")) == 이기계))
              if 이기계 else "—")
        지금 = 결정_수(turns)
        m = re.match(r"/p/([^/]+)/", path)
        현재 = urllib.parse.unquote(m.group(1)) if m else None
        이름 = 화면이름
        링크 = _다섯_고리(path, 지금, 현재 or (items[0]["name"] if items else None))
        분석 = [_사이드바_고리("/timeline", 이름["timeline"], path == "/timeline"), _사이드바_고리("/signals", 이름["usage"], path == "/signals")]
        프로젝트 = []
        for item, r in zip(items, rows):
            수 = sum(1 for c in r["카드"] if c["상태"] == "진행")
            고름 = _칸_고름([r])
            막힘 = len(고름["멈춤"])
            색 = "gray" if r["까닭"] else "orange" if 막힘 else "blue" if 수 else "ochre" if 고름["보류"] else "gray"
            아래 = ""
            if item["name"] == 현재:
                주 = _주소(item["name"])
                아래 = '<div class="sub">%s</div>' % "".join(
                    _사이드바_고리(주 + 끝, 이름[키], path == 주 + 끝) for 키, 끝 in (("board", ""), ("features", "features"), ("graph", "graph"), ("improve", "improve")))
            프로젝트.append('<a href="%s"%s><span class="dot-%s"></span><span class="pn">%s</span><span class="n">%d · %d</span></a>%s'
                        % (esc(_주소(item["name"]), quote=True), ' aria-current="page"' if item["name"] == 현재 else "", 색, esc(item["name"]), 수, 막힘, 아래))
        때들 = [(REMOTE.get(os.path.abspath(i["path"])) or {}).get("때") for i in items]
        때들 = [t for t in 때들 if t]
        가장 = min(때들) if 때들 else None
        원격 = ["원격 읽음 %s" % (가장.strftime("%H:%M" if 가장.date() == dt.date.today() else "%Y-%m-%d %H:%M") if 가장 else "—")]
        # 못 읽은 프로젝트는 자기 마지막 읽은 시각(「원격 읽음」)을 걸러내지 않는다 — 위의 전체 시각이 다른 프로젝트 것이어도 가려지지 않게
        원격 += [("%s · %s" % (i["name"], x), _원격_경고줄(x)) for i, r in zip(items, rows) for x in r.get("원격", [])
               if not x.startswith("원격 읽음") or any(y.startswith("원격 저장소를 아직 못 읽음") for y in r.get("원격", []))]
        상자 = ["러너 %s / 상한 %d" % (러너, max_parallel_read())] + 원격 + dispatch_lines(items, rows) + ["stop-loop %s" % (plugin_version_read() or "—")]
        return _사이드바_묶기(_사이드바_머리 % esc(이기계 or "—"), 링크,
                          '<div class="grp"><span class="gh">프로젝트</span>%s<span class="gh">숫자는 진행 중 · 막힘</span></div>' % ("".join(프로젝트) or '<span class="nolink">보는 프로젝트 없음</span>')
                          + '<div class="grp"><span class="gh">분석</span>%s</div>' % "".join(분석)
                          + '<div class="sbox">%s</div>' % "".join('<span class="warn">%s</span>' % esc(x[0]) if isinstance(x, tuple) and x[1] else "<span>%s</span>" % esc(x[0] if isinstance(x, tuple) else x) for x in 상자))
    except Exception:
        return 최소_사이드바(path)


def _사이드바_묶기(머리, 다섯, 나머지):
    """사이드바 한 벌 — 머리(브랜드·검색), 다섯 화면 고리 한 묶음(`nav` 바로 아래의 유일한 `.grp`), 그리고 나머지(프로젝트·분석·상태)를 담은 `details.smore`.
    넓은 화면에서는 「더 보기」 머리가 숨고 늘 펼쳐져 있어 예전 배치 그대로다. 좁은 화면에서만 `_더보기_스크립트` 가 접는다."""
    return ('<nav class="side" aria-label="보드 메뉴">%s<div class="grp">%s</div>'
            '<details class="smore" id="smore" open><summary>더 보기</summary><div class="smb">%s</div></details></nav>'
            % (머리, "".join(다섯), 나머지))


def _더보기_스크립트():
    """좁은 화면이면 「더 보기」를 접고, 폭이 바뀌면(휴대폰을 돌림) 다시 맞춘다. 스크립트가 꺼져 있으면 펼친 채 남는다 — 내용은 그대로 보인다."""
    return ('<script>(function () { var m = matchMedia("%s"), d = document.getElementById("smore"); if (!d) return;'
            ' function f() { d.open = !m.matches; } f(); if (m.addEventListener) m.addEventListener("change", f); })();</script>' % 좁은_화면)


def _다섯_고리(path, 정할수=None, 지도프로젝트=None):
    """맨 위 메뉴 — 다섯 화면(전체 현황·프로젝트 지도·작업·내 할 일·워크플로우 개선) 고리 목록.
    프로젝트 지도는 그 프로젝트(없으면 보는 목록 첫 프로젝트, 그것도 없으면 고르지 않은 지도)를 연다.
    옛 화면(카드 목록·회고)은 주소가 그대로 살아 있고, 그 화면을 보는 동안 그 화면을 요약한 새 고리에 현재 표시가 붙는다.
    `정할수` 가 None 이면 내 할 일 배지를 달지 않는다(최소 사이드바)."""
    이름 = 화면이름
    지도 = "/map?p=" + urllib.parse.quote(지도프로젝트, safe="") if 지도프로젝트 else "/map"
    배지 = "" if 정할수 is None else str(정할수)
    return [_사이드바_고리("/", 이름["home"], path == "/"), _사이드바_고리(지도, 이름["map"], path == "/map"),
            _사이드바_고리("/work", 이름["work"], path in ("/work", "/cards")),
            _사이드바_고리("/todo", 이름["todo"], path == "/todo", 배지, bool(정할수)),
            _사이드바_고리("/workflow", 이름["wf"], path in ("/workflow", "/retro"))]


def 최소_사이드바(path):
    def 묶음(고리들):
        return "".join(_사이드바_고리(href, 화면이름[k], path == cur) for href, k, cur in 고리들)
    return _사이드바_묶기("", _다섯_고리(path), '<div class="grp"><span class="gh">분석</span>%s</div><div class="sbox"><span>사이드바 못 그림</span></div>'
                      % 묶음((("/timeline", "timeline", "/timeline"), ("/signals", "usage", "/signals"))))


def with_shell(page, nav):
    """첫 `<body>` 를 사이드바와 본문 상자로, 마지막 `</body>` 를 닫는 글로 바꾼다. `<body>` 가 없으면 그대로."""
    if "<body>" not in page:
        return page
    page = _화면들_채우기(page).replace("<body>", '<body class="with-side"><div class="shell">' + nav + _더보기_스크립트() + '<div class="page">', 1)
    i = page.rindex("</body>")
    return page[:i] + "</div></div>" + page[i:]


def render_alarms(alarms, href=lambda a: a["열어 볼 곳"]):
    """경보 묶음. 없으면 빈 글 — 그 자리를 그리지 않는다."""
    if not alarms:
        return ""
    esc = html.escape
    return '<div class="alarms"><h2>멈춘 카드 경보 (%d)</h2>%s</div>\n' % (len(alarms), "".join(
        '<a class="card" href="%s"><h3>%s · %s</h3><p class="meta">%s — %s%s</p></a>'
        % (esc(href(a), quote=True), esc(a["프로젝트"]), esc(a["title"]), esc(a["종류"]), esc(a["근거"]),
           " · 알림 못 띄움" if a.get("알림") is False else "") for a in alarms))


NOW_MAX = 5                 # 첫 화면 「지금」 탭에 보이는 줄 수
_종류_색 = {"멈춤": "orange", "경보": "orange", "못 읽음": "orange", "사람이 병합할 PR": "blue", "완료 선언": "teal", "올리기": "gray"}


def my_turns(rows, turns):
    """내 차례 한 목록 — 사람 차례(`all_turns`)에 멈춘 카드 경보(종류 「경보」)를 합친 것. 못 읽음 줄이 맨 위, 그 아래 경보, 그 아래 나머지."""
    alarms = [{"열쇠": "경보:%s:%s" % (a["프로젝트"], a["file"]), "종류": "경보", "프로젝트": a["프로젝트"], "시나리오": "", "제목": a["title"],
               "기다리는 것": "%s — %s" % (a["종류"], a["근거"]), "생긴 때": "", "열어 볼 곳": a["열어 볼 곳"], "알림": a.get("알림")}
              for r in rows for a in r.get("경보") or []]
    미룸 = {(r["name"], c["file"]) for r, c in _칸_고름(rows)["보류"]}       # 일부러 미룬 보류는 내 할 일이 아니다 — 보류 보기에서 본다
    bad = [t for t in turns if t["종류"] == "못 읽음"]
    return bad + alarms + [t for t in turns if t["종류"] != "못 읽음" and not (t["종류"] == "멈춤" and (t["프로젝트"], t["열쇠"].partition(":")[2]) in 미룸)]


def _병합_누가(제목):
    """병합 커밋 제목 → `(누가, 카드)`(누가 = 「러너」·「사람」), 규칙에 맞지 않으면 None."""
    m = re.match(r"\[loop\] (.+?) — 자동 병합", 제목)
    if m:
        return "러너", m.group(1)
    m = re.match(r"Merge pull request #\d+ from [^/\s]+/loop/(\S+)", 제목) or re.match(r"Merge branch 'loop/([^']+)'", 제목)
    return ("사람", m.group(1)) if m else None


def _병합_읽기(project, 끝):
    """원격 끝에서 닿는 병합 커밋마다 `<때>\t<제목>` 줄. 못 읽으면 OSError."""
    r = subprocess.run(["git", "-C", _읽을_저장소(project), "log", 끝, "--merges", "--format=%ct\t%s"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise OSError("병합 이력을 읽지 못했다")
    return r.stdout


def _이번주_병합(items, today):
    """이번 주(월요일 0시부터) 원격 기준 가지 끝에서 닿는 병합 커밋 — `(줄들, 모름)`. 줄 = {프로젝트, 누가, 카드, 때}.
    끝을 읽은 프로젝트가 없으면 줄들은 None. 끝을 모르거나 git 이 실패한 프로젝트는 `모름` 으로 센다."""
    monday = dt.datetime.combine(today - dt.timedelta(days=today.weekday()), dt.time()).timestamp()
    줄들, 모름 = [], 0
    읽음 = 0
    for item in items:
        끝 = (REMOTE.get(os.path.abspath(item["path"])) or {}).get("끝")
        try:
            글 = _재료("병합", item["path"], 끝, _병합_읽기) if 끝 else None
        except 계산중:
            continue                                     # 처음 계산 중 — 모름이 아니다. 구역 한 줄이 알린다(`뒤_살핌`)
        except (OSError, subprocess.SubprocessError):
            글 = None
        if 글 is None:
            모름 += 1
            continue
        읽음 += 1
        for 줄 in 글.splitlines():                   # 때는 직접 거른다 — `--since` 는 날짜가 거꾸로 선 이력에서 앞에서 멈춘다
            때, _, 제목 = 줄.partition("\t")
            누가 = _병합_누가(제목) if 때.isdigit() and int(때) >= monday else None
            if 누가:
                줄들.append({"프로젝트": item["name"], "누가": 누가[0], "카드": 누가[1], "때": dt.datetime.fromtimestamp(int(때))})
    return (줄들 if 읽음 else None), 모름


def week_merges(items, today):
    """이번 주 병합 커밋 수 — `{자동, 사람, 모름, 계산}`. 끝을 읽은 프로젝트가 없으면 None. 세는 규칙은 `_이번주_병합` 하나다.
    `계산` 은 지난 값을 썼거나 처음 계산 중인 프로젝트가 있을 때만 싣는 한 줄(`살핌_글`)."""
    with 뒤_살핌() as 모은:
        줄들, 모름 = _이번주_병합(items, today)
    if 줄들 is None:
        return {"자동": 0, "사람": 0, "모름": 모름, "계산": 살핌_글(모은), "없음": True} if 모은 else None
    수 = {"자동": sum(x["누가"] == "러너" for x in 줄들), "사람": sum(x["누가"] == "사람" for x in 줄들), "모름": 모름}
    return dict(수, 계산=살핌_글(모은)) if 모은 else 수


def _배지_색(상태):
    if 상태.startswith("보류"):
        return "ochre"
    return {"완료": "teal", "완료 선언 대기": "teal", "멈춤": "orange", "미룸": "ochre", "읽지 못함": "orange", "진행": "blue", "검토": "blue", "대기": "blue"}.get(상태, "gray")


카드_보기 = ("진행", "대기", "병합", "멈춤", "보류")


def 카드_목록(rows, 보기, 병합줄, now):
    """`/cards` 의 묶음 — `[{이름, 줄: [{프로젝트, 상태, 제목, 까닭, 때, 기계, href}]}]`. href 가 빈 글자면 고리 없음.
    `보기` 가 넷 밖이거나 병합인데 `병합줄` 이 None(원격 끝을 못 읽음)이면 None. 칸 숫자와 같은 고르기(`_칸_고름`)·같은 병합 줄(`_이번주_병합`)이다."""
    if 보기 not in 카드_보기 or (보기 == "병합" and 병합줄 is None):
        return None
    묶음 = {}

    def 더(이름, 줄):
        묶음.setdefault(이름, []).append(줄)

    if 보기 == "병합":
        파일 = {r["name"]: {c["file"]: c for c in r.get("카드") or []} for r in rows}
        for x in sorted(병합줄, key=lambda x: (x["프로젝트"], -x["때"].timestamp())):
            c = 파일.get(x["프로젝트"], {}).get(x["카드"] + ".md")
            더(x["프로젝트"], {"프로젝트": x["프로젝트"], "상태": "병합", "제목": c["title"] if c else x["카드"], "까닭": x["누가"] + " 병합",
                            "때": x["때"].strftime("%Y-%m-%d"), "기계": "—", "href": _주소(x["프로젝트"]) + urllib.parse.quote(c["file"]) if c else ""})
        return [{"이름": k, "줄": v} for k, v in 묶음.items()]
    for r, c, *갈래 in _칸_고름(rows)[보기]:
        if 갈래:
            종류 = next((a["종류"] for a in r.get("경보") or [] if a["file"] == c["file"]), "") if 갈래[0] == "경보" else ""
            글 = 종류 or _한줄(r.get("카드") or [], c, {}, now)[0]
            if 보기 == "멈춤" and 갈래[0] != "경보":
                글 = c["멈춘이유"] or "까닭 없음"
        else:
            글 = _한줄(r.get("카드") or [], c, {}, now)[0]
        더(갈래[0] if 갈래 else r["name"],
           {"프로젝트": r["name"], "상태": 보류_화면이름(c), "제목": c["title"], "까닭": 글, "때": c["갱신"],
            "기계": c.get("도는 기계") or c.get("돈기계") or c.get("기기") or "—", "href": _주소(r["name"]) + urllib.parse.quote(c["file"])})
    순서 = ("러너가 멈춤", "경보", "예상 넘김")
    이름들 = [k for k in 순서 if k in 묶음] if 보기 == "멈춤" else list(묶음)
    return [{"이름": k, "줄": 묶음[k]} for k in 이름들]


_보기_제목 = {"진행": "진행 중인 카드", "대기": "대기 중인 카드", "병합": "이번 주 완료", "멈춤": "손볼 것", "보류": "미룸"}


def render_cards(보기, 묶음들, 덧=()):
    """카드 목록 화면 HTML — 검색 결과 묶음(`.sr-g`·`.sr-h`·`.sr-r`)과 같은 모양. `묶음들` 이 None 이면 원격을 아직 못 읽은 병합 목록.
    한 줄은 고리가 있으면 `<a class="sr-r">`, 없으면 `<div class="sr-r">`(줄 세기는 둘 다 같다). 값은 모두 escape 한다."""
    esc = html.escape
    parts = ["<h1>%s</h1>" % esc(_보기_제목.get(보기, 보기))]
    parts += ["<p>%s</p>" % esc(x) for x in 덧]
    if 묶음들 is None:
        parts.append("<p>원격 저장소를 아직 못 읽음</p>")
    elif not 묶음들:
        parts.append('<p>없음 · <a href="/">%s</a></p>' % 화면이름["home"])
    for g in 묶음들 or []:
        rows = []
        for x in g["줄"]:
            속 = ('<span class="sr-meta"><span class="badge b-%s">%s</span><span class="sr-b">%s</span><span class="sr-m">%s · %s</span></span>'
                 '<span class="sr-t">%s</span><span class="sr-l">%s</span>'
                 % (_배지_색(x["상태"]), esc(x["상태"]), esc(x["프로젝트"]), esc(x["때"]), esc(_기기_글(x["기계"])), esc(x["제목"]), esc(x["까닭"])))
            rows.append('<a class="sr-r" href="%s">%s</a>' % (esc(x["href"], quote=True), 속) if x["href"] else '<div class="sr-r">%s</div>' % 속)
        parts.append('<div class="sr-g" data-g="%s"><div class="sr-h"><b>%s</b><span class="sr-n">%d</span></div>%s</div>'
                     % (esc(g["이름"]), esc(g["이름"]), len(g["줄"]), "".join(rows)))
    틀 = FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>', '<a href="/">← %s</a>' % 화면이름["home"])
    틀 = 틀.replace("<h1>%(name)s</h1>\n", "", 1)           # 제목은 본문 `<h1>` 하나
    return 틀 % {"name": esc(_보기_제목.get(보기, 보기)), "body": "\n".join(parts)}


def _마지막_요청_줄(x):
    """카드 머리말 `요청결과` 한 줄 — 내 할 일 멈춤·병합 항목과 PR 검토 화면이 함께 쓴다. 없으면 빈 글. 값은 이스케이프된다."""
    if not x:
        return ""
    esc = html.escape
    return '<div class="tm">마지막 요청: %s — %s(%s)</div>' % (esc(str(x.get("종류", ""))), esc(str(x.get("결과", ""))), esc(str(x.get("까닭") or "")))


def _요청_줄(t, now=None):
    """카드에 보낸 요청의 지금 — 올리지 못함(이 보드의 마지막 시도), 받기를 기다림(`요청_기다림`), 아니면 「마지막 요청」 줄.
    `t` 는 `요청`·`요청실패`·`요청결과`·`돈기계` 를 가진 사전(내 할 일 항목). 없으면 빈 글. 값은 이스케이프된다."""
    esc = html.escape
    줄 = ""
    실패 = t.get("요청실패")
    if 실패:
        줄 += '<div class="tm rq-bad">요청을 올리지 못함 · %s · %s</div>' % (esc(실패["때"][11:16]), esc(실패["까닭"]))
    요청 = t.get("요청")
    if not 요청_기다림(요청, t.get("요청결과")):
        return 줄 + _마지막_요청_줄(t.get("요청결과"))
    try:
        분 = " · %d분째" % max(0, int(((now or dt.datetime.now()) - dt.datetime.fromisoformat(str(요청.get("때")))).total_seconds() // 60))
    except (ValueError, TypeError):
        분 = ""
    return 줄 + '<div class="tm rq-wait">요청 보냄 · %s · %s 가 받기를 기다림%s%s</div>' % (
        esc(str(요청.get("종류", ""))), esc(t.get("돈기계") or "받을 기기"), 분, " · " + esc(t["배차소식"]) if t.get("배차소식") else "")


def _확인_단추(단추, 물음, 보내기="보내기"):
    """폼의 보내기 자리 — 「단추」를 누르면 그 자리에 물음과 「보내기」·「취소」가 펼쳐진다. 서버가 요구하는 `confirm=1` 은 「보내기」 단추에만 실린다 —
    다른 길(글 칸의 Enter, 스크립트 꺼짐)로 나간 폼은 서버가 받지 않는다. 펼치면 초점이 「보내기」로, 「취소」 뒤에는 「단추」로 간다 — 화면은 「보내기」가 보일 만큼만 민다(가운데로 튀지 않게, 아래 고정 탭에 가리지 않게). 값은 이스케이프된다."""
    esc = html.escape
    return ('<details class="ask" ontoggle="if (this.open) { var s = this.querySelector(\'button[name=confirm]\'); s.focus({preventScroll: true}); s.scrollIntoView({block: \'nearest\'}); }"><summary>%s</summary>'
            '<div class="ask-b"><p class="ask-q">%s</p><button type="submit" name="confirm" value="1">%s</button> '
            '<button type="button" onclick="var d = this.closest(\'details\'); d.open = false; d.querySelector(\'summary\').focus()">취소</button></div></details>'
            % (esc(단추), esc(물음), esc(보내기)))


def _확인_폼(action, 덧=""):
    """`_확인_단추` 를 담는 폼의 머리 — `<form …>` 와 맨 앞의 숨은 기본 단추. 글 칸에서 Enter 를 누르면 브라우저는 폼의 첫 제출 단추(이것)를 누른다.
    `onsubmit` 은 확인 칸이 닫혔거나 제출한 단추가 「보내기」가 아니면 칸을 펼치고(초점은 「보내기」로) 보내지 않는다. 스크립트가 꺼져 있으면 이 단추로 나간 폼에
    `confirm=1` 이 없어 서버가 받지 않는다.
    보낼 때는 `form.sending`(THEME)으로 단추를 막고 「보내는 중」을 보인다. `덧` 은 폼 태그에 더할 속성 글(이스케이프된 것)."""
    return ('<form method="post" action="%s"%s onsubmit="var d = this.querySelector(\'details.ask\');'
            ' if (!d.open || !event.submitter || event.submitter.name !== \'confirm\') { event.preventDefault(); d.open = true; return false; }'
            ' this.classList.add(\'sending\')"><button type="submit" hidden aria-hidden="true" tabindex="-1"></button>' % (html.escape(action, quote=True), 덧))


_안_표지 = re.compile(r"\(([A-Z])\)")


def 안_가르기(x):
    """정할 것 하나의 `(보일 물음, 고를 안 목록)`. 안이 하나뿐이고 그 글이 「(A) … (B) … (C) …」처럼 이어 쓴 것이면, 또는 안 목록이 비고 물음 글이 그렇다면 표지마다 가른다.
    표지 사슬은 (A) 에서 시작해 다음 글자 표지만 이어 잡은 것 가운데 가장 긴 것(같으면 뒤의 것)이다 — 안 글 속에서 앞 안을 가리키는 「(A)」나
    물음 앞쪽의 「(A) 와 (B) 중」 같은 언급은 표지가 아니다. 물음 글에서 갈랐으면 사슬 앞 글이 보일 물음이고, 비면 보일 물음도 비운다.
    화면과 `POST card-request` 검사가 이 한 판정을 쓴다."""
    def 가르기(글):
        표지 = [(m.group(1), m.start()) for m in _안_표지.finditer(글)]
        사슬 = []
        for i, (글자, _) in enumerate(표지):
            if 글자 != "A":
                continue
            잡은, 다음 = [표지[i][1]], "B"
            for 글자2, 자리 in 표지[i + 1:]:
                if 글자2 == 다음:
                    잡은.append(자리)
                    다음 = chr(ord(다음) + 1)
            if len(잡은) >= len(사슬):
                사슬 = 잡은
        if len(사슬) < 2:
            return None
        return 글[:사슬[0]].strip(), [글[a:b].strip() for a, b in zip(사슬, 사슬[1:] + [len(글)])]
    물음, 안 = x.get("정할 것", ""), list(x.get("안") or [])
    if not 안:
        got = 가르기(물음)
        return got if got else (물음, [])
    if len(안) == 1:
        got = 가르기(안[0])
        if got and not got[0]:
            return 물음, got[1]
    return 물음, 안


_권함_표지 = re.compile(r"[(（]\s*(권장|추천|권함)\s*[)）]")


def 권하는_안(안):
    """안 목록 가운데 권하는 안의 차례 — 안 글에 「(권장)」·「(추천)」·「(권함)」 표지가 정확히 하나에만 있을 때 그것, 아니면 None.
    러너가 권하는 안을 따로 적는 칸은 없다 — 안 글에 쓴 표지만 믿고 짐작하지 않는다."""
    걸린 = [n for n, a in enumerate(안) if _권함_표지.search(a)]
    return 걸린[0] if len(걸린) == 1 else None


def _답_칸(i, x):
    """정할 것 하나의 답 칸 — 물음, 한 줄에 하나씩인 안(권하는 안에는 「권함」 표지), 직접 쓰기와 덧붙일 말. 직접 쓰기 칸에 쓰면 「직접 쓰기」가 골라진다."""
    esc = html.escape
    물음, 안 = 안_가르기(x)
    권함 = 권하는_안(안)
    고름 = "".join('<label class="opt"><input type="radio" name="pick%d" value="%s"><span>%s</span>%s</label>'
                 % (i, esc(a, quote=True), esc(a), '<span class="rec">권함</span>' if n == 권함 else "") for n, a in enumerate(안))
    return ('<div class="tq"><input type="hidden" name="q%d" value="%s">%s%s'
            '<label class="opt"><input type="radio" name="pick%d" value="직접 쓰기"%s><span>직접 쓰기</span></label>'
            '<input type="text" name="own%d" aria-label="직접 쓴 답" placeholder="직접 쓴 답" oninput="this.previousElementSibling.firstChild.checked=true">'
            '<input type="text" name="note%d" placeholder="덧붙일 말 (선택)" aria-label="덧붙일 말 (선택)"></div>'
            % (i, esc(x["정할 것"], quote=True), '<p class="tq-q">%s</p>' % esc(물음) if 물음 else "", 고름, i, "" if 안 else " checked", i, i))


def _병합_칸(t):
    """내 할 일 「사람이 병합할 PR」 줄 아래 요약 — 원격바퀴가 미리 읽은 값만 그린다(첫 화면은 `gh` 를 부르지 않는다). 모든 값은 이스케이프된다."""
    esc = html.escape
    요 = t.get("요약")
    줄 = []
    if not 요:
        줄.append("요약을 아직 읽지 못함 — 다음 원격 확인(1분 안)")
    elif 요.get("오류"):
        줄.append("PR 을 읽지 못함 — %s" % 요["오류"])
    else:
        까닭 = 요.get("막은 까닭")
        줄.append("자동 병합 안 됨 — %s" % (" · ".join(까닭) if 까닭 else "까닭 기록 없음"))
        줄.append("바뀐 파일 %d · +%d −%d" % (요.get("파일 수", 0), 요.get("더함", 0), 요.get("뺌", 0)))
        줄.append("기계 검사 통과")
        줄.append("08 품질 확인 %s" % 요.get("08", "기록 없음"))
        줄.append("반려 이력 " + " ".join("%s %s회" % (x["단계"], x["회차"]) for x in 요.get("반려") or []) if 요.get("반려") else "반려 없음")
        줄.append("정할 것 %d건" % 요["사람 결정 수"] if 요.get("사람 결정 수") else "정할 것 없음")
    고리 = []
    if t.get("검토"):
        고리.append('<a href="%s">검토하고 병합</a>' % esc(t["검토"], quote=True))
    if 요 and str(요.get("주소") or "").startswith("https://"):
        고리.append('<a href="%s">GitHub 에서 보기</a>' % esc(요["주소"], quote=True))
    return '<div class="treq" style="flex-basis:100%%">%s%s<div class="tm">%s</div></div>' % (
        "".join('<div class="tm">%s</div>' % esc(x) for x in 줄), _요청_줄(t), " · ".join(고리))


def _선언_칸(t):
    """내 할 일 「완료 선언」 줄 아래 칸 — 진척, 확인 안 된 완료 기준, 시나리오 화면과 같은 값의 폼, 고리."""
    esc = html.escape
    if "요소" not in t:
        return ""
    미확인 = [tuple(x) for x in t.get("확인 안 됨") or []]
    줄 = ["요소 %d/%d 완료 · 완료 기준 %d/%d 확인" % (tuple(t["요소"]) + tuple(t["기준"]))]
    줄 += ["확인 안 된 완료 기준 %s %s" % x for x in 미확인] or ["확인 안 된 완료 기준 없음"]
    고리 = '<a href="%s">완료 보고서</a> · <a href="%s">시나리오 상세</a>' % (esc(t["열어 볼 곳"], quote=True), esc(t["시나리오 화면"], quote=True))
    return '<div class="treq" style="flex-basis:100%%">%s%s<div class="tm">%s</div></div>' % (
        "".join('<div class="tm">%s</div>' % esc(x) for x in 줄), 선언_폼(t["프로젝트"], t["시나리오"], t["제목"], 미확인), 고리)


def _올리기_칸(t):
    """내 할 일 「올리기」 항목 아래 칸 — 크기·돌 기기, 카드 상세와 같은 값의 「대기로 올리기」 폼, 카드 읽기 고리."""
    esc = html.escape
    카드 = t["열쇠"].partition(":")[2]
    메타 = " · ".join(x for x in ("크기 %s" % t["크기"] if t.get("크기") else "", "돌 기기: %s" % t["기기"] if t.get("기기") else "") if x)
    폼 = 승격_폼(t["프로젝트"], {"상태": "아이디어", "시나리오": "", "title": t["제목"], "file": 카드})
    return '<div class="treq" style="flex-basis:100%%">%s%s<a href="%s">카드 읽기</a></div>' % (
        '<div class="tm">%s</div>' % esc(메타) if 메타 else "", 폼, esc(t["열어 볼 곳"], quote=True))


def _멈춤_폼들(t, 다시=False):
    """러너가 멈춘 카드(종류 「멈춤」, 단추 답하기·이어받기·보류로 두기)에 보낼 수 있는 폼 글 목록 — 앞의 것이 가장 권하는 것.
    폼은 모두 그 자리에서 한 번 더 묻는다(`_확인_폼`·`_확인_단추`). `_요청_칸` 과 내 할 일 화면이 같은 폼을 쓴다.
    `다시` 면 받기를 기다리던 요청을 다시 보내는 것이라 단추 글 앞에 「다시 보내기 — 」를 붙인다(보내는 값은 같다)."""
    esc = html.escape
    kind = t.get("단추")
    카드 = t["열쇠"].partition(":")[2]
    action = "/p/%s/card-request" % urllib.parse.quote(t["프로젝트"], safe="")

    def form(종류, 단추, 안, 물음):
        return ('%s<input type="hidden" name="card" value="%s"><input type="hidden" name="kind" value="%s">%s%s</form>'
                % (_확인_폼(action), esc(카드, quote=True), esc(종류, quote=True), 안, _확인_단추(("다시 보내기 — " if 다시 else "") + 단추, 물음)))
    폼 = []
    if kind == "답하기":
        칸 = ['<input type="hidden" name="n" value="%d">' % len(t["정할것"])] + [_답_칸(i, x) for i, x in enumerate(t["정할것"])]
        폼.append(form("답", "답 보내고 이어받기", "".join(칸), "고른 답을 보내고 %s 배차가 이어받게 할까요?" % (t.get("돈기계") or "")))
    elif kind in ("이어받기", "보류로 두기"):
        if kind == "이어받기":
            폼.append(form("이어받기", "이어받기", "", "이 카드를 %s 배차가 이어받게 할까요?" % (t.get("돈기계") or "")))
        폼.append(form("보류로 두기", "보류로 두기", "", "이 카드를 일부러 미룬 보류로 둘까요?"))
    return 폼


def _할일_폼들(프로젝트, 파일, 제목, 오늘):
    """직접 할 일 카드에 보낼 폼 `[끝냄, 미루기, 할 일 취소]` — 앞의 것이 가장 권하는 것. 내 할 일 줄과 할 일 카드 화면이 같은 폼을 쓴다.
    셋 다 입력 칸 하나(결과 한 줄·새 날짜·취소 까닭 한 줄)를 채워야 나가고, 그 자리에서 한 번 더 묻는다(`_확인_폼`·`_확인_단추`)."""
    esc = html.escape
    action = "/p/%s/todo-act" % urllib.parse.quote(프로젝트, safe="")
    내일 = (dt.date.fromisoformat(오늘) + dt.timedelta(days=1)).isoformat()

    def form(조치, 칸, 단추, 물음):
        return ('%s<input type="hidden" name="card" value="%s"><input type="hidden" name="act" value="%s"><div class="tq">%s</div>%s</form>'
                % (_확인_폼(action), esc(파일, quote=True), 조치, 칸, _확인_단추(단추, 물음)))
    return [form("끝냄", '<input type="text" name="text" required aria-label="결과 한 줄" placeholder="결과 한 줄 — 무엇을 했고 어디에 반영했는지">',
                 "끝냄", "「%s」을 끝난 것으로 적을까요? 결과 한 줄이 카드에 남습니다." % 제목),
            form("미루기", '<input type="date" name="date" required min="%s" value="%s" aria-label="새 기한">' % (내일, 내일),
                 "미루기", "「%s」의 기한과 다음 확인을 고른 날로 미룰까요?" % 제목),
            form("취소", '<input type="text" name="text" required aria-label="취소 까닭 한 줄" placeholder="취소 까닭 한 줄">',
                 "할 일 취소", "「%s」을 취소할까요? 까닭 한 줄이 카드에 남습니다." % 제목)]


def render_todo_card(프로젝트, 파일, text, 오늘):
    """할 일 카드 화면 본문 — 머리말은 값이 있는 열쇠만 한 줄로, 본문의 자리 표시 HTML 주석은 지우고 그래서 빈 절에는 「아직 <절 이름> 없음」 한 줄.
    조치할 수 있는 직접 할 일이면 본문 위에 「끝냄」 폼과 접힌 「미루기」·「할 일 취소」(내 할 일 줄과 같은 폼). 머리말이 깨졌으면 글 전체를 본문으로 그린다."""
    esc = html.escape
    fm = remote_front_matter(text)
    본문 = text
    if fm is not None:
        줄들 = text.split("\n")
        본문 = "\n".join(줄들[next(i for i in range(1, len(줄들)) if 줄들[i].strip() == "---") + 1:])
    본문 = re.sub(r"<!--.*?-->", "", 본문, flags=re.S)
    본문 = re.sub(r"^## (.+?)[ \t]*\n\s*(?=^## |\Z)", lambda m: "## %s\n\n아직 %s 없음\n\n" % (m.group(1), m.group(1)), 본문, flags=re.M)
    머리 = '<p class="meta">%s</p>' % esc(" · ".join("%s %s" % kv for kv in fm.items() if kv[1])) if fm else ""
    조치 = ""
    if fm and 할일_조치_가능(fm):
        제목 = next((l[2:].strip() for l in 본문.split("\n") if l.startswith("# ")), 파일)
        폼 = _할일_폼들(프로젝트, 파일, 제목, 오늘)
        조치 = '%s<details class="stay"><summary>다른 선택</summary>%s</details>' % (폼[0], "".join(폼[1:]))
    return 머리 + 조치 + 본문_그리기(본문)


def _요청_칸(t):
    """내 할 일 「멈춤」 줄 아래 요청 칸 — 보낸 요청의 지금(`_요청_줄`)과 단추 종류대로 폼. 단추가 없는 항목은 빈 글.
    폼은 모두 그 자리에서 한 번 더 묻는다(`_확인_단추`). 받기를 기다리는 요청이 있으면 같은 폼을 「다시 보내기」 안에 접어 둔다. 카드 상세도 이 칸을 쓴다."""
    if t.get("종류") == "사람이 병합할 PR":
        return _병합_칸(t)
    if t.get("종류") == "완료 선언":
        return _선언_칸(t)
    if t.get("종류") == "올리기":
        return _올리기_칸(t)
    kind = t.get("단추")
    if t.get("종류") != "멈춤" or not kind:
        return ""
    조각 = [_요청_줄(t)]
    if kind == "돌던 기기를 모름":
        조각.append('<span class="badge b-gray">돌던 기기를 모름</span>')
        return '<div class="treq" style="flex-basis:100%%">%s</div>' % "".join(조각)
    폼 = _멈춤_폼들(t)
    if 요청_기다림(t.get("요청"), t.get("요청결과")):
        조각.append('<details class="again"><summary>다시 보내기</summary>%s</details>' % "".join(폼))
    else:
        조각 += 폼
    return '<div class="treq" style="flex-basis:100%%">%s</div>' % "".join(조각)


# ── 다섯 화면 가운데 「전체 현황」과 「내 할 일」 (2026-12-09 직접 수정, 승인된 목업 · 기록 54 결정 6) ──
# 화면 하나에 질문 하나: 전체 현황은 「지금 전체가 잘 굴러가고 있는가」, 내 할 일은 「지금 내가 정해야 하는 것은 무엇인가」.
# 둘 다 요청마다 카드·사람 차례를 새로 읽는다(`project_row`·`all_turns`) — 사람이 결정하는 자료는 미리 계산한 값(`뒤값`)을 쓰지 않는다.
_자동_이어받기 = "자동 이어받기"     # 배차가 일시적 실패 카드를 스스로 이어받을 때 카드 `요청결과` 에 쓰는 종류(bin/dispatch.py `auto_resume`) — 보드는 배차를 가져오지 않아 글자를 다시 적는다


_시스템_기한 = dt.timedelta(minutes=30)     # 시스템 몫 후보가 이보다 오래 처리되지 않으면 사람 몫으로 올린다


def _받는_배차_막힘(돈기계, now=None):
    """받을 기기의 배차가 꺼짐·멈춤·소식 없음인 것을 알면 그 한 마디, 아니면 빈 글 — `받는_배차_판단` 의 막힘."""
    return 받는_배차_판단(돈기계, now)[0]


_처음_본 = {}                # {열쇠 글: 처음 본 때 ISO} — 시각 없이 날짜만 아는 시스템 몫 항목의 기한 시작. 디스크에도 둔다
_처음_본_읽음 = False
_처음_본_잠금 = threading.Lock()


def _날짜만(t):
    """항목의 생긴 때가 시각 없는 날짜(YYYY-MM-DD)뿐이면 그 날짜, 아니면 None — 다른 기기에서 돈 카드는 머리말 `갱신` 날짜만 있다."""
    글 = str(t.get("생긴 때") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", 글):
        return None
    try:
        return dt.date.fromisoformat(글)
    except ValueError:
        return None


def _처음_본_열쇠(t):
    """프로젝트·카드·멈춘 상태(종류·단추·생긴 때)로 가른 열쇠 — 상태가 바뀌면 다른 항목이다."""
    return "\x1f".join(str(t.get(k) or "") for k in ("프로젝트", "열쇠", "단추", "생긴 때"))


def _처음_본_파일():
    return os.path.join(CACHE_DIR, "first-seen.json")


def _처음_본_불러오기():
    global _처음_본_읽음
    if _처음_본_읽음:
        return
    _처음_본_읽음 = True
    try:
        with open(_처음_본_파일(), encoding="utf-8") as f:
            값 = json.load(f)
        if isinstance(값, dict):
            _처음_본.update({k: v for k, v in 값.items() if isinstance(k, str) and isinstance(v, str)})
    except (OSError, ValueError):
        pass


def _처음_본_저장():
    """원자적 쓰기 — 다른 이름에 쓰고 바꿔 단다. 못 쓰면 메모리 값만 남는다(다시 띄우면 기한이 처음부터 다시 시작한다)."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        임시 = _처음_본_파일() + ".쓰는중"
        with open(임시, "w", encoding="utf-8") as f:
            json.dump(_처음_본, f, ensure_ascii=False)
        os.replace(임시, _처음_본_파일())
    except OSError:
        pass


def 처음_본_때(t, now):
    """보드가 그 항목을 처음 본 때 — 처음이면 지금으로 적어 둔다(메모리와 `board-cache/first-seen.json`).
    파일에 쓰는 것은 보드 서버의 요청 길(`_요청_중`)뿐이다 — 정적 board.html 생성처럼 따로 띄운 프로세스는 읽기만 하고 덮어쓰지 않는다."""
    열쇠 = _처음_본_열쇠(t)
    with _처음_본_잠금:
        _처음_본_불러오기()
        if 열쇠 not in _처음_본:
            _처음_본[열쇠] = now.isoformat(timespec="seconds")
            if _요청_중():
                _처음_본_저장()
        try:
            return dt.datetime.fromisoformat(_처음_본[열쇠])
        except ValueError:
            return now


def 처음_본_정리(turns):
    """지금 차례 목록에 없는 항목(풀린 것)의 처음 본 때를 지운다 — 전체 목록을 본 요청에서만 부른다."""
    남길 = {_처음_본_열쇠(t) for t in turns}
    못읽음 = {t["프로젝트"] for t in turns if t.get("종류") == "못 읽음"}     # 못 읽은 프로젝트의 항목은 풀린 것이 아니다 — 남긴다
    with _처음_본_잠금:
        _처음_본_불러오기()
        지울 = [k for k in _처음_본 if k not in 남길 and k.split("\x1f", 1)[0] not in 못읽음]
        for k in 지울:
            del _처음_본[k]
        if 지울 and _요청_중():
            _처음_본_저장()


def _시스템_넘김(t, now=None):
    """시스템이 스스로 처리할 수 있는 항목(보낸 요청이 받기를 기다림·일시적 실패로 배차가 저절로 이어받을 멈춤)을 사람에게 올릴 까닭.
    그런 항목이 아니면 None, 아직 시스템 몫이면 빈 글. 올리는 까닭(위에서 먼저 맞는 것):
    - 요청을 원격에 올리지 못함(`요청실패`) — 사람이 다시 보내야 한다
    - 일시적 실패인데 `요청결과` 가 있음 — 자동이든 사람이든 한 번 이어받은 실행이다. 배차는 실행마다 한 번만 저절로 잇고
      (`bin/dispatch.py` 의 `has_auto_mark` — 실행 폴더의 표지 파일) 보드는 그 표지를 요청 길에서 읽을 수 없어 이것으로 가른다
    - 받을 기기가 이 기기이고 배차가 꺼짐·멈춤·소식 없음 — 기다려도 처리되지 않는다
    - 생긴 때(요청이면 요청한 때)부터 30분(`_시스템_기한`)이 지남, 또는 그 때를 읽지 못함.
      생긴 때가 시각 없는 날짜뿐이면 자정부터 재지 않는다 — 그날이 끝난 때부터도 30분이 지났으면 확실히 넘었고,
      아니면 보드가 그 항목을 처음 본 때(`처음_본_때`)부터 잰다"""
    종류 = t.get("종류")
    기다림 = 종류 in ("멈춤", "사람이 병합할 PR") and 요청_기다림(t.get("요청"), t.get("요청결과"))
    이어 = 종류 == "멈춤" and t.get("단추") == "이어받기" and not 기다림
    if not (기다림 or 이어):
        return None
    now = now or dt.datetime.now()
    if t.get("요청실패"):
        return "요청을 원격에 올리지 못했습니다 — 다시 보내야 합니다"
    if 이어 and t.get("요청결과"):
        return "한 번 이어받은 뒤 또 %s로 멈췄습니다 — 배차가 다시 저절로 잇지 않습니다" % (t.get("멈춘종류") or "일시적 실패")
    막힘 = _받는_배차_막힘(t.get("돈기계", ""), now)
    if 막힘:
        return 막힘 + " — 기다려도 처리되지 않습니다"
    날 = None if 기다림 else _날짜만(t)
    if 날 is not None:
        if now - dt.datetime.combine(날 + dt.timedelta(days=1), dt.time()) > _시스템_기한:
            return "시스템이 30분 넘게 처리하지 못했습니다"
        시작 = 처음_본_때(t, now)
    else:
        때 = (t.get("요청") or {}).get("때") if 기다림 else t.get("생긴 때")
        try:
            시작 = dt.datetime.fromisoformat(str(때))
            지남 = now - 시작
        except (ValueError, TypeError):
            return "언제부터 기다렸는지 알 수 없어 올립니다"
    return "시스템이 30분 넘게 처리하지 못했습니다" if now - 시작 > _시스템_기한 else ""


def 차례_몫(t, now=None):
    """내 할 일 항목 하나가 누구 몫인가 — 「결정」(사람이 정한다: 멈춤·답·병합·완료 선언)·「직접」(할 일 카드 가운데 내가 직접 할 일)·
    「밖」(답 확인일이 됐거나 기한이 지난 고객 답 할 일 카드 — 지금 다시 물어볼 것)·「시스템」(시스템이 스스로 처리하거나 처리해야 한다)·「후보」(대기로 올릴 후보, 급하지 않다).
    사람 몫은 방향·범위·돈·외부 약속·되돌릴 수 없는 일의 결정이다(기록 54 결정 6). 시스템 몫은 지금 자료로 알 수 있는 것뿐이다:
    - 못 읽은 프로젝트, 멈춘 카드 경보(러너가 살아 있지 않음·조용함·소식 끊김) — 고장이지 사람이 정할 것이 아니다
    - 보낸 요청을 받는 기기가 아직 처리하지 않은 것, 일시적 실패로 배차가 한 번 저절로 이어받을 멈춤 — `_시스템_넘김` 이 빈 글일 때만.
      기한(30분)이 지나거나 받을 이 기기의 배차가 꺼져 있거나 이미 한 번 이어받은 실행이면 사람 몫 결정이다
    돌던 기기를 모르는 멈춤은 요청을 보낼 곳이 없으니 사람이 카드를 봐야 한다 — 결정이다."""
    종류 = t.get("종류")
    if 종류 == "올리기":
        return "후보"
    if 종류 in ("못 읽음", "경보"):
        return "시스템"
    if _시스템_넘김(t, now) == "":
        return "시스템"
    if 종류 == "고객 답":
        return "밖"
    if 종류 == "직접" or "/todo/" in str(t.get("열어 볼 곳") or ""):
        return "직접"
    return "결정"


def 결정_수(turns, now=None):
    """사람이 정할 것의 수 — 사이드바 배지와 전체 현황이 같은 가르기(`차례_몫` 의 「결정」)로 센다. 할 일 카드는 세지 않는다."""
    now = now or dt.datetime.now()
    return sum(1 for t in turns if 차례_몫(t, now) == "결정")


def _기다린(t, now):
    """항목이 생긴 때부터 지금까지(timedelta) — 생긴 때를 읽지 못하거나 시간대가 붙어 뺄 수 없으면 None.
    시각 없는 날짜뿐이면 확실히 지난 만큼(그날이 끝난 때부터, 오늘이면 0)만 센다 — 자정부터 잰 값을 쓰지 않는다."""
    날 = _날짜만(t)
    if 날 is not None:
        return max(now - dt.datetime.combine(날 + dt.timedelta(days=1), dt.time()), dt.timedelta(0))
    try:
        때 = dt.datetime.fromisoformat(str(t.get("생긴 때") or ""))
    except ValueError:
        return None
    if 때.tzinfo is not None:
        return None
    return max(now - 때, dt.timedelta(0))


def _기다림_표(t, d, now):
    """결정 줄 머리의 기다린 동안 — 날짜만 알면 「오늘 멈춤」(멈춤이 아니면 「오늘부터 기다림」)·「n일째 기다림」, 시각까지 알면 「n시간째 기다림」."""
    날 = _날짜만(t)
    if 날 is not None:
        일 = (now.date() - 날).days
        return ("오늘 멈춤" if t.get("종류") == "멈춤" else "오늘부터 기다림") if 일 <= 0 else "%d일째 기다림" % 일
    return "%s째 기다림" % _동안_글(d) if d is not None else "생긴 때 모름"


def _가장_오래(줄들, now):
    """줄들 가운데 가장 오래 기다린 것의 「n일째」 같은 한 마디 — 날짜만 아는 항목은 날 수로. 1분이 안 되거나 모르면 빈 글."""
    표 = []
    for t, d, _ in 줄들:
        날 = _날짜만(t)
        if 날 is not None and (now.date() - 날).days > 0:
            표.append((dt.timedelta(days=(now.date() - 날).days), "%d일째" % (now.date() - 날).days))
        elif 날 is None and d is not None and d >= dt.timedelta(minutes=1):
            표.append((d, "%s째" % _동안_글(d)))
    return max(표)[1] if 표 else ""


def _동안_글(d):
    """기다린 동안 한 마디 — 「방금」·「n분」·「n시간」·「n일」."""
    분 = int(d.total_seconds() // 60)
    return "방금" if 분 < 1 else "%d분" % 분 if 분 < 60 else "%d시간" % (분 // 60) if 분 < 1440 else "%d일" % (분 // 1440)


def _뒤_카드_수(rows, 프로젝트들):
    """`{(프로젝트, 카드 파일): 그 카드가 끝나야 시작할 수 있는 뒤 카드 수}` — 선행 화살표(`precedence`)를 끝까지 따라가 완료 아닌 카드만 센다.
    `프로젝트들` 에 든 프로젝트만 센다(내 할 일 항목이 있는 프로젝트). 선행을 못 읽은 프로젝트는 빈 값이다."""
    out = {}
    for r in rows:
        if r.get("name") not in 프로젝트들 or not r.get("카드") or not r.get("시나리오들"):
            continue
        try:
            그림 = precedence("", r["카드"], r["시나리오들"])
        except Exception:                                # noqa: BLE001 — 차례 하나 못 세도 화면은 뜬다
            continue
        다음 = {}
        for s in 그림:
            for a in s["화살표"]:
                다음.setdefault(a["앞"], set()).add(a["뒤"])
        상태 = {c["file"]: c["상태"] for c in r["카드"]}
        for f in 다음:
            본, 할 = set(), list(다음[f])
            while 할:
                x = 할.pop()
                if x == f or x in 본:
                    continue
                본.add(x)
                할 += 다음.get(x, ())
            n = sum(1 for x in 본 if 상태.get(x) != "완료")
            if n:
                out[(r["name"], f)] = n
    return out


def 결정_차례(turns, rows, now, 몫="결정"):
    """사람이 정할 것(`몫` 이 다른 값이면 그 묶음)을 급한 차례로 — `[(항목, 기다린 동안 또는 None, 막는 뒤 카드 수)]`.
    차례 규칙: 막고 있는 뒤 카드가 많은 것이 먼저, 같으면 오래 기다린 것이 먼저, 생긴 때를 모르는 것은 그 무리의 맨 뒤."""
    결정 = [t for t in turns if 차례_몫(t, now) == 몫]
    막음 = _뒤_카드_수(rows, {t["프로젝트"] for t in 결정})
    out = [(t, _기다린(t, now), 막음.get((t["프로젝트"], t["열쇠"].partition(":")[2]), 0)) for t in 결정]
    return sorted(out, key=lambda x: (-x[2], x[1] is None, -(x[1] or dt.timedelta(0)).total_seconds()))


def 시스템_알림(items, rows, now=None, 프로젝트=""):
    """「시스템이 스스로 처리하고 있는 것」 가운데 카드 항목이 아닌 것 — `[{글, 덧, 고리}]`. 메모리와 작은 파일만 읽는다(git 을 부르지 않는다).
    - 배차가 꺼지거나 멈추거나 소식이 없는 기기(`dispatch_lines`) 가운데 그 기기에 묶인 대기 카드가 있는 것 — 그 카드들이 출발하지 못한다
    - 이 기기에서 도는 카드가 있는데 프로세스 목록을 아직 못 읽음 — 러너가 살아 있는지 모른다(요청 길은 `ps` 를 띄우지 않는다)
    - 이 기기의 작업 사본이 원격과 어긋난 프로젝트 수(올리지 않은 커밋·고친 파일·뒤처짐) — 자세한 것은 전체 현황의 「올리지 않은 작업」
    `프로젝트` 가 있으면 그 프로젝트(와 그 프로젝트 대기 카드가 묶인 기기) 것만."""
    out = []
    이름 = 이_기기_이름(items)
    줄들 = dispatch_lines(items, rows, now)
    대기 = {}
    for item, r in zip(items, rows):
        if 프로젝트 and item["name"] != 프로젝트:
            continue
        for c in r.get("카드") or []:
            if c.get("상태") == "대기":
                기기 = _기기_이름(c.get("기기")) or _기기_이름(item.get("기기"))
                대기[기기] = 대기.get(기기, 0) + 1
    for n, (글, _) in enumerate(줄들):
        기기, 뜻 = (이름, 글) if n == 0 else 글.split(" · ", 1) if " · " in 글 else ("", 글)
        if not ("꺼짐" in 뜻 or "멈춤" in 뜻 or 뜻.startswith("소식 없음") or "못 읽음" in 뜻):
            continue
        수 = 대기.get(_기기_이름(기기), 0)
        if not 수:
            continue                                     # 그 기기에 묶인 대기 카드가 없으면 배차가 꺼져 있어도 막히는 일이 없다
        out.append({"글": "%s — %s" % (_기기_글(기기 or "이 기기"), 뜻), "덧": "이 기기에 묶인 대기 카드 %d장이 출발하지 못합니다" % 수,
                    "고리": "/cards?보기=" + urllib.parse.quote("대기")})
    도는 = sum(1 for item, r in zip(items, rows) if not 프로젝트 or item["name"] == 프로젝트
             for c in r.get("카드") or [] if c.get("상태") == "진행" and _기기_이름(item.get("기기"))
             and _기기_이름(c.get("도는 기계")) == _기기_이름(item.get("기기")))
    if 도는 and 프로세스_기억_읽기(now)[1] is None:          # 요청 길은 `ps` 를 띄우지 않는다 — 원격바퀴가 아직 못 읽었으면 모른다고 적는다
        out.append({"글": "이 기기 프로세스 목록을 아직 읽지 못함", "덧": "이 기기에서 도는 카드 %d장의 러너가 살아 있는지 아직 모릅니다 — 원격 읽기 바퀴가 1분 안에 다시 읽습니다" % 도는,
                    "고리": "/cards?보기=" + urllib.parse.quote("진행")})
    어긋남 = sorted({이름 for 모음 in _기기별_상태(items).values() for 이름, 상태 in 모음
                    if _올리지_않은_작업(상태.get("작업") or {}) and (not 프로젝트 or 이름 == 프로젝트)})
    if 어긋남:
        out.append({"글": "작업 사본이 원격과 어긋난 프로젝트 %d곳 — %s" % (len(어긋남), ", ".join(어긋남)),
                    "덧": "올리지 않은 커밋·고친 파일·뒤처짐은 %s 의 「올리지 않은 작업」에 있습니다" % 화면이름["home"], "고리": "/#h-unp"})
    return out


def _결정_글(t):
    """결정 항목의 한 줄 — 무엇을 정하는지."""
    제목 = t["제목"]
    종류, 단추 = t.get("종류"), t.get("단추")
    if 종류 == "멈춤" and 단추 == "답하기":
        return "「%s」 — 답할 물음 %d개" % (제목, len(t.get("정할것") or []))
    if 종류 == "멈춤":
        return "「%s」이 멈췄습니다 — 어떻게 이을지 정합니다" % 제목
    if 종류 == "사람이 병합할 PR":
        return "「%s」 — PR 을 병합할지 정합니다" % 제목
    if 종류 == "완료 선언":
        return "「%s」 — 완료를 선언할지 정합니다" % 제목
    return "「%s」 — %s" % (제목, t.get("기다리는 것") or "")


_결정_표지 = {"멈춤": "멈춘 카드", "사람이 병합할 PR": "병합", "완료 선언": "완료 선언"}


def _결정_줄(t, 동안, 막음, now=None):
    """사람이 정할 것 한 줄 — 머리(프로젝트·종류·기다린 동안·막는 뒤 카드), 무엇을 정하는지, 가장 권하는 조치 하나, 펼치면 다른 선택과 자세한 맥락.
    폼은 기존 그대로다(`_멈춤_폼들`·`선언_폼` — 확인 칸 안의 「보내기」로만 나간다). 「보류로 두기」는 어느 줄에서도 맨 앞 조치가 아니다 —
    단추가 그것 하나뿐인 멈춤은 맨 앞이 「카드 보기 — 까닭 확인」이고 보류로 두기는 「다른 선택」에 접힌다.
    시스템 몫에서 올라온 항목(`_시스템_넘김`)은 그 까닭 한 줄을 보이고, 받기를 기다리던 요청이면 맨 앞 조치가 같은 폼의 「다시 보내기」다."""
    esc = html.escape
    종류 = t.get("종류")
    단추 = t.get("단추")
    표지 = "답하기" if 단추 == "답하기" else _결정_표지.get(종류, 종류)
    머리 = ['<span class="pj">%s</span>' % esc(t["프로젝트"]), '<span class="kind k-%s">%s</span>' % (_종류_색.get(종류, "gray"), esc(표지))]
    머리.append("<span>%s</span>" % _기다림_표(t, 동안, now or dt.datetime.now()))
    if 막음:
        머리.append('<span class="blk">뒤 카드 %d장을 막음</span>' % 막음)
    if t.get("알림") is False:
        머리.append("<span>알림 못 띄움</span>")
    조각 = ['<div class="dmeta">%s</div><p class="dq">%s</p>' % ("".join(머리), esc(_결정_글(t)))]
    넘김 = _시스템_넘김(t, now)
    if 넘김:
        조각.append('<p class="dwhy blk">%s</p>' % esc(넘김))
    맥락 = ["<p>%s</p>" % esc(x) for x in (t.get("기다리는 것"), "시나리오 %s" % t["시나리오"] if t.get("시나리오") else "",
                                           "생긴 때 %s" % t["생긴 때"] if t.get("생긴 때") else "") if x]
    맥락.append('<p><a href="%s">%s</a></p>' % (esc(t["열어 볼 곳"], quote=True), "완료 보고서 보기" if 종류 == "완료 선언" else "카드 보기"))
    다른 = []
    if 종류 == "멈춤" and 단추 in ("답하기", "이어받기", "보류로 두기"):
        if 단추 != "답하기":
            조각.append('<p class="dwhy">멈춘 까닭: %s</p>' % esc(t.get("기다리는 것") or "까닭 없음"))
        조각.append(_요청_줄(t))
        폼 = _멈춤_폼들(t, 다시=요청_기다림(t.get("요청"), t.get("요청결과")))
        if 단추 == "보류로 두기":                         # 보류로 두기는 맨 앞 조치가 되지 않는다 — 먼저 까닭을 본다
            조각.append('<a class="pri" href="%s">카드 보기 — 까닭 확인</a>' % esc(t["열어 볼 곳"], quote=True))
            다른 = 폼
        else:
            조각.append(폼[0])
            다른 = 폼[1:]
    elif 종류 == "멈춤" and 단추 == "돌던 기기를 모름":
        조각.append('<p class="dwhy">돌던 기기를 모름 — 요청을 보낼 곳이 없습니다 · %s</p>' % esc(t.get("기다리는 것") or "까닭 없음"))
        조각.append('<a class="pri" href="%s">카드 보기</a>' % esc(t["열어 볼 곳"], quote=True))
    elif 종류 == "사람이 병합할 PR" and t.get("검토"):
        if 넘김:
            조각.append(_요청_줄(t))
        조각.append('<a class="pri" href="%s">검토하고 병합</a>' % esc(t["검토"], quote=True))
        맥락.append(_병합_칸(t))
    elif 종류 == "완료 선언" and "요소" in t:
        조각.append(선언_폼(t["프로젝트"], t["시나리오"], t["제목"], [tuple(x) for x in t.get("확인 안 됨") or []]))
        맥락 += ["<p>%s</p>" % esc(x) for x in ["요소 %d/%d 완료 · 완료 기준 %d/%d 확인" % (tuple(t["요소"]) + tuple(t["기준"]))]
                 + (["확인 안 된 완료 기준 %s %s" % tuple(x) for x in t.get("확인 안 됨") or []] or ["확인 안 된 완료 기준 없음"])]
        맥락.append('<p><a href="%s">시나리오 상세</a></p>' % esc(t["시나리오 화면"], quote=True))
    elif 종류 == "직접" and t.get("조치"):
        폼 = _할일_폼들(t["프로젝트"], t["열쇠"].partition(":")[2], t["제목"], (now or dt.datetime.now()).date().isoformat())
        조각.append(폼[0])
        다른 = 폼[1:]
        if t.get("할 일"):
            맥락.insert(0, 본문_그리기(t["할 일"]))
    else:
        조각.append('<a class="pri" href="%s">%s</a>' % (esc(t["열어 볼 곳"], quote=True), "완료 보고서 보기" if 종류 == "완료 선언" else "열어 보기"))
    if 다른:
        조각.append('<details class="stay"><summary>다른 선택</summary>%s</details>' % "".join(다른))
    조각.append('<details class="stay ctx"><summary>자세히</summary>%s</details>' % "".join(맥락))
    return '<li class="dl">%s</li>' % "".join(조각)


def _시스템_줄(t):
    """시스템 몫 항목 한 줄 — 무엇이 일어나고 있는지 한 줄과 사실 한 줄. 사람이 직접 하고 싶으면 펼쳐서 기존 폼을 쓴다."""
    esc = html.escape
    종류 = t.get("종류")
    곳 = '<a href="%s">%s</a>' % (esc(t["열어 볼 곳"], quote=True), "보드 보기" if 종류 == "못 읽음" else "카드 보기")
    머리 = '<span class="tag">%s%s</span><b>%s</b>' % (esc(t["프로젝트"]), " · 알림 못 띄움" if t.get("알림") is False else "", esc(t["제목"]))
    if 종류 == "못 읽음":
        return '<li class="sl">%s<span>%s</span>%s</li>' % (머리, esc(t.get("기다리는 것") or ""), 곳)
    if 종류 == "경보":
        return '<li class="sl">%s<span>멈춘 카드 경보 — %s</span>%s</li>' % (머리, esc(t.get("기다리는 것") or ""), 곳)
    기한 = "30분 안에 처리되지 않으면 정할 것으로 올립니다"
    if 요청_기다림(t.get("요청"), t.get("요청결과")):
        return '<li class="sl">%s<span>보낸 요청을 받을 기기가 아직 처리하지 않았습니다 — %s</span>%s%s</li>' % (머리, 기한, _요청_칸(t), 곳)
    배차 = 받는_배차_글(t.get("돈기계", ""))         # 받을 이 기기의 배차가 꺼져 있으면 이 줄에 오지 않는다(`_시스템_넘김`) — 「저절로 이어받는다」와 「처리되지 않는다」가 함께 찍히지 않는다
    return ('<li class="sl">%s<span>%s로 멈춤 — 배차가 한 번 저절로 이어받습니다 · %s</span>%s<details class="stay"><summary>직접 하기</summary>%s</details>%s</li>'
            % (머리, esc(t.get("멈춘종류") or "일시적 실패"), 기한, '<span class="tm">%s</span>' % esc(배차) if 배차 else "", _요청_칸(t), 곳))


def _줄_목록(줄들, now, 빈글):
    """`결정_차례` 줄들을 다섯까지 보이고 나머지는 접는다."""
    if not 줄들:
        return '<p class="none">%s</p>' % 빈글
    보임 = "".join(_결정_줄(*x, now=now) for x in 줄들[:NOW_MAX])
    나머지 = ('<details class="stay fold"><summary>나머지 %d건 열어 보기</summary><ol class="dlist">%s</ol></details>'
            % (len(줄들) - NOW_MAX, "".join(_결정_줄(*x, now=now) for x in 줄들[NOW_MAX:]))) if len(줄들) > NOW_MAX else ""
    return '<ol class="dlist">%s</ol>%s' % (보임, 나머지)


def render_todo(rows, turns, 오류, 처리=(), now=None, 프로젝트="", tab="", 알림=()):
    """「내 할 일」 화면 — 질문은 「지금 내가 정해야 하는 것은 무엇인가」. 맨 위 답 한 문장(정할 것만 센다), 그 아래 작은 줄(직접 할 일·확인할 때가 된 밖의 답·시스템이 처리 중),
    ① 정할 것(멈춤·답·병합·완료 선언 — 급한 차례로 다섯, 나머지는 접음) ② 내가 직접 할 일(할 일 카드 가운데 직접, 다섯까지)
    ③ 확인할 때가 된 밖의 답(답 확인일이 됐거나 기한이 지난 고객 답 — 다섯까지, 나머지는 접음) ④ 「시스템이 스스로 처리하고 있는 것」 ⑤ 접힌 「대기로 올릴 후보」·「최근 처리한 것」 순.
    `turns` 는 `my_turns` 결과(요청마다 새로 읽은 것). `프로젝트` 가 있으면 그 프로젝트 몫만, `tab` 이 done 이면 최근 처리한 것을 펼친다(옛 주소 `/?tab=done`).
    `알림` 은 `시스템_알림` 결과."""
    esc = html.escape
    now = now or dt.datetime.now()
    if 프로젝트:
        turns = [t for t in turns if t["프로젝트"] == 프로젝트]
        처리 = [x for x in 처리 if x["프로젝트"] == 프로젝트]
    결정 = 결정_차례(turns, rows, now)
    직접 = 결정_차례(turns, rows, now, "직접")
    밖 = 결정_차례(turns, rows, now, "밖")
    시스템 = [t for t in turns if 차례_몫(t, now) == "시스템"]
    후보 = [t for t in turns if 차례_몫(t, now) == "후보"]
    if 결정:
        가장 = _가장_오래(결정, now)
        답 = "정할 것 %d건" % len(결정) + (" — 가장 오래 기다린 것은 %s" % 가장 if 가장 else "")
    else:
        답 = "지금 정할 것이 없습니다"
    sub = [esc("직접 할 일 %d건" % len(직접)), esc("확인할 때가 된 밖의 답 %d건" % len(밖)), esc("시스템이 처리 중 %d건" % (len(시스템) + len(알림))),
           esc("대기로 올릴 후보 %d건" % len(후보))]
    미룸 = sum(1 for r, _ in _칸_고름(rows)["보류"] if not 프로젝트 or r["name"] == 프로젝트)
    if 미룸:                                             # 일부러 미룬 보류는 정할 것이 아니다 — 보류 보기에서 본다
        sub.append('<a href="/cards?보기=%s">미룸 %d장은 따로 보기</a>' % (urllib.parse.quote("보류"), 미룸))
    if 프로젝트:
        sub.insert(0, '%s 몫만 보는 중 · <a href="/todo">모든 프로젝트</a>' % esc(프로젝트))
    sub = " · ".join(sub)
    정할 = ('<section class="panel" aria-labelledby="h-dec"><div class="ph"><h2 id="h-dec">정할 것</h2>'
          '<span class="hint">막고 있는 뒤 카드가 많은 것, 오래 기다린 것이 위</span></div>%s</section>'
          % _줄_목록(결정, now, "지금 정할 것이 없습니다 — 새로 생기면 여기에 오릅니다"))
    직접칸 = ('<section class="panel" aria-labelledby="h-own"><div class="ph"><h2 id="h-own">내가 직접 할 일</h2>'
            '<span class="hint">할 일 카드 — 오래 기다린 것이 위</span></div>%s</section>' % _줄_목록(직접, now, "직접 할 일 없음")) if 직접 else ""
    밖칸 = ('<section class="panel" aria-labelledby="h-ext"><div class="ph"><h2 id="h-ext">확인할 때가 된 밖의 답 %d건</h2>'
           '<span class="hint">답 확인일이 됐거나 기한이 지난 고객 답 — 지금 다시 물어볼 것</span></div>%s</section>' % (len(밖), _줄_목록(밖, now, ""))) if 밖 else ""
    sys_줄 = [_시스템_줄(t) for t in 시스템] + [
        '<li class="sl"><b>%s</b><span>%s</span><a href="%s">보기</a></li>' % (esc(x["글"]), esc(x["덧"]), esc(x["고리"], quote=True)) for x in 알림]
    시스템칸 = ('<section class="panel" aria-labelledby="h-sys"><div class="ph"><h2 id="h-sys">시스템이 스스로 처리하고 있는 것</h2>'
             '<span class="hint">사람이 정할 일이 아닙니다 — 알고 계시라고 보여 드립니다</span></div>%s</section>'
             % ('<ul class="slist">%s</ul>' % "".join(sys_줄) if sys_줄 else '<p class="none">지금 없음</p>'))
    후보칸 = ""
    if 후보:
        묶음 = {}
        for t in 후보:
            묶음.setdefault(t["프로젝트"], []).append(t)
        후보칸 = ('<details class="stay fold" id="cand"><summary>대기로 올릴 후보 %d건 — 급하지 않습니다. 시간이 날 때 펼쳐 한 장씩 고르십시오</summary>%s</details>'
                % (len(후보), "".join('<div class="ph"><h2>%s</h2><span class="hint">%d장</span></div><ul class="slist">%s</ul>'
                                      % (esc(p), len(ts), "".join('<li class="sl"><b>%s</b>%s</li>' % (esc(t["제목"]), _올리기_칸(t)) for t in ts))
                                      for p, ts in 묶음.items())))
    처리칸 = ('<details class="stay fold" id="done"%s><summary>최근 처리한 것 %d건</summary>%s</details>'
            % (" open" if tab == "done" else "", len(처리),
               "".join('<div class="done-l">%s <span class="tm">%s</span></div>' % (esc(x["글"]), esc(" · ".join(y for y in (x["때"], x["프로젝트"]) if y)))
                       for x in 처리) or '<p class="none">처리함 없음</p>'))
    err = '<p class="why">%s</p>' % esc(오류) if 오류 else ""
    return HOME_TEMPLATE % {"refresh": 새로고침(10), "title": esc(화면이름["todo"]), "question": "이 화면의 질문 — 지금 내가 정해야 하는 것은 무엇인가",
                            "err": err, "answer": esc(답), "sub": sub, "body": 정할 + 직접칸 + 밖칸 + 시스템칸 + 후보칸 + 처리칸}


def _보류_가르기(r):
    """프로젝트 줄의 보류 카드 수를 `(러너가 멈춘 것, 일부러 미룬 것)` 으로 — 가르는 규칙은 `러너가_멈춤` 하나다. 카드 목록이 없는 줄은 모두 미룬 것으로 센다."""
    보류 = (r.get("상태수") or {}).get("보류", 0)
    멈춘 = sum(1 for c in r.get("카드") or [] if c.get("상태") == "보류" and 러너가_멈춤(c))
    return 멈춘, 보류 - 멈춘


def 프로젝트_판정(r, 결정들):
    """전체 현황의 프로젝트 상태 — `(판정, 까닭 한 줄)`. 판정은 「멈춤」·「주의」·「순조」·「쉼」 가운데 하나이고 위에서 먼저 맞는 것이다.
    1. 멈춤 — 프로젝트를 읽지 못함. 또는 러너가 멈춘 카드(사람 손이 필요한 멈춤)가 있는데 나아갈 대기·진행·검토가 하나도 없음
    2. 주의 — 러너가 멈춘 카드·멈춘 카드 경보·예상을 넘긴 카드(`_칸_고름` 의 멈춤 갈래)가 하나라도 있음, 하루 넘게 기다린 결정이 있음, 원격 읽기 경고가 있음
    3. 순조 — 진행·검토·대기 카드가 있음
    4. 쉼 — 그 밖(일부러 미룬 보류만 남음, 아이디어만 있음, 열린 카드 없음). 순조와 같은 급이고 목록 아래쪽이다
    `결정들` 은 그 프로젝트의 `결정_차례` 줄."""
    if r.get("까닭"):
        return "멈춤", "읽지 못함 — %s" % r["까닭"]
    수 = r.get("상태수") or {}
    움직임 = 수.get("대기", 0) + 수.get("진행", 0) + 수.get("검토", 0)
    멈춘, 미룸 = _보류_가르기(r)
    if 멈춘 and not 움직임:
        return "멈춤", "멈춘 카드 %d장 — 나아갈 대기·진행 카드가 없습니다%s" % (멈춘, " · 미룬 보류 %d장" % 미룸 if 미룸 else "")
    고름 = _칸_고름([r])
    주의 = []
    멈춤갈래 = sum(1 for _, _, 갈래 in 고름["멈춤"] if 갈래 != "예상 넘김")
    넘김 = len(고름["멈춤"]) - 멈춤갈래
    if 멈춤갈래:
        주의.append("멈춘 카드 %d장" % 멈춤갈래)
    if 넘김:
        주의.append("예상을 넘긴 카드 %d장" % 넘김)
    오래 = sum(1 for _, d, _ in 결정들 if d is not None and d > dt.timedelta(hours=24))
    if 오래:
        주의.append("하루 넘게 기다린 결정 %d건" % 오래)
    if any(_원격_경고줄(x) for x in r.get("원격") or []):
        주의.append("원격 읽기 경고")
    if 주의:
        return "주의", " · ".join(주의)
    if 수.get("진행", 0) or 수.get("검토", 0):
        return "순조", " · ".join(x for x in ("진행 %d장" % 수["진행"] if 수.get("진행") else "", "검토 %d장" % 수["검토"] if 수.get("검토") else "") if x)
    if 수.get("대기"):
        return "순조", "대기 %d장 — 배차가 집기를 기다림" % 수["대기"]
    if 미룸:
        return "쉼", "쉬는 중 — 미룬 보류 %d장" % 미룸
    if 수.get("아이디어"):
        return "쉼", "아이디어 %d장 — 올린 카드 없음" % 수["아이디어"]
    return "쉼", "쉬는 중 — 열린 카드 없음"


_판정_차례 = {"멈춤": 0, "주의": 1, "순조": 2, "쉼": 3}
_판정_클래스 = {"멈춤": "st-stop", "주의": "st-warn", "순조": "st-ok", "쉼": "st-rest"}


def 현황_한문장(판정들):
    """전체 현황 맨 위 답 한 문장 — 판정마다 센 수로. 0 인 판정은 말하지 않는다. 쉼(미룬 보류만 남은 것 등)은 멈춤으로 말하지 않는다."""
    n = len(판정들)
    if not n:
        return "보는 프로젝트가 없습니다"
    수 = {k: sum(1 for x in 판정들 if x == k) for k in _판정_차례}
    if 수["순조"] == n:
        return "프로젝트 %d개 모두 순조롭습니다" % n
    하나 = {"쉼": "쉬고 있습니다", "주의": "살펴볼 것이 있습니다", "멈춤": "멈춰 있습니다"}
    for k, 글 in 하나.items():
        if 수[k] == n:
            return "프로젝트 %d개 모두 %s" % (n, 글)
    조각 = [글 % 수[k] for k, 글 in (("순조", "%d개는 순조롭고"), ("쉼", "%d개는 쉬고 있고"), ("주의", "%d개는 살펴볼 것이 있고"),
                                    ("멈춤", "%d개는 멈춰 있습니다")) if 수[k]]
    for 앞, 뒤 in (("순조롭고", "순조롭습니다"), ("쉬고 있고", "쉬고 있습니다"), ("살펴볼 것이 있고", "살펴볼 것이 있습니다")):
        조각[-1] = 조각[-1].replace(앞, 뒤)
    return "프로젝트 %d개 가운데 %s" % (n, ", ".join(조각))


def _움직임_글(값, now):
    """`project_row` 의 「마지막 움직임」(YYYY-MM-DD HH:MM 또는 없음)을 「n분 전」처럼."""
    try:
        return _얼마_전(dt.datetime.strptime(값, "%Y-%m-%d %H:%M")) if 값 and 값 != "없음" else "없음"
    except ValueError:
        return 값


def render_home(rows, turns, 오류, today=None, machines="", now=None, 병합=None, feed=""):
    """「전체 현황」 — 질문은 「지금 전체가 잘 굴러가고 있는가」. 맨 위 답 한 문장(`현황_한문장`), 숫자 넷 한 줄(판단을 붙인 고리),
    프로젝트마다 한 줄(판정·진행 막대·내가 정할 것 수·마지막 움직임 — 급한 판정이 위), 기기(서버가 그린 `machines` 조각), 접힌 최근 활동 순.
    `turns` 는 `my_turns` 결과."""
    esc = html.escape
    today = today or dt.date.today()
    now = now or dt.datetime.now()
    결정 = 결정_차례(turns, rows, now)
    판정들 = [(r, *프로젝트_판정(r, [x for x in 결정 if x[0]["프로젝트"] == r["name"]])) for r in rows]

    def 줄(r, 판정, 까닭):
        덧 = r.get("표시") or []
        이름 = '<a class="pl" href="%sboard.html">%s</a>' % (esc(_주소(r["name"]), quote=True), esc(r["name"]))
        머리 = ('<div class="pn2"><div class="t"><span class="st %s">%s</span>%s</div><div class="pw">%s</div></div>'
              % (_판정_클래스[판정], 판정, 이름, esc(" · ".join([까닭] + 덧))))
        수 = r.get("상태수") or {}
        멈춘, 미룸 = _보류_가르기(r)                 # 러너가 멈춘 것(멈춤)과 일부러 미룬 것(미룸)은 다른 조각·다른 이름이다
        칸 = (("완료", "b4-done", 수.get("완료", 0)), ("진행", "b4-run", 수.get("진행", 0) + 수.get("검토", 0)),
             ("대기", "b4-wait", 수.get("대기", 0)), ("멈춤", "b4-stop", 멈춘), ("미룸", "b4-hold", 미룸))
        전체 = sum(x[2] for x in 칸)
        if 전체 and not r.get("까닭"):
            글 = "완료 %d/%d · 진행 %d · 대기 %d · 멈춤 %d" % (칸[0][2], 전체, 칸[1][2], 칸[2][2], 칸[3][2]) + (" · 미룸 %d" % 미룸 if 미룸 else "")
            막대 = ('<div class="pg2"><div class="bar4" role="img" aria-label="%s">%s</div><span class="lab">%s</span></div>'
                  % (esc(글), "".join('<i class="%s" style="width:%d%%"></i>' % (cls, n * 100 // 전체) for _, cls, n in 칸 if n),
                     esc(글 + (" · " + r["남은 예상"] if r.get("남은 예상") not in (None, "", "—") else ""))))
        else:
            막대 = '<div class="pg2"><span class="lab">%s</span></div>' % ("—" if r.get("까닭") else "카드 없음")
        내것 = sum(1 for x in 결정 if x[0]["프로젝트"] == r["name"])
        정할 = ('<a href="/todo?p=%s" aria-label="%s 의 정할 것 %d건"><b>%d</b></a>' % (urllib.parse.quote(r["name"], safe=""), esc(r["name"], quote=True), 내것, 내것)
              if 내것 else "<b>0</b>")
        return ('<div class="prow">%s%s<div class="cv"><span class="k">내가 정할 것</span>%s</div>'
                '<div class="cv"><span class="k">마지막 움직임</span>%s</div></div>'
                % (머리, 막대, 정할, esc(_움직임_글(r.get("마지막 움직임"), now))))
    순서 = sorted(판정들, key=lambda x: _판정_차례[x[1]])
    if rows:
        표 = ('<div class="progress"><div class="prow head"><span>프로젝트와 상태</span><span>카드 진행</span><span>내가 정할 것</span><span>마지막 움직임</span></div>%s</div>'
             % "".join(줄(*x) for x in 순서))
    else:
        표 = '<p class="none">보는 프로젝트 없음 — %s 의 "projects"·"보기" 에 올리면 보인다</p>' % esc(LIST_FILE)
    수 = {k: sum(1 for x in 판정들 if x[1] == k) for k in _판정_차례}
    프로젝트칸 = ('<section class="panel" aria-labelledby="h-proj"><div class="ph"><h2 id="h-proj">프로젝트</h2>'
              '<span class="hint">멈춤 %d · 주의 %d · 순조 %d · 쉼 %d — 급한 순서. 이름을 누르면 그 프로젝트 보드</span></div>%s</section>'
              % (수["멈춤"], 수["주의"], 수["순조"], 수["쉼"], 표))
    칸들 = home_numbers(rows, today, 병합)
    숫자 = " · ".join('<a href="%s" title="%s">%s %s</a>' % (esc(c["고리"], quote=True), esc(c["설명"], quote=True), esc(c["이름"]), c["수"]) for c in 칸들)
    숫자 += ' · <a href="/todo">정할 것 %d</a>' % len(결정)
    설명 = [c["설명"] for c in 칸들 if c["이름"] in ("이번 주 완료", "손볼 것") and c["설명"]]
    sub = 숫자 + ("" if not 설명 else ' <span class="meta">(%s)</span>' % esc(" · ".join(설명)))
    sub += "".join(' <span class="why">%s</span>' % esc(x) for c in 칸들 for x in c.get("글줄") or [])
    활동 = '<details class="stay fold"><summary>최근 활동</summary>%s</details>' % feed if feed else ""
    err = '<p class="why">%s</p>' % esc(오류) if 오류 else ""
    옛고리 = 'if (location.hash === "#todo") location.replace("/todo"); '      # 옛 주소 `/#todo` 는 내 할 일 화면으로 — 다시 부르기 조각 안에 넣어 스크립트는 하나다
    return HOME_TEMPLATE % {"refresh": 새로고침(10).replace("<script>", "<script>" + 옛고리, 1), "title": esc(화면이름["home"]), "question": "이 화면의 질문 — 지금 전체가 잘 굴러가고 있는가",
                            "err": err, "answer": esc(현황_한문장([x[1] for x in 판정들])), "sub": sub,
                            "body": 프로젝트칸 + machines + 활동}


def render_home_feed(줄, 못):
    """첫 화면 「최근 활동」 — 새것이 위인 앞 10줄과 「전체」 고리. 거르개 폼은 프로젝트 보드에만 있다."""
    esc = html.escape

    def li(x):
        색 = "teal" if x["결과"] in ("통과", "상태 → 완료") else "orange" if x["결과"] in ("반려", "멈춤") else "blue"
        글 = esc("%s · %s · %s" % (x["카드"].removesuffix(".md"), x["단계"], x["결과"]))
        if x.get("카드있음", True):                                # 카드 파일이 없는 줄(옛 작업 폴더 이름)은 눌러도 404 라 글만 둔다
            글 = '<a href="/p/%s/%s">%s</a>' % (urllib.parse.quote(x["프로젝트"], safe=""), urllib.parse.quote(x["카드"], safe=""), 글)
        return ('<li class="act"><span class="fd fd-%s"></span><div><div>%s</div><div class="tm">%s</div></div></li>'
                % (색, 글, esc("%s · %s · %s" % (x["프로젝트"], _기기_글(x["기계"]), _얼마_전(x["때"])))))
    top = sorted(줄, key=lambda x: x["때"], reverse=True)[:10]
    why = "".join('<p class="why">%s: 이 프로젝트 활동 못 읽음</p>' % esc(n) for n in 못)
    body = '<ol class="flist">%s</ol>' % "".join(li(x) for x in top) if top else '<p class="more">최근 활동 없음</p>'
    return ('<section class="panel feedp" aria-labelledby="h-act"><div class="ph"><h2 id="h-act">최근 활동</h2>'
            '<a href="/timeline">전체</a></div>%s%s</section>' % (why, body))


def _홈_피드(items, rows, qs):
    """첫 화면에 끼울 「최근 활동」. 어떤 예외가 나도 나머지 화면이 뜨도록 구역 안에서 막는다. 주소의 거르개는 그대로 걸린다."""
    g = lambda k: (qs.get(k) or [""])[0].strip()          # noqa: E731
    try:
        with 뒤_살핌() as 모은:
            줄, 못 = collect_feed(items, rows, {"프로젝트": g("feed_project"), "기계": g("feed_machine")}, dt.datetime.now())
        return render_home_feed(줄, 못).replace("<a href=\"/timeline\">전체</a></div>", "<a href=\"/timeline\">전체</a></div>" + 살핌_줄(모은), 1)
    except Exception:
        return ('<section class="panel feedp" aria-labelledby="h-act"><div class="ph"><h2 id="h-act">최근 활동</h2>'
                '<a href="/timeline">전체</a></div><p class="why">활동 못 읽음</p></section>')


def render_machine_pills(data, 기기들=None):
    """첫 화면 기계 줄 — 기계마다 알약 하나(점·이름·한 줄 설명)와 판 다름·못 읽음 경고.
    `기기들` 은 `기기_전체_상태()` — 그 기기의 상태가 있으면 판·올리지 않은 커밋·배차 소식·건너뛴 까닭을 그것으로 보이고, 그 기기 알약이 없으면 더한다."""
    esc = html.escape
    기기들 = 기기들 or {}
    줄 = data["줄"] + [{"기계": k, "이 기계": False, "도는 카드": [], "판": ""} for k in sorted(set(기기들) - {x["기계"] for x in data["줄"]})]

    def 설명(x):
        상태 = 기기들.get(x["기계"])
        if not 상태:
            return "카드 %d · %s · 올리지 않은 커밋 —" % (len(x["도는 카드"]), _판_글(x["판"]) if x["판"] else "판 모름")
        판 = 상태.get("플러그인") or x["판"]
        앞섬 = sum(p.get("앞섬") or 0 for p in (상태.get("프로젝트들") or {}).values() if isinstance(p, dict))
        글 = "카드 %d · %s · 올리지 않은 커밋 %d · %s" % (max(len(x["도는 카드"]), len(상태.get("카드") or [])),
                                               _판_글(판) if 판 else "판 모름", 앞섬, esc(배차_소식_글(상태)))
        if 상태.get("연결"):
            글 = esc(연결_글(상태["연결"], 이름=x["기계"])) + " · " + 글
        건너뜀 = (상태.get("배차") or {}).get("건너뜀")
        모름 = sorted((k, p["까닭"]) for k, p in (상태.get("프로젝트들") or {}).items() if isinstance(p, dict) and p.get("까닭"))
        return (글 + "".join(esc(" · 건너뜀 %s: %s" % kv) for kv in sorted((건너뜀 if isinstance(건너뜀, dict) else {}).items()) if kv[1])
                + "".join(esc(" · 상태 모름 %s: %s" % kv) for kv in 모름))
    pills = "".join(
        '<div class="pill"><span class="%s"></span><b>%s%s</b><span class="tm">%s</span></div>'
        % ("dot-blue" if x["도는 카드"] else "dot-gray", esc(_기기_글(x["기계"])), " · 이 기기" if x["이 기계"] else "", 설명(x))
        for x in 줄) or '<p class="meta">알려진 기기 없음</p>'
    why = "".join('<p class="why">%s</p>' % esc(x) for x in (
        ["판 다름 — " + _판_다름_글(data["판 다름"])] if data["판 다름"] else [])
        + ["%s — 이력을 못 읽어 기기 현황에서 뺐다" % n for n, _ in data["못 읽음"]])
    return '<section class="panel mach" aria-labelledby="h-mach"><h2 id="h-mach">기기</h2>%s%s</section>' % (pills, why)


# ── 카드 상세 화면 (ISSUE-sc02-e5-card-detail-2026-11-20) ──
# 소각 커밋을 알아보는 규칙은 `bin/runcost.py` 의 `burn_commits`·`read_state` 와 같다 — 보드는 표준 라이브러리만
# 가져와야 해서(test_board_discipline D01) 같은 바탕의 git 읽기를 여기 작게 다시 쓴다. 바꿀 때 두 곳을 함께 고친다.
_구분 = "\x1f"
_이력_서식 = "\x1e" + _구분.join(
    ["%H", "%ad", "%s"] + ["%(trailers:key=Loop-" + k + ",valueonly)"
                           for k in ("Issue", "Card", "Stage", "Resumed", "Verdict", "Findings")])


def _걸린(ms):
    """밀리초를 사람 말로 — 3분 27초 · 1시간 5분 · 40초."""
    sec = int(ms // 1000)
    h, rest = divmod(sec, 3600)
    m, sec = divmod(rest, 60)
    return "%d시간 %d분" % (h, m) if h else "%d분 %d초" % (m, sec) if m else "%d초" % sec


def read_status_stages(폴더명, 카드):
    """`STATUS_DIR/<폴더명>__<카드>.json` 의 `stages`. (단계 사전, 오류 글) — 파일이 없으면 ({}, ""), 깨지면 ({}, 글)."""
    path = os.path.join(STATUS_DIR, "%s__%s.json" % (폴더명, 카드))
    if not os.path.isfile(path):
        return {}, ""
    try:
        with open(path, encoding="utf-8") as f:
            stages = json.load(f).get("stages") or {}
        return (stages, "") if isinstance(stages, dict) else ({}, "상태 파일을 읽지 못했다")
    except (OSError, ValueError, AttributeError):
        return {}, "상태 파일을 읽지 못했다"


def _git_읽기(project, *args):
    """프로젝트의 이력 읽기 git 한 번. 그림에 끝이 있고 거울이 있으면 거울에서 읽는다(설정을 읽는 `remote` 만 사본)."""
    대상 = project if args[:1] == ("remote",) else _읽을_저장소(project)
    return subprocess.run(["git", "-C", 대상] + list(args), capture_output=True, text=True, timeout=30)


def _전체_log(project, *뒤, 앞=()):
    """`git log --all` 에 원격 읽기가 받아 둔 원격 끝(`REMOTE[…]["끝"]`)에서 닿는 커밋을 더해 읽는다 — 같은 커밋은 한 번만 나온다.
    끝은 해시 인자로만 넘기고 참조를 쓰지 않아 작업 사본은 그대로다. 끝이 없거나 이 기계에 그 객체가 없으면 끝 없이 이 기계 참조만 읽는다."""
    끝 = (REMOTE.get(os.path.abspath(project)) or {}).get("끝")
    r = _git_읽기(project, *앞, "log", "--all", *([끝] if 끝 else []), *뒤)
    if r.returncode != 0 and 끝:
        r = _git_읽기(project, *앞, "log", "--all", *뒤)
    return r


_불변 = {}                   # {(종류, 프로젝트, 커밋 해시, …): 값} — 커밋 해시로 정해지는 읽기 결과. 커밋 내용은 안 바뀌어 무효화가 없다
_불변_상한 = 50000
_불변_글자_상한 = 32 * 1024 * 1024   # 기억한 글의 글자 수 합 상한 — 넘으면 비우고 다시 쌓는다
_불변_글자 = 0


_없음 = object()


def _불변값(열쇠, 읽기):
    """`읽기()` 가 돌려준 `(값, 확정)` 의 값 — 확정이면 열쇠로 기억해 다음에는 git 을 부르지 않는다. 실패한 읽기는 확정이 아니다."""
    있음 = _불변.get(열쇠, _없음)
    if 있음 is not _없음:
        return 있음
    값, 확정 = 읽기()
    if 확정:
        _불변_넣기(열쇠, 값)
    return 값


def _불변_넣기(열쇠, 값):
    global _불변_글자
    크기 = len(값) if isinstance(값, str) else 1
    if len(_불변) >= _불변_상한 or _불변_글자 + 크기 > _불변_글자_상한:
        _불변.clear()
        _불변_글자 = 0
    _불변[열쇠] = 값
    _불변_글자 += 크기


def _소각_읽기(project, sha):
    """소각 커밋이 지운 `state.json` 의 metrics. (metrics, None) 또는 (None, 까닭). 예외를 내지 않는다. 돌려준 값은 고치지 않는다."""
    def 읽기():
        r = _git_읽기(project, "-c", "core.quotepath=false", "diff-tree", "--no-commit-id", "-r", "--diff-filter=D", "--name-only", sha)
        paths = [x for x in r.stdout.splitlines() if re.fullmatch(r"\.workflow/[^/]+/state\.json", x)]
        if not paths:
            return (None, "소각 커밋이 지운 파일에 state.json 없음"), r.returncode == 0
        got = _git_읽기(project, "show", "%s^:%s" % (sha, paths[0]))
        if got.returncode != 0:
            return (None, "부모 커밋에 %s 없음" % paths[0]), False
        try:
            return (json.loads(got.stdout).get("metrics") or {}, None), True
        except (ValueError, AttributeError):
            return (None, "state.json 을 읽지 못함(JSON 깨짐)"), True
    return _불변값(("소각", os.path.abspath(project), sha), 읽기)


TOKEN_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")   # bin/runner.py 와 같은 이름


def _빈줄():
    return dict({"runs": 0, "ms": 0, "cost": 0.0, "model": "", "판정": "", "지적": ""}, **{k: 0 for k in TOKEN_KEYS})


def _더하기(rows, 단계, runs, ms, cost, model="", 토큰=None):
    row = rows.setdefault(단계, _빈줄())
    for k in TOKEN_KEYS:
        row[k] += _수((토큰 or {}).get(k))
    row["runs"] += runs
    row["ms"] += ms
    row["cost"] += cost
    row["model"] = row["model"] or model


def _수(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _이력_묶음(project):
    """카드 이력용 `git log --all --topo-order --reverse` 를 한 번 읽어 카드 이름마다 9칸 기록을 커밋 순서대로 나눈다 — `{카드 이름: [기록]}`.
    기록 하나는 issue·card·그 둘의 `.md` 뗀 꼴·병합 제목의 카드 이름 아래에 한 번씩 든다. git 이 실패하면 None(담지 않는다)."""
    기억 = getattr(_한번, "이력", None)
    if 기억 is not None and project in 기억:
        return 기억[project]
    r = _전체_log(project, "--topo-order", "--reverse", "--date=format:%Y-%m-%d %H:%M", "--format=" + _이력_서식)
    if r.returncode != 0:
        return None
    나눔 = {}
    for rec in r.stdout.split("\x1e")[1:]:
        f = [x.strip() for x in rec.split(_구분)]
        if len(f) != 9:
            continue
        issue, card = f[3], f[4]
        누가 = _병합_누가(f[2])
        for k in {issue, card, issue.removesuffix(".md"), card.removesuffix(".md"), 누가[1] if 누가 else ""} - {""}:
            나눔.setdefault(k, []).append(f)
    if 기억 is not None:
        기억[project] = 나눔
    return 나눔


def read_card_history(project, 카드):
    """한 카드의 이력 — {"단계": {단계: {runs, ms, cost, model, 판정, 지적}}, "못찾음": [까닭], "이어받기": n,
    "커밋": [(때, 단계, 제목)], "오류": git 을 못 읽은 까닭, "상태오류": 상태 파일 오류}. 예외를 내지 않는다.

    단계 값은 상태 파일과 소각된 실행(`state.json` 의 metrics)을 같은 단계끼리 더한 것이다 — 보정하지 않는다.
    다만 상태 파일에 남은 끝난 실행의 요약과 값이 같은 소각 단계는 같은 실행이라 더하지 않는다."""
    stem = os.path.splitext(카드)[0]
    out = {"단계": {}, "못찾음": [], "이어받기": 0, "커밋": [], "오류": "", "상태오류": "",
           "판정수": {n: {"판정": 0, "반려": 0} for n in ("02", "06", "08", "09")},
           "PR": None, "병합": "", "이어받은 단계": [], "이어받은 실행": 0, "이어받은 실행 단계": []}
    앞이어받음, 대기, 시작때 = False, None, None      # 대기 = 이어받은 실행이 막 시작돼 아직 단계를 새로 돌리지 않은 때 [마지막으로 건너뛴 단계]
    stages, out["상태오류"] = read_status_stages(os.path.basename(os.path.abspath(project)), stem)
    for st, v in stages.items():
        if isinstance(v, dict):
            _더하기(out["단계"], str(st), _수(v.get("runs")), _수(v.get("ms")), _수(v.get("cost")), str(v.get("model") or ""), v)
    try:
        묶음 = _이력_묶음(project)
        if 묶음 is None:
            out["오류"] = "커밋 이력을 읽지 못했다"
            return out
        for f in 묶음.get(stem, ()):
            sha, 때, 제목, issue, card, num, resumed, verdict, findings = f
            누가 = _병합_누가(제목)               # 병합 커밋은 Loop 꼬리표가 없어 카드 이름으로 거르기 전에 본다
            if 누가 and 누가[1] == stem:
                out["병합"] = 누가[0]
                pr = re.match(r"Merge pull request #(\d+) ", 제목)
                out["PR"] = int(pr.group(1)) if pr else None
            if stem not in (issue, card, issue.removesuffix(".md"), card.removesuffix(".md")):
                continue
            if issue and num == "burn":
                metrics, why = _소각_읽기(project, sha)
                if metrics is None:
                    out["못찾음"].append("%s — %s" % (제목, why))
                else:
                    for st, v in metrics.items():
                        # 상태 파일은 끝난 실행의 요약을 소각 뒤에도 남기므로, 같은 값이면 같은 실행이다 — 한 번만 센다
                        if isinstance(v, dict) and stages.get(str(st)) != v:
                            _더하기(out["단계"], str(st), _수(v.get("runs")), _수(v.get("ms")), _수(v.get("cost")),
                                   str(v.get("model") or ""), v)
            elif num.isdigit() and issue:
                row = out["단계"].setdefault(num, _빈줄())
                if verdict:
                    row["판정"], row["지적"] = verdict, findings
                    if num in out["판정수"]:
                        out["판정수"][num]["판정"] += 1
                        out["판정수"][num]["반려"] += verdict == "반려"
            if resumed == "true":
                out["이어받기"] += 1
                if num:
                    out["이어받은 단계"].append(num)
                # 러너는 이어받을 때 산출물이 있는 단계마다 이 꼬리표 커밋을 남기므로(bin/runner.py 이어받음 빈 커밋) 한 실행이 여러 커밋이다 —
                # 연속한 묶음이나 01 에서 다시 시작한 것을 한 번으로 센다(`_이어받기_묶음_첫` 과 같은 규칙)
                if not 앞이어받음 or (num == "01" and 때 != 시작때):
                    out["이어받은 실행"] += 1
                    out["이어받은 실행 단계"] += 대기 or []         # 앞 실행이 새로 돈 단계 없이 끝났으면 마지막으로 건너뛴 단계
                    대기, 시작때 = [], 때
                if 대기 is not None and num:
                    대기[:] = [num]
            elif 대기 is not None and re.fullmatch(r"\d+[a-z]?", num):
                out["이어받은 실행 단계"].append(num)          # 묶음 뒤 처음 꼬리표 없이 실제로 돈 단계 — 이어받아 막혔던 자리
                대기 = None
            앞이어받음 = resumed == "true"
            out["커밋"].append((때, num or ("머리말" if card else "—"), 제목))
        out["이어받은 실행 단계"] += 대기 or []
    except Exception:                                # git 이 없거나 느려도 화면은 나머지를 그대로 낸다
        out["오류"] = "커밋 이력을 읽지 못했다"
    return out


# ── 카드 상세 — 단계 흐름·중앙값·판정과 지적 (ISSUE-ui-3-card-detail-2026-11-22) ──
# 단계 이름은 `bin/runner.py` 의 `STAGE_LABEL` 이름 부분과 같다. 보드는 러너를 가져오지 못해(test_board_discipline D01) 사본을 둔다 — 바꿀 때 두 곳을 함께 고친다.
STAGE_NAME = {"01": "분석", "02": "범위 검증", "03": "확인 요청", "03a": "답변", "07a": "결정", "04": "범위 통제", "05": "설계",
              "05u": "시안", "06": "설계 검토", "07": "구현", "08": "품질 확인", "09": "검토", "10": "인계", "11": "회고"}


def _원격_웹(project):
    """`origin` 이 깃허브면 `https://github.com/<주인>/<저장소>`, 아니면(없음·다른 곳·읽기 실패) 빈 글."""
    try:
        r = _git_읽기(project, "remote", "get-url", "origin")
    except (OSError, subprocess.SubprocessError):
        return ""
    if r.returncode != 0:
        return ""
    m = re.fullmatch(r"(?:git@github\.com:|https://github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?", r.stdout.strip())
    return "https://github.com/%s/%s" % m.groups() if m else ""


def _소각_로그(project):
    """소각 커밋(`Loop-Stage: burn`)마다 `(sha, 카드 이름, [지운 .workflow 파일])` — git 한 번. 한 번의 계산 안이면 그 목록을 나눠 쓴다(받는 쪽은 고치지 않는다)."""
    기억 = getattr(_한번, "소각", None)
    if 기억 is not None and project in 기억:
        return 기억[project]
    # --full-history: 경로를 걸면 git 이 병합된 가지 안의 생성·소각을 건너뛴다 — 가지 참조가 없는 거울에서도 찾게 한다
    r = _전체_log(project, "--full-history", "--diff-filter=D", "--name-only",
                  "--format=\x1e%H" + _구분 + "%(trailers:key=Loop-Issue,valueonly)" + _구분 + "%(trailers:key=Loop-Stage,valueonly)" + _구분,
                  "--", ".workflow", 앞=("-c", "core.quotepath=false"))
    if r.returncode != 0:
        raise OSError("커밋 이력을 읽지 못했다")
    out = []
    for rec in r.stdout.split("\x1e")[1:]:
        f = rec.split(_구분)
        if len(f) == 4 and f[2].strip() == "burn" and f[1].strip():
            out.append((f[0].strip(), f[1].strip(), [x for x in f[3].splitlines() if x.strip()]))
    if 기억 is not None:
        기억[project] = out
    return out


def _묶음_읽기(project, 열쇠들):
    """`git cat-file --batch` 한 번으로 `<sha>^:<경로>` 들의 글 — {열쇠: 글 또는 None(없음)}. 커밋 해시로 시작하는 열쇠의 읽은 글은 기억해 다시 묻지 않는다."""
    if not 열쇠들:
        return {}
    곳 = os.path.abspath(project)
    out = {k: v for k in 열쇠들 for v in [_불변.get(("묶음", 곳, k), _없음)] if v is not _없음}
    새로 = [k for k in dict.fromkeys(열쇠들) if k not in out]
    if 새로:
        out.update(_묶음_새로(project, 새로))
        for k in 새로:
            if out[k] is not None and re.match(r"[0-9a-f]{40}\^?:\.workflow/", k):        # 실행 산출물만 — 카드 글은 `_카드글_저장` 이 따로 기억한다
                _불변_넣기(("묶음", 곳, k), out[k])
    return out


def _묶음_새로(project, 열쇠들):
    r = subprocess.run(["git", "-C", _읽을_저장소(project), "cat-file", "--batch"], input="".join(x + "\n" for x in 열쇠들).encode("utf-8"),
                       capture_output=True, timeout=30)
    data, pos, out = r.stdout, 0, {}
    for k in 열쇠들:
        nl = data.index(b"\n", pos)
        head = data[pos:nl].split()
        pos = nl + 1
        if head[-1] == b"missing":
            out[k] = None
            continue
        size = int(head[2])
        out[k] = data[pos:pos + size].decode("utf-8", errors="replace")
        pos += size + 1
    return out


def read_size_medians(item, cards, card):
    """같은 크기·완료·자기 뺀 카드들의 단계별 걸린 시간 중앙값과 카드당 비용 합의 중앙값.
    `{"단계": {단계: ms}, "비용": float|None, "표본": 카드 수, "오류": 글}`. git 은 표본 수와 상관없이 둘(로그·묶음 읽기). 예외를 내지 않는다.

    표본 카드의 단계 값은 `read_card_history` 와 같은 규칙(상태 파일 + 소각 metrics, 같은 값이면 한 번)이다 — 바꿀 때 두 곳을 함께 고친다."""
    out = {"단계": {}, "비용": None, "표본": 0, "오류": ""}
    try:
        if card["크기"] not in ("S", "M", "L"):
            return out
        same = [c["file"] for c in cards if c["file"] != card["file"] and c["크기"] == card["크기"] and c["상태"] == "완료"]
        if not same:
            return out
        인자 = {"크기": card["크기"], "뺀 카드": card["file"], "표본": tuple(sorted(same))}
        return _잠깐저장("크기중앙값", [item], 인자, lambda: _중앙값_계산(item["path"], same, out))
    except Exception:
        out["오류"] = "같은 크기 중앙값을 읽지 못했다"
        return out


def _중앙값_계산(project, same, out):
    stems = {os.path.splitext(x)[0] for x in same}
    out["표본"] = len(same)
    burns = [x for x in _소각_로그(project) if x[1] in stems]
    paths = {sha: [p for p in names if re.fullmatch(r"\.workflow/[^/]+/state\.json", p)] for sha, _, names in burns}
    글 = _묶음_읽기(project, ["%s^:%s" % (sha, p) for sha, ps in paths.items() for p in ps])
    rows, 상태 = {}, {}
    for st in stems:
        stages, _ = read_status_stages(os.path.basename(os.path.abspath(project)), st)
        상태[st] = stages
        rows[st] = {}
        for k, v in stages.items():
            if isinstance(v, dict):
                _더하기(rows[st], str(k), _수(v.get("runs")), _수(v.get("ms")), _수(v.get("cost")), str(v.get("model") or ""), v)
    for sha, st, _ in burns:
        for p in paths[sha]:
            try:
                metrics = json.loads(글.get("%s^:%s" % (sha, p)) or "").get("metrics") or {}
            except (ValueError, AttributeError):
                continue
            for k, v in metrics.items():
                if isinstance(v, dict) and 상태[st].get(str(k)) != v:
                    _더하기(rows[st], str(k), _수(v.get("runs")), _수(v.get("ms")), _수(v.get("cost")), str(v.get("model") or ""), v)
    per = {}
    for st, r in rows.items():
        for k, v in r.items():
            if v["ms"] > 0:
                per.setdefault(k, []).append(v["ms"])
    out["단계"] = {k: int(statistics.median(v) + 0.5) for k, v in per.items()}
    costs = [sum(v["cost"] for v in r.values()) for r in rows.values()]
    costs = [c for c in costs if c > 0]
    out["비용"] = float(statistics.median(costs)) if costs else None
    return out


_판정_파일 = re.compile(r"\.workflow/[^/]+/(\d{2}[a-z]?)-verdict\.json(?:\.r(\d+))?")


def read_card_review(project, 카드):
    """그 카드의 소각 커밋 부모에 있던 판정 파일과 검토 문서 항목.
    `{"판정": [{"단계", "회차"(끝 파일은 None), "판정", "지적": [{"what", "where"}], "오류"}], "항목": [{"종류", "단계", "원문", "출처"}], "있음": 소각 커밋을 찾았는가}`.
    판정은 단계·회차 순. 예외를 내지 않는다."""
    out = {"판정": [], "항목": [], "있음": False}
    stem = os.path.splitext(카드)[0]
    try:
        burns = [x for x in _소각_로그(project) if x[1] == stem]
        out["있음"] = bool(burns)
        파일 = {}      # (sha, 경로) → 이름
        for sha, _, names in reversed(burns):
            for p in names:
                base = p.rsplit("/", 1)[-1]
                if _판정_파일.fullmatch(p) or base in _개선_절:
                    파일[(sha, p)] = base
        글 = _묶음_읽기(project, ["%s^:%s" % k for k in 파일])
        for (sha, p), base in 파일.items():
            text = 글.get("%s^:%s" % (sha, p))
            m = _판정_파일.fullmatch(p)
            if m:
                row = {"단계": m.group(1), "회차": int(m.group(2)) if m.group(2) else None, "판정": "", "지적": [], "오류": ""}
                try:
                    data = json.loads(text)
                    row["판정"] = str(data.get("verdict") or "")
                    row["지적"] = [{"what": str(x.get("what") or "—"), "where": str(x.get("where") or "—")}
                                  for x in data.get("findings") or [] if isinstance(x, dict)]
                except (ValueError, TypeError, AttributeError):
                    row["오류"] = "판정 파일을 읽지 못함"
                row["이름"] = base
                out["판정"].append(row)
            elif text is not None:
                for 제목, 종류, 단계 in _개선_절[base]:
                    if 종류 in ("선택 사항", "이연 후보", "사람 결정 미결"):
                        for 원문 in _절_항목(text, 제목) or []:
                            out["항목"].append({"종류": 종류, "단계": 단계 or "", "원문": 원문, "출처": base})
        out["판정"].sort(key=lambda r: (r["단계"], 10 ** 9 if r["회차"] is None else r["회차"]))
    except Exception:
        pass
    return out


# ── 비용·품질 화면 (ISSUE-sc02-e10-cost-quality-2026-11-20) ──
# 요청마다 git 과 파일을 읽는다 — 화면 단위 잠깐 저장(`_잠깐저장`)만 있다. 비용·토큰·판정 회차는 카드 상세와 같은 `read_card_history` 에서 온다.
_멈춤_까닭 = "같은 지적 재발"
_판정_단계 = ("02", "06", "08", "09")


def _stops_읽기(project, sha, path):
    got = _git_읽기(project, "show", "%s:%s" % (sha, path))
    if got.returncode != 0:
        return None, False
    try:
        return json.loads(got.stdout).get("stops"), True
    except (ValueError, AttributeError):
        return None, True


def read_stops(project):
    """실행 폴더(`.workflow/<카드>-<날짜>/`)마다 git 에 마지막으로 쓰인 state.json 의 `stops` 에서 카드별 「같은 지적 재발」 수.
    ({카드: 수}, {못 읽은 카드: 까닭}, 오류 글). 폴더가 하나도 읽히지 않은 카드만 못 읽은 것이다. 예외를 내지 않는다."""
    try:
        r = _전체_log(project, "--full-history", "--diff-filter=AM", "--name-only", "--format=\x1e%H", "--",     # 가지 안 state.json 도(_소각_로그 참고)
                    ".workflow/*/state.json", 앞=("-c", "core.quotepath=false"))
        if r.returncode != 0:
            return {}, {}, "커밋 이력을 읽지 못했다"
        last = {}
        for rec in r.stdout.split("\x1e")[1:]:
            lines = [x for x in rec.splitlines() if x.strip()]
            for path in lines[1:]:
                last.setdefault(path, lines[0])               # 가장 새 커밋이 먼저 나온다
        counts, bad = {}, {}
        for path, sha in last.items():
            m = re.fullmatch(r"\.workflow/(.+)-\d{4}-\d{2}-\d{2}/state\.json", path)
            if not m:
                continue
            card, stops = m.group(1), _불변값(("stops", os.path.abspath(project), sha, path), lambda sha=sha, path=path: _stops_읽기(project, sha, path))
            if isinstance(stops, list):
                counts[card] = counts.get(card, 0) + sum(1 for x in stops if isinstance(x, dict) and x.get("reason") == _멈춤_까닭)
                bad.pop(card, None)
            elif card not in counts:
                bad[card] = "state.json 의 stops 를 읽지 못함"
        return counts, bad, ""
    except Exception:
        return {}, {}, "커밋 이력을 읽지 못했다"


def read_merges(project):
    """병합 커밋 제목에서 카드별 「러너」(`[loop] <카드> — 자동 병합`) 또는 「사람」. 둘 다 있으면 러너. ({카드: 누가}, 오류 글)."""
    try:
        r = _전체_log(project, "--merges", "--format=%s")
        if r.returncode != 0:
            return {}, "커밋 이력을 읽지 못했다"
    except Exception:
        return {}, "커밋 이력을 읽지 못했다"
    out = {}
    for 제목 in r.stdout.splitlines():
        누가 = _병합_누가(제목)
        if 누가 and 누가[0] == "러너":
            out[누가[1]] = "러너"
        elif 누가:
            out.setdefault(누가[1], "사람")
    return out, ""


def _합():
    return {"단계": {}, "비용": 0.0, "토큰": {k: 0 for k in TOKEN_KEYS}, "판정": {n: [0, 0] for n in _판정_단계},
            "멈춤": 0, "병합": [0, 0], "기록 없음": {"비용": 0, "판정": 0, "멈춤": 0, "병합": 0}, "카드": {}}


def _합에_더하기(합, stem, 정보):
    def 올림(이름):
        합["카드"].setdefault(이름, []).append(stem)
    for st, row in 정보["단계"].items():
        합["단계"].setdefault(st, {"cost": 0.0, "토큰": {k: 0 for k in TOKEN_KEYS}})
        합["단계"][st]["cost"] += row["cost"]
        합["비용"] += row["cost"]
        for k in TOKEN_KEYS:
            합["단계"][st]["토큰"][k] += row[k]
            합["토큰"][k] += row[k]
        올림("cost:" + st)
    if any(r["cost"] > 0 for r in 정보["단계"].values()):
        올림("cost")
    for n, (판정, 반려) in 정보["판정"].items():
        합["판정"][n][0] += 반려
        합["판정"][n][1] += 판정
        if 판정:
            올림("verdict:" + n)
        if 반려:
            올림("rej:" + n)
    if 정보["멈춤"]:
        합["멈춤"] += 정보["멈춤"]
        올림("stop")
    if 정보["병합"]:
        합["병합"][1] += 1
        합["병합"][0] += 정보["병합"] == "러너"
        올림("merged")
        if 정보["병합"] == "러너":
            올림("auto")
    for 신호, 이름 in (("비용", "cost"), ("판정", "verdict"), ("멈춤", "stop"), ("병합", "merge")):
        if 신호 in 정보["없음"]:
            합["기록 없음"][신호] += 1
            올림("none:" + 이름)


@_한번_읽기()
def read_signals(items, qs):
    """(결과, 까닭). 결과는 프로젝트마다 {"name", "오류", "제목": {카드: (파일, 제목)}, "묶음": {"전체"·시나리오: 합}}.
    거르개 p·sc·from·to 에 맞는 **시작한 적이 있는 카드**(머리말 시작 또는 단계 커밋)만 센다. 기간은 카드 갱신 날짜 기준."""
    cond, 까닭 = _조건(qs)
    if 까닭:
        return [], 까닭
    only = (qs.get("p") or [""])[0].strip()
    out = []
    for item in items:
        if only and item["name"] != only:
            continue
        r = {"name": item["name"], "오류": [], "제목": {}, "묶음": {}, "카드정보": {}, "앞비용": 0.0}
        out.append(r)
        backlog = os.path.join(item["path"], "docs", "backlog")
        try:
            if not os.path.isdir(backlog):
                raise OSError("작업목록 폴더를 읽지 못했다: %s" % backlog)
            cards = merge_cards(read_cards(backlog), REMOTE.get(os.path.abspath(item["path"])), item.get("기기", ""))
        except Exception as e:
            r["오류"].append(str(e))
            continue
        def 시작한(조건):
            got = []
            for c in cards:
                if not _카드_쓸것(c, 조건):
                    continue
                h = read_card_history(item["path"], c["file"])
                if (c.get("시작") or "").strip() or any(x[1].isdigit() for x in h["커밋"]):
                    got.append((c, h))
            return got
        started = 시작한(cond)
        앞시작, 앞끝 = _앞기간(cond["시작"], cond["끝"])
        if 앞시작:
            r["앞비용"] = sum(row["cost"] for _, h in 시작한(dict(cond, 시작=앞시작, 끝=앞끝)) for row in h["단계"].values())
        if not started:
            continue
        counts, bad, 멈춤오류 = read_stops(item["path"])
        merges, 병합오류 = read_merges(item["path"])
        r["오류"] += [x for x in (멈춤오류, 병합오류) if x]
        for c, h in started:
            stem = os.path.splitext(c["file"])[0]
            r["제목"][stem] = (c["file"], c["title"])
            단계 = {st: row for st, row in h["단계"].items() if row["runs"] or row["cost"] or any(row[k] for k in TOKEN_KEYS)}
            없음 = set()
            if not 단계:
                없음.add("비용")
            if h["오류"]:
                없음.add("판정")
            if 멈춤오류 or stem not in counts:
                없음.add("멈춤")
            if 병합오류:
                없음.add("병합")
            정보 = {"단계": 단계, "판정": {n: (v["판정"], v["반려"]) for n, v in h["판정수"].items()},
                    "멈춤": counts.get(stem, 0), "병합": merges.get(stem, ""), "없음": 없음}
            r["카드정보"][stem] = {"비용": sum(row["cost"] for row in 단계.values()), "크기": c.get("크기", ""), "갱신": c["갱신"],
                               "반려": any(v["반려"] for v in h["판정수"].values()),
                               "판정": any(v["판정"] for v in h["판정수"].values()), "병합": merges.get(stem, "")}
            for 이름 in ("전체", c.get("시나리오") or "시나리오 없음"):
                _합에_더하기(r["묶음"].setdefault(이름, _합()), stem, 정보)
    return out, ""


_신호_기간_이름 = {"week": "이번 주", "last": "지난주", "30": "30일"}


def _앞기간(시작, 끝):
    """보는 기간 바로 앞의 같은 길이 구간 `(시작, 끝)`. 둘 다 있고 올바른 날짜일 때만, 아니면 ("", "")."""
    if not (시작 and 끝 and _날짜(시작) and _날짜(끝)):
        return "", ""
    a, z = (dt.datetime.strptime(x, "%Y-%m-%d").date() for x in (시작, 끝))
    n = (z - a).days + 1
    return (a - dt.timedelta(days=n)).isoformat(), (a - dt.timedelta(days=1)).isoformat()


def signals_기간(period, 시작, 끝, today):
    """`(시작, 끝, 앞시작, 앞끝, 까닭)` 날짜 글. 우선순위: period > from·to(맞춤 기간, 빈 쪽은 열린 채) > 이번 주. 모르는 period 는 이번 주 + 까닭."""
    period, 시작, 끝 = period.strip(), 시작.strip(), 끝.strip()
    if not period and (시작 or 끝):
        return (시작, 끝) + _앞기간(시작, 끝) + ("",)
    까닭 = ""
    if period not in _신호_기간_이름 and period:
        까닭, period = "기간은 이번 주·지난주·30일", "week"
    월 = today - dt.timedelta(days=today.weekday())
    a, z = {"last": (월 - dt.timedelta(days=7), 월 - dt.timedelta(days=1)), "30": (today - dt.timedelta(days=29), today)}.get(
        period, (월, 월 + dt.timedelta(days=6)))
    a, z = a.isoformat(), z.isoformat()
    return (a, z) + _앞기간(a, z) + (까닭,)


def _돈(x):
    return "$%.2f" % x


def _비율(수, 모):
    return ("%d%%" % round(수 * 100 / 모)) if 모 else "—"


def _중앙(infos):
    기록 = [i["비용"] for i in infos if i["비용"] > 0]       # 비용 기록 없는 카드(비용 0)는 센 수에서 뺀다
    return _돈(statistics.median(기록)) if 기록 else "—"


def signals_지표(infos, 앞비용):
    """지표 네 칸의 글. 분모·표본이 0 이면 「—」."""
    합 = sum(i["비용"] for i in infos)
    판정 = [i for i in infos if i["판정"]]
    통과 = [i for i in 판정 if not i["반려"]]
    병합 = [i for i in infos if i["병합"]]
    러너 = [i for i in 병합 if i["병합"] == "러너"]
    차이 = "—" if 앞비용 <= 0 else ("+" if 합 >= 앞비용 else "-") + _돈(abs(합 - 앞비용))
    return {"비용": _돈(합), "차이": 차이, "중앙": _중앙(infos),
            "S": _중앙([i for i in infos if i["크기"] == "S"]), "M": _중앙([i for i in infos if i["크기"] == "M"]),
            "통과": _비율(len(통과), len(판정)), "통과수": "%d장 중 %d장" % (len(판정), len(통과)) if 판정 else "—",
            "자동": _비율(len(러너), len(병합)), "자동수": "%d장 중 %d장" % (len(병합), len(러너)) if 병합 else "—"}


def signals_일별(결과, 시작, 끝):
    """날짜마다(카드 없는 날도) `{"날짜", "합", "구간": {프로젝트: 비용}, "높이": 0~1}`. 비용은 카드 갱신 날짜에 통째로 넣는다. 시작이 비면 가장 이른 갱신, 끝이 비면 오늘."""
    카드 = [(r["name"], i) for r in 결과 for i in r["카드정보"].values()]
    시작 = 시작 or min([i["갱신"] for _, i in 카드] or [dt.date.today().isoformat()])
    끝 = 끝 or dt.date.today().isoformat()
    a, z = (dt.datetime.strptime(x, "%Y-%m-%d").date() for x in (시작, 끝))
    일 = [{"날짜": (a + dt.timedelta(days=n)).isoformat(), "합": 0.0, "구간": {}, "높이": 0} for n in range((z - a).days + 1)]
    by = {d["날짜"]: d for d in 일}
    for 이름, i in 카드:
        d = by.get(i["갱신"])
        if d:
            d["합"] += i["비용"]
            d["구간"][이름] = d["구간"].get(이름, 0.0) + i["비용"]
    최대 = max([d["합"] for d in 일] or [0])
    for d in 일:
        d["높이"] = d["합"] / 최대 if 최대 > 0 else 0
    return 일


def signals_반려율(결과):
    """판정 단계마다 `(단계, 퍼센트 글, 막대 폭)`. 판정 회차가 0 이면 (「—」, 0)."""
    out = []
    for n in _판정_단계:
        반려, 판정 = (sum((r["묶음"].get("전체", {}).get("판정", {}).get(n) or [0, 0])[k] for r in 결과) for k in (0, 1))
        out.append((n, _비율(반려, 판정), 반려 * 100 / 판정 if 판정 else 0))
    return out


def signals_프로젝트표(결과):
    """프로젝트마다 한 행. 카드가 없으면 숫자 칸은 「—」. `비싼` = (파일, 제목, 비용 글) 또는 None."""
    rows = []
    for r in 결과:
        infos = r["카드정보"]
        if not infos:
            rows.append({"이름": r["name"], "카드": "—", "비용": "—", "중앙": "—", "자동": "—", "비싼": None})
            continue
        지표 = signals_지표(list(infos.values()), 0)
        stem = max(infos, key=lambda k: infos[k]["비용"])
        rows.append({"이름": r["name"], "카드": str(len(infos)), "비용": 지표["비용"], "중앙": 지표["중앙"], "자동": 지표["자동"],
                     "비싼": r["제목"][stem] + (_돈(infos[stem]["비용"]),)})
    return rows


_숫자이름 = re.compile(r"cost|stop|merged|auto|cost:[0-9][0-9a-z]*|(?:verdict|rej):\d+|none:(?:cost|verdict|stop|merge)")


_신호_CSS = """main { max-width:1280px; }
.sg-top { display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin:0 0 16px; }
.sg-top h1 { margin:0; font-size:20px; font-weight:700; color:var(--fg); }
.sg-pg { display:flex; gap:2px; padding:2px; border-radius:8px; background:var(--soft); margin-left:auto; }
.sg-pg a { display:inline-flex; align-items:center; min-height:30px; padding:0 12px; border-radius:6px; font-size:12px; color:var(--dim); }
.sg-pg a[aria-pressed="true"] { background:var(--panel); color:var(--fg); font-weight:600; }
.sg-hint { font-size:12px; color:var(--dim); }
.sg-k { margin:0 0 16px; }
@media (max-width:640px) { .sg-k { grid-template-columns:repeat(2, minmax(0, 1fr)); } }
.sg-row { display:flex; flex-wrap:wrap; gap:16px; align-items:stretch; margin:0 0 16px; }
.sg-row .panel { margin:0; }
.sg-day { flex:3 1 520px; min-width:0; }
.sg-rej { flex:2 1 340px; min-width:0; }
.sg-in { padding:16px 18px; display:flex; flex-direction:column; gap:12px; }
.sg-lg { display:inline-flex; flex-wrap:wrap; gap:12px; font-size:12px; color:var(--ink2); }
.sg-lg i { display:inline-block; width:10px; height:10px; margin-right:4px; border-radius:2px; }
.sg-bars { display:flex; align-items:flex-end; gap:6px; height:200px; padding:0 4px; border-bottom:1px solid var(--line); }
.sg-col { flex:1; min-width:0; height:100%; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; gap:4px; overflow:hidden; }
.sg-dt { max-width:100%; font-size:11px; color:var(--dim); white-space:nowrap; overflow:hidden; }
.sg-stack { width:100%; max-width:44px; display:flex; flex-direction:column; justify-content:flex-end; }
.sg-c0 { background:var(--pj-0); } .sg-c1 { background:var(--pj-1); } .sg-c2 { background:var(--pj-2); } .sg-c3 { background:var(--pj-3); }
.sg-lbls { display:flex; gap:6px; padding:0 4px; font-size:11px; color:var(--dim); }
.sg-lbls span { flex:1; min-width:0; text-align:center; overflow:hidden; white-space:nowrap; }
.sg-rr { display:grid; grid-template-columns:minmax(0, 90px) minmax(0, 1fr) 48px; gap:10px; align-items:center; font-size:13px; }
.sg-track { height:8px; border-radius:4px; background:var(--soft); overflow:hidden; }
.sg-fill { height:8px; background:var(--blue); } .sg-fill.hot { background:var(--orange); }
.sg-pct { text-align:right; font:12px var(--mono); }
.sg-wrap { overflow-x:auto; }
.sg-wrap h2 { margin:0; padding:14px 18px; font-size:15px; font-weight:600; border-bottom:1px solid var(--line2); }
.sg-t { width:100%; min-width:760px; border-collapse:collapse; font-size:13px; }
.sg-t th { padding:10px 12px; font-weight:500; font-size:12px; color:var(--dim); text-align:left; border:0; }
.sg-t td { padding:12px; border:0; border-top:1px solid var(--line2); }
.sg-t th:first-child, .sg-t td:first-child { padding-left:18px; font-weight:600; }
.sg-empty { margin:0 0 16px; font-size:13px; color:var(--dim); }
details.sg-old { margin:16px 0; }
details.sg-old > summary { cursor:pointer; font-size:13px; color:var(--dim); }
"""


def render_signals(qs, 결과, 까닭, 낡음=None):
    """비용·품질 화면 HTML. 값은 모두 escape 한다. 맨 위는 목업 구성(기간 단추 → 지표 네 칸 → 일별 막대·단계별 반려율 → 프로젝트별 표),
    옛 단계별 토큰 표·숫자 고리·거르개 폼은 `<details>` 한 칸에 접어 둔다. 숫자는 고리이고 누르면 `show=<숫자 이름>` 으로 카드 목록이 아래에 나온다."""
    esc = html.escape

    def v(k):
        return (qs.get(k) or [""])[0]
    시작, 끝, _, _, 기간까닭 = signals_기간(v("period"), v("from"), v("to"), dt.date.today())
    눌림 = v("period") if v("period") in _신호_기간_이름 else ("week" if v("period") or not (v("from") or v("to")) else "")
    거른 = {k: v(k) for k in ("p", "sc") if v(k)}
    단추 = "".join('<a href="/signals?%s" aria-pressed="%s">%s</a>' % (
        esc(urllib.parse.urlencode(dict(거른, period=k))), "true" if k == 눌림 else "false", 글) for k, 글 in _신호_기간_이름.items())
    parts = ['<div class="sg-top"><h1>%s</h1><div class="sg-pg" role="group" aria-label="기간">%s</div>'
             '<span class="sg-hint">기간을 바꾸면 아래 숫자가 모두 바뀐다</span></div>' % (esc(화면이름["usage"]), 단추)]
    if 낡음:
        parts.append('<p class="sg-hint" data-k="계산중">%s</p>' % esc(낡음_글(낡음)))
    if 까닭 or 기간까닭:
        parts.append("<p>%s</p>" % esc(까닭 or 기간까닭))
    elif not 결과:
        parts.append("<p>보는 프로젝트 없음</p>")
    if not 까닭 and 결과:
        infos = [i for r in 결과 for i in r["카드정보"].values()]
        m = signals_지표(infos, sum(r["앞비용"] for r in 결과))
        타일 = [("비용", m["비용"], "앞 기간보다 " + m["차이"]), ("카드당 중앙값", m["중앙"], "S %s · M %s" % (m["S"], m["M"])),
              ("반려 없이 통과", m["통과"], m["통과수"]), ("자동 병합", m["자동"], m["자동수"] if m["자동수"] == "—" else m["자동수"] + " · 기간 안에 갱신된 병합 카드 수 — 커밋 수가 아니다")]
        parts.append('<section aria-label="요약" class="tiles sg-k">%s</section>' % "".join(
            '<div class="tile"><div class="lb">%s</div><div class="v">%s</div><div class="sub">%s</div></div>' % tuple(esc(x) for x in t)
            for t in 타일))
        if not infos:
            parts.append('<p class="sg-empty">이 기간에 시작한 카드가 없다</p>')
        일 = signals_일별(결과, 시작, 끝)
        이름들 = [r["name"] for r in 결과]
        색 = lambda 이름: "sg-c%d" % (이름들.index(이름) % 4)       # noqa: E731
        막대 = "".join(
            '<div class="sg-col"><span class="sg-dt">%s</span><div class="sg-stack" style="height:%.1f%%">%s</div></div>' % (
                _돈(d["합"]) if d["합"] else "", d["높이"] * 85,
                "".join('<div class="%s" style="height:%.1f%%"></div>' % (색(n), x * 100 / d["합"]) for n, x in d["구간"].items() if d["합"]))
            for d in 일)
        글 = ", ".join("%s %s" % (d["날짜"][5:], _돈(d["합"])) for d in 일 if d["합"]) or "비용 없음"
        parts.append(
            '<div class="sg-row"><section aria-labelledby="h-day" class="panel sg-day"><div class="ph"><h2 id="h-day">일별 비용</h2>'
            '<span class="sg-lg">%s</span></div><div class="sg-in"><div class="sg-bars" role="img" aria-label="%s">%s</div>'
            '<div class="sg-lbls">%s</div></div></section>'
            % ("".join('<span><i class="%s"></i>%s</span>' % (색(n), esc(n)) for n in 이름들),
               esc("일별 비용 막대 — " + 글, quote=True), 막대, "".join("<span>%s</span>" % d["날짜"][5:] for d in 일)))
        parts.append(
            '<section aria-labelledby="h-rej" class="panel sg-rej"><div class="ph"><h2 id="h-rej">단계별 반려율</h2></div><div class="sg-in">%s</div></section></div>'
            % "".join('<div class="sg-rr"><span>%s</span><div class="sg-track"><div class="sg-fill%s" style="width:%.1f%%"></div></div>'
                      '<span class="sg-pct">%s</span></div>' % (n, " hot" if 폭 >= 25 else "", 폭, 퍼센트)
                      for n, 퍼센트, 폭 in signals_반려율(결과)))
        행 = []
        for row, r in zip(signals_프로젝트표(결과), 결과):
            비싼 = ('<a href="/p/%s/%s">%s %s</a>' % (urllib.parse.quote(r["name"], safe=""), urllib.parse.quote(row["비싼"][0], safe=""),
                                                    esc(row["비싼"][1]), esc(row["비싼"][2])) if row["비싼"] else "—")
            행.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                esc(row["이름"]), row["카드"], row["비용"], row["중앙"], row["자동"], 비싼))
            행 += ['<tr><td colspan="6">읽지 못함 — %s</td></tr>' % esc(x) for x in r["오류"]]
        parts.append('<section aria-labelledby="h-proj" class="panel sg-wrap"><h2 id="h-proj">프로젝트별</h2><table class="sg-t"><thead><tr>%s</tr></thead>'
                     "<tbody>%s</tbody></table></section>" % (
                         "".join("<th>%s</th>" % x for x in ("프로젝트", "카드", "비용", "카드당 중앙값", "자동 병합", "비싼 카드")), "".join(행)))

    box = lambda k, label, typ="text": '<label>%s <input type="%s" name="%s" value="%s"></label> ' % (
        label, typ, k, esc(v(k), quote=True))
    parts.append('<details class="sg-old"><summary>필터와 단계별 토큰 표</summary>'
                 '<form method="get" action="/signals"><p>%s%s%s%s<button type="submit">보기</button></p></form>'
                 "<p>기간은 카드의 갱신 날짜 기준이다. 시작한 적이 있는 카드만 센다.</p>"
                 % (box("p", "프로젝트"), box("sc", "시나리오"), box("from", "기간 시작", "date"), box("to", "끝", "date")))

    def 고리(프로젝트, 묶음, show, 글):
        q = {k: v(k) for k in ("sc", "from", "to", "period") if v(k)}
        q.update(p=프로젝트, b=묶음, show=show)
        return '<a href="/signals?%s">%s</a>' % (esc(urllib.parse.urlencode(q)), esc(str(글)))

    def 표(head, rows):
        return ("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
                % ("".join("<th>%s</th>" % esc(h) for h in head),
                   "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows)))
    for r in 결과:
        P = r["name"]
        parts.append("<h2>%s</h2>" % esc(P))
        parts += ["<p>읽지 못함 — %s</p>" % esc(x) for x in r["오류"]]
        if not r["묶음"]:
            parts.append("<p>기록 없음</p>")
        for 이름, 합 in r["묶음"].items():
            parts.append("<h4>%s</h4>" % esc(이름))
            rows = [[esc(st)] + [고리(P, 이름, "cost:" + st, x) for x in
                                ["%.2f" % d["cost"]] + ["{:,}".format(d["토큰"][k]) for k in TOKEN_KEYS]]
                    for st, d in sorted(합["단계"].items())]
            rows.append(["합계"] + [고리(P, 이름, "cost", x) for x in
                                  ["%.2f" % 합["비용"]] + ["{:,}".format(합["토큰"][k]) for k in TOKEN_KEYS]])
            parts.append(표(["단계", "비용", "입력", "캐시 만들기", "캐시 읽기", "출력"], rows))
            q = [[n, (고리(P, 이름, "rej:" + n, 합["판정"][n][0]) + "/" + 고리(P, 이름, "verdict:" + n, 합["판정"][n][1]))
                  if 합["판정"][n][1] else "없음"] for n in _판정_단계]
            q.append(["멈춤", 고리(P, 이름, "stop", 합["멈춤"])])
            q.append(["러너병합", (고리(P, 이름, "auto", 합["병합"][0]) + "/" + 고리(P, 이름, "merged", 합["병합"][1]))
                      if 합["병합"][1] else "없음"])
            q += [["기록 없음 · " + 글, 고리(P, 이름, "none:" + 키, 합["기록 없음"][신호])]
                  for 신호, 키, 글 in (("비용", "cost", "비용"), ("판정", "verdict", "판정"),
                                      ("멈춤", "stop", "멈춤"), ("병합", "merge", "병합"))]
            parts.append(표(["신호", "값"], q))
    parts.append("</details>")
    show = v("show")
    if _숫자이름.fullmatch(show):
        묶음 = v("b") or "전체"
        for r in 결과:
            names = (r["묶음"].get(묶음) or {}).get("카드", {}).get(show, [])
            parts.append("<h2>%s</h2>" % esc(r["name"]))
            if not names:
                parts.append("<p>해당 카드 없음</p>")
            for stem in names:
                file, title = r["제목"][stem]
                parts.append('<h3><a href="/p/%s/%s">%s</a></h3>' % (urllib.parse.quote(r["name"], safe=""),
                                                                    urllib.parse.quote(file, safe=""), esc(title)))
    틀 = FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>', '<a href="/">← %s</a>' % 화면이름["home"]).replace("<h1>%(name)s</h1>\n", "", 1)
    return (틀 % {"name": 화면이름["usage"], "body": "\n".join(parts)}).replace("</style>", _신호_CSS + "</style>", 1)


# ── 워크플로우 회고 화면 (ISSUE-ui-17-workflow-retro-2026-11-24) ──
# 단계·게이트·에이전트·러너가 어디서 사람 손과 시간과 돈을 새게 하나를 본다. 읽기만 한다 — 카드 만들기는 기존 `POST /p/<이름>/make-card` 길이다.
# 여섯 칸이 모두 같은 카드 묶음(시작한 적이 있는 카드, 기간은 머리말 `갱신`)에서 계산한다. 칸 5 만 변경 표 줄의 날짜로 건다.
# 멈춘 종류 이름·처방은 `bin/runner.py` 의 `STOP_KIND_RULES`·`stop_kind` 종류 이름의 사본이다 — 보드는 러너를 가져오지 못해(test_board_discipline D01) 바꿀 때 두 곳을 함께 고친다.
# 처방은 종류마다 할 일 한 문장이다(ISSUE-board-retro-stop-kinds-2026-12-02). 「기계 검사 실패」는 러너 07 게이트가 `stopKind` 로 직접 싣는다.
_멈춤_처방 = {"일시적 실패": "배차가 한 번 저절로 이어받는다 — 되풀이되면 단계 시간 상한과 기계 부하를 본다",
          "기계 검사 실패": "실행 폴더의 07 기계 검사 출력 파일에서 실패한 시험을 보고 이어받는다 — 부하 탓이면 그대로 다시 시도한다",
          "사람 결정": "카드의 정할 것에 답하고 이어받는다",
          "기준 가지 실패": "기준 가지에서 깨진 검사를 먼저 고치고 다시 인계한다",
          "시간 초과": "배차가 한 번 저절로 이어받는다 — 되풀이되면 그 단계의 시간 상한과 일의 크기를 본다",
          "병합 충돌": "기준 가지를 받아 충돌을 풀고 이어받는다 — 같은 파일이 되풀이되면 카드 시작점 겹침을 본다",
          "기존 시험 실패": "기준 가지에서도 실패하는 검사다 — 기준 가지를 먼저 고치고, 시험 이름을 못 가르는 검사면 출력 형식을 본다",
          "시험 증거 없음": "07 이 시험을 먼저 쓰고 커밋했는지 본다 — 문서만 바뀐 카드는 이 관문을 면제받는다",
          "같은 지적 재발": "검증자 지적과 고친 결과를 함께 읽고 누가 맞는지 정한다",
          "범위 밖 파일 변경": "바뀐 파일을 되돌리고, 그 단계 지시나 검증자 규칙에서 막을 자리를 고친다",
          "산출물 형식 오류": "빈 절이나 못 읽은 판정 파일을 보고 틀이나 위임문을 고친다",
          "기타": "멈춘이유를 읽고, 되풀이되면 종류를 하나 더 가른다"}
# 자동 병합을 막은 까닭의 머리 — `bin/runner.py` 의 `merge_reasons`·`HUMAN_REASON`·`IRREVERSIBLE_HEAD` 글의 사본이다. 바꿀 때 두 곳을 함께 고친다.
_막은_까닭_머리 = ("보호 경로를 건드렸다", "반려가 있었다", "크기가 S 가 아니다", "이어받은 실행이다", "사람 결정 미결이 있다", "되돌리기 어려운 변경")
_회고_절 = (("3", "3. 되풀이 신호", "되풀이 신호"), ("4", "4. 규칙 후보", "규칙 후보"),
          ("7", "7. 지표 제안", "지표 제안"), ("8", "8. 워크플로우 몫", "워크플로우 몫"))
_오래머묾_날 = 14           # 채택 뒤 이 날수를 넘겨 반영되지 않으면 경고 — 근거 없이 정한 값이라 한 곳에 둔다(03 답 Q7)
_아는_지표 = {"첫 통과율": "첫 통과율", "자동 병합": "자동 병합", "멈춘 종류별 건수": "멈춘 종류", "회고 제안 연결 비율": "회고 제안", "사람 개입": "사람 개입"}
_변경표_경로 = os.path.join("workflows", "metrics", "워크플로우-변경.md")


def read_stop_kinds(project):
    """카드 파일 이력에서 러너가 쓴 `멈춘종류:` 값 — `({카드: {종류: 수}}, 오류 글)`. 빈 값(지움)은 세지 않고, 같은 카드·같은 작성 시각·같은 값은 한 번만 센다."""
    try:
        r = _전체_log(project, "--no-renames", "-p", "-U0", "--format=\x1e%at", "--", "docs/backlog", 앞=("-c", "core.quotepath=false"))
        if r.returncode != 0:
            return {}, "커밋 이력을 읽지 못했다"
        본 = set()
        out = {}
        for rec in r.stdout.split("\x1e")[1:]:
            때, _, 몸 = rec.partition("\n")
            카드 = None
            for line in 몸.splitlines():
                m = re.match(r"diff --git a/docs/backlog/(.+)\.md b/", line)
                if m:
                    카드 = m.group(1)
                elif 카드 and line.startswith("+멈춘종류:"):
                    값 = line[len("+멈춘종류:"):].strip()
                    if 값 and (카드, 때.strip(), 값) not in 본:
                        본.add((카드, 때.strip(), 값))
                        out.setdefault(카드, {})[값] = out.get(카드, {}).get(값, 0) + 1
        return out, ""
    except (OSError, subprocess.SubprocessError):
        return {}, "커밋 이력을 읽지 못했다"


def _막은_까닭(글):
    """`10-handoff.md` 의 `## 병합 판단` 절에서 자동 병합을 막은 까닭의 머리 목록. 절이 없으면 None(기록 없음), 까닭이 없으면 빈 목록."""
    항목 = _절_항목(글 or "", "병합 판단")
    if 항목 is None:
        return None
    머리들 = (t.split(":", 1)[0].strip() for t in 항목)
    return [x for x in 머리들 if x.startswith(_막은_까닭_머리)]


def _회고_제안_읽기(글):
    """회고 글의 3·4·7·8절 제안 줄 — `[(절 번호, 원문, 열쇠 또는 None)]`. 열쇠는 표 바로 아래 `열쇠: R-1 · R-2` 한 줄이고, 줄 수와 다르면 그 절의 열쇠는 모른다."""
    줄들 = 글.splitlines()
    out = []
    for 번호, 제목, _ in _회고_절:
        글들 = _절_항목(글, 제목)
        if not 글들:
            continue
        열쇠 = None
        시작 = next(i for i, l in enumerate(줄들) if l.strip() == "## " + 제목)
        for l in 줄들[시작 + 1:]:
            if re.match(r"#{1,6} ", l):
                break
            if l.strip().startswith("열쇠:"):
                열쇠 = re.findall(r"R-\d+", l)
        if 열쇠 is not None and len(열쇠) != len(글들):
            열쇠 = None
        out += [(번호, t, 열쇠[i] if 열쇠 else None) for i, t in enumerate(글들)]
    return out


def _제안_묶기(회고들):
    """`[(회고한 카드, 날짜, 제안 줄들[, {프로젝트, 폴더}])]` → 같은 원문끼리 묶은 `[{원문, 절, 근거수(서로 다른 회고 카드 수), 새로나옴(가장 이른 날짜), 출처: [(카드, 열쇠)],
    프로젝트수, 마지막(가장 늦은 날짜), 상세: [{프로젝트, 폴더, 카드, 열쇠, 날, 원문}]}]`. 넷째 칸(메타)이 없으면 상세의 프로젝트·폴더는 None 이다."""
    묶음 = {}
    for 카드, 날짜, 줄들, *메 in 회고들:
        메 = 메[0] if 메 else {}
        for 절, 원문, 열쇠 in 줄들:
            z = 묶음.setdefault(원문, {"원문": 원문, "절": 절, "근거수": 0, "새로나옴": 날짜, "마지막": 날짜, "출처": [], "카드들": set(), "상세": []})
            z["카드들"].add(카드)
            z["새로나옴"] = min(z["새로나옴"], 날짜)
            z["마지막"] = max(z["마지막"], 날짜)
            if (카드, 열쇠) not in z["출처"]:
                z["출처"].append((카드, 열쇠))
            상세 = {"프로젝트": 메.get("프로젝트"), "폴더": 메.get("폴더"), "카드": 카드, "열쇠": 열쇠, "날": 날짜, "원문": 원문}
            if not any((x["프로젝트"], x["폴더"], x["열쇠"]) == (상세["프로젝트"], 상세["폴더"], 열쇠) for x in z["상세"]):
                z["상세"].append(상세)
    for z in 묶음.values():
        z["근거수"] = len(z.pop("카드들"))
        z["프로젝트수"] = len({x["프로젝트"] for x in z["상세"]})
    return list(묶음.values())


# ── 회고 검토 기록과 보관함 (ISSUE-board-retro-review-archive-2026-12-02) ──
# 검토 기록은 hq 저장소 `docs/retro/reviewed.jsonl` — 한 줄이 제안 하나(출처 = 프로젝트·실행 폴더·제안 열쇠)의 판정이다. 회고 문장은 적지 않는다.
# 덧붙이기만 하고 같은 출처는 마지막 줄이 이긴다. 쓰는 길은 판정 단추(`retro-review`)와 처음 채우기 명령(`--회고검토-채우기`) 둘이다.
검토_경로 = "docs/retro/reviewed.jsonl"
검토_판정 = ("반영함", "작게 반영", "넘김", "지켜봄")
_검토_필수 = ("프로젝트", "폴더", "열쇠", "날", "판정")
_검토_선택 = ("까닭", "묶음", "이음")


def 검토_줄_검사(d):
    """검토 기록 한 줄(사전)이 쓸 수 있는 모양인가 — 틀린 까닭 하나, 맞으면 빈 글. 판정 단추와 처음 채우기 명령이 함께 쓴다."""
    if not isinstance(d, dict):
        return "JSON 객체가 아니다"
    for k in _검토_필수:
        if not isinstance(d.get(k), str) or not d[k].strip():
            return "필수 칸 「%s」 이 비었다" % k
    if d["판정"] not in 검토_판정:
        return "판정은 %s 중 하나여야 한다 — %s" % ("·".join(검토_판정), d["판정"])
    if not _날짜(d["날"]):
        return "날은 YYYY-MM-DD 여야 한다 — %s" % d["날"]
    if d["판정"] == "넘김" and not str(d.get("까닭") or "").strip():
        return "넘김은 까닭이 있어야 한다"
    for k in _검토_선택:
        if k in d and not isinstance(d[k], str):
            return "칸 「%s」 은 글이어야 한다" % k
    return ""


def 검토_줄_글(d):
    """검토 기록 한 줄의 글 — 필수 다섯과 값이 있는 선택 칸만, 정해진 차례로."""
    return json.dumps({k: d[k] for k in _검토_필수 + _검토_선택 if k in d and (k in _검토_필수 or str(d[k]).strip())}, ensure_ascii=False)


def 검토_읽기(글):
    """검토 기록 글 → `{"기록": {(프로젝트, 폴더, 열쇠): 줄 사전}, "건너뜀": n}`. 글이 None(파일 없음)이면 빈 기록.
    JSON 이 아니거나 필수 칸이 빠진 줄은 건너뛰어 센다(빈 줄은 세지 않는다). 같은 출처는 마지막 줄이 이긴다."""
    기록, 건너뜀 = {}, 0
    for l in (글 or "").splitlines():
        if not l.strip():
            continue
        try:
            d = json.loads(l)
        except ValueError:
            건너뜀 += 1
            continue
        if not isinstance(d, dict) or any(not isinstance(d.get(k), str) or not d[k].strip() for k in _검토_필수):
            건너뜀 += 1
            continue
        기록[(d["프로젝트"], d["폴더"], d["열쇠"])] = d
    return {"기록": 기록, "건너뜀": 건너뜀}


def 검토_입히기(제안들, 기록, 채택):
    """`_제안_진행` 의 묶음들에 검토 기록을 입힌다 — 묶음 이름이 같은 묶음끼리 합치고(FN-03), 출처마다 판정을 붙이고(FN-04),
    「반영 뒤 재발」을 가린 뒤(FN-05) 재발 → 프로젝트 수 → 카드 수 → 마지막 날 차례로 늘어놓는다. 묶음마다 더하는 칸:
    `묶음이름`(없으면 빈 글)·`원문들`·`출처상태: [{프로젝트, 폴더, 열쇠, 날, 카드, 원문, 판정(미검토면 None), 까닭, 검토날, 이음}]`·`미검토수`·`재발`."""
    채택표 = {}
    for c in 채택:
        m = re.fullmatch(r"(\S+)\s+(R-\d+)", (c.get("회고제안") or "").strip())
        if m:
            채택표.setdefault((m.group(1), m.group(2)), c["file"].removesuffix(".md"))
    글 = lambda d, k: str(d.get(k) or "").strip()          # noqa: E731 — 손으로 고친 줄의 선택 칸이 글이 아니어도 화면이 죽지 않게
    이름 = lambda z: next((글(기록[k], "묶음") for k in ((x["프로젝트"], x["폴더"], x["열쇠"]) for x in z["상세"])   # noqa: E731
                          if k in 기록 and 글(기록[k], "묶음")), "")
    합친, 차례 = {}, []
    for z in 제안들:
        n = 이름(z)
        if n and n in 합친:
            y = 합친[n]
            y["원문들"].append(z["원문"])
            y["상세"] += [x for x in z["상세"] if x not in y["상세"]]
            y["출처"] += [s for s in z["출처"] if s not in y["출처"]]
            y["새로나옴"], y["마지막"] = min(y["새로나옴"], z["새로나옴"]), max(y["마지막"], z["마지막"])
            for k in ("반영", "효과", "경고"):
                y[k] = y[k] or z[k]
            y["채택"] = y["채택"] or z["채택"]
            continue
        y = dict(z, 묶음이름=n, 원문들=[z["원문"]], 상세=list(z["상세"]), 출처=list(z["출처"]))
        if n:
            y["원문"] = n
            합친[n] = y
        차례.append(y)
    for y in 차례:
        y["근거수"] = len({x["카드"] for x in y["상세"]})
        y["프로젝트수"] = len({x["프로젝트"] for x in y["상세"]})
        상태 = []
        for x in y["상세"]:
            d = 기록.get((x["프로젝트"], x["폴더"], x["열쇠"]))
            판정, 까닭, 검토날, 이음 = None, "", "", ""
            if d:
                판정, 까닭, 검토날, 이음 = d["판정"], 글(d, "까닭"), d["날"], 글(d, "이음")
            elif (x["카드"], x["열쇠"]) in 채택표:
                이음 = 채택표[(x["카드"], x["열쇠"])]
                판정 = "반영함(%s)" % 이음
            상태.append(dict(x, 판정=판정, 까닭=까닭, 검토날=검토날, 이음=이음))
        y["출처상태"] = 상태
        y["미검토수"] = sum(1 for s in 상태 if s["판정"] is None)
        반영날 = [s["검토날"] for s in 상태 if s["판정"] in ("반영함", "작게 반영") and s["검토날"]]
        y["재발"] = bool(반영날) and any(s["판정"] is None and s["날"] > min(반영날) for s in 상태)
    return sorted(차례, key=lambda y: (not y["재발"], -y["프로젝트수"], -y["근거수"], _역순(y["마지막"])))


def _역순(글):
    """날짜 글을 늦은 것이 앞에 오는 정렬 열쇠로."""
    return [-ord(ch) for ch in 글 or ""]


def _제안_진행(제안들, 카드들, 변경, 오늘):
    """제안 줄마다 채택(그 제안을 머리말 `회고제안:` 으로 가리킨 카드)·반영(그 카드 완료)·효과 확인(변경 표 줄이 그 카드를 가리키고 판정이 「—」이 아님)·경고(채택 뒤 오래 반영 안 됨)."""
    채택표 = {}
    for c in 카드들:
        m = re.fullmatch(r"(\S+)\s+(R-\d+)", (c.get("회고제안") or "").strip())
        if m:
            채택표.setdefault((m.group(1), m.group(2)), c)
    out = []
    for z in 제안들:
        c = next((채택표[s] for s in z["출처"] if s in 채택표), None)
        stem = c["file"].removesuffix(".md") if c else None
        반영 = bool(c) and c["상태"] == "완료"
        효과 = bool(c) and any(stem in x["변경"] and x["판정"] != "—" for x in 변경)
        경고 = False
        if c and not 반영:
            m = re.search(r"(\d{4}-\d{2}-\d{2})$", stem)
            날 = m.group(1) if m else c.get("갱신", "")
            경고 = _날짜(날) and (오늘 - dt.datetime.strptime(날, "%Y-%m-%d").date()).days > _오래머묾_날
        out.append(dict(z, 채택=stem, 반영=반영, 효과=효과, 경고=bool(경고)))
    return out


def _변경표_읽기(글):
    """변경 표의 줄 — `([{날짜, 변경, 지표, 기대, 아는지표}], 건너뛴 줄 수)`. 네 칸이 아닌 줄은 건너뛴다."""
    줄들, 건너뜀 = [], 0
    for l in 글.splitlines():
        if not l.strip().startswith("|") or _표_줄.match(l.strip()):
            continue
        칸 = [c.strip() for c in l.strip().strip("|").split("|")]
        if 칸[0] == "날짜":
            continue
        if len(칸) != 4:
            건너뜀 += 1
            continue
        아는 = [이름 for 조각 in 칸[2].split(" · ") for 이름, 낱말 in _아는_지표.items() if 낱말 in 조각]
        줄들.append({"날짜": 칸[0], "변경": 칸[1], "지표": 칸[2], "기대": 칸[3], "아는지표": 아는})
    return 줄들, 건너뜀


def _수치(글):
    m = re.search(r"-?\d+(?:\.\d+)?", str(글))
    return float(m.group()) if m else None


def _판정(전, 뒤, 기대):
    """기대 방향과 전·뒤 값만 본다(문턱 없음) — 기대대로·반대로·변화 없음, 계산할 수 없으면 「—」."""
    a, c = _수치(전), _수치(뒤)
    낮을수록 = True if "줄" in 기대 else False if ("늘" in 기대 or "오르" in 기대) else None
    if a is None or c is None or 낮을수록 is None:
        return "—"
    if a == c:
        return "변화 없음"
    return "기대대로" if (c < a) == 낮을수록 else "반대로"


def _병합_찾기(project):
    """병합 커밋 제목에서 `{카드: (누가, 병합 커밋)}` — 러너가 있으면 러너. 못 읽으면 OSError."""
    r = _전체_log(project, "--merges", "--format=%H" + _구분 + "%s")
    if r.returncode != 0:
        raise OSError("커밋 이력을 읽지 못했다")
    out = {}
    for line in r.stdout.splitlines():
        sha, _, 제목 = line.partition(_구분)
        누가 = _병합_누가(제목)
        if 누가 and (누가[1] not in out or (누가[0] == "러너" and out[누가[1]][0] != "러너")):
            out[누가[1]] = (누가[0], sha)
    return out


def _손으로_고친(project, 병합):
    """병합 커밋 가지의 꼬리표 달린 마지막 커밋 뒤에 쌓인 꼬리표 없는 병합 아닌 커밋 수 — 러너가 마지막 단계를 커밋한 뒤 사람이 고친 것. 못 읽으면 None."""
    def 읽기():
        r = _git_읽기(project, "log", "--topo-order", "--no-merges", "--format=\x1e%H" + _구분 + "%(trailers:key=Loop-Issue,valueonly)",
                      "%s^1..%s^2" % (병합, 병합))
        if r.returncode != 0:
            return None, False
        n = 0
        for rec in r.stdout.split("\x1e")[1:]:
            if rec.partition(_구분)[2].strip():
                break
            n += 1
        return n, True
    return _불변값(("손", os.path.abspath(project), 병합), 읽기)


def _회고_맥락(item):
    """프로젝트 하나를 한 번 읽은 것 — 카드 목록·멈춘종류 이력·병합·소각된 실행. 못 읽으면 예외."""
    path = item["path"]
    backlog = os.path.join(path, "docs", "backlog")
    if not os.path.isdir(backlog):
        raise OSError("작업목록 폴더를 읽지 못했다: %s" % backlog)
    cards = merge_cards(read_cards(backlog), REMOTE.get(os.path.abspath(path)), item.get("기기", ""))
    stops, 오류 = read_stop_kinds(path)
    if 오류:
        raise OSError(오류)
    소각 = {}
    for sha, stem, names in _소각_로그(path):
        폴더들 = {}
        for n in names:
            m = re.fullmatch(r"\.workflow/([^/]+)/(.+)", n)
            if m:
                폴더들.setdefault(m.group(1), []).append(m.group(2))
        for 폴더, 파일 in sorted(폴더들.items()):
            소각.setdefault(stem, []).append({"sha": sha, "폴더": 폴더, "파일": 파일})
    for rs in 소각.values():
        rs.sort(key=lambda r: r["폴더"])
    채택 = []
    for c in cards:                          # 채택은 시작하지 않은 카드의 머리말도 센다
        try:
            fm = front_matter(os.path.join(backlog, c["file"]))
        except (OSError, UnicodeDecodeError):
            fm = {}
        채택.append({"file": c["file"], "상태": c["상태"], "갱신": c["갱신"], "회고제안": fm.get("회고제안", "")})
    return {"item": item, "path": path, "cards": cards, "stops": stops, "병합": _병합_찾기(path), "소각": 소각, "글": None, "메모": {}, "채택": 채택}


def _본문(ctx, 실행, 이름):
    """소각된 실행이 지운 산출물의 글 — 부모 커밋의 글이다(`git show <소각>^:<경로>` 와 같다). 한 프로젝트의 것을 git 한 번으로 읽는다."""
    if ctx["글"] is None:
        ctx["글"] = _묶음_읽기(ctx["path"], ["%s^:.workflow/%s/%s" % (r["sha"], r["폴더"], n)
                                             for rs in ctx["소각"].values() for r in rs for n in r["파일"]
                                             if n in ("11-retro.md", "10-handoff.md", "state.json")])
    return ctx["글"].get("%s^:.workflow/%s/%s" % (실행["sha"], 실행["폴더"], 이름))


def _카드_자료(ctx, c):
    """시작한 적이 있는 카드의 자료, 아니면 None."""
    if c["file"] in ctx["메모"]:
        return ctx["메모"][c["file"]]
    stem = c["file"].removesuffix(".md")
    h = read_card_history(ctx["path"], c["file"])
    d = None
    if (c.get("시작") or "").strip() or any(x[1].isdigit() for x in h["커밋"]):
        실행 = ctx["소각"].get(stem, [])
        병합 = ctx["병합"].get(stem)
        막은 = {}
        for r in 실행:
            for 까닭 in _막은_까닭(_본문(ctx, r, "10-handoff.md") or "") or []:
                막은[까닭] = 막은.get(까닭, 0) + 1
        d = {"카드": stem, "제목": c["title"], "file": c["file"], "갱신": c["갱신"], "크기": c.get("크기", ""), "h": h, "c": c, "ctx": ctx,
             "멈춤": ctx["stops"].get(stem, {}), "병합": 병합[0] if 병합 else "", "실행": 실행,
             "답": sum(1 for r in 실행 if "07-answers.md" in r["파일"]),
             "손커밋": _손으로_고친(ctx["path"], 병합[1]) if 병합 else None, "막은까닭": 막은}
    ctx["메모"][c["file"]] = d
    return d


def _카드들(ctx, cond):
    return [d for c in ctx["cards"] if _카드_쓸것(c, cond) for d in [_카드_자료(ctx, c)] if d]


def _지표(ds):
    """칸 1 의 지표 — 카드 묶음에서. 카드가 없으면 숫자는 모두 「—」."""
    n = len(ds)
    infos = [{"비용": sum(r["cost"] for r in d["h"]["단계"].values()), "크기": d["크기"], "갱신": d["갱신"],
              "반려": any(v["반려"] for v in d["h"]["판정수"].values()), "판정": any(v["판정"] for v in d["h"]["판정수"].values()),
              "병합": d["병합"]} for d in ds]
    s = signals_지표(infos, 0)
    넷 = {"사람 결정 멈춤": sum(d["멈춤"].get("사람 결정", 0) for d in ds), "07 답": sum(d["답"] for d in ds),
         "이어받기": sum(d["h"]["이어받은 실행"] for d in ds)}
    센 = [d for d in ds if d["손커밋"] is not None]
    넷["손으로 고친 커밋"] = sum(d["손커밋"] for d in 센) if 센 else None
    시간 = [x for x in (sum(r["ms"] for r in d["h"]["단계"].values()) for d in ds) if x > 0]
    막은 = {}
    for d in ds:
        for 까닭, 수 in d["막은까닭"].items():
            막은[까닭] = 막은.get(까닭, 0) + 수
    return {"개입": "%.1f" % (sum(v or 0 for v in 넷.values()) / n) if n else "—", "개입넷": 넷, "손커밋표본": (len(센), n),
            "통과": s["통과"], "통과수": s["통과수"], "자동": s["자동"], "자동수": s["자동수"], "막은까닭": 막은,
            "비용중앙": s["중앙"], "시간중앙": _걸린(statistics.median(시간)) if 시간 else "—"}


def _진하기(값, 가장):
    if not 값 or not 가장:
        return 0
    return min(3, int(-(-round(3 * 값 / 가장, 9) // 1)))


def _단계_표(ds):
    """칸 2 — 단계마다 반려율·평균 시간·예상 대비·이어받기·헛도는 회차와 진하기, 막힌 카드와 막힌 자리. 고른 카드 어디에도 자료가 없는 단계는 줄을 내지 않는다."""
    순서 = list(STAGE_NAME)
    단계들 = {st for d in ds for st in d["h"]["단계"]} | {st for d in ds for st, v in d["h"]["판정수"].items() if v["판정"]}
    줄들 = []
    for st in sorted(단계들, key=lambda x: (순서.index(x) if x in 순서 else len(순서), x)):
        판 = [d["h"]["판정수"].get(st) for d in ds if st in d["h"]["판정수"]]
        j, rj = sum(v["판정"] for v in 판), sum(v["반려"] for v in 판)
        ms = [d["h"]["단계"][st]["ms"] for d in ds if st in d["h"]["단계"] and d["h"]["단계"][st]["ms"] > 0]
        배 = []
        for d in ds:
            중앙 = d["ctx"] and read_size_medians(d["ctx"]["item"], d["ctx"]["cards"], d["c"])["단계"].get(st)
            row = d["h"]["단계"].get(st)
            if row and row["ms"] > 0 and 중앙:
                배.append(row["ms"] / 중앙)
        값 = {"반려율": (rj / j) if j else None, "평균": (sum(ms) / len(ms) / 60000) if ms else None,
             "예상대비": (sum(배) / len(배)) if 배 else None, "이어받기": sum(d["h"]["이어받은 실행 단계"].count(st) for d in ds),
             "헛돎": sum(1 for d in ds if st in d["h"]["단계"] and d["h"]["단계"][st]["runs"] > 1)}
        글 = {"반려율": _비율(rj, j), "평균": "%d분" % int(값["평균"] + 0.5) if ms else "—",
             "예상대비": "%.1f배" % 값["예상대비"] if 배 else "—", "이어받기": str(값["이어받기"]), "헛돎": str(값["헛돎"])}
        막힌, 자리 = [], {}
        for d in ds:
            row = d["h"]["단계"].get(st)
            반려, 이어 = d["h"]["판정수"].get(st, {}).get("반려", 0), d["h"]["이어받은 실행 단계"].count(st)
            runs = row["runs"] if row else 0
            # 막힌 카드는 반려나 헛돈 회차(이어받아 다시 돈 몫을 뺀 회차)가 있는 카드만 — 03 답 Q1
            if not 반려 and runs - 1 - 이어 < 1:
                continue
            조각 = [("반려", 반려), ("이어받기", 이어), ("회차", runs if runs > 1 else 0)]
            막힌.append((d["카드"], d["제목"], " · ".join("%s %d" % x for x in 조각 if x[1])))
            for r in d["실행"]:
                for 문장 in _절_항목(_본문(d["ctx"], r, "11-retro.md") or "", "2. 막힌 자리") or []:
                    칸 = 문장.split(" · ")
                    if 칸[0].strip().startswith(st):
                        자리.setdefault(칸[2].strip() if len(칸) > 2 else 문장, []).append((d["카드"], 문장))
        묶음 = sorted(({"where": k, "수": len(v), "줄": v} for k, v in 자리.items()), key=lambda g: -g["수"])
        줄들.append({"단계": st, "이름": STAGE_NAME.get(st, ""), "값": 값, "글": 글, "진하기": {}, "막힌카드": 막힌, "막힌자리": 묶음})
    for 열 in ("반려율", "평균", "예상대비", "이어받기", "헛돎"):
        가장 = max([z["값"][열] or 0 for z in 줄들] or [0])
        for z in 줄들:
            z["진하기"][열] = 0 if 열 == "예상대비" and (z["값"][열] or 0) <= 1.2 else _진하기(z["값"][열], 가장)
    return 줄들


def _회고_줄들(ctx, ds):
    """카드들의 소각된 실행 가운데 회고 글이 있는 것 — `[(카드, 날짜, 제안 줄들, {프로젝트, 폴더})]` 와 `{(카드, 원문): (프로젝트, 경로, 커밋, 종류)}`.
    열쇠를 모르는 제안 줄의 열쇠는 `<절 번호>#<그 절 표 안 순번>` 으로 채운다 — 검토 기록이 그 제안을 가리킬 수 있게."""
    out, 위치 = [], {}
    for d in ds:
        for r in d["실행"]:
            글 = _본문(ctx, r, "11-retro.md")
            if not 글:
                continue
            줄들, 순번 = [], {}
            for 절, 원문, 열쇠 in _회고_제안_읽기(글):
                순번[절] = 순번.get(절, 0) + 1
                줄들.append((절, 원문, 열쇠 or "%s#%d" % (절, 순번[절])))
            날 = re.search(r"(\d{4}-\d{2}-\d{2})$", r["폴더"])
            out.append((d["카드"], 날.group(1) if 날 else "", 줄들, {"프로젝트": ctx["item"]["name"], "폴더": r["폴더"]}))
            for 절, 원문, _ in 줄들:
                위치.setdefault((d["카드"], 원문), (ctx["item"]["name"], ".workflow/%s/11-retro.md" % r["폴더"], r["sha"],
                                                 next(t for n, _, t in _회고_절 if n == 절)))
    return out, 위치


def _회고_요약(글):
    """칸 6 의 요약 — 회고 4절(규칙 후보)·8절(워크플로우 몫) 줄. `{"규칙": [원문], "몫": [원문]}`, 글이 없으면 None."""
    if 글 is None:
        return None
    줄들 = _회고_제안_읽기(글)
    return {"규칙": [t for n, t, _ in 줄들 if n == "4"], "몫": [t for n, t, _ in 줄들 if n == "8"]}


def _구간_값(ctx, 구간, 이름, 캐시):
    """변경 표 줄의 전·뒤 값 — 그 프로젝트의 시작한 카드 가운데 `갱신` 날짜가 구간에 드는 것으로 칸 1·3·4 와 같은 규칙으로 센다."""
    if 구간 not in 캐시:
        ds = _카드들(ctx, {"시나리오": "", "기능": "", "기기": "", "시작": 구간[0], "끝": 구간[1]})
        회고들, _ = _회고_줄들(ctx, ds)
        진행 = _제안_진행(_제안_묶기(회고들), ctx["채택"], [], dt.date.today())
        캐시[구간] = (ds, _지표(ds), 진행)
    ds, m, 진행 = 캐시[구간]
    if not ds:
        return "—"
    if 이름 == "첫 통과율":
        return m["통과"]
    if 이름 == "자동 병합":
        return m["자동"]
    if 이름 == "사람 개입":
        return m["개입"]
    if 이름 == "멈춘 종류별 건수":
        return str(sum(sum(d["멈춤"].values()) for d in ds))
    return _비율(sum(1 for x in 진행 if x["채택"]), len(진행))


def _변경_칸(ctx, 시작, 끝):
    """칸 5 — 변경 표 줄 가운데 날짜가 기간 안인 것에 전·뒤 값과 판정을 단다. 파일이 없으면 줄이 없다."""
    try:
        with open(os.path.join(ctx["path"], _변경표_경로), encoding="utf-8") as f:
            줄들, 건너뜀 = _변경표_읽기(f.read())
    except (OSError, UnicodeDecodeError):
        return [], 0
    일수 = ((dt.datetime.strptime(끝, "%Y-%m-%d") - dt.datetime.strptime(시작, "%Y-%m-%d")).days + 1) if 시작 and 끝 and _날짜(시작) and _날짜(끝) else None
    캐시, out = {}, []
    for x in 줄들:
        if not _날짜(x["날짜"]) or (시작 and x["날짜"] < 시작) or (끝 and x["날짜"] > 끝):
            continue
        전 = 뒤 = "—"
        if x["아는지표"] and 일수:
            날 = dt.datetime.strptime(x["날짜"], "%Y-%m-%d").date()
            이름 = x["아는지표"][0]
            전 = _구간_값(ctx, ((날 - dt.timedelta(days=일수)).isoformat(), (날 - dt.timedelta(days=1)).isoformat()), 이름, 캐시)
            뒤 = _구간_값(ctx, (날.isoformat(), (날 + dt.timedelta(days=일수 - 1)).isoformat()), 이름, 캐시)
        out.append(dict(x, 전=전, 뒤=뒤, 판정=_판정(전, 뒤, x["기대"]), 프로젝트=ctx["item"]["name"]))
    return out, 건너뜀


def _막힘_글(d):
    조각 = ["%s 반려 %d" % (st, v["반려"]) for st, v in d["h"]["판정수"].items() if v["반려"]]
    if d["h"]["이어받은 실행"]:
        조각.append("이어받기 %d" % d["h"]["이어받은 실행"])
    조각 += ["%s 멈춤 %d" % (k, n) for k, n in d["멈춤"].items() if n]
    return " · ".join(조각) or "막힘 없음"


def _비용_글(ctx, 실행):
    try:
        metrics = json.loads(_본문(ctx, 실행, "state.json") or "").get("metrics") or {}
        비용 = [v["cost"] for v in metrics.values() if isinstance(v, dict) and isinstance(v.get("cost"), (int, float))]
    except (ValueError, AttributeError):
        return "—"
    return _돈(sum(비용)) if 비용 else "—"


def _회고_빈것(items, qs):
    """칸이 모두 빈 회고 자료 — 읽기 전 틀이자 계산 중일 때 그리는 것."""
    g = lambda k: (qs.get(k) or [""])[0].strip()          # noqa: E731
    시작, 끝, 앞시작, 앞끝, 기간까닭 = signals_기간(g("period"), g("from"), g("to"), dt.date.today())
    return {"기간": (시작, 끝, 앞시작, 앞끝), "기간까닭": 기간까닭, "프로젝트들": [i["name"] for i in items], "오류": [], "지표": _지표([]), "앞지표": _지표([]),
            "단계": [], "멈춤": [], "제안": [], "변경": {"줄": [], "건너뜀": 0}, "회고": []}


@_한번_읽기()
def read_retro(items, qs):
    """`/retro` 의 자료 — `(자료, 까닭)`. 예외를 내지 않는다 — 못 읽은 프로젝트는 `자료["오류"]` 한 줄이 되고 나머지 칸은 그대로 낸다."""
    qs = _비용품질_인자(qs)
    자료 = _회고_빈것(items, qs)
    시작, 끝, 앞시작, 앞끝 = 자료["기간"]
    cond, 까닭 = _조건(qs)
    if 까닭:
        return 자료, 까닭
    현재, 앞, 변경, 채택, 회고들, 위치, 회고줄 = [], [], [], [], [], {}, []
    for item in items:
        if cond["프로젝트"] and item["name"] != cond["프로젝트"]:
            continue
        try:
            ctx = _회고_맥락(item)
            ds = _카드들(ctx, cond)
            앞ds = _카드들(ctx, dict(cond, 시작=앞시작, 끝=앞끝)) if 앞시작 else []
            줄, 건너뜀 = _변경_칸(ctx, 시작, 끝)
            회, 위 = _회고_줄들(ctx, ds)
            행 = [{"카드": d["카드"], "제목": d["제목"], "프로젝트": item["name"], "폴더": r["폴더"], "날짜": (re.search(r"(\d{4}-\d{2}-\d{2})$", r["폴더"]) or [None, ""])[1],
                  "커밋": r["sha"], "글": _본문(ctx, r, "11-retro.md"), "막힘": _막힘_글(d), "비용": _비용_글(ctx, r),
                  "경로": ".workflow/%s/11-retro.md" % r["폴더"], "요약": _회고_요약(_본문(ctx, r, "11-retro.md"))}
                 for d in ds for r in d["실행"]]
        except Exception as e:                       # 한 프로젝트의 실패가 다른 프로젝트 읽기를 막지 않는다
            자료["오류"].append("%s: 못 읽음 — %s" % (item["name"], str(e) or type(e).__name__))
            continue
        현재 += ds
        앞 += 앞ds
        변경 += 줄
        자료["변경"]["건너뜀"] += 건너뜀
        채택 += ctx["채택"]
        회고들 += 회
        위치.update(위)
        회고줄 += 행
    자료["지표"], 자료["앞지표"] = _지표(현재), _지표(앞)
    자료["단계"] = _단계_표(현재)
    종류 = {}
    for d in 현재:
        for k, n in d["멈춤"].items():
            z = 종류.setdefault(k, {"종류": k, "수": 0, "사례": [], "처방": _멈춤_처방.get(k, "분류 없음")})
            z["수"] += n
            if len(z["사례"]) < 3 and d["카드"] not in z["사례"]:
                z["사례"].append(d["카드"])
    자료["멈춤"] = sorted(종류.values(), key=lambda z: (-z["수"], z["종류"]))
    자료["변경"]["줄"] = 변경
    진행 = _제안_진행(_제안_묶기(회고들), 채택, 변경, dt.date.today())
    for z in 진행:
        카드, 열쇠 = z["출처"][0]
        프로젝트, 경로, 커밋, 종류_ = 위치.get((카드, z["원문"]), (None, None, None, None))
        z["종류"] = 종류_ or ""
        z["양식"] = ({"프로젝트": 프로젝트, "pick": 항목_열쇠(_항목(종류_, 카드, "11", z["새로나옴"], z["원문"], 경로, 커밋, "이력"))}
                   if not z["채택"] and 프로젝트 else None)
    검토 = _검토_자료(items)
    자료["검토"] = {k: 검토[k] for k in ("까닭", "건너뜀", "hq")}
    for z in 검토_입히기(진행, 검토["기록"], 채택):
        if z["양식"]:
            z["양식"] = dict(z["양식"], retro=next(("%s %s" % (x["카드"], x["열쇠"]) for x in z["상세"] if re.fullmatch(r"R-\d+", x["열쇠"] or "")), ""))
        자료["제안"].append(z)
    자료["회고"] = 회고줄
    return 자료, ""


def _검토_글(path):
    """hq 의 검토 기록 글 — `(글 또는 None(파일 없음), 못 읽은 까닭)`. 원격 끝이 있고 거울이 있으면 거울의 그 끝에서, 아니면 작업 사본에서 읽는다."""
    끝 = (REMOTE.get(os.path.abspath(path)) or {}).get("끝")
    거울 = _거울_경로(path)
    if 끝 and os.path.isdir(거울):
        r = _원격_git(거울, "-c", "core.quotepath=false", "ls-tree", "--name-only", 끝, "--", 검토_경로)
        if r.returncode:
            return None, _끝줄(r)
        if not r.stdout.strip():
            return None, ""
        r = _원격_git(거울, "show", "%s:%s" % (끝, 검토_경로))
        return (r.stdout, "") if r.returncode == 0 else (None, _끝줄(r))
    try:
        with open(os.path.join(path, 검토_경로), encoding="utf-8") as f:
            return f.read(), ""
    except FileNotFoundError:
        return None, ""
    except (OSError, UnicodeDecodeError) as e:
        return None, str(e) or type(e).__name__


def _검토_자료(items):
    """보는 목록의 hq 에서 읽은 검토 기록 — `{기록, 까닭: [안내 줄], 건너뜀, hq: 있음 여부}`. 예외를 내지 않는다.
    읽지 못하면 빈 기록이라 모든 제안이 미검토로 남는다(보관이 사라지는 쪽으로 실패하지 않는다)."""
    hq = next((i for i in items if i["name"] == "hq"), None)
    if hq is None:
        return {"기록": {}, "까닭": ["검토 기록을 읽을 hq 가 보는 목록에 없다"], "건너뜀": 0, "hq": False}
    try:
        글, 까닭 = _검토_글(hq["path"])
    except Exception as e:                           # noqa: BLE001 — 검토 기록이 회고 화면을 죽이지 않는다
        글, 까닭 = None, str(e) or type(e).__name__
    if 까닭:
        return {"기록": {}, "까닭": ["검토 기록을 읽지 못함 — %s" % 까닭], "건너뜀": 0, "hq": True}
    r = 검토_읽기(글)
    return {"기록": r["기록"], "까닭": ["검토 기록에서 형식이 다른 줄 %d개를 건너뜀" % r["건너뜀"]] if r["건너뜀"] else [], "건너뜀": r["건너뜀"], "hq": True}


_회고_CSS = """.rt-lv { display:inline-block; min-width:44px; padding:2px 6px; border-radius:4px; text-align:center; }
.rt-lv[data-lv="1"] { background:var(--soft); } .rt-lv[data-lv="2"] { background:var(--orange-bg); color:var(--orange); } .rt-lv[data-lv="3"] { background:var(--orange-line); color:var(--orange); }
.rt-head { display:grid; grid-template-columns:minmax(120px,1.4fr) repeat(5, minmax(70px,1fr)); gap:8px; font-size:12px; color:var(--dim); padding:6px 0; }
.stg > summary { display:grid; grid-template-columns:minmax(120px,1.4fr) repeat(5, minmax(70px,1fr)); gap:8px; align-items:center; cursor:pointer; padding:6px 0; }
.rt pre { white-space:pre-wrap; font-family:ui-monospace,Menlo,monospace; font-size:12px; overflow:auto; }
.rt-warn { color:var(--orange); font-weight:600; }
.rt-empty { color:var(--dim); font-size:13px; }
.rt-sub { font-size:12px; color:var(--dim); }
.sg-t form input { width:130px; }
.rt-fold > summary { cursor:pointer; padding:6px 0; }
"""


회고_반영중 = {}             # {출처 글: 올린 때(monotonic)} — 기다림을 넘겨 지난 값이 보일 동안 그 줄을 「반영 중」으로
회고_반영중_초 = 600


def render_retro(qs, 자료, 까닭, 낡음=None):
    """워크플로우 회고 화면 HTML. 칸마다 `<section class="panel" data-panel="n">`, 숫자 칸마다 `data-k`. 값은 모두 escape 한다."""
    esc = html.escape
    qs = _비용품질_인자(qs)
    v = lambda k: (qs.get(k) or [""])[0]          # noqa: E731
    눌림 = v("period") if v("period") in _신호_기간_이름 else ("week" if v("period") or not (v("from") or v("to")) else "")
    보기 = "보관함" if v("보기") == "보관함" else ""
    거른 = {k: v(k) for k in ("p",) if v(k)}
    if 보기:
        거른["보기"] = 보기
    단추 = "".join('<a href="/retro?%s" aria-pressed="%s">%s</a>' % (
        esc(urllib.parse.urlencode(dict(거른, period=k))), "true" if k == 눌림 else "false", 글) for k, 글 in _신호_기간_이름.items())
    고르개 = ('<form method="get" action="/retro"><select name="p" aria-label="프로젝트"><option value="">모든 프로젝트</option>%s</select>'
           '<input type="hidden" name="period" value="%s">%s<button type="submit">보기</button></form>'
           % ("".join('<option value="%s"%s>%s</option>' % (esc(n, quote=True), " selected" if n == v("p") else "", esc(n)) for n in 자료.get("프로젝트들", [])),
              esc(눌림 or "week", quote=True), '<input type="hidden" name="보기" value="보관함">' if 보기 else ""))
    기간인자 = {k: v(k) for k in ("p",) if v(k)}
    기간인자.update({"period": 눌림} if 눌림 else {k: v(k) for k in ("from", "to") if v(k)})
    parts = ['<div class="sg-top"><h1>%s</h1><div class="sg-pg" role="group" aria-label="기간">%s</div>%s'
             '<span class="sg-hint">기간을 바꾸면 여섯 칸이 모두 바뀐다</span></div>' % (esc(화면이름["retro"]), 단추, 고르개)]
    if 낡음:
        parts.append('<p class="sg-hint" data-k="계산중">%s</p>' % esc(낡음_글(낡음)))
    if 까닭 or 자료.get("기간까닭"):
        parts.append("<p>%s</p>" % esc(까닭 or 자료["기간까닭"]))
    parts += ['<p class="sg-hint">%s</p>' % esc(x) for x in 자료.get("오류", [])]
    비었음 = '<p class="rt-empty">기록이 아직 없음</p>'

    def 칸(번호, 제목, 본문):
        return '<section class="panel" data-panel="%d"><div class="ph"><h2>%s</h2></div><div class="sg-in">%s</div></section>' % (번호, esc(제목), 본문)

    # 1. 핵심 지표
    m, 앞 = 자료["지표"], 자료["앞지표"]
    넷 = m["개입넷"]
    칸글 = lambda x: "—" if x is None else str(x)          # noqa: E731
    타일 = [("개입", "카드당 사람 개입", "사람 결정 멈춤 %s · 07 답 %s · 이어받기 %s · 손으로 고친 커밋 %s" % tuple(칸글(넷[k]) for k in ("사람 결정 멈춤", "07 답", "이어받기", "손으로 고친 커밋"))),
          ("통과", "첫 통과율", m["통과수"]),
          ("자동", "자동 병합 비율", "막은 까닭: " + (", ".join("%s %d" % x for x in m["막은까닭"].items()) or "—")),
          ("비용", "카드당 비용 중앙값", "")]
    칸1 = ['<div class="tiles sg-k">']
    for 열쇠, 이름, 아래 in 타일:
        값, 앞값 = (m["비용중앙"], 앞["비용중앙"]) if 열쇠 == "비용" else (m[열쇠], 앞[열쇠])
        부 = esc(아래) + ('카드당 걸린 시간 중앙값 <span data-k="지표:시간">%s</span> (직전 <span data-k="앞:시간">%s</span>)' % (esc(m["시간중앙"]), esc(앞["시간중앙"])) if 열쇠 == "비용" else "")
        칸1.append('<div class="tile"><div class="lb">%s</div><div class="v" data-k="지표:%s">%s</div><div class="sub">%s</div>'
                 '<div class="sub">직전 기간 <span data-k="앞:%s">%s</span></div></div>' % (esc(이름), 열쇠, esc(값), 부, 열쇠, esc(앞값)))
    칸1.append("</div>")
    if m["손커밋표본"][1]:
        칸1.append('<p class="rt-sub">손으로 고친 커밋: 카드 %d장 가운데 병합된 %d장만 센다</p>' % (m["손커밋표본"][1], m["손커밋표본"][0]))
    # 2. 단계별 표
    열 = (("반려율", "반려율"), ("평균", "평균 시간"), ("예상대비", "예상 대비"), ("이어받기", "이어받기"), ("헛돎", "헛도는 회차"))
    칸2 = ""
    if 자료["단계"]:
        칸2 = '<div class="rt-head"><span>단계</span>%s</div>' % "".join("<span>%s</span>" % esc(n) for _, n in 열)
        for z in 자료["단계"]:
            칸들 = "".join('<span class="rt-lv" data-k="%s" data-lv="%d">%s</span>' % (
                esc("단계:%s:%s" % (z["단계"], k), quote=True), z["진하기"][k], esc(z["글"][k])) for k, _ in 열)
            막힌 = "".join("<li>%s %s — %s</li>" % (esc(c), esc(t), esc(why)) for c, t, why in z["막힌카드"]) or "<li>막힌 카드 없음</li>"
            자리 = "".join("<li>%s — %d건<ul>%s</ul></li>" % (esc(g["where"]), g["수"], "".join(
                "<li>%s — %s</li>" % (esc(c), esc(s)) for c, s in g["줄"])) for g in z["막힌자리"]) or "<li>기록이 아직 없음</li>"
            칸2 += ('<details class="stg" data-st="%s"><summary><b>%s %s</b>%s</summary><p class="rt-sub">막힌 카드</p><ul>%s</ul>'
                  '<p class="rt-sub">막힌 자리</p><ul>%s</ul></details>' % (esc(z["단계"], quote=True), esc(z["단계"]), esc(z["이름"]), 칸들, 막힌, 자리))
    # 3. 멈춤 원인
    칸3 = ""
    if 자료["멈춤"]:
        칸3 = ("<table class=\"sg-t\"><thead><tr><th>종류</th><th>수</th><th>사례</th><th>처방</th></tr></thead><tbody>%s</tbody></table>" % "".join(
            '<tr><td>%s</td><td data-k="%s">%d</td><td>%s</td><td data-k="%s">%s</td></tr>' % (
                esc(z["종류"]), esc("멈춤:%s:수" % z["종류"], quote=True), z["수"], esc(", ".join(z["사례"])),
                esc("멈춤:%s:처방" % z["종류"], quote=True), esc(z["처방"])) for z in 자료["멈춤"]))
    # 4. 반복 지적에서 규칙까지 — 기본은 미검토 묶음, 「보관함」은 검토 기록에 있거나 카드로 이어진 묶음
    칸4 = ""
    if 자료["제안"]:
        검토 = 자료.get("검토") or {"까닭": [], "hq": False}
        미검토 = [z for z in 자료["제안"] if z["미검토수"]]
        보관 = [z for z in 자료["제안"] if not z["미검토수"]]
        고리 = lambda 값, 글, n: '<a href="/retro?%s" aria-pressed="%s">%s %d</a>' % (          # noqa: E731
            esc(urllib.parse.urlencode(dict(기간인자, **({"보기": 값} if 값 else {})))), "true" if 보기 == 값 else "false", 글, n)
        칸4 = '<div class="sg-pg" role="group" aria-label="검토">%s%s</div>' % (고리("", "미검토", len(미검토)), 고리("보관함", "보관함", len(보관)))
        칸4 += "".join('<p class="rt-sub">%s</p>' % esc(x) for x in 검토["까닭"])

        def 제목칸(z):
            글 = esc(z["원문"]) + (' <span class="rt-warn">반영 뒤 재발</span>' if z.get("재발") else "")
            if z["묶음이름"]:
                글 = "<b>%s</b><ul>%s</ul>" % (글, "".join("<li>%s</li>" % esc(t) for t in z["원문들"]))
            return 글

        def 줄_값(z):
            양식 = z.get("양식") or {}
            d = {"n": z["미검토수"], "src": ["\x1f".join((s["프로젝트"] or "", s["폴더"] or "", s["열쇠"] or "")) for s in z["출처상태"] if s["판정"] is None]}
            if z["묶음이름"]:
                d["bundle"] = z["묶음이름"]
            if 양식:
                d.update({"p": 양식["프로젝트"], "pick": 양식["pick"]}, **({"retro": 양식["retro"]} if 양식.get("retro") else {}))
            return d

        if not 보기:
            행 = []
            지금 = time.monotonic()
            반영중 = {k for k, t in 회고_반영중.items() if 지금 - t < 회고_반영중_초} if 낡음 else set()
            for z in 미검토:
                만들기 = '<details class="rt-act" data-act="make"><summary>카드로 만들기</summary></details>' if z.get("양식") else "—"
                판정 = '<td><details class="rt-act" data-act="review"><summary>넘김·지켜봄</summary></details></td>' if 검토["hq"] else ""
                d = 줄_값(z)
                if 반영중 and set(d["src"]) <= 반영중:
                    판정 = '<td><span class="rt-sub" data-k="반영중">반영 중</span></td>'
                    만들기 = "—"
                행.append('<tr data-rt="%s"><td>%s</td><td>%d</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s%s</td><td>%s</td>%s</tr>' % (
                    esc(json.dumps(d, ensure_ascii=False), quote=True), 제목칸(z), z["근거수"], z["프로젝트수"], esc(z["새로나옴"]), esc(z["마지막"]), esc("미검토 %d / 전체 %d" % (z["미검토수"], len(z["출처상태"]))),
                    esc(z["채택"] or "—"), "예" if z["반영"] else "—", "예" if z["효과"] else "—",
                    ' <span class="rt-warn">오래 머묾</span>' if z["경고"] else "", 만들기, 판정))
            if 행:          # 기본은 접어 둔다 — 머리줄의 건수로 양을 본다
                칸4 += ('<details class="rt-fold"><summary>미검토 제안 %d건</summary>'
                       "<table class=\"sg-t\"><thead><tr><th>제안</th><th>카드 수</th><th>프로젝트 수</th><th>처음</th><th>마지막</th><th>검토</th><th>채택</th><th>반영</th>"
                       "<th>효과 확인</th><th>카드로 만들기</th>%s</tr></thead><tbody>%s</tbody></table></details>" % (len(행), "<th>판정</th>" if 검토["hq"] else "", "".join(행)))
            else:
                칸4 += '<p class="rt-empty">미검토 제안 없음 — 보관함 %d건</p>' % len(보관)
        else:
            거름 = v("판정") if v("판정") in 검토_판정 else ""
            칸4 += '<div class="sg-pg" role="group" aria-label="판정">%s</div>' % "".join(
                '<a href="/retro?%s" aria-pressed="%s">%s</a>' % (esc(urllib.parse.urlencode(dict(기간인자, 보기="보관함", **({"판정": k} if k else {})))),
                                                               "true" if k == 거름 else "false", esc(k or "모두")) for k in ("",) + 검토_판정)
            고른 = [z for z in 보관 if not 거름 or any((x["판정"] or "").startswith(거름) for x in z["출처상태"])]
            모음 = lambda z, k: " · ".join(dict.fromkeys(str(x[k]) for x in z["출처상태"] if x[k])) or "—"      # noqa: E731
            행 = ["<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%d</td><td>%d</td><td>%s</td><td>%s</td></tr>" % (
                제목칸(z), esc(모음(z, "판정")), esc(모음(z, "검토날")), esc(모음(z, "이음")), esc(모음(z, "까닭")), z["근거수"], z["프로젝트수"],
                esc(z["새로나옴"]), esc(z["마지막"])) for z in 고른]
            if 행:
                칸4 += ("<table class=\"sg-t\"><thead><tr><th>제안</th><th>판정</th><th>검토한 날</th><th>이은 카드나 기록</th><th>까닭</th><th>카드 수</th>"
                       "<th>프로젝트 수</th><th>처음</th><th>마지막</th></tr></thead><tbody>%s</tbody></table>" % "".join(행))
            else:
                칸4 += '<p class="rt-empty">%s</p>' % ("이 판정의 보관 제안 없음" if 보관 else "보관한 제안이 아직 없음")
    # 5. 바꾼 것의 효과
    칸5 = ""
    if 자료["변경"]["줄"]:
        행 = []
        for i, x in enumerate(자료["변경"]["줄"], 1):
            행.append('<tr><td>%s</td><td>%s</td><td data-k="변경:%d:지표">%s</td><td>%s</td>%s</tr>' % (
                esc(x["날짜"]), esc(x["변경"]), i, esc("지표 미정" if x["지표"].strip() in ("", "—") else x["지표"]), esc(x["기대"]),
                "".join('<td data-k="변경:%d:%s">%s</td>' % (i, k, esc(x[k])) for k in ("전", "뒤", "판정"))))
        칸5 = ("<table class=\"sg-t\"><thead><tr><th>날짜</th><th>변경</th><th>겨냥한 지표</th><th>기대 방향</th><th>전</th><th>뒤</th><th>판정</th></tr></thead>"
             "<tbody>%s</tbody></table>" % "".join(행))
    if 자료["변경"]["건너뜀"]:
        칸5 += '<p class="rt-sub">형식이 다른 줄 %d개를 건너뜀</p>' % 자료["변경"]["건너뜀"]
    # 6. 이 기간의 회고
    칸6 = ""
    for x in 자료["회고"]:
        요약 = x.get("요약")
        본문, 요약글 = 비었음, ""
        if x["글"] is not None:
            요약 = 요약 or {"규칙": [], "몫": []}
            줄 = ["<li>규칙 후보: %s</li>" % esc(t) for t in 요약["규칙"]] + ["<li>워크플로우 몫: %s</li>" % esc(t) for t in 요약["몫"]]
            본문 = '%s<details class="rt-src" data-src="%s"><summary>원문</summary><pre></pre></details>' % (
                "<ul>%s</ul>" % "".join(줄) if 줄 else "", esc(회고_원문_주소(x["프로젝트"], x["커밋"], x["폴더"]), quote=True))
            요약글 = ' <span data-k="%s">%s</span> <code>%s</code>' % (esc("회고:%s:요약" % x["카드"], quote=True),
                                                                   esc("규칙 후보 %d줄 · 워크플로우 몫 %d줄" % (len(요약["규칙"]), len(요약["몫"]))), esc(x.get("경로", "")))
        칸6 += ('<details class="rt"><summary><b>%s</b> %s %s <code>%s</code> <span data-k="%s">%s</span> <span data-k="%s">%s</span>%s</summary>%s</details>' % (
            esc(x["제목"]), esc(x["카드"]), esc(x["날짜"]), esc(x["커밋"][:7]), esc("회고:%s:막힘" % x["카드"], quote=True), esc(x["막힘"]),
            esc("회고:%s:비용" % x["카드"], quote=True), esc(x["비용"]), 요약글, 본문))
    if 칸6:              # 기본은 접어 둔다 — 머리줄의 개수로 양을 본다
        칸6 = '<details class="rt-fold"><summary>이 기간의 회고 %d개</summary>%s</details>' % (len(자료["회고"]), 칸6)
    칸들 = [("핵심 지표", "".join(칸1)), ("단계별 표", 칸2), ("멈춤 원인", 칸3),
          ("반복 지적에서 규칙까지", 칸4), ("바꾼 것의 효과", 칸5), ("이 기간의 회고", 칸6)]
    for i, (제목, 본문) in enumerate(칸들, 1):
        parts.append(칸(i, 제목, 본문 + (비었음 if i == 1 and not m["손커밋표본"][1] else "") if i == 1 else 본문 or 비었음))
    parts.append(_회고_양식_틀() + _회고_스크립트)
    틀 = FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>', '<a href="/">← %s</a>' % 화면이름["home"]).replace("<h1>%(name)s</h1>\n", "", 1)
    return (틀 % {"name": 화면이름["retro"], "body": "\n".join(parts)}).replace("</style>", _신호_CSS + _회고_CSS + "</style>", 1)


def 회고_원문_주소(프로젝트, 커밋, 폴더):
    """칸 6 원문을 펼칠 때 읽는 주소 — `GET /retro/text` 가 그 소각 커밋 부모의 `.workflow/<폴더>/11-retro.md` 를 글로 낸다."""
    return "/retro/text?" + urllib.parse.urlencode({"p": 프로젝트, "c": 커밋, "d": 폴더})


def 회고_원문(items, qs):
    """`GET /retro/text` 의 글 — 보는 목록 프로젝트의 소각 커밋 부모에 있는 그 실행 폴더 회고 글. 인자가 틀렸거나 없으면 None.
    회고 계산이 같은 글을 이미 읽었으면 git 을 부르지 않는다(`_묶음_읽기`)."""
    g = lambda k: (qs.get(k) or [""])[0]          # noqa: E731
    item = next((i for i in items if i["name"] == g("p")), None)
    if item is None or not re.fullmatch(r"[0-9a-f]{40}", g("c")) or not re.fullmatch(r"[^/\\\0\r\n]+", g("d")) or g("d") in (".", ".."):
        return None
    열쇠 = "%s^:.workflow/%s/11-retro.md" % (g("c"), g("d"))
    return _묶음_읽기(item["path"], [열쇠]).get(열쇠)


# 칸 4 의 카드로 만들기·넘김·지켜봄 양식은 줄마다 미리 그리지 않는다. 서버가 양식 틀(`_회고_양식_틀`)을 한 번 그리고,
# 줄을 펼칠 때 스크립트가 그 틀을 복사해 줄의 `data-rt` 값(pick·retro·출처·묶음)만 숨은 칸으로 채운다 — 보내는 값은 서버가 그리던 양식과 같다.
# 판정 틀은 다른 쓰기 폼과 같은 `_확인_폼`·`_확인_단추` 꼴이다 — 확인 창 없이 그 자리에서 묻고 「올리기」만 `confirm=1` 을 싣는다. 칸 6 의 원문은 펼칠 때 `GET /retro/text` 로 읽는다.
def _회고_양식_틀():
    def 판정틀(판정, 안):
        return ('<template id="rt-review-%s">' % 판정 + _확인_폼("/p/hq/retro-review") + '<input type="hidden" name="판정" value="%s">%s%s</form></template>'
                % (판정, 안, _확인_단추(판정, "", "올리기")))
    return ('<template id="rt-make"><form method="post" action=""><input name="title" placeholder="제목" required>'
            '<input name="slug" placeholder="파일 이름(영문 소문자)" required><button type="submit">카드로 만들기</button></form></template>'
            + 판정틀("넘김", '<input name="까닭" placeholder="까닭" required>') + 판정틀("지켜봄", ""))


_회고_스크립트 = r"""<script>
(function () {
  function hidden(f, n, v) { var x = document.createElement("input"); x.type = "hidden"; x.name = n; x.value = v; f.appendChild(x); }
  function 틀(id) { return document.getElementById(id).content.firstElementChild.cloneNode(true); }
  document.addEventListener("toggle", function (e) {
    var d = e.target;
    if (!d.open || d.dataset.made || !d.classList) return;
    if (d.classList.contains("rt-src")) {
      d.dataset.made = "1";
      var pre = d.querySelector("pre");
      pre.textContent = "읽는 중…";
      fetch(d.dataset.src).then(function (r) { if (!r.ok) throw r.status; return r.text(); })
        .then(function (t) { pre.textContent = t; }, function () { pre.textContent = "원문을 읽지 못함"; delete d.dataset.made; });
      return;
    }
    if (!d.classList.contains("rt-act")) return;
    d.dataset.made = "1";
    var r = JSON.parse(d.closest("tr").dataset.rt);
    if (d.dataset.act === "make") {
      var f = 틀("rt-make");
      f.action = "/p/" + encodeURIComponent(r.p) + "/make-card";
      hidden(f, "pick", r.pick);
      if (r.retro) hidden(f, "retro", r.retro);
      d.appendChild(f);
      return;
    }
    ["넘김", "지켜봄"].forEach(function (판정) {
      var f = 틀("rt-review-" + 판정);
      if (r.bundle) hidden(f, "묶음", r.bundle);
      r.src.forEach(function (s) { hidden(f, "출처", s); });
      f.querySelector(".ask-q").textContent = "검토 기록에 " + r.n + "줄(" + 판정 + ")을 원격 저장소에 올린다. 올리겠습니까?";
      d.appendChild(f);
    });
  }, true);
})();
</script>"""


# ── 기능 진척 화면과 정리된 시나리오 상세 (ISSUE-ui-13-features-scenario-2026-11-24) ──
# 요소 상태는 `요소_칸`(→ `scenario_progress`)·완료 기준은 `criteria_rows` 가 정한다 — 이 화면들은 그 결과를 그리기만 한다.
_기능_CSS = """main { max-width:1200px; }\n.fx { font-size:14px; }
.fx h1 { font-size:22px; font-weight:700; color:var(--fg); margin:4px 0 12px; }
.fx h1 span { font-size:13px; font-weight:400; color:var(--dim); margin-left:8px; }
.fx .ftabs { display:flex; flex-wrap:wrap; gap:4px; margin:0 0 16px; }
.fx .ftabs a { padding:4px 12px; border-radius:6px; font-size:13px; color:var(--dim); }
.fx .ftabs a[aria-current] { background:var(--soft); color:var(--fg); font-weight:600; }
.fx .tiles { display:flex; flex-wrap:wrap; gap:12px; margin:0 0 16px; }
.fx .tile { flex:1; min-width:150px; padding:12px 16px; border:1px solid var(--line); border-radius:var(--r-card); display:flex; flex-direction:column; }
.fx .tile .lb { font-size:12px; color:var(--dim); } .fx .tile .v { font-size:22px; font-weight:700; color:var(--fg); } .fx .tile .sub { font-size:12px; color:var(--dim); }
.fx .lg { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 12px; font-size:12px; color:var(--dim); }
.fx .fr { padding:12px 0; border-top:1px solid var(--line); }
.fx .fh { display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin:0 0 8px; }
.fx .fh .sid { font:12px var(--mono); color:var(--dim); } .fx .fh .fn { font-size:15px; font-weight:600; color:var(--fg); }
.fx .fm { margin:8px 0 0; font-size:12px; color:var(--dim); }
.fx .cells { display:flex; flex-wrap:wrap; gap:6px; }
.fx .ec { min-width:34px; padding:3px 8px; border-radius:6px; border:1px solid transparent; font:12px var(--mono); text-align:center; }
.fx .ec-done { background:var(--teal-bg); color:var(--teal); } .fx .ec-doing { background:var(--blue-bg); color:var(--blue); }
.fx .ec-hold { background:var(--ochre-bg); color:var(--ochre-ink); } .fx .ec-stop { background:var(--orange-bg); color:var(--orange); }
.fx .ec-idea { border:1px dashed var(--gray); color:var(--dim); } .fx .ec-none { background:var(--gray-bg); color:var(--dim); }
.fx .fbar { width:160px; height:6px; border-radius:3px; background:var(--soft); overflow:hidden; } .fx .fbar i { display:block; height:6px; background:var(--blue); }
.fx .who { display:flex; gap:12px; flex-wrap:wrap; margin:0 0 16px; color:var(--fg); }
.fx .who-box { flex:1 1 260px; background:var(--panel); border:1px solid var(--line); border-radius:var(--r-card); padding:12px 14px; }
.fx .who-box h3 { margin:0 0 6px; font-size:12px; color:var(--dim); font-weight:600; } .fx .who-box p { margin:0; }
.fx details { margin:6px 0; } .fx summary { cursor:pointer; color:var(--fg); }
.fx .crumb { font-size:12px; color:var(--dim); margin:0 0 8px; }
.fx table { display:table; }
"""
_취소선 = re.compile(r"~~(.+?)~~")


def _취소선_뺌(x):
    """칸 글에서 `~~지운 글~~` 조각을 빼고 공백을 하나로 줄인다."""
    return re.sub(r"\s+", " ", _취소선.sub("", x).replace("~~", "")).strip()


def _기능_틀():
    return FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>\n<h1>%(name)s</h1>\n', "", 1).replace("</style>", _기능_CSS + "</style>", 1)


def render_features(item, items, cards, scenarios):
    """`/p/<이름>/features` — 프로젝트 탭, 요약 넷, 시나리오마다 한 줄(요소 칸), 시나리오 밖 카드 한 줄."""
    esc = html.escape
    주소 = _주소(item["name"])
    탭 = "".join('<a href="%sfeatures"%s>%s</a>' % (esc(_주소(p["name"]), quote=True), ' aria-current="page"' if p["name"] == item["name"] else "", esc(p["name"]))
               for p in items)
    칸들 = {s["번호"]: 요소_칸(cards, s) for s in scenarios}
    기준들 = {s["번호"]: criteria_rows(cards, s) for s in scenarios if not s["오류"]}
    요소 = [k for v in 칸들.values() for k in v]
    기준 = [r for v in 기준들.values() for r in v]
    보류 = [c for c in cards if c["상태"] == "보류"]
    적힘 = sum(1 for c in 보류 if c["멈춘이유"].strip())
    기다림 = sum(1 for s in scenarios if not s["오류"] and _시나리오_배지(cards, s) == "완료 선언 대기")

    def tile(이름, 값, 설명=""):
        return '<div class="tile"><span class="lb">%s</span><span class="v">%s</span><span class="sub">%s</span></div>' % (esc(이름), esc(값), esc(설명))
    요약 = '<div class="tiles">%s</div>' % "".join([
        tile("시나리오", str(len(scenarios)), "완료 선언 대기 %d" % 기다림),
        tile("요소 완료", "%d/%d" % (sum(1 for k in 요소 if k["상태"] == "완료"), len(요소)) if scenarios else "—", "카드 없음 %d" % sum(1 for k in 요소 if k["상태"] == "카드 없음")),
        tile("완료 기준 확인", "%d/%d" % (sum(1 for r in 기준 if r["모두 완료"]), len(기준)) if 기준 else "—", ""),
        tile("보류", str(len(보류)), "까닭 적힘 %d · 까닭 없음 %d" % (적힘, len(보류) - 적힘))])

    def 셀(k):
        제목 = "%s · %s%s" % (k["요소"], k["상태"], " — " + k["까닭"] if k["상태"] == "보류" else "")
        cls = "ec ec-%s" % _칸_클래스[k["모양"]]
        if k["카드"]:
            return '<a class="%s" href="%s" title="%s">%s</a>' % (cls, esc(주소 + urllib.parse.quote(k["카드"]["file"]), quote=True), esc(제목, quote=True), esc(k["요소"]))
        return '<span class="%s" title="%s">%s</span>' % (cls, esc(제목, quote=True), esc(k["요소"]))

    def 줄(s):
        머리 = '<span class="sid">%s</span>' % esc(s["번호"])
        if s["오류"]:
            return '<section class="fr" data-sc="%s"><div class="fh">%s<span class="fn">%s</span><span class="why">%s</span></div></section>' % (
                esc(s["번호"]), 머리, esc(s["이름"]), esc(s["오류"]))
        p = scenario_progress(cards, s)
        r = 기준들[s["번호"]]
        배지 = _시나리오_배지(cards, s)
        셀들 = "".join(셀(k) for k in 칸들[s["번호"]]) or '<span class="meta">요소 없음</span>'
        return ('<section class="fr" data-sc="%s"><div class="fh">%s<a class="fn" href="%splan/%s">%s</a><span class="badge b-%s">%s</span>'
                '<div class="fbar"><i style="width:%d%%"></i></div></div><div class="cells">%s</div>'
                '<p class="fm">완료 %d/%d · 완료 기준 확인 %s</p></section>'
                % (esc(s["번호"]), 머리, esc(주소, quote=True), esc(s["file"], quote=True), esc(_취소선_뺌(s["이름"])), _배지_색(배지), esc(배지),
                   p["퍼센트"] or 0, 셀들, p["수"]["완료"], p["분모"],
                   "%d/%d" % (sum(1 for x in r if x["모두 완료"]), len(r)) if r else "—"))
    known = {s["번호"] for s in scenarios}
    낱장 = [c for c in cards if c["시나리오"] not in known]
    분포 = sorted(collections.Counter(c["상태"] for c in 낱장).items(), key=lambda kv: (-kv[1], COLUMNS.index(kv[0]) if kv[0] in COLUMNS else 99))
    밖 = "시나리오 밖 카드 %d" % len(낱장) + (" — " + " · ".join("%s %d" % kv for kv in 분포) if 낱장 else "")
    범례 = '<p class="lg">%s</p>' % "".join('<span class="ec ec-%s">%s</span>' % (c, esc(n)) for c, n in (
        ("done", "완료"), ("doing", "진행·대기"), ("hold", "보류"), ("stop", "멈춘 실행"), ("idea", "아이디어"), ("none", "카드 없음")))
    본문 = ('<div class="fx"><p class="crumb"><a href="/">%s</a> / <a href="%s">%s</a> / %s</p>%s<div class="ftabs">%s</div>'
          '<h1>%s<span>%s</span></h1>%s%s%s<p class="fm">%s</p></div>'
          % (esc(화면이름["home"]), esc(주소, quote=True), esc(item["name"]), esc(화면이름["features"]), _프로젝트_탭(item["name"], "features"), 탭, esc(화면이름["features"]), esc(item["name"]), 요약,
             범례 if scenarios else "", "".join(줄(s) for s in scenarios) or '<p class="meta">시나리오 없음 — docs/plan/SC-*.md 가 없다</p>', esc(밖)))
    return _기능_틀() % {"name": esc("%s · %s" % (화면이름["features"], item["name"])), "body": 본문}


def _시나리오_머리(text):
    """시나리오 문서 원문에서 (머리 표 칸 `{열쇠: 값}`, `## ` 절 `[(제목, [줄])]`). 맨 위 `---` 머리말 블록은 건너뛴다."""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        끝 = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if 끝 is not None:
            lines = lines[끝 + 1:]
    칸, 절, 지금 = {}, [], None
    for l in lines:
        if l.startswith("## "):
            지금 = (l[3:].strip(), [])
            절.append(지금)
        elif 지금 is not None:
            지금[1].append(l)
        elif l.strip().startswith("|") and not _표_구분줄.match(l):
            c = _칸(l)
            if len(c) >= 2:
                칸.setdefault(c[0], c[1])
    return 칸, 절


def _선언_블록(item, cards, s, 주소):
    """시나리오 화면의 「완료 선언」 — 내 할 일이 그 시나리오를 「완료 선언」으로 띄우는 조건일 때만, 끝 보고 고리 옆에 한 번 더 묻는 폼과 확인 안 된 완료 기준."""
    if not 선언_조건(item["path"], cards, s):
        return ""
    미확인 = 미확인_기준(cards, s)
    목록 = "".join("<li>%s %s</li>" % (html.escape(n), html.escape(g)) for n, g in 미확인) or "<li>확인 안 된 완료 기준 없음</li>"
    return ('<div class="decl"><p><a href="%splan/%s">완료 보고서</a></p><ul>%s</ul>%s</div>'
            % (html.escape(주소, quote=True), html.escape(urllib.parse.quote(END_REPORT % s["번호"]), quote=True), 목록, 선언_폼(item["name"], s["번호"], ("%s %s" % (s["번호"], s["이름"])).strip(), 미확인)))


def render_scenario(item, cards, scenarios, s, text):
    """`/p/<이름>/plan/SC-nn-*.md` 의 정리된 화면 — 머리말 블록과 `~~` 는 보이지 않고, 요소 표 줄마다 카드 고리가 있다. 원문은 `?원본=1`."""
    esc = html.escape
    주소 = _주소(item["name"])
    칸값, 절들 = _시나리오_머리(text)
    칸 = {k["요소"]: k for k in 요소_칸(cards, s)}
    mine = [c for c in cards if c["시나리오"] == s["번호"]]
    p = scenario_progress(cards, s)
    기준 = criteria_rows(cards, s)
    배지 = _시나리오_배지(cards, s)
    바뀜 = [x for k in ("누가", "왜") for x in _취소선.findall(칸값.get(k, ""))]
    상자 = {k: '<div class="who-box"><h3>%s</h3><p>%s</p>' % (k, esc(_취소선_뺌(칸값.get(k, ""))) or "—") for k in ("누가", "왜")}
    if 바뀜:
        상자["누가"] += ('<details class="chg"><summary>바뀐 내역 %d</summary><ul>%s</ul></details>'
                      % (len(바뀜), "".join("<li><del>%s</del></li>" % esc(x) for x in 바뀜)))
    누가왜 = "".join(v + "</div>" for v in 상자.values())

    def 링크(c):
        return '<a href="%s">%s</a>' % (esc(주소 + urllib.parse.quote(c["file"]), quote=True), esc(_취소선_뺌(c["title"])))
    줄들 = []
    for e in sorted(s["요소"], key=lambda x: int(x[2:])):
        have = sorted((c for c in mine if e in c["요소"]), key=lambda c: c["file"])
        k = 칸.get(e)
        상태 = k["상태"] if k else "카드 아님" if e in s["카드아님"] else "없어짐"
        까닭 = k["까닭"] if k and k["상태"] == "보류" else "—"
        이은 = ", ".join(sorted({a for c in have for a in (c["완료기준"] or c["인수조건"])})) or "—"
        기기 = " · ".join(dict.fromkeys(x for c in have for x in (c["돈기계"] or c["기기"],) if x)) or "—"
        줄들.append('<tr><td>%s %s</td><td>%s</td><td><span class="badge b-%s">%s</span></td><td>%s</td><td>%s</td><td>%s</td></tr>'
                  % (esc(e), esc(_취소선_뺌(s["요소이름"].get(e, ""))), "<br>".join(링크(c) for c in have) or "—", _배지_색(상태), esc(상태), esc(까닭), esc(이은), esc(기기)))
    요소표 = ('<table class="et"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
            % ("".join("<th>%s</th>" % h for h in ("요소", "카드", "상태", "보류 까닭", "이은 완료 기준", "기기")), "".join(줄들))
            if 줄들 else '<p class="meta">요소 없음</p>')
    기준줄 = []
    for r in 기준:
        판정 = "확인됨" if r["모두 완료"] else "남음" if r["카드"] else "카드 없음 — 확인 필요"
        기준줄.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                    % (esc(r["번호"]), esc(_취소선_뺌(s["완료기준"].get(r["번호"], ""))), esc(", ".join("%s (%s)" % x for x in r["카드"]) or "—"), esc(판정)))
    기준표 = ('<table class="ct"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>'
            % ("".join("<th>%s</th>" % h for h in ("번호", "기준", "이은 카드", "판정")), "".join(기준줄))
            if 기준줄 else '<p class="meta">완료 기준 없음</p>')
    접힘 = []
    for 제목, 줄 in 절들:
        if 제목 == "요소" or 제목 in _기준절:
            continue
        글 = "\n".join(_취소선.sub("", x).replace("~~", "") for x in 줄)
        try:
            속 = 본문_그리기(글)
        except Exception:                                # 그리기가 실패해도 글은 보인다
            속 = "<pre>%s</pre>" % esc(글)
        접힘.append('<details class="sec"><summary>%s</summary><div class="md">%s</div></details>' % (esc(_취소선_뺌(제목)), 속))
    본문 = ('<div class="fx"><p class="crumb"><a href="/">%s</a> / <a href="%s">%s</a> / <a href="%sfeatures">%s</a> / %s</p>'
          '<h1>%s %s</h1><p><span class="badge b-%s">%s</span> <span class="badge b-%s">%s</span></p>'
          '<div class="fbar"><i style="width:%d%%"></i></div><p class="fm">요소 %d/%d 완료 · 완료 기준 %s 확인</p>%s'
          '<section class="who">%s</section><h2>요소</h2>%s<h2>완료 기준</h2>%s%s%s'
          '<p><a href="%splan/%s?원본=1">원본 문서 보기</a></p></div>'
          % (esc(화면이름["home"]), esc(주소, quote=True), esc(item["name"]), esc(주소, quote=True), esc(화면이름["features"]), esc(화면이름["scenario"]),
             esc(s["번호"]), esc(_취소선_뺌(s["이름"])), _배지_색(배지), esc(배지), _배지_색(s["상태"]), esc(s["상태"]), p["퍼센트"] or 0,
             p["수"]["완료"], p["분모"], "%d/%d" % (sum(1 for x in 기준 if x["모두 완료"]), len(기준)) if 기준 else "—",
             _선언_블록(item, cards, s, 주소), 누가왜, 요소표, 기준표, "".join(접힘), _지도_절(item, cards, scenarios, "시나리오:" + s["번호"]), esc(주소, quote=True), esc(s["file"], quote=True)))
    return _기능_틀() % {"name": esc("%s %s" % (s["번호"], _취소선_뺌(s["이름"]))), "body": 본문}


def _표_html(head, rows, 날것=False):
    """`날것` 이면 칸 글을 이미 이스케이프된 HTML 로 보고 그대로 둔다(고리가 든 칸)."""
    칸글 = (lambda c: str(c)) if 날것 else (lambda c: html.escape(str(c)))                 # noqa: E731
    return ("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
            % ("".join("<th>%s</th>" % html.escape(h) for h in head),
               "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % 칸글(c) for c in r) for r in rows)))


def _선행_고리(card, cards, scenarios, 주소, e):
    """선행 요소 e 의 보이는 HTML 과 그 요소를 가진 같은 시나리오 카드 — 카드가 있으면 고리, 없으면 글. 어느 카드로 가는지는 기능 진척 칸과 같다."""
    no = card.get("시나리오", "")
    s = next((x for x in scenarios if x["번호"] == no), None)
    칸 = {k["요소"]: k["카드"] for k in 요소_칸(cards, s)} if s else {}
    held = 칸[e] if e in 칸 else next(iter(sorted((c for c in cards if c["시나리오"] == no and e in c["요소"]), key=lambda c: c["file"])), None)
    if held is None:
        return html.escape(e), None
    return '<a href="%s">%s</a>' % (html.escape(주소 + urllib.parse.quote(held["file"]), quote=True), html.escape(e)), held


def _시나리오_절(card, cards, scenarios, 주소=""):
    no = card.get("시나리오", "")
    if not no:
        return ""
    s = next((x for x in scenarios if x["번호"] == no), None)
    if s is None:
        return "<h2>시나리오</h2><p>%s — 시나리오 파일을 찾지 못했다</p>" % html.escape(no)
    if s["오류"]:
        return "<h2>시나리오</h2><p>%s — %s</p>" % (html.escape(no), html.escape(s["오류"]))
    esc = html.escape
    rows = [("시나리오", '<a href="%splan/%s">%s</a>' % (esc(주소, quote=True), esc(s["file"], quote=True), esc('%s %s' % (no, s["이름"]))))]
    rows += [("요소", esc("%s %s" % (e, s["요소이름"].get(e, "")))) for e in card["요소"]]
    for ac in card["완료기준"] + card["인수조건"]:
        rows.append((esc("완료 기준 " + ac), esc(s["완료기준"].get(ac, "시나리오에 없는 완료 기준"))))
    for e in card["선행"]:
        글, held = _선행_고리(card, cards, scenarios, 주소, e)
        rows.append(("선행", "%s (%s)" % (글, esc(held["상태"]) if held else "카드 없음")))
    return '<h2>시나리오</h2><p><a href="board.html">← %s</a></p>' % esc(화면이름["board"]) + _표_html(("항목", "내용"), rows, 날것=True)


_기능줄 = re.compile(r"F-\d{3}")
_기능맵_머리 = ("ID", "정의", "상태", "코드 위치", "시험 위치", "근거 문서", "관련 기능", "알려진 문제")


def read_featuremap(project):
    """프로젝트 기능맵 `{"있음", "줄": {ID: {"경로", "칸"}}, "오류": [(보이는 경로, 까닭)]}`. 옛 한 장, 그다음 그룹 폴더 이름순.

    줄 판별은 `bin/featuremap_check.py` 의 `rows`·`map_files` 와 같다 — 보드는 표준 라이브러리만 가져올 수 있어 따로 둔다.
    한쪽 규칙을 바꾸면 다른 쪽도 고친다. 같은 ID 는 먼저 읽은 줄을 쓴다. 파일을 고치지 않는다."""
    files = []
    old = os.path.join(project, "docs", "기능맵.md")
    if os.path.isfile(old):
        files.append(("docs/기능맵.md", old))
    folder = os.path.join(project, "docs", "기능맵")
    if os.path.isdir(folder):
        files += [("docs/기능맵/" + n, os.path.join(folder, n)) for n in sorted(os.listdir(folder))
                  if n.endswith(".md") and os.path.isfile(os.path.join(folder, n))]
    줄, 오류 = {}, []
    for shown, full in files:
        try:
            with open(full, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            오류.append((shown, str(e) or type(e).__name__))
            continue
        fenced = False
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("```"):
                fenced = not fenced
            elif not fenced and s.startswith("|"):
                cells = [c.strip() for c in s.strip("|").split("|")]
                if len(cells) == 8 and _기능줄.fullmatch(cells[0]):
                    줄.setdefault(cells[0], {"경로": shown, "칸": cells})
    return {"있음": bool(files), "줄": 줄, "오류": 오류}


def _기능_절(card, fmap):
    ids = card.get("기능") or []
    if not ids:
        return ""
    esc = html.escape
    parts = ["<h2>기능</h2>"]
    if not fmap["있음"]:
        return parts[0] + "<p>%s</p>" % esc(", ".join(ids))
    rows = []
    for i in ids:
        r = fmap["줄"].get(i)
        if r:
            rows.append('<tr><td><a href="/search?fn=%s">%s</a></td>%s</tr>'
                        % (esc(urllib.parse.quote(i), quote=True), esc(i), "".join("<td>%s</td>" % esc(c) for c in r["칸"][1:])))
        else:
            rows.append("<tr><td>%s</td><td>기능맵에 없음</td>%s</tr>" % (esc(i), "<td></td>" * 6))
    parts.append("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>"
                 % ("".join("<th>%s</th>" % h for h in _기능맵_머리), "".join(rows)))
    parts += ["<p>기능맵 읽지 못함 — %s</p>" % esc(p) for p, _ in fmap["오류"]]
    return "".join(parts)


def _단계_글(n):
    return "%s %s" % (n, STAGE_NAME[n]) if n in STAGE_NAME else n


def _메모(n, v, h):
    """단계 칸 한 줄 메모 — 판정 단계는 「통과」·「반려 n → 통과」, 이어받은 단계는 「이어받음 n」, 없으면 「—」."""
    조각 = []
    판 = (h.get("판정수") or {}).get(n)
    if 판 and 판["판정"]:
        조각.append(("반려 %d → 통과" if v["판정"] == "통과" else "반려 %d") % 판["반려"] if 판["반려"] else "통과")
    받음 = (h.get("이어받은 단계") or []).count(n)
    if 받음:
        조각.append("이어받음 %d" % 받음)
    return " · ".join(조각) or "—"


def _머리_html(card, h, fm, 웹, 시나리오=(), 카드들=(), 주소="", 프로젝트=""):
    esc = html.escape
    stem = os.path.splitext(card["file"])[0]
    꼬리 = (card["시나리오"] + (" " + ", ".join(card["요소"]) if card["요소"] else "")) if card["시나리오"] else "시나리오 밖"
    상태 = card["상태"] + (" · %s 병합" % h["병합"] if h.get("병합") else "")
    색 = {"완료": "teal", "진행": "blue", "보류": "orange"}.get(card["상태"], "gray")
    배지 = ('<span class="badge b-%s">%s</span><span class="badge b-gray">%s</span><span class="badge b-gray">%s</span>'
           '<span class="badge b-gray">되돌리기: %s</span>'
           % (색, esc(상태), esc(card["크기"] or "—"), esc(card["돈기계"] or "—"), esc((fm.get("되돌리기") or "").strip() or "—")))
    pr = h.get("PR")
    버튼 = ('<a class="btn" href="%s/pull/%d">PR #%d</a>' % (esc(웹, quote=True), pr, pr)) if 웹 and pr else '<span class="btn">PR —</span>'
    버튼 += ('<a class="btn" href="%s/blob/HEAD/docs/backlog/%s">카드 파일</a>' % (esc(웹, quote=True), urllib.parse.quote(card["file"])) if 웹
            else '<span class="btn">카드 파일 —</span>')
    sc = next((x for x in 시나리오 if x["번호"] == card["시나리오"]), None)
    시 = ('<a href="%splan/%s">%s</a>' % (esc(주소, quote=True), esc(sc["file"], quote=True), esc(card["시나리오"]))
        if sc else esc(card["시나리오"] or "—"))
    선 = ", ".join(_선행_고리(card, 카드들, 시나리오, 주소, e)[0] for e in card["선행"]) or "—"
    return ('<p class="crumb"><a href="/">%s</a> / <a href="board.html">%s</a> / %s</p>'
            '<div class="badges">%s</div><h1>%s</h1><p class="sub">%s · 시나리오 %s · 선행 %s</p><div class="btns">%s</div>'
            % (esc(화면이름["home"]), esc(프로젝트), esc(꼬리), 배지, esc(card["title"]), esc(stem), 시, 선, 버튼))


def _요약_html(card, cards, h, 중앙값):
    esc = html.escape
    분 = actual_minutes(card)
    예상 = size_estimate(cards, card)["분"]
    늦음 = 예상 is not None and 분 > 예상
    if 예상 is None:
        차이 = "예상 —"
    else:
        퍼센트 = int(abs(분 - 예상) / 예상 * 100 + 0.5) if 예상 else 0
        차이 = "예상 %s · %d%% %s" % (_분글(예상), 퍼센트, "늦음" if 늦음 else "빠름") if 분 != 예상 else "예상 %s · 같음" % _분글(예상)
    비용 = sum(v["cost"] for v in h["단계"].values())
    중비 = 중앙값.get("비용")
    반려 = [n for n, x in (h.get("판정수") or {}).items() if x["반려"]]
    받음 = sorted(set(h.get("이어받은 단계") or []))
    칸 = [("걸린 시간", _분글(분), 차이, " risk" if 늦음 else ""),
         ("비용", "$%.2f" % 비용 if 비용 else "—", "같은 크기 중앙값 " + ("$%.2f" % 중비 if 중비 else "—"), ""),
         ("반려", str(sum(h["판정수"][n]["반려"] for n in 반려)) if h.get("판정수") else "0", ", ".join(_단계_글(n) for n in 반려) or "없음", ""),
         ("이어받기", str(h["이어받기"]), ", ".join(_단계_글(n) for n in 받음) or "없음", "")]
    return '<section class="tiles" aria-label="요약">%s</section>' % "".join(
        '<div class="tile%s"><span class="lb">%s</span><span class="v">%s</span><span class="sub">%s</span></div>' % (c, esc(a), esc(v), esc(d))
        for a, v, d, c in 칸)


def _흐름_html(h, 중앙값):
    esc = html.escape
    단계 = h["단계"]
    중 = 중앙값.get("단계") or {}
    기준 = max([v["ms"] for v in 단계.values()] + list(중.values()) + [0])
    칸 = []
    for n in sorted(단계):
        v = 단계[n]
        퍼 = lambda ms: int(ms / 기준 * 100 + 0.5) if 기준 else 0          # noqa: E731
        눈금 = '<i class="md" style="left:%d%%"></i>' % 퍼(중[n]) if n in 중 else ""
        반려 = bool((h.get("판정수") or {}).get(n, {}).get("반려"))
        칸.append('<div class="stg%s"><div class="hd"><span class="no">%s</span><span class="nm">%s</span></div>'
                 '<div class="trk"><i class="bar" style="width:%d%%"></i>%s</div><span class="tm">%s</span><span class="memo">%s</span></div>'
                 % (" rej" if 반려 else "", esc(n), esc(STAGE_NAME.get(n, "")), 퍼(v["ms"]), 눈금,
                    _걸린(v["ms"]) if v["ms"] else "—", esc(_메모(n, v, h))))
    return ('<section class="panel flow" aria-label="단계 흐름"><div class="ph"><h2>단계 흐름</h2>'
            '<span class="hint">막대 = 걸린 시간 · 눈금 = 같은 크기 카드의 중앙값</span></div>%s</section>'
            % ('<div class="rail">%s</div>' % "".join(칸) if 칸 else '<p class="more">실행 기록 없음</p>'))


def _판정_html(card, 검토):
    esc = html.escape
    줄 = []
    for r in (검토 or {}).get("판정", []):
        이름 = "%s %s" % (r["단계"], r["판정"])
        if r["오류"]:
            줄.append('<div class="fnd"><span class="badge b-gray">%s</span><span class="tx">%s</span><code class="wh">%s</code></div>'
                    % (esc(r["단계"] + " 읽지 못함"), esc(r["오류"]), esc(r["이름"])))
        for x in r["지적"]:
            줄.append('<div class="fnd"><span class="badge b-%s">%s</span><span class="tx">%s</span><code class="wh">%s</code></div>'
                    % ("orange" if r["판정"] == "반려" else "teal", esc(이름), esc(x["what"]), esc(x["where"])))
        if not r["오류"] and not r["지적"]:
            줄.append('<div class="fnd"><span class="badge b-%s">%s</span><span class="tx">지적 없음</span></div>'
                    % ("orange" if r["판정"] == "반려" else "teal", esc(이름)))
    줄 += ['<div class="fnd"><span class="badge b-gray">%s</span><span class="tx">%s</span><code class="wh">%s</code></div>'
          % (esc(_종류_글("선택 사항")), esc(x["원문"]), esc(x["출처"])) for x in (검토 or {}).get("항목", []) if x["종류"] == "선택 사항"]
    if not 줄:
        줄 = ['<div class="more">판정 기록 없음%s</div>' % (" — 실행이 끝나 소각된 뒤에 읽힌다" if card["상태"] == "진행" else "")]
    return '<section class="panel judge"><div class="ph"><h2>판정과 지적</h2></div><div class="flist">%s</div></section>' % "".join(줄)


def _사람_html(card, 검토):
    """「사람이 볼 것」 — 카드 머리말 `정할것`(내 할 일과 같은 값)이 있으면 그 물음과 안, 없으면 판정 기록의 사람 결정 미결, 그리고 미룬 일·권고 수."""
    esc = html.escape
    항목 = (검토 or {}).get("항목", [])
    수 = lambda 종류: sum(1 for x in 항목 if x["종류"] == 종류)          # noqa: E731
    줄 = (['<div class="fnd">%s%s</div>' % (esc(물음), '<span class="wh">%s</span>' % esc(" / ".join(안)) if 안 else "")
           for 물음, 안 in map(안_가르기, card.get("정할것") or [])]
          or ["<div class=\"fnd\">%s</div>" % esc(x["원문"]) for x in 항목 if x["종류"] == "사람 결정 미결"] or ["<div class=\"fnd\">%s 없음</div>" % esc(_종류_글("사람 결정 미결"))])
    줄.append('<div class="fnd">%s %d · %s %d → <a href="improve?c=%s">%s</a></div>'
             % (_종류_글("이연 후보"), 수("이연 후보"), _종류_글("선택 사항"), 수("선택 사항"),
                urllib.parse.quote(os.path.splitext(card["file"])[0], safe=""), esc(화면이름["improve"])))
    return '<section class="panel human"><div class="ph"><h2>사람이 볼 것</h2></div><div class="flist">%s</div></section>' % "".join(줄)


# ── 점과 선 지도 (ISSUE-ui-15-graph-2026-11-24) ──
# 점 = 시나리오·카드·문서·기능, 선 = 선행·요소·기능·인용·언급. 계산은 모두 여기(서버)서 하고, 화면 안 스크립트는 배치·끌기·확대·누름만 맡는다.
_점_종류 = ("시나리오", "카드", "문서", "기능")
_선_글 = {"선행": "선행", "요소": "시나리오·요소", "기능": "기능", "인용": "문서 인용", "언급": "다른 시나리오 언급"}
_색_기준 = ("상태", "시나리오", "기기")
_지도_경로 = re.compile(r"docs/[A-Za-z]+/[^\s`)|,\]\"'<>]+")
_지도_번호 = re.compile(r"(?<![A-Za-z0-9_])SC-(\d{2})(?![0-9])")
_지도_색들 = 8


def _깊이(x):
    """주변 깊이 — 1~4 로 묶고 숫자가 아니면 2."""
    try:
        return max(1, min(4, int(x)))
    except (TypeError, ValueError):
        return 2


def _지도_본문(project, s):
    try:
        with open(os.path.join(project, "docs", "plan", s["file"]), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def 연관_자료(project, cards, scenarios, 기능맵):
    """프로젝트 하나의 점과 선 `{"점": {ID: {...}}, "선": [{"앞", "뒤", "종류", ("요소")}]}`. 파일을 고치지 않고 예외를 내지 않는다."""
    점, 선, 봄 = {}, [], set()

    def 더하기(id_, 종류, 이름, 상태="", 시나리오="", 기기="", 고리=""):
        점.setdefault(id_, {"종류": 종류, "이름": 이름, "상태": 상태, "시나리오": 시나리오, "기기": 기기, "고리": 고리})

    def 잇기(앞, 뒤, 종류, 요소=None):
        if 앞 == 뒤 or 앞 not in 점 or 뒤 not in 점 or (앞, 뒤, 종류) in 봄:
            return
        봄.add((앞, 뒤, 종류))
        선.append({"앞": 앞, "뒤": 뒤, "종류": 종류, **({"요소": list(요소 or [])} if 종류 == "요소" else {})})
    for s in scenarios:
        더하기("시나리오:" + s["번호"], "시나리오", "%s %s" % (s["번호"], s["오류"] or _취소선_뺌(s["이름"])), s["상태"], s["번호"], "", "plan/" + urllib.parse.quote(s["file"]))
    for c in cards:
        더하기("카드:" + c["file"], "카드", _취소선_뺌(c["title"]), c["상태"], c["시나리오"], c["기기"], urllib.parse.quote(c["file"]))
    for 폴더 in ("analysis", "requirements"):
        for 위, 밑, 파일 in os.walk(os.path.join(project, "docs", 폴더)):
            밑.sort()
            for f in sorted(파일):
                if f.endswith((".md", ".txt")):
                    rel = os.path.relpath(os.path.join(위, f), project).replace(os.sep, "/")
                    더하기("문서:" + rel, "문서", rel)
    for fid, row in 기능맵.get("줄", {}).items():
        더하기("기능:" + fid, "기능", "%s %s" % (fid, row["칸"][1]), row["칸"][2])
    try:
        for p in precedence(project, cards, scenarios):
            for a in p["화살표"]:
                잇기("카드:" + a["앞"], "카드:" + a["뒤"], "선행")
    except Exception:                                 # noqa: BLE001 — 선행 그림이 못 읽혀도 나머지 선은 그린다
        pass
    for c in cards:
        for v in c["선행"]:
            잇기("카드:%s.md" % v, "카드:" + c["file"], "선행")
        if c["시나리오"]:
            해당 = "시나리오:" + c["시나리오"]
            if 해당 in 점:
                if (해당, "카드:" + c["file"], "요소") not in 봄:
                    잇기(해당, "카드:" + c["file"], "요소", c["요소"])
        for f in c["기능"]:
            잇기("카드:" + c["file"], "기능:" + f, "기능")
    for s in scenarios:
        if s["오류"]:
            continue
        나 = "시나리오:" + s["번호"]
        본문 = _지도_본문(project, s)
        for m in _지도_경로.finditer(본문):
            경로 = m.group(0).rstrip(".:;")
            조각 = 경로.split("/")
            이름 = 조각[-1]
            if not 이름.endswith((".md", ".txt")):
                continue
            if 조각[1] in ("analysis", "requirements"):
                잇기(나, "문서:" + 경로, "인용")
            elif len(조각) == 3 and 조각[1] == "backlog":
                잇기(나, "카드:" + 이름, "인용")
            elif (len(조각) == 3 and 조각[1] == "plan" and not _시나리오이름.match(이름)
                  and not 이름.startswith(("끝보고-", "사람손-")) and os.path.isfile(os.path.join(project, 경로))):
                더하기("문서:" + 경로, "문서", 경로)
                잇기(나, "문서:" + 경로, "인용")
        for m in _지도_번호.finditer(본문):
            잇기(나, "시나리오:SC-" + m.group(1), "언급")
    return {"점": 점, "선": 선}


def _보이는(자료, 거르개, 가운데=None):
    """거르개(`점종류`·`선종류`·`완료숨김`, 없으면 모두)를 건 점과 선. 가운데 점은 걸려도 남는다."""
    g = 거르개 or {}
    종류들, 선들, 숨김 = g.get("점종류"), g.get("선종류"), g.get("완료숨김")

    def 남나(i):
        p = 자료["점"][i]
        return i == 가운데 or not ((종류들 is not None and p["종류"] not in 종류들) or (숨김 and p["종류"] == "카드" and p["상태"] == "완료"))
    점 = {i: p for i, p in 자료["점"].items() if 남나(i)}
    return {"점": 점, "선": [e for e in 자료["선"] if (선들 is None or e["종류"] in 선들) and e["앞"] in 점 and e["뒤"] in 점]}


def 주변(자료, 가운데, 깊이, 거르개=None):
    """가운데에서 선(방향 무시)을 깊이 번 이하로 따라 닿는 점과 그 사이 선. 거르개가 먼저 걸리고 남은 선으로만 이웃을 센다."""
    if 가운데 not in 자료["점"]:
        return {"점": {}, "선": []}
    보임 = _보이는(자료, 거르개, 가운데)
    이웃 = {}
    for e in 보임["선"]:
        이웃.setdefault(e["앞"], []).append(e["뒤"])
        이웃.setdefault(e["뒤"], []).append(e["앞"])
    닿음, 끝 = {가운데}, [가운데]
    for _ in range(_깊이(깊이)):
        다음 = []
        for i in 끝:
            for j in 이웃.get(i, ()):
                if j not in 닿음:
                    닿음.add(j)
                    다음.append(j)
        끝 = 다음
    return {"점": {i: p for i, p in 보임["점"].items() if i in 닿음}, "선": [e for e in 보임["선"] if e["앞"] in 닿음 and e["뒤"] in 닿음]}


def _지도_주소(기본, 인자):
    """`기본?키=값&…` — 값만 퍼센트 부호로, 키는 그대로. 이 화면의 고리는 모두 여기서 만든다."""
    return 기본 + ("?" + "&".join("%s=%s" % (k, urllib.parse.quote(str(v), safe="")) for k, v in 인자) if 인자 else "")


def _화살촉(x1, y1, x2, y2, r):
    """(x1,y1)→(x2,y2) 선의 뒤 끝 동그라미(반지름 r) 가장자리에 놓는 작은 삼각형 `points` 값."""
    dx, dy = x2 - x1, y2 - y1
    d = (dx * dx + dy * dy) ** 0.5 or 1.0
    ux, uy = dx / d, dy / d
    tx, ty = x2 - ux * r, y2 - uy * r
    bx, by = tx - ux * 8, ty - uy * 8
    return "%.1f,%.1f %.1f,%.1f %.1f,%.1f" % (tx, ty, bx - uy * 3.5, by + ux * 3.5, bx + uy * 3.5, by - ux * 3.5)


def _원형(ids, cx, cy, R):
    out = {}
    for k, i in enumerate(ids):
        a = 2 * math.pi * k / max(len(ids), 1) - math.pi / 2
        out[i] = (cx + R * math.cos(a), cy + R * math.sin(a))
    return out


_지도_CSS = """.rmsvg { width:100%; border:1px solid var(--line); border-radius:8px; background:var(--panel); }
.rm-c0 { fill:var(--blue); } .rm-c1 { fill:var(--orange); } .rm-c2 { fill:var(--teal); } .rm-c3 { fill:var(--gray); }
.rm-st-teal { fill:var(--teal); } .rm-st-blue { fill:var(--blue); } .rm-st-ochre { fill:var(--ochre); } .rm-st-orange { fill:var(--orange); } .rm-st-gray { fill:var(--gray); }
.rm-c4 { fill:var(--pj-0); } .rm-c5 { fill:var(--ochre); } .rm-c6 { fill:var(--pj-1); } .rm-c7 { fill:var(--pj-3); }
.rmsvg line { stroke:var(--gray); stroke-width:1; opacity:.75; } .rmsvg line.d { stroke-dasharray:4 3; }
.rmsvg polygon.ah { fill:var(--gray); } .rmsvg circle { stroke:var(--fg); stroke-width:.6; }
.rmsvg .sel circle, .rmsvg .ctr circle { stroke-width:3; } .rmsvg text { font-size:10px; fill:var(--fg); pointer-events:none; }
.rmsvg g.pt { cursor:pointer; }"""


def _작은_지도(자료, 가운데, 주소):
    """카드·시나리오 상세 아래 절 — 가운데 점과 깊이 1 이웃을 원형으로 놓은 스크립트 없는 그림과 지도 고리."""
    esc = html.escape
    부분 = 주변(자료, 가운데, 1)
    if 가운데 not in 부분["점"]:
        return ""
    남 = sorted(i for i in 부분["점"] if i != 가운데)
    자리 = {가운데: (180.0, 130.0), **_원형(남, 180.0, 130.0, 95.0)}
    반지름 = lambda i: 9 if 부분["점"][i]["종류"] == "시나리오" else 6          # noqa: E731
    색 = {"시나리오": 1, "카드": 0, "문서": 3, "기능": 2}
    줄 = []
    for e in 부분["선"]:
        (x1, y1), (x2, y2) = 자리[e["앞"]], 자리[e["뒤"]]
        줄.append('<line class="%s" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % ("d" if e["종류"] in ("인용", "언급") else "", x1, y1, x2, y2))
        if e["종류"] == "선행":
            줄.append('<polygon class="ah" points="%s"/>' % _화살촉(x1, y1, x2, y2, 반지름(e["뒤"])))
    for i in [가운데] + 남:
        p, (x, y) = 부분["점"][i], 자리[i]
        줄.append('<g class="%s"><title>%s</title><circle cx="%.1f" cy="%.1f" r="%d" class="rm-c%d"/><text x="%.1f" y="%.1f" text-anchor="middle">%s</text></g>'
                % ("ctr" if i == 가운데 else "pt", esc(p["이름"]), x, y, 반지름(i), 색[p["종류"]], x, y + 반지름(i) + 11, esc(p["이름"][:8])))
    고리 = _지도_주소(주소 + "graph", [("범위", "주변"), ("점", 가운데), ("깊이", 1)])
    return ('<h2>%s</h2><style>%s</style><svg class="rmsvg" viewBox="0 0 360 260" role="img" aria-label="%s">%s</svg>%s<p><a href="%s">%s 열기</a></p>'
            % (esc(화면이름["graph"]), _지도_CSS, esc(화면이름["graph"], quote=True), "".join(줄),
               "" if 남 else '<p class="meta">이어진 점 없음</p>', esc(고리, quote=True), esc(화면이름["graph"])))


def _지도_절(item, cards, scenarios, 가운데):
    try:
        return _작은_지도(연관_자료(item["path"], cards, scenarios, read_featuremap(item["path"])), 가운데, _주소(item["name"]))
    except Exception:                                  # noqa: BLE001 — 작은 지도가 막혀도 상세 화면은 그대로 나온다
        return ""


def _지도_상태(qs):
    def 하나(k):
        return (qs.get(k) or [""])[0]
    return {"범위": "주변" if 하나("범위") == "주변" else "전체", "점": 하나("점"), "깊이": _깊이(하나("깊이") or None), "고름": 하나("고름"),
            "거름": 하나("거름") == "1", "점종류": list(qs.get("점종류", [])), "선종류": list(qs.get("선종류", [])),
            "색": 하나("색") if 하나("색") in _색_기준 else "상태", "완료숨김": 하나("완료숨김") == "1"}


def _지도_인자(상태, 바꿈=None):
    s = {**상태, **(바꿈 or {})}
    out = []
    if s["범위"] == "주변":
        out += [("범위", "주변"), ("점", s["점"]), ("깊이", s["깊이"])]
    if s["고름"]:
        out.append(("고름", s["고름"]))
    if s["거름"]:
        out += [("거름", "1")] + [("점종류", x) for x in s["점종류"]] + [("선종류", x) for x in s["선종류"]]
    if s["색"] != "상태":
        out.append(("색", s["색"]))
    if s["완료숨김"]:
        out.append(("완료숨김", "1"))
    return out


def _지도_색값(p, 기준):
    if 기준 == "시나리오":
        return p["시나리오"] or "시나리오 없음"
    if 기준 == "기기":
        return _기기_글(p["기기"] or "기기 모름") if p["종류"] == "카드" else ""
    return p["상태"]


_지도_스크립트 = r"""(function () {
  var MAX_ITER = 300, STOP_MOVE = 0.5, W = 800, H = 600, REP = 10, REST = 40, SPRING = 0.05, PULL = 0.02, DAMP = 0.8;
  var data = JSON.parse(document.getElementById("relmap-data").textContent);
  var svg = document.getElementById("relmap-svg"), status = document.getElementById("relmap-status");
  var nodes = data.nodes, links = data.links, n = nodes.length, NS = "http://www.w3.org/2000/svg";
  if (!n) { status.textContent = "자리 잡음 · 0 ms"; return; }
  var gs = svg.querySelectorAll("g.pt"), ls = svg.querySelectorAll("line"), arrows = {};
  Array.prototype.forEach.call(svg.querySelectorAll("polygon.ah"), function (h) { arrows[h.getAttribute("data-l")] = h; });
  var px = [], py = [], vx = [], vy = [], i, j, k;
  for (i = 0; i < n; i++) { px[i] = nodes[i].x; py[i] = nodes[i].y; vx[i] = 0; vy[i] = 0; }
  if (n <= 60) {
    for (i = 0; i < n; i++) {
      var t = document.createElementNS(NS, "text");
      t.setAttribute("x", 0); t.setAttribute("y", nodes[i].r + 11); t.setAttribute("text-anchor", "middle");
      t.textContent = nodes[i].n.slice(0, 10); gs[i].appendChild(t);
    }
  }
  function draw() {
    for (i = 0; i < n; i++) gs[i].setAttribute("transform", "translate(" + px[i].toFixed(1) + " " + py[i].toFixed(1) + ")");
    for (k = 0; k < links.length; k++) {
      var a = links[k][0], b = links[k][1], l = ls[k];
      l.setAttribute("x1", px[a].toFixed(1)); l.setAttribute("y1", py[a].toFixed(1));
      l.setAttribute("x2", px[b].toFixed(1)); l.setAttribute("y2", py[b].toFixed(1));
      var h = arrows[k];
      if (h) {
        var dx = px[b] - px[a], dy = py[b] - py[a], d = Math.sqrt(dx * dx + dy * dy) || 1, ux = dx / d, uy = dy / d;
        var tx = px[b] - ux * nodes[b].r, ty = py[b] - uy * nodes[b].r, bx = tx - ux * 8, by = ty - uy * 8;
        h.setAttribute("points", tx.toFixed(1) + "," + ty.toFixed(1) + " " + (bx - uy * 3.5).toFixed(1) + "," + (by + ux * 3.5).toFixed(1) +
          " " + (bx + uy * 3.5).toFixed(1) + "," + (by - ux * 3.5).toFixed(1));
      }
    }
  }
  var fx = [], fy = [], iter = 0, start = performance.now(), held = -1;
  function step() {
    var dx, dy, d2, d, f, m, maxMove = 0;
    for (i = 0; i < n; i++) { fx[i] = (W / 2 - px[i]) * PULL; fy[i] = (H / 2 - py[i]) * PULL; }
    for (i = 0; i < n; i++) for (j = i + 1; j < n; j++) {
      dx = px[i] - px[j]; dy = py[i] - py[j]; d2 = dx * dx + dy * dy;
      if (d2 < 1) { dx = 1; dy = 0; d2 = 1; }
      f = REP / d2; fx[i] += dx * f; fy[i] += dy * f; fx[j] -= dx * f; fy[j] -= dy * f;
    }
    for (k = 0; k < links.length; k++) {
      var a = links[k][0], b = links[k][1];
      dx = px[b] - px[a]; dy = py[b] - py[a]; d = Math.sqrt(dx * dx + dy * dy) || 1; f = (d - REST) * SPRING / d;
      fx[a] += dx * f; fy[a] += dy * f; fx[b] -= dx * f; fy[b] -= dy * f;
    }
    for (i = 0; i < n; i++) {
      if (i === held) continue;
      vx[i] = (vx[i] + fx[i]) * DAMP; vy[i] = (vy[i] + fy[i]) * DAMP;
      m = Math.sqrt(vx[i] * vx[i] + vy[i] * vy[i]);
      if (m > 12) { vx[i] *= 12 / m; vy[i] *= 12 / m; m = 12; }
      px[i] = Math.min(W - 20, Math.max(20, px[i] + vx[i])); py[i] = Math.min(H - 20, Math.max(20, py[i] + vy[i])); if (m > maxMove) maxMove = m;
    }
    iter++;
    return maxMove;
  }
  function settle() {
    var moved = 1, c = 0;
    while (c++ < 10 && iter < MAX_ITER && moved >= STOP_MOVE) moved = step();
    draw();
    if (iter < MAX_ITER && moved >= STOP_MOVE) requestAnimationFrame(settle);
    else status.textContent = "자리 잡음 · " + Math.round(performance.now() - start) + " ms";
  }
  draw(); requestAnimationFrame(settle);
  var anchors = {};
  Array.prototype.forEach.call(document.querySelectorAll("a[data-pid]"), function (a) { anchors[a.getAttribute("data-pid")] = a; });
  function go(idx, center) { var a = anchors[nodes[idx].id]; if (a) location.href = a.getAttribute(center ? "data-ctr" : "href"); }
  var vb = { x: 0, y: 0, w: W, h: H }, pan = null, moved = 0, timer = null, lastHit = -1;
  function setView() { svg.setAttribute("viewBox", vb.x + " " + vb.y + " " + vb.w + " " + vb.h); }
  function at(e) { var r = svg.getBoundingClientRect(); return [vb.x + (e.clientX - r.left) * vb.w / r.width, vb.y + (e.clientY - r.top) * vb.h / r.height]; }
  function hit(e) { var g = e.target.closest ? e.target.closest("g.pt") : null; return g ? Array.prototype.indexOf.call(gs, g) : -1; }
  svg.addEventListener("pointerdown", function (e) {
    moved = 0; held = hit(e); pan = [e.clientX, e.clientY]; svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", function (e) {
    if (!pan) return;
    var r = svg.getBoundingClientRect(), dx = e.clientX - pan[0], dy = e.clientY - pan[1];
    moved += Math.abs(dx) + Math.abs(dy); pan = [e.clientX, e.clientY];
    if (held >= 0) { var p = at(e); px[held] = p[0]; py[held] = p[1]; vx[held] = 0; vy[held] = 0; draw(); }
    else { vb.x -= dx * vb.w / r.width; vb.y -= dy * vb.h / r.height; setView(); }
  });
  svg.addEventListener("pointerup", function (e) {
    var h = held; pan = null; held = -1;
    if (h < 0 || moved > 4) return;
    if (timer && lastHit === h) { clearTimeout(timer); timer = null; go(h, true); return; }
    lastHit = h; timer = setTimeout(function () { timer = null; go(h, false); }, 260);
  });
  svg.addEventListener("wheel", function (e) {
    e.preventDefault();
    var p = at(e), z = e.deltaY < 0 ? 0.9 : 1.1, w = Math.min(Math.max(vb.w * z, 80), 6000), s = w / vb.w;
    vb.x = p[0] - (p[0] - vb.x) * s; vb.y = p[1] - (p[1] - vb.y) * s; vb.w = w; vb.h = vb.h * s; setView();
  }, { passive: false });
})();"""


def render_relmap(item, items, 자료, qs):
    """`/p/<이름>/graph` — 범위 탭·거르개·그림·점 목록·고른 점 상자. 범위·깊이·가운데·고름·거르개·색은 모두 주소 인자이고 여기서 그대로 그린다."""
    esc = html.escape
    상태 = _지도_상태(qs)
    기본 = _주소(item["name"]) + "graph"
    거르개 = {"점종류": set(상태["점종류"]) if 상태["거름"] else None, "선종류": set(상태["선종류"]) if 상태["거름"] else None, "완료숨김": 상태["완료숨김"]}
    없음글 = ""
    if 상태["범위"] == "주변":
        보임 = 주변(자료, 상태["점"], 상태["깊이"], 거르개)
        if 상태["점"] not in 자료["점"]:
            없음글 = "그 점이 없다 — %s" % 상태["점"]
    else:
        보임 = _보이는(자료, 거르개)
        if not 자료["점"]:
            없음글 = "점이 없다 — 카드·시나리오·문서가 하나도 없다"
    ids = sorted(보임["점"], key=lambda i: (_점_종류.index(보임["점"][i]["종류"]), i))
    주소_ = lambda 바꿈: esc(_지도_주소(기본, _지도_인자(상태, 바꿈)), quote=True)      # noqa: E731

    # 탭
    가운데이름 = 자료["점"][상태["점"]]["이름"] if 상태["점"] in 자료["점"] else 상태["점"]
    탭 = ['<a href="%s"%s>프로젝트 전체</a>' % (주소_({"범위": "전체"}), ' aria-current="page"' if 상태["범위"] == "전체" else "")]
    if 상태["범위"] == "주변":
        탭.append('<a href="%s" aria-current="page">%s 주변</a>' % (주소_({}), esc(가운데이름)))
        탭 += ['<a class="dp" href="%s"%s>깊이 %d</a>' % (주소_({"깊이": n}), ' aria-current="true"' if n == 상태["깊이"] else "", n) for n in range(1, 5)]

    # 왼쪽 거르개
    def 켬(값, 종류들):
        return not 상태["거름"] or 값 in 종류들
    기능있음 = any(p["종류"] == "기능" for p in 자료["점"].values())
    점수 = collections.Counter(p["종류"] for p in 자료["점"].values())
    선수 = collections.Counter(e["종류"] for e in 자료["선"])
    점칸 = []
    for k in _점_종류:
        글 = "기능맵 기능" if k == "기능" else k
        if k == "기능" and not 기능있음:
            점칸.append('<span class="meta">기능맵 기능 (없음)</span>')
        else:
            점칸.append('<label><input type="checkbox" name="점종류" value="%s"%s> %s %d</label>' % (k, " checked" if 켬(k, 상태["점종류"]) else "", esc(글), 점수[k]))
    선칸 = ['<label><input type="checkbox" name="선종류" value="%s"%s> %s %d</label>' % (k, " checked" if 켬(k, 상태["선종류"]) else "", esc(_선_글[k]), 선수[k])
          for k in _선_글]
    색칸 = ['<label><input type="radio" name="색" value="%s"%s> %s</label>' % (k, " checked" if 상태["색"] == k else "", k) for k in _색_기준]
    숨은 = "".join('<input type="hidden" name="%s" value="%s">' % (k, esc(str(v), quote=True)) for k, v in
                  [("범위", "주변"), ("점", 상태["점"]), ("깊이", 상태["깊이"])] * (상태["범위"] == "주변") + [("고름", 상태["고름"])] * bool(상태["고름"]))
    왼쪽 = ('<form class="rm-left" method="get" action="%s">%s<input type="hidden" name="거름" value="1">'
          '<fieldset><legend>점 종류</legend>%s</fieldset><fieldset><legend>선 종류</legend>%s</fieldset>'
          '<fieldset><legend>색 기준</legend>%s</fieldset><label><input type="checkbox" name="완료숨김" value="1"%s> 완료 카드 숨기기</label>'
          '<button type="submit">적용</button></form>'
          % (esc(기본, quote=True), 숨은, "".join(점칸), "".join(선칸), "".join(색칸), " checked" if 상태["완료숨김"] else ""))

    # 가운데 그림
    값들 = {i: _지도_색값(보임["점"][i], 상태["색"]) for i in ids}
    색순서 = {v: k % _지도_색들 for k, v in enumerate(sorted({v for v in 값들.values() if v}))}
    자리 = _원형(ids, 400.0, 300.0, 230.0)
    반지름 = lambda i: 9 if 보임["점"][i]["종류"] == "시나리오" else 5 if 보임["점"][i]["종류"] == "문서" else 6    # noqa: E731
    번호 = {i: k for k, i in enumerate(ids)}
    선그림, 화살 = [], []
    for k, e in enumerate(보임["선"]):
        (x1, y1), (x2, y2) = 자리[e["앞"]], 자리[e["뒤"]]
        선그림.append('<line class="%s" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>' % ("d" if e["종류"] in ("인용", "언급") else "", x1, y1, x2, y2))
        if e["종류"] == "선행":
            화살.append('<polygon class="ah" data-l="%d" points="%s"/>' % (k, _화살촉(x1, y1, x2, y2, 반지름(e["뒤"]))))
    점색 = (lambda v: "rm-st-" + _배지_색(v)) if 상태["색"] == "상태" else (lambda v: "rm-c%d" % 색순서.get(v, 3))   # noqa: E731
    점그림 = []
    for i in ids:
        p, (x, y) = 보임["점"][i], 자리[i]
        cls = "pt k-%s%s%s" % (p["종류"], " sel" if i == 상태["고름"] else "", " ctr" if 상태["범위"] == "주변" and i == 상태["점"] else "")
        점그림.append('<g class="%s" data-id="%s" data-색="%s" transform="translate(%.1f %.1f)"><title>%s</title><circle r="%d" class="%s"/></g>'
                    % (cls, esc(i, quote=True), esc(값들[i], quote=True), x, y, esc(p["이름"]), 반지름(i), 점색(값들[i])))
    데이터 = json.dumps({"nodes": [{"id": i, "n": 보임["점"][i]["이름"], "x": round(자리[i][0], 1), "y": round(자리[i][1], 1), "r": 반지름(i)} for i in ids],
                       "links": [[번호[e["앞"]], 번호[e["뒤"]], 1 if e["종류"] == "선행" else 0] for e in 보임["선"]]},
                      ensure_ascii=False).replace("<", "\\u003c")
    범례 = "".join('<span class="lgd"><svg width="10" height="10"><circle cx="5" cy="5" r="4" class="%s"/></svg> %s</span>' % (점색(v), esc(v))
                 for v in 색순서)
    그림 = ('<p class="rm-cnt">보이는 점 %d · 선 %d (프로젝트 전체 점 %d · 선 %d)</p><p class="meta" id="relmap-status">자리 잡는 중</p>%s'
          '<svg id="relmap-svg" class="rmsvg" viewBox="0 0 800 600" role="img" aria-label="%s" style="height:560px;touch-action:none">%s%s%s</svg>'
          '<div class="rm-lg">%s</div>'
          % (len(보임["점"]), len(보임["선"]), len(자료["점"]), len(자료["선"]), '<p class="meta">%s</p>' % esc(없음글) if 없음글 else "",
             esc(화면이름["graph"], quote=True), "".join(선그림), "".join(화살), "".join(점그림), 범례))

    # 점 목록 — 키보드로도 점을 고를 수 있다
    목록 = "".join('<li><a href="%s" data-pid="%s" data-ctr="%s">%s · %s</a></li>'
                 % (주소_({"고름": i}), esc(i, quote=True), 주소_({"범위": "주변", "점": i, "깊이": 1, "고름": i}), esc(보임["점"][i]["종류"]), esc(보임["점"][i]["이름"]))
                 for i in ids)

    # 오른쪽 — 고른 점
    고름 = 상태["고름"]
    if not 고름:
        오른쪽 = '<p class="meta">점을 고르면 들어오는 선·나가는 선이 보인다</p>'
    elif 고름 not in 자료["점"]:
        오른쪽 = '<p class="meta">그 점이 없다 — %s</p>' % esc(고름)
    else:
        p = 자료["점"][고름]

        def 줄(e, 방향):
            다른 = e["뒤"] if 방향 == "→" else e["앞"]
            return ('<li>%s %s <a href="%s">%s</a>%s</li>'
                    % (esc(_선_글[e["종류"]]), 방향, 주소_({"고름": 다른}), esc(자료["점"][다른]["이름"]), esc(" · " + ", ".join(e["요소"])) if e.get("요소") else ""))
        들 = [줄(e, "←") for e in 자료["선"] if e["뒤"] == 고름]
        나 = [줄(e, "→") for e in 자료["선"] if e["앞"] == 고름]
        열기 = ('<p><a href="%s">카드 상세 열기</a></p>' % esc(_주소(item["name"]) + p["고리"], quote=True)) if p["고리"] else \
            '<p class="meta">%s</p>' % esc(고름[len(p["종류"]) + 1:])
        오른쪽 = ('<h3>%s</h3><p class="meta">%s · %s</p><h4>들어오는 선 %d</h4><ul>%s</ul><h4>나가는 선 %d</h4><ul>%s</ul>%s<p><a href="%s">이 점을 가운데로</a></p>'
               % (esc(p["이름"]), esc(p["종류"]), esc(p["상태"] or "상태 없음"), len(들), "".join(들) or "<li>없음</li>", len(나), "".join(나) or "<li>없음</li>",
                  열기, 주소_({"범위": "주변", "점": 고름, "깊이": 1, "고름": 고름})))
    본문 = ('<style>%s .rm { font-size:14px; } .rm h1 span { font-size:13px; font-weight:400; color:var(--dim); margin-left:8px; }'
          ' .rm-tabs { display:flex; flex-wrap:wrap; gap:4px; margin:0 0 12px; } .rm-tabs a { padding:4px 12px; border-radius:6px; }'
          ' .rm-tabs a[aria-current] { background:var(--soft); color:var(--fg); font-weight:600; }'
          ' .rm-grid { display:flex; gap:16px; align-items:flex-start; } .rm-left { flex:0 0 190px; display:flex; flex-direction:column; gap:8px; }'
          ' .rm-left fieldset { display:flex; flex-direction:column; gap:4px; border:1px solid var(--line); border-radius:6px; }'
          ' .rm-mid { flex:1; min-width:0; } .rm-right { flex:0 0 260px; } .plist { columns:2; font-size:13px; margin:12px 0; }'
          ' .lgd { margin-right:10px; font-size:12px; }</style>'
          '<div class="rm"><p class="crumb"><a href="/">%s</a> / <a href="%s">%s</a> / %s</p><h1>%s<span>%s</span></h1>%s<div class="rm-tabs">%s</div>'
          '<div class="rm-grid">%s<div class="rm-mid">%s<ul class="plist">%s</ul></div><aside class="rm-right">%s</aside></div></div>'
          '<script type="application/json" id="relmap-data">%s</script><script>%s</script>'
          % (_지도_CSS, esc(화면이름["home"]), esc(_주소(item["name"]), quote=True), esc(item["name"]), esc(화면이름["graph"]), esc(화면이름["graph"]), esc(item["name"]),
             _프로젝트_탭(item["name"], "graph"), "".join(탭), 왼쪽, 그림, 목록, 오른쪽, 데이터, _지도_스크립트))
    return _기능_틀() % {"name": esc("%s · %s" % (화면이름["graph"], item["name"])), "body": 본문}


class _본문_그림(Exception):
    """카드 상세 본문 절을 이미 그렸다는 표시 — 아래 `except` 가 받아 넘어간다."""


def render_card_detail(item, card, cards, scenarios, history, 머리말=None, 중앙값=None, 검토=None, 웹="", 본문=None, 차례=None):
    """카드 상세 HTML 문자열. 예외 없이 문자열을 돌려준다. 값을 못 읽은 자리는 이유를 적고 나머지는 그대로 낸다.
    위쪽은 목업(머리·요약·단계 흐름·판정과 지적·사람이 볼 것), 아래쪽은 지금까지의 절이다. 새 인자가 비면 중앙값 없음·판정 기록 없음·원격 없음.
    `차례` 는 이 카드의 내 할 일 항목(`human_turns`) — 멈춤이면 내 할 일과 같은 요청 칸, 검토면 보낸 요청의 지금 줄을 머리 아래에 둔다."""
    esc = html.escape
    path = 카드_경로(item["path"], card["file"])
    parts = []
    try:
        fm = 머리말 if 머리말 is not None else front_matter(path)
    except (OSError, UnicodeDecodeError):
        fm = {}
    중앙값 = 중앙값 or {"단계": {}, "비용": None, "표본": 0, "오류": ""}
    h = history
    할 = (_요청_칸({**차례, "프로젝트": item["name"]}) if 차례["종류"] == "멈춤" else _요청_줄(차례)) if 차례 else ""
    위 = [_머리_html(card, h, fm, 웹, scenarios, cards, _주소(item["name"]), item["name"]), 승격_폼(item["name"], card, scenarios, cards)
         + (우선_폼(item["name"], card, str(fm.get("우선") or "")) if os.path.isfile(path) else "") + _검토_고리(item["name"], card),
         '<section class="panel"><div class="ph"><h2>지금 할 일</h2></div><div style="padding:12px 18px">%s</div></section>' % 할 if 할 else "",
         _요약_html(card, cards, h, 중앙값), _흐름_html(h, 중앙값),
         '<div class="cols">%s%s</div>' % (_판정_html(card, 검토), _사람_html(card, 검토))]
    if "출처" in card:
        parts.append("<p>출처: %s · 실행 기기 %s</p>" % (esc(card["출처"].replace("이 기계", "이 기기")), esc(_기기_글(card["도는 기계"]))))
    parts.append("<h2>머리말</h2>" + (_표_html(("키", "값"), list(fm.items())) if fm else "<p>머리말 없음</p>"))
    try:
        if isinstance(본문, tuple):                  # 거울에서 못 읽음 — 사본 글로 돌아가지 않는다(머리말은 원격, 본문은 사본인 화면을 만들지 않는다)
            parts.append("<h2>본문</h2><p>본문을 원격에서 읽지 못함 — %s</p>" % esc(본문[1]))
            raise _본문_그림
        if isinstance(본문, str):
            text = 본문
        else:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        try:
            shown = 본문_그리기(text)
        except Exception:                            # 그리기가 무엇으로 실패하든 원문이 보인다
            shown = "<pre>%s</pre>" % esc(text)
        parts.append("<h2>본문</h2>" + shown)
    except _본문_그림:
        pass
    except OSError:
        parts.append("<h2>본문</h2><p>본문은 이 기기에 없음 — 원격에만 있는 카드</p>")
    parts.append("<h2>단계별 실행 기록</h2>")
    if h.get("상태오류"):
        parts.append("<p>%s</p>" % esc(h["상태오류"]))
    if h["단계"]:
        parts.append(_표_html(("단계", "회차", "시간", "비용", "모델", "판정", "지적 수"), [
            (st, v["runs"] or "—", _걸린(v["ms"]) if v["ms"] else "—", "$%.4f" % v["cost"] if v["cost"] else "—",
             v["model"] or "—", v["판정"] or "—", v["지적"] or "—") for st, v in sorted(h["단계"].items())]))
    elif not h["못찾음"]:
        parts.append("<p>실행 기록 없음</p>")
    parts += ["<p>기록 못 찾음 — %s</p>" % esc(x) for x in h["못찾음"]]
    try:
        재인계 = int(fm.get("재인계", "0") or 0)
    except ValueError:
        재인계 = 0
    parts.append("<p>이어받기 %d · 재인계 %d</p>" % (h["이어받기"], 재인계))
    parts.append("<h2>커밋</h2>")
    parts.append("<p>%s</p>" % esc(h["오류"]) if h["오류"] else
                 _표_html(("때", "단계", "제목"), h["커밋"]) if h["커밋"] else "<p>커밋 없음</p>")
    parts.append(_시나리오_절(card, cards, scenarios, _주소(item["name"])))
    parts.append(_기능_절(card, read_featuremap(item["path"])))
    parts.append(_지도_절(item, cards, scenarios, "카드:" + card["file"]))
    return CARD_TEMPLATE % {"name": esc(card["title"]), "head": "\n".join(위), "body": "\n".join(parts)}


def _없는_카드(name):
    body = '<p>그런 카드 없음 — %s</p>' % html.escape(name)
    return FILE_TEMPLATE % {"name": "그런 카드 없음", "body": body}


# ── 지난 작업 검색 (ISSUE-sc02-e6-search-2026-11-20) ──
# 요청마다 git 과 파일을 읽는다 — 색인을 두지 않고 화면 단위 잠깐 저장(`_잠깐저장`)만 둔다. 카드와 커밋을 잇는 규칙은 `read_card_history` 와 같다.
def find_lines(text, 낱말):
    """낱말(글자 그대로, 대소문자 무시)이 든 줄마다 {"앞", "줄", "뒤"}."""
    lines = text.splitlines()
    needle = 낱말.lower()
    return [{"앞": lines[i - 1] if i else "", "줄": line, "뒤": lines[i + 1] if i + 1 < len(lines) else ""}
            for i, line in enumerate(lines) if needle in line.lower()]


def _날짜(s):
    try:
        return dt.datetime.strptime(s, "%Y-%m-%d").strftime("%Y-%m-%d") == s
    except ValueError:
        return False


def _조건(qs):
    """쿼리 사전(`parse_qs` 모양)에서 (조건 사전, 까닭). 까닭이 비어 있지 않으면 찾지 않는다."""
    def g(k):
        return (qs.get(k) or [""])[0].strip()
    cond = {"낱말": g("q"), "시나리오": g("sc"), "기능": g("fn"), "기기": g("dev"), "시작": g("from"), "끝": g("to"),
            "반려": g("rej") == "1", "아래": None, "위": None, "프로젝트": g("p"), "종류": g("kind")}
    if cond["종류"] not in ("", "카드", "커밋", "인계"):
        return cond, "종류는 카드·커밋·인계"
    for k in ("시작", "끝"):
        if cond[k] and not _날짜(cond[k]):
            return cond, "날짜는 YYYY-MM-DD"
    if cond["시작"] and cond["끝"] and cond["시작"] > cond["끝"]:
        return cond, "기간의 시작이 끝보다 늦다"
    for k, key in (("아래", "cmin"), ("위", "cmax")):
        if g(key):
            try:
                v = float(g(key))
            except ValueError:
                v = -1.0
            if not 0 <= v < float("inf"):
                return cond, "비용 범위는 0 이상의 수"
            cond[k] = v
    return cond, ""


def _거르개_글(cond):
    out = []
    for k in ("시나리오", "기능", "기기"):
        if cond[k]:
            out.append("%s %s" % (k if k != "기능" else "기능 ID", cond[k]))
    if cond["시작"] or cond["끝"]:
        out.append("기간 %s~%s" % (cond["시작"], cond["끝"]))
    if cond["반려"]:
        out.append("반려 있음")
    if cond["아래"] is not None or cond["위"] is not None:
        out.append("비용 %s~%s 달러" % ("" if cond["아래"] is None else "%g" % cond["아래"],
                                     "" if cond["위"] is None else "%g" % cond["위"]))
    return out


_커밋_서식 = "\x1e" + _구분.join(["%H", "%ad", "%(trailers:key=Loop-Issue,valueonly)", "%(trailers:key=Loop-Card,valueonly)",
                                 "%(trailers:key=Loop-Verdict,valueonly)", "%B"])


def _커밋들(project):
    """[(해시, 날짜, 연결 이름들, 반려인가, 메시지 전체)] — 못 읽으면 예외."""
    r = _git_읽기(project, "log", "--all", "--date=format:%Y-%m-%d %H:%M", "--format=" + _커밋_서식)
    if r.returncode != 0:
        raise OSError("커밋 이력을 읽지 못했다")
    out = []
    for rec in r.stdout.split("\x1e")[1:]:
        f = rec.split(_구분, 5)
        if len(f) != 6:
            continue
        names = {x.strip().removesuffix(".md") for x in (f[2], f[3]) if x.strip()}
        out.append((f[0], f[1], names, f[4].strip() == "반려", f[5]))
    return out


def _소각_인계(project):
    """소각 커밋이 지운 인계 문서 {폴더 이름: 지워지기 전 글} — 같은 폴더가 여럿이면 가장 최근 것."""
    r = _git_읽기(project, "-c", "core.quotepath=false", "log", "--all", "--full-history", "--diff-filter=D", "-p", "--format=\x1e%H", "--",
                 ".workflow/*/10-handoff.md")          # --full-history: 가지 안에서 소각한 것도(_소각_로그 참고)
    out = {}
    if r.returncode != 0:
        return out
    for rec in r.stdout.split("\x1e")[1:]:
        folder, body, hunk = None, [], False
        for line in rec.splitlines():
            m = re.match(r"diff --git a/\.workflow/([^/]+)/10-handoff\.md ", line)
            if m:
                if folder and folder not in out:
                    out[folder] = "\n".join(body)
                folder, body, hunk = m.group(1), [], False
            elif line.startswith("@@"):
                hunk = True
            elif hunk and line.startswith("-"):
                body.append(line[1:])
        if folder and folder not in out:
            out[folder] = "\n".join(body)
    return out


def _카드_쓸것(card, cond):
    """머리말만으로 거르는 조건(시나리오·기능 ID·기기·기간)을 채우는가."""
    if cond["시나리오"] and card["시나리오"] != cond["시나리오"]:
        return False
    if cond["기능"] and cond["기능"] not in card["기능"]:
        return False
    if cond["기기"] and card["도는 기계"] != cond["기기"]:
        return False
    if cond["시작"] or cond["끝"]:
        d = card["갱신"]
        if not _날짜(d) or (cond["시작"] and d < cond["시작"]) or (cond["끝"] and d > cond["끝"]):
            return False
    return True


def _프로젝트_찾기(item, cond):
    out = {"name": item["name"], "오류": [], "카드": []}
    backlog = os.path.join(item["path"], "docs", "backlog")
    try:
        if not os.path.isdir(backlog):
            raise OSError("작업목록 폴더를 읽지 못했다: %s" % backlog)
        cards = merge_cards(read_cards(backlog), REMOTE.get(os.path.abspath(item["path"])), item.get("기기", ""))
    except Exception as e:                            # 한 프로젝트의 실패가 다른 프로젝트를 막지 않는다
        out["오류"].append(str(e))
        return out
    cards = [c for c in cards if _카드_쓸것(c, cond)]
    낱말 = cond["낱말"]
    commits = None
    if 낱말 or cond["반려"]:
        try:
            commits = _커밋들(item["path"])
        except Exception:
            out["오류"].append("커밋 이력을 읽지 못했다")
    stems = {os.path.splitext(c["file"])[0] for c in cards}
    linked = {s: [] for s in stems}
    for 커밋 in commits or []:
        for s in stems & 커밋[2]:
            linked[s].append(커밋)
    if cond["반려"]:
        cards = [c for c in cards if any(x[3] for x in linked[os.path.splitext(c["file"])[0]])]
    handoffs = {}
    if 낱말 and commits is not None:
        for p in glob.glob(os.path.join(item["path"], ".workflow", "*", "10-handoff.md")):
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    handoffs[os.path.basename(os.path.dirname(p))] = f.read()
            except OSError:
                pass
        try:
            for folder, text in _소각_인계(item["path"]).items():
                handoffs.setdefault(folder, text)
        except Exception:
            pass
    owner = {}                                        # 폴더 이름 → 가장 긴 카드 이름
    for folder in handoffs:
        names = [s for s in stems if folder.startswith(s + "-")]
        if names:
            owner[folder] = max(names, key=len)
    for c in cards:
        stem = os.path.splitext(c["file"])[0]
        found = []
        if 낱말:
            if not c.get("원격만"):
                try:
                    with open(os.path.join(backlog, c["file"]), encoding="utf-8", errors="replace") as f:
                        found += [dict(x, 출처="카드 본문", 어디="") for x in find_lines(f.read(), 낱말)]
                except OSError:
                    pass
            for sha, 때, _, _, msg in linked[stem]:
                found += [dict(x, 출처="커밋 메시지", 어디="%s %s" % (sha[:7], 때), 제목=(msg.strip().splitlines() or [""])[0])
                          for x in find_lines(msg, 낱말)]
            for folder in sorted(f for f, o in owner.items() if o == stem):
                found += [dict(x, 출처="인계 문서", 어디=folder) for x in find_lines(handoffs[folder], 낱말)]
            if not found:
                continue
        if cond["아래"] is not None or cond["위"] is not None:
            cost = sum(v["cost"] for v in read_card_history(item["path"], c["file"])["단계"].values())
            if (cond["아래"] is not None and cost < cond["아래"]) or (cond["위"] is not None and cost > cond["위"]):
                continue
        out["카드"].append({"file": c["file"], "title": c["title"], "상태": c["상태"], "갱신": c["갱신"], "찾은 것": found,
                           "href": "/p/%s/%s" % (urllib.parse.quote(item["name"], safe=""), urllib.parse.quote(c["file"], safe=""))})
    return out


def search(items, qs):
    """(결과, 까닭) — 낱말·거르개가 모두 비면 아무것도 읽지 않는다. 까닭이 있으면 찾지 않는다. 결과는 카드나 오류가 있는 프로젝트만."""
    cond, 까닭 = _조건(qs)
    if 까닭 or not (cond["낱말"] or _거르개_글(cond)):
        return [], 까닭
    found = [_프로젝트_찾기(p, cond) for p in items if not cond["프로젝트"] or p["name"] == cond["프로젝트"]]
    return [r for r in found if r["카드"] or r["오류"]], ""


def _찾은줄(줄, 낱말):
    """찾은 줄 하나를 escape 한 HTML 로. 낱말이 앞쪽 40자보다 뒤면 앞을 「… 」로 자르고, 낱말마다 `<mark>` 를 씌운다."""
    esc = html.escape
    줄 = 줄.strip()
    if not 낱말:
        return esc(줄)
    m = re.search(re.escape(낱말), 줄, re.I)
    if m and m.start() > 40:
        줄 = "… " + 줄[m.start() - 20:]
    out, pos = [], 0
    for m in re.finditer(re.escape(낱말), 줄, re.I):
        out += [esc(줄[pos:m.start()]), "<mark>%s</mark>" % esc(m.group())]
        pos = m.end()
    return "".join(out) + esc(줄[pos:])


def _짧은_날짜(d):
    return d[5:10] if len(d) >= 10 and d[4] == "-" else "—"


def _묶음(결과, 낱말):
    """결과를 종류별 줄로 묶는다 — {"가장 맞는 것", "카드", "커밋", "인계 문서"} 각각 줄 목록. 줄 = 프로젝트·상태·날짜·제목·줄·href."""
    def 줄(r, c, 상태, 날짜, 제목, 찾음):
        return {"프로젝트": r["name"], "상태": 상태, "날짜": _짧은_날짜(날짜), "제목": 제목, "줄": 찾음, "href": c["href"]}

    def 카드줄(r, c):
        본문 = [x for x in c["찾은 것"] if x["출처"] == "카드 본문"]
        return 줄(r, c, c["상태"], c["갱신"], c["title"], (본문 or c["찾은 것"] or [{"줄": ""}])[0]["줄"])

    카드, 커밋, 인계, 본 = [], [], [], set()
    for r in 결과:
        for c in r["카드"]:
            if not 낱말 or any(x["출처"] == "카드 본문" for x in c["찾은 것"]):
                카드.append(카드줄(r, c))
            for x in c["찾은 것"]:
                if x["출처"] == "커밋 메시지":
                    sha, _, 때 = x["어디"].partition(" ")
                    키 = ("커밋", r["name"], sha)
                    if 키 not in 본:
                        본.add(키)
                        커밋.append(줄(r, c, sha, 때, x.get("제목", ""), x["줄"]))
                elif x["출처"] == "인계 문서":
                    키 = ("인계", r["name"], x["어디"])
                    if 키 not in 본:
                        본.add(키)
                        인계.append(줄(r, c, c["상태"], c["갱신"], c["title"], x["줄"]))
    best = []
    if 낱말:
        제목 = [(r, c) for r in 결과 for c in r["카드"] if 낱말.lower() in c["title"].lower()]
        본문 = [(r, c) for r in 결과 for c in r["카드"] if any(x["출처"] == "카드 본문" for x in c["찾은 것"])]
        고름 = max(제목, key=lambda rc: rc[1]["갱신"]) if 제목 else (본문[0] if 본문 else None)
        best = [카드줄(*고름)] if 고름 else []
    return {"가장 맞는 것": best, "카드": 카드, "커밋": 커밋, "인계 문서": 인계}


def _검색_주소(qs, **바꿈):
    """지금 쿼리에서 `바꿈` 만 바꾼 검색 주소. 값이 빈 글자면 그 열쇠를 뺀다. 화면 형식(`as`)은 가져가지 않는다."""
    q = {k: v for k, v in qs.items() if k != "as"}
    for k, v in 바꿈.items():
        if v:
            q[k] = [v]
        else:
            q.pop(k, None)
    return "/search?" + urllib.parse.urlencode(q, doseq=True)


def _검색_입력(qs, 이름들=(), 건수=""):
    """검색 한 줄·거르개 칩 줄·숨은 제출 단추 — 폼 하나. 쿼리 이름 아홉(q·sc·fn·dev·from·to·rej·cmin·cmax)이 모두 이 안에 있다."""
    esc = html.escape
    cond = _조건(qs)[0]

    def v(k):
        return esc((qs.get(k) or [""])[0], quote=True)
    box = lambda k, label, typ="text": '<label>%s <input type="%s" name="%s" value="%s"></label>' % (label, typ, k, v(k))
    rej = (qs.get("rej") or [""])[0] == "1"
    칩 = lambda 글, 켬, href: '<a class="sr-chip%s" href="%s">%s</a>' % (" on" if 켬 else "", esc(href, quote=True), esc(글))
    chips = [칩("모든 프로젝트", not cond["프로젝트"], _검색_주소(qs, p=""))]
    chips += [칩(n, cond["프로젝트"] == n, _검색_주소(qs, p="" if cond["프로젝트"] == n else n)) for n in 이름들]
    chips += [칩(k if k != "인계" else "인계 문서", cond["종류"] == k, _검색_주소(qs, kind="" if cond["종류"] == k else k))
              for k in ("카드", "커밋", "인계")]
    기간 = "기간: %s~%s" % (cond["시작"], cond["끝"]) if cond["시작"] or cond["끝"] else "기간"
    chips.append('<details class="sr-d"%s><summary class="sr-chip%s">%s</summary>%s %s</details>' % (
        " open" if cond["시작"] or cond["끝"] else "", " on" if cond["시작"] or cond["끝"] else "", esc(기간),
        box("from", "시작", "date"), box("to", "끝", "date")))
    더 = any(cond[k] for k in ("시나리오", "기능", "기기", "반려")) or cond["아래"] is not None or cond["위"] is not None
    chips.append('<details class="sr-d"%s><summary class="sr-chip%s">+ 필터</summary>%s %s %s '
                 '<label>반려 <select name="rej"><option value="">—</option><option value="1"%s>반려 있음</option></select></label> %s %s</details>'
                 % (" open" if 더 else "", " on" if 더 else "", box("sc", "시나리오"), box("fn", "기능 ID"), box("dev", "기기"),
                    " selected" if rej else "", box("cmin", "비용 아래(달러)", "number"), box("cmax", "위", "number")))
    숨김 = "".join('<input type="hidden" name="%s" value="%s">' % (k, v(k)) for k in ("p", "kind") if v(k))
    return ('<form method="get" action="/search"><label class="sr-box"><span aria-hidden="true">⌕</span>'
            '<input type="search" name="q" value="%s" placeholder="낱말" aria-label="검색어"><span class="sr-cnt">%s</span></label>%s'
            '<div class="sr-chips">%s</div><button type="submit" class="sr-sub">찾기</button></form>'
            % (v("q"), esc(건수), 숨김, "".join(chips)))


def _묶음_그리기(이름, 줄들, 낱말, qs, 모두):
    esc = html.escape
    kind = {"카드": "카드", "커밋": "커밋", "인계 문서": "인계"}[이름]
    보일 = 줄들 if 모두 else 줄들[:5]
    head = '<div class="sr-h"><b>%s</b><span class="sr-n">%d</span>' % (esc(이름), len(줄들))
    if len(줄들) > 5 and not 모두:
        head += '<a class="sr-more" href="%s">%d건 모두</a>' % (esc(_검색_주소(qs, kind=kind), quote=True), len(줄들))
    rows = []
    for x in 보일:
        rows.append('<a class="sr-r" href="%s"><span class="sr-meta"><span class="sr-b">%s</span><span class="sr-m">%s · %s</span></span>'
                    '<span class="sr-t">%s</span>%s</a>'
                    % (esc(x["href"], quote=True), esc(x["프로젝트"]), esc(x["상태"]), esc(x["날짜"]), esc(x["제목"]),
                       '<span class="sr-l">%s</span>' % _찾은줄(x["줄"], 낱말) if x["줄"] else ""))
    return '<div class="sr-g" data-g="%s">%s</div>%s</div>' % (esc(이름), head, "".join(rows))


def render_search(qs, 결과, 까닭, 초=None, 이름들=None):
    """검색 화면 HTML. 값은 모두 escape 한다. `이름들` 은 칩으로 보일 프로젝트 이름(없으면 결과에 나온 프로젝트)."""
    esc = html.escape
    cond = _조건(qs)[0]
    거르개 = _거르개_글(cond)
    활성 = bool(cond["낱말"] or 거르개) and not 까닭
    n = sum(len(r["카드"]) for r in 결과)
    건수 = ("%d건" % n + (" · %.1f초" % 초 if 초 is not None else "")) if 활성 else ""
    parts = [_검색_입력(qs, [r["name"] for r in 결과] if 이름들 is None else 이름들, 건수)]
    if 까닭:
        parts.append("<p>%s</p>" % esc(까닭))
    elif not 활성:
        parts.append("<p>낱말이나 필터를 넣고 찾는다</p>")
    else:
        if 거르개:
            parts.append('<p class="sr-flt">필터: %s</p>' % esc(", ".join(거르개)))
        for r in 결과:
            parts += ["<p>%s: 찾지 못함 — %s</p>" % (esc(r["name"]), esc(x)) for x in r["오류"]]
        if not n:
            parts.append("<p>찾은 것 없음</p>")
            if cond["낱말"] and 거르개:
                parts.append('<p><a href="%s">필터를 풀고 「%s」만으로 찾기</a></p>'
                             % (esc(_검색_주소({"q": [cond["낱말"]]}), quote=True), esc(cond["낱말"])))
            elif not cond["낱말"]:
                parts.append("<p>낱말을 넣고 찾는다</p>")
        묶음 = _묶음(결과, cond["낱말"])
        if not cond["종류"] and 묶음["가장 맞는 것"]:
            x = 묶음["가장 맞는 것"][0]
            parts.append('<div class="sr-g" data-g="가장 맞는 것"><div class="sr-h"><b>가장 맞는 것</b><span class="sr-n">1</span></div>'
                         '<a class="sr-r" href="%s"><span class="sr-meta"><span class="sr-b">%s</span><span class="sr-m">%s · %s</span></span>'
                         '<span class="sr-t">%s</span>%s</a></div>'
                         % (esc(x["href"], quote=True), esc(x["프로젝트"]), esc(x["상태"]), esc(x["날짜"]), esc(x["제목"]),
                            '<span class="sr-l">%s</span>' % _찾은줄(x["줄"], cond["낱말"]) if x["줄"] else ""))
        for 이름 in ("카드", "커밋", "인계 문서"):
            kind = {"카드": "카드", "커밋": "커밋", "인계 문서": "인계"}[이름]
            if 묶음[이름] and cond["종류"] in ("", kind):
                parts.append(_묶음_그리기(이름, 묶음[이름], cond["낱말"], qs, bool(cond["종류"])))
    틀 = FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>', '<a href="/">← %s</a>' % 화면이름["home"])
    return 틀 % {"name": "지난 작업 검색", "body": "\n".join(parts)}


def search_json(items, 결과, 까닭, 낱말=""):
    cards = [{"프로젝트": r["name"], "title": c["title"], "href": c["href"],
              "줄": c["찾은 것"][0]["줄"] if c["찾은 것"] else ""} for r in 결과 for c in r["카드"]]
    best = _묶음(결과, 낱말)["가장 맞는 것"]
    best = {"프로젝트": best[0]["프로젝트"], "title": best[0]["제목"], "href": best[0]["href"], "줄": best[0]["줄"]} if best else None
    return json.dumps({"건": len(cards), "까닭": 까닭, "카드": cards, "가장 맞는 것": best,
                       "프로젝트": [{"name": p["name"], "href": "/p/%s/board.html" % urllib.parse.quote(p["name"], safe="")}
                                 for p in items]}, ensure_ascii=False)


# ── 기계별 시간 막대 (ISSUE-sc02-e8-timeline-2026-11-20) ──
# 요청마다 git 을 읽는다 — 색인을 두지 않고 화면 단위 잠깐 저장(`_잠깐저장`)만 둔다. 이어받기·재인계를 세는 규칙은 `read_card_history` 와 같다 —
# 바꿀 때 두 곳(`_이력_서식` 의 `Loop-Resumed` 읽기·`read_card_history` 의 셈과 아래 `read_timeline_project`)을 함께 고친다.
_시간_서식 = "\x1e" + _구분.join(["%H", "%ct", "%s"] + ["%(trailers:key=Loop-" + k + ",valueonly)" for k in ("Issue", "Card", "Resumed", "Stage")])


_카드글_저장 = {}                                       # {(프로젝트, 해시, 카드 파일): 글 또는 None(커밋은 있는데 파일이 없음)} — 커밋 내용은 안 바뀌어 무효화가 없다
_카드글_저장_상한 = 20000


def _카드_내용들(project, 쪽지):
    """`[(해시, 카드 파일)]` 의 그 커밋 때 카드 파일 내용 `{(해시, 카드 파일): 글}`. 없는 것은 빠진다.
    읽은 것은 저장해 두고 다시 묻지 않는다. 「커밋 객체가 이 기계에 없음」만 저장하지 않는다 — 원격을 받으면 읽히기 때문이다."""
    out, 새로 = {}, []
    for x in dict.fromkeys(쪽지):
        if (project,) + x in _카드글_저장:
            if _카드글_저장[(project,) + x] is not None:
                out[x] = _카드글_저장[(project,) + x]
        else:
            새로.append(x)
    if not 새로:
        return out
    커밋들 = list(dict.fromkeys(h for h, _ in 새로))     # 같은 입력에 커밋마다 `<해시>^{commit}` 줄을 덧붙여 「커밋 없음」과 「파일 없음」을 가른다
    r = subprocess.run(["git", "-C", _읽을_저장소(project), "cat-file", "--batch"], capture_output=True, timeout=30,
                       input="".join(["%s:docs/backlog/%s\n" % x for x in 새로] + ["%s^{commit}\n" % h for h in 커밋들]).encode("utf-8"))
    data, pos, 읽음, 있는커밋 = r.stdout, 0, {}, set()
    for key in 새로 + [(h, None) for h in 커밋들]:
        end = data.index(b"\n", pos)
        head = data[pos:end].decode("utf-8", "replace").split()
        pos = end + 1
        if len(head) == 3 and head[1] in ("blob", "commit"):
            size = int(head[2])
            if key[1] is None:
                있는커밋.add(key[0])
            elif head[1] == "blob":
                읽음[key] = data[pos:pos + size].decode("utf-8", "replace")
            pos += size + 1
    if r.returncode == 0:
        if len(_카드글_저장) + len(새로) > _카드글_저장_상한:
            _카드글_저장.clear()
        for key in 새로:
            if key in 읽음:
                _카드글_저장[(project,) + key] = 읽음[key]
            elif key[0] in 있는커밋:
                _카드글_저장[(project,) + key] = None
    out.update(읽음)
    return out


def _시간_읽기(project, 끝):
    """`read_timeline_project` 의 git 몫 — `{"커밋", "끝_읽힘", "머리말": {카드: [머리말 커밋 줄]}, "끝머리": {카드: 원격 끝 트리의 머리말 또는 None(깨짐)}}`.
    `끝머리` 에 없는 카드는 끝 트리에 그 파일이 없다. 카드 글은 `cat-file --batch` 한 번으로 읽는다. 못 읽으면 OSError."""
    log = ["git", "-C", _읽을_저장소(project), "log", "--all"] + ([끝] if 끝 else []) + ["--format=" + _시간_서식]
    r = subprocess.run(log, capture_output=True, text=True, timeout=30)
    끝_읽힘 = bool(끝) and r.returncode == 0              # 끝을 붙여 읽혔으면 그 끝 커밋이 이 기계에 있다 — 「지금」을 원격 끝 트리에서 읽을 수 있다
    if r.returncode != 0 and 끝:                       # 원격 끝 객체가 이 기계에 없으면 이 기계 참조만 읽는다
        r = subprocess.run(log[:5] + log[6:], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise OSError("커밋 이력을 읽지 못했다: %s" % (r.stderr.strip().splitlines() or ["git 실패"])[-1])
    commits = []
    for rec in r.stdout.split("\x1e")[1:]:
        f = [x.strip() for x in rec.split(_구분)]
        if len(f) == 7:
            commits.append({"sha": f[0], "때": dt.datetime.fromtimestamp(int(f[1])), "제목": f[2],
                            "issue": f[3].removesuffix(".md"), "card": f[4].removesuffix(".md"), "resumed": f[5] == "true", "stage": f[6]})
    commits.sort(key=lambda c: c["때"])
    heads = [c for c in commits if c["card"] and not c["issue"] and c["제목"].startswith("작업목록:")]
    후보 = sorted({c["card"] for c in heads} | {c["issue"] for c in commits if c["issue"]}) if 끝 else []   # 원격 끝 머리말을 볼 카드 — 같은 프로세스로 함께 읽는다
    내용 = _카드_내용들(project, [(c["sha"], c["card"] + ".md") for c in heads] + [(끝, card + ".md") for card in 후보])
    by_card = {}
    for c in heads:
        text = 내용.get((c["sha"], c["card"] + ".md"))
        if text is None:                                # 카드 파일 내용을 못 읽은 커밋은 건너뛴다
            continue
        fm = remote_front_matter(text) or {}
        by_card.setdefault(c["card"], []).append({**c, "fm": fm, "제목글": next((x[2:].strip() for x in text.splitlines() if x.startswith("# ")), c["card"]),
                                                   "열쇠": c["제목"].partition(" — ")[2]})
    끝머리 = {card: remote_front_matter(내용[(끝, card + ".md")]) for card in 후보 if (끝, card + ".md") in 내용}
    return {"커밋": commits, "끝_읽힘": 끝_읽힘, "머리말": by_card, "끝머리": 끝머리}


def read_timeline_project(project, 끝=None, now=None):
    """한 프로젝트의 시간 막대 자료 — {"구간": [...], "작은 수정": [(때, 제목)], "완료 때": {카드 파일: 때},
    "기다림": [...], "병합": [(때, 누가)], "이어받기 때": [때]}. 구간마다 `국면` 조각이 붙는다. git 을 못 읽으면 OSError.
    git 몫(`_시간_읽기`)은 뒤에서 계산해 둔 것을 쓴다."""
    now = now or dt.datetime.now()
    재료 = _재료("시간", project, 끝, _시간_읽기)
    commits, 끝_읽힘, by_card, 끝머리 = 재료["커밋"], 재료["끝_읽힘"], 재료["머리말"], 재료["끝머리"]
    steps, 이어받음 = {}, {}
    for c in commits:
        if c["issue"]:
            steps.setdefault(c["issue"], []).append(c)
        if c["resumed"]:
            for k in {c["issue"], c["card"]} - {""}:
                이어받음.setdefault(k, []).append(c["때"])

    def 지금(card):                                      # 지금 카드 머리말 — 작업 사본 파일, 없으면 마지막 머리말 커밋 내용
        path = 카드_경로(project, card + ".md")
        if os.path.isfile(path):
            return front_matter(path), title(path)
        last = (by_card.get(card) or [None])[-1]
        return (last["fm"], last["제목글"]) if last else ({}, card)

    def 지금_상태(card, 사본_머리):                      # (지금 머리말, 지워진 카드인가) — 원격 끝이 읽혔으면 끝 트리, 못 읽으면(끝 객체 없음·깨진 머리말) 작업 사본
        if 끝_읽힘:
            if card not in 끝머리:
                return {}, True
            if 끝머리[card] is not None:
                return 끝머리[card], False
        if os.path.isfile(카드_경로(project, card + ".md")):
            return 사본_머리, False
        return {}, True

    이기계 = this_machine_read()
    호스트 = socket.gethostname() if 이기계 else ""

    def 기계(fm):
        돈 = _기기_이름(fm.get("돈기계"))
        if 이기계 and 돈 == 호스트:                       # 옛 기록이 호스트 이름으로 남긴 이 기계 — 같은 이름으로 묶는다
            돈 = 이기계
        return next((v for v in (돈, _기기_이름(fm.get("기기"))) if v), "기기 모름")

    구간, 완료때, 기다림 = [], {}, []
    cards = set(by_card) | set(steps)
    for card in sorted(cards):
        resumed = 이어받음.get(card, [])
        now_fm, now_title = 지금(card)
        지금머리, 지워짐 = 지금_상태(card, now_fm)
        n_resumed = len(resumed)
        n_hand = int(now_fm.get("재인계", "")) if now_fm.get("재인계", "").isdigit() else 0
        seq = by_card.get(card)
        if not seq:
            times = [c["때"] for c in steps[card]]
            기 = 기계(now_fm)
            if 기 == "기기 모름" and card in 끝머리:          # 이 기계 머리말에 기기가 없으면 원격 끝 트리의 같은 카드 머리말을 본다
                기 = 기계(끝머리[card] or {})
            구간.append({"카드": card + ".md", "제목": now_title, "기계": 기, "시작": min(times), "끝": max(times), "진행 중": False,
                       "기록 없음": True, "끊김": [(t, "이어받기") for t in sorted(set(resumed)) if min(times) <= t <= max(times)],
                       "이어받기": n_resumed, "재인계": n_hand, "국면": []})
            완료때[card + ".md"] = max(times)
            continue
        run, prev, wait, 아는기계 = None, None, None, None
        for c in seq:
            state = c["fm"].get("상태", "대기")
            if 기계(c["fm"]) != "기기 모름":
                아는기계 = 기계(c["fm"])
            if state == "진행":
                run = (run or {"시작": c["때"], "커밋": []})
                run["커밋"].append(c)
            elif run:
                구간.append(_구간_만들기(card, run, c["때"], False, 기계, n_resumed, n_hand, resumed, steps.get(card, [])))
                run = None
            종류 = _기다림_종류(c["fm"])
            if wait and wait["종류"] != 종류:               # 기다림이 풀렸거나 종류가 바뀌면 이 머리말 커밋에서 구간을 닫는다
                기다림.append({**wait, "끝": c["때"], "진행 중": False})
                wait = None
            if 종류 and not wait:
                wait = {"카드": card + ".md", "제목": c["제목글"], "기계": 아는기계 or "기기 모름", "시작": c["때"], "종류": 종류}
            if state == "완료" and prev != "완료":
                완료때[card + ".md"] = c["때"]
            prev = state
        마지막단계 = max((c["때"] for c in steps.get(card, [])), default=None)
        if run:
            if 지워짐 or 지금머리.get("상태") != "진행":    # 지금 진행이 아닌데 열린 채 — 닫는 커밋이 꼬리표가 없거나 카드가 지워졌다. 지금까지 늘리지 않고 닫을 근거에서 닫는다
                끝점 = next((t for t in (완료때.get(card + ".md"), 마지막단계, seq[-1]["때"] if 지워짐 else None) if t and t > run["시작"]), None)
                if 끝점:
                    구간.append(_구간_만들기(card, run, min(끝점, now), False, 기계, n_resumed, n_hand, resumed, steps.get(card, [])))
            else:
                구간.append(_구간_만들기(card, run, now, True, 기계, n_resumed, n_hand, resumed, steps.get(card, [])))
        if wait and (지워짐 or 지금머리.get("상태") == "완료"):  # 지금 완료(또는 지워짐)인데 기다림이 열린 채 — 닫는 커밋이 꼬리표가 없어 못 읽은 것. 완료 때, 없으면 마지막 단계 커밋(지워짐은 마지막 머리말 커밋)으로 닫는다
            끝점 = 완료때.get(card + ".md") or 마지막단계 or (seq[-1]["때"] if 지워짐 else None)
            if 끝점 and wait["시작"] < min(끝점, now):
                기다림.append({**wait, "끝": min(끝점, now), "진행 중": False})
        elif wait:
            기다림.append({**wait, "끝": now, "진행 중": True})
    작은 = [(c["때"], c["제목"]) for c in commits if c["제목"].startswith("작은 수정:")]
    병합 = [(c["때"], _병합_누가(c["제목"])[0]) for c in commits if _병합_누가(c["제목"])]
    return {"구간": 구간, "작은 수정": 작은, "완료 때": 완료때, "기다림": 기다림, "병합": 병합,
            "이어받기 때": [c["때"] for card in sorted(steps) for c in _이어받기_묶음_첫(steps[card])]}


# 멈춘 종류 이름은 `bin/runner.py` 의 `STOP_KIND_RULES`·`stop_kind` 종류 이름의 사본이다 — 보드는 러너를 가져오지 못해 바꿀 때 두 곳을 함께 고친다.
_기다림_이름 = {"검토": "병합 기다림", "보류": "보류", "멈춤": "멈춤(사람 결정·기타)", "오류": "멈춤(오류)", "일시": "멈춤(일시적 실패)"}
_오류_멈춘종류 = ("범위 밖 파일 변경", "산출물 형식 오류", "기준 가지 실패", "기존 시험 실패")
_일시_멈춘종류 = ("일시적 실패", "시간 초과")


def _기다림_종류(fm):
    """머리말 하나의 기다림 종류 — 검토·보류·멈춤·오류·일시, 기다림이 아니면 "". `멈춘이유` 가 차 있으면 상태보다 이긴다."""
    if (fm.get("멈춘이유") or "").strip():
        종류 = (fm.get("멈춘종류") or "").strip()
        return "오류" if 종류 in _오류_멈춘종류 else "일시" if 종류 in _일시_멈춘종류 else "멈춤"
    return {"보류": "보류", "검토": "검토"}.get(fm.get("상태", "대기"), "")


def _이어받기_묶음_첫(단계들):
    """한 카드의 단계 커밋에서 이어받아 다시 시작한 실행마다 한 커밋 — 앞 커밋이 이어받기가 아닌 이어받기 커밋,
    또는 앞 커밋도 이어받기지만 앞 실행과 다른 때에 01 단계가 다시 시작된 것(새 실행은 01 부터 「이어받음」 커밋을 남긴다).
    한 실행의 커밋은 같은 때에 찍혀 순서가 섞이므로 「앞 실행의 때」와 견준다."""
    앞, 시작때 = None, None
    for c in sorted(단계들, key=lambda x: x["때"]):
        if c["resumed"] and (not (앞 and 앞["resumed"]) or (c["stage"] == "01" and c["때"] != 시작때)):
            yield c
            시작때 = c["때"]
        앞 = c


def _국면_나누기(시작, 끝, 단계들):
    """구간 `[시작, 끝]` 을 단계 커밋으로 자른 `[{"국면", "시작", "끝"}]`. 조각은 앞 단계 커밋(첫 조각은 구간 시작)부터 이 커밋까지이고
    색은 이 커밋 단계의 국면이다. 이어받기 묶음의 첫 커밋(앞 단계 커밋이 이어받기가 아닌 것)으로 끝나는 조각은 「멈춤」이다.
    국면을 모르는 단계(`07a` 등)는 조각을 만들지 않아 그 시간이 다음 조각에 들어간다."""
    out, prev, 앞 = [], 시작, None
    for c in sorted(단계들, key=lambda x: x["때"]):
        if c["때"] > 끝:
            break
        if c["때"] >= 시작:
            국면 = "멈춤" if c["resumed"] and 앞 is not None and not 앞["resumed"] else STAGE_PHASE.get(c["stage"])
            if 국면 and c["때"] > prev:
                out.append({"국면": 국면, "시작": prev, "끝": c["때"]})
                prev = c["때"]
        앞 = c
    return out


def _구간_만들기(card, run, 끝, 진행중, 기계, n_resumed, n_hand, resumed, 단계들=()):
    last = run["커밋"][-1]
    cuts = [(t, "이어받기") for t in sorted(set(resumed)) if run["시작"] <= t <= 끝]
    cuts += [(c["때"], "재인계") for c in run["커밋"] if "재인계" in [k.strip() for k in c["열쇠"].split(",")]]
    return {"카드": card + ".md", "제목": last["제목글"], "기계": 기계(last["fm"]), "시작": run["시작"], "끝": 끝, "진행 중": 진행중,
            "기록 없음": False, "끊김": sorted(cuts), "이어받기": n_resumed, "재인계": n_hand, "국면": _국면_나누기(run["시작"], 끝, 단계들)}


def timeline_period(qs, today, 일수=7):
    """볼 기간 `(시작 datetime, 끝 datetime, 까닭)`. 끝은 마지막 날 다음 날 00:00. 기본은 오늘을 끝으로 한 `일수`일(첫 화면은 7, `/timeline` 은 2)."""
    today = dt.datetime(today.year, today.month, today.day)
    기본 = (today - dt.timedelta(days=일수 - 1), today + dt.timedelta(days=1),
          "볼 기간을 읽지 못해 오늘까지 %s로 보인다" % ("48시간" if 일수 == 2 else "%d일" % 일수))
    g = lambda k: (qs.get(k) or [""])[0].strip()          # noqa: E731
    a, z = g("시작"), g("끝")
    if not a and not z:
        return 기본[0], 기본[1], ""
    if (a and not _날짜(a)) or (z and not _날짜(z)):
        return 기본
    last = dt.datetime.strptime(z, "%Y-%m-%d") if z else today
    first = dt.datetime.strptime(a, "%Y-%m-%d") if a else last - dt.timedelta(days=일수 - 1)
    if first > last:
        return 기본
    return first, last + dt.timedelta(days=1), ""


_움직임_서식 = "\x1e" + _구분.join(["%ct"] + ["%(trailers:key=Loop-" + k + ",valueonly)" for k in ("Issue", "Card", "Plugin")])


def read_moves(project, 끝=None):
    """커밋마다 `{"때", "카드"(.md 뺀 이름), "단계"(러너 단계 커밋이면 True), "판"}`. 카드는 `Loop-Issue`, 없으면 `Loop-Card`. 못 읽으면 OSError.
    뒤에서 계산해 둔 것을 쓴다(`_재료`)."""
    return _재료("움직임", project, 끝, _움직임_읽기)


def _움직임_읽기(project, 끝):
    log = ["git", "-C", _읽을_저장소(project), "log", "--all"] + ([끝] if 끝 else []) + ["--format=" + _움직임_서식]
    r = subprocess.run(log, capture_output=True, text=True, timeout=30)
    끝_읽힘 = bool(끝) and r.returncode == 0              # 끝을 붙여 읽혔으면 그 끝 커밋이 이 기계에 있다 — 「지금」을 원격 끝 트리에서 읽을 수 있다
    if r.returncode != 0 and 끝:                       # 원격 끝 객체가 이 기계에 없으면 이 기계 참조만 읽는다
        r = subprocess.run(log[:5] + log[6:], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise OSError("커밋 이력을 읽지 못했다: %s" % (r.stderr.strip().splitlines() or ["git 실패"])[-1])
    out = []
    for rec in r.stdout.split("\x1e")[1:]:
        f = [x.strip() for x in rec.split(_구분)]
        if len(f) == 4 and (f[1] or f[2]):
            out.append({"때": dt.datetime.fromtimestamp(int(f[0])), "카드": (f[1] or f[2]).removesuffix(".md"), "단계": bool(f[1]), "판": f[3]})
    return sorted(out, key=lambda m: m["때"])


# ── 최근 활동 피드 (ISSUE-sc02-e20-activity-feed-2026-11-20) ──
FEED_MAX = 30
_피드_서식 = "\x1e" + _구분.join(["%H", "%ct"] + ["%(trailers:key=Loop-" + k + ",valueonly)" for k in ("Issue", "Card", "Stage", "Verdict")])


def _피드_읽기(project, 끝):
    """`read_feed` 의 git 몫 — `(커밋들, {머리말 커밋: 카드 파일 diff})`. 못 읽으면 OSError."""
    def git(*args):
        r = subprocess.run(["git", "-C", _읽을_저장소(project), "-c", "core.quotepath=false", *args], capture_output=True, text=True, timeout=30)
        if r.returncode != 0 and 끝 and args[0] == "log" and 끝 in args:      # 원격 끝 객체가 이 기계에 없으면 이 기계 참조만 읽는다
            return git(*[a for a in args if a != 끝])
        if r.returncode != 0:
            raise OSError("커밋 이력을 읽지 못했다: %s" % (r.stderr.strip().splitlines() or ["git 실패"])[-1])
        return r.stdout

    commits = []
    for rec in git("log", "--all", *([끝] if 끝 else []), "--format=" + _피드_서식).split("\x1e")[1:]:
        f = [x.strip() for x in rec.split(_구분)]
        if len(f) == 6:
            commits.append(dict(zip(("sha", "때", "이슈", "카드", "단계", "판정"), f)))
    heads = [c for c in commits if c["카드"] and not c["단계"]]
    diffs = {}
    if heads:                                          # 머리말 커밋의 카드 파일 diff 만 한 번에 읽는다
        for rec in git("log", "--no-walk=unsorted", "--unified=0", "--no-color", "--format=\x1e%H", *[c["sha"] for c in heads],
                       "--", "docs/backlog").split("\x1e")[1:]:
            sha, _, diff = rec.partition("\n")
            diffs[sha.strip()] = diff
    return commits, diffs


def read_feed(project, 끝, 기계맵):
    """프로젝트 한 곳의 활동 줄 `{"때", "카드", "단계", "결과", "기계"}`. 못 읽으면 OSError. git 몫은 뒤에서 계산해 둔 것을 쓴다.

    단계 커밋(`Loop-Stage`)은 `Loop-Verdict` 가 통과·반려일 때만, 머리말 커밋(`Loop-Card` 만)은 카드 파일의 `멈춘이유:` 가
    빈 값에서 채워지면 「멈춤」, 아니면 `상태:` 가 바뀌면 「상태 → 새 값」. 기계는 `기계맵`(카드 파일 → 도는 기계), 모르면 「기기 모름」."""
    commits, diffs = _재료("피드", project, 끝, _피드_읽기)
    out = []
    for c in commits:
        card = c["카드"] if c["카드"].endswith(".md") else c["카드"] + ".md"
        if c["단계"]:
            if c["판정"] not in ("통과", "반려") or not c["이슈"]:
                continue
            card, 단계, 결과 = c["이슈"].removesuffix(".md") + ".md", c["단계"], c["판정"]
        elif c["카드"]:
            old, new, 파일 = {}, {}, ""
            for line in diffs.get(c["sha"], "").splitlines():
                if line.startswith("+++ "):
                    파일 = os.path.basename(line[4:])
                for sign, d in (("-", old), ("+", new)):
                    for k in ("상태", "멈춘이유"):
                        if 파일 == card and line.startswith(sign + k + ":"):
                            d[k] = line[len(sign) + len(k) + 1:].strip()
            if new.get("멈춘이유") and not old.get("멈춘이유"):
                단계, 결과 = "머리말", "멈춤"
            elif "상태" in old and new.get("상태") and old["상태"] != new["상태"]:
                단계, 결과 = "머리말", "상태 → " + new["상태"]
            else:
                continue
        else:
            continue
        out.append({"때": dt.datetime.fromtimestamp(int(c["때"])), "카드": card, "단계": 단계, "결과": 결과, "기계": 기계맵.get(card) or "기기 모름"})
    return out


def _재료(이름, project, 끝, 읽기, 기다림=None):
    """프로젝트 한 곳의 git 재료 `읽기(project, 끝)` — 그 프로젝트 판과 `끝` 이 같으면 뒤에서 계산해 둔 것(`뒤값`). 계산 중이고 지난 값도 없으면 `계산중`."""
    def 판():
        v = _판(project)
        return None if v is None else (v, 끝)
    return 뒤값((이름, os.path.abspath(project)), 판, lambda: 읽기(project, 끝), 기다림, 되풀이=False)[0]


_홈_재료 = (("시간", _시간_읽기), ("움직임", _움직임_읽기), ("피드", _피드_읽기), ("병합", _병합_읽기))   # 홈·프로젝트 보드가 쓰는 git 재료 — 데우기가 프로젝트마다 맡긴다


def collect_feed(items, rows, 거르개, now):
    """`(줄, 못 읽은 프로젝트 이름들)`. 줄은 새것이 위이고 거르개를 적용한 **뒤** 앞 `FEED_MAX` 줄. `rows` 는 `items` 와 같은 순서이고 `카드`·`까닭` 을 가진다."""
    줄, 못 = [], []
    for item, row in zip(items, rows):
        if 거르개.get("프로젝트") and 거르개["프로젝트"] != item["name"]:
            continue
        try:
            if row["까닭"]:
                raise OSError(row["까닭"])
            끝 = (REMOTE.get(os.path.abspath(item["path"])) or {}).get("끝")
            맵 = {c["file"]: c["도는 기계"] for c in row["카드"]}
            줄 += [{**x, "프로젝트": item["name"], "카드있음": x["카드"] in 맵} for x in read_feed(item["path"], 끝, 맵)]
        except 계산중:
            continue
        except Exception:                              # 한 프로젝트의 실패가 다른 프로젝트 줄을 막지 않는다
            못.append(item["name"])
    if 거르개.get("기계"):
        줄 = [x for x in 줄 if x["기계"] == 거르개["기계"]]
    줄.sort(key=lambda x: (x["때"], x["프로젝트"], x["카드"], x["결과"]), reverse=True)
    return 줄[:FEED_MAX], 못


def _얼마_전(때):
    분 = max(0, int((dt.datetime.now() - 때).total_seconds() // 60))
    return "방금" if 분 < 1 else "%d분 전" % 분 if 분 < 60 else "%d시간 전" % (분 // 60) if 분 < 1440 else "%d일 전" % (분 // 1440)


def render_feed(줄, 못, 거르개, 프로젝트들, 기계들, 폼=True):
    """최근 활동 구역 하나. 줄 전체가 그 카드 상세 링크이고 거르개는 GET 폼이다(`폼=False` 면 폼 없이 줄만 — 프로젝트 보드는 기계 칩이 거른다)."""
    esc = html.escape

    def select(name, 고른, 값들, 처음):
        opts = "".join('<option value="%s"%s>%s</option>' % (esc(v, quote=True), " selected" if v == 고른 else "", esc(_기기_글(v))) for v in 값들)
        return '<select name="%s"><option value="">%s</option>%s</select>' % (name, 처음, opts)

    form = ('<form method="get">%s %s <button type="submit">적용</button></form>'
            % (select("feed_project", 거르개.get("프로젝트", ""), 프로젝트들, "모든 프로젝트"),
               select("feed_machine", 거르개.get("기계", ""), 기계들, "모든 기기")))
    body = "".join('<p><a href="/p/%s/%s">%s</a></p>' % (
        urllib.parse.quote(x["프로젝트"], safe=""), urllib.parse.quote(x["카드"], safe=""),
        esc("%s · %s · %s (%s, %s)" % (x["카드"].removesuffix(".md"), x["단계"], x["결과"], _기기_글(x["기계"]), _얼마_전(x["때"]))))
        for x in 줄) or "<p>최근 활동 없음</p>"
    why = "".join('<p class="why">%s: 이 프로젝트 활동 못 읽음</p>' % esc(n) for n in 못)
    return '<div class="feed"><h2>최근 활동</h2>%s%s%s</div>' % (form if 폼 else "", why, body)


def _피드_구역(items, rows, qs, 고정=None, 폼=True):
    """화면에 끼울 피드 HTML. 어떤 예외가 나도 나머지 화면이 뜨도록 구역 안에서 막는다. `고정` 은 프로젝트 보드가 거르는 프로젝트."""
    g = lambda k: (qs.get(k) or [""])[0].strip()          # noqa: E731
    거르개 = {"프로젝트": 고정 or g("feed_project"), "기계": g("feed_machine") or g("기계")}
    try:
        with 뒤_살핌() as 모은:
            줄, 못 = collect_feed(items, rows, 거르개, dt.datetime.now())
        기계들 = sorted({c["도는 기계"] for r in rows for c in r["카드"]})
        return render_feed(줄, 못, 거르개, [i["name"] for i in items], 기계들, 폼).replace("<h2>최근 활동</h2>", "<h2>최근 활동</h2>" + 살핌_줄(모은), 1)
    except Exception:
        return '<div class="feed"><h2>최근 활동</h2><p class="why">활동 못 읽음</p></div>'


def plugin_mismatch(줄):
    """판을 아는기계(「기기 모름」 제외)의 판이 둘 이상 다르면 `[(기계, 판)]`, 아니면 `[]`."""
    known = [(x["기계"], x["판"]) for x in 줄 if x["판"] and x["기계"] != "기기 모름"]
    return known if len({v for _, v in known}) > 1 else []


def read_machines(items, rows, 시작, 끝, now):
    """첫 화면 기계 현황 자료. `rows` 는 `items` 와 같은 순서의 `project_row` 결과. 한 프로젝트의 실패는 `못 읽음` 에 모은다.

    단계 커밋(`Loop-Issue`)은 같은 카드의 진행 구간 가운데 시작이 그 커밋 시각 이하인 마지막 구간의 기계에 잇고(없으면 「기기 모름」),
    머리말 커밋(`Loop-Card`)은 그 시각을 품은 같은 카드 구간의 기계에 잇는다."""
    lines, 못 = {}, []

    def line(기계):
        return lines.setdefault(기계, {"기계": 기계, "이 기계": False, "도는 카드": [], "마지막 움직임": None, "판": "", "판 때": None,
                                    "시간": 0, "카드 수": 0, "_카드": set()})

    names = {_기기_이름(i.get("기기")) for i in items} - {""}
    for n in names:
        line(n)
    for item, row in zip(items, rows):
        try:
            if row["까닭"]:
                raise OSError(row["까닭"])
            끝점 = (REMOTE.get(os.path.abspath(item["path"])) or {}).get("끝")
            tl, moves = read_timeline_project(item["path"], 끝점, now), read_moves(item["path"], 끝점)
        except 계산중:
            continue                                     # 처음 계산 중 — 못 읽은 것이 아니다. 구역 한 줄이 알린다(`뒤_살핌`)
        except Exception as e:                           # 한 프로젝트의 실패가 다른 프로젝트 그리기를 막지 않는다
            못.append((item["name"], str(e) or type(e).__name__))
            continue
        for c in row["카드"]:
            if c["상태"] == "진행":
                line(c["도는 기계"])["도는 카드"].append((item["name"], c["title"], c["단계"]))
        by_card = {}
        for x in tl["구간"]:
            by_card.setdefault(x["카드"], []).append(x)
            if x["끝"] >= 시작 and x["시작"] < 끝:
                L = line(x["기계"])
                L["시간"] += int((min(x["끝"], 끝) - max(x["시작"], 시작)).total_seconds())
                L["_카드"].add((item["name"], x["카드"]))
        for m in moves:
            ivs = by_card.get(m["카드"] + ".md", [])
            if m["단계"]:
                prior = [x for x in ivs if x["시작"] <= m["때"]]
                기계 = max(prior, key=lambda x: x["시작"])["기계"] if prior else "기기 모름"
            else:
                inside = [x for x in ivs if x["시작"] <= m["때"] <= x["끝"]]
                if not inside:
                    continue
                기계 = inside[0]["기계"]
            L = line(기계)
            if L["마지막 움직임"] is None or m["때"] > L["마지막 움직임"]:
                L["마지막 움직임"] = m["때"]
            if m["판"] and (L["판 때"] is None or m["때"] >= L["판 때"]):
                L["판"], L["판 때"] = m["판"], m["때"]
    out = []
    for L in sorted(lines.values(), key=lambda x: (x["기계"] == "기기 모름", x["기계"])):
        L["카드 수"] = len(L.pop("_카드"))
        L.pop("판 때")
        out.append(L)
    이기계 = next(iter(names)) if len(names) == 1 else ""
    for L in out:
        L["이 기계"] = bool(이기계) and L["기계"] == 이기계
    return {"이 기계": 이기계, "줄": out, "판 다름": plugin_mismatch(out), "못 읽음": 못}


def _시간_글(초):
    h, m = divmod(초 // 60, 60)
    return "%d시간 %d분" % (h, m) if h else "%d분" % m


def _판_번호(v):
    """`0.13.0 (364e29210a09)` → `0.13.0`. 그 꼴이 아니면 그대로."""
    m = re.fullmatch(r"(\S+) \((.+)\)", v or "")
    return m.group(1) if m else v


def _판_글(v):
    """보이는 곳의 플러그인 판 — 번호만 보이고 전체 값은 마우스를 올렸을 때(title)."""
    n = _판_번호(v)
    return html.escape(v) if n == v else '<span title="%s">%s</span>' % (html.escape(v, quote=True), html.escape(n))


def _판_다름_글(쌍):
    """판 다름 경고의 `기계 판` 이음. 번호만으로도 서로 갈리면 번호, 번호가 같고 해시만 다르면 전체 값."""
    짧게 = len({_판_번호(v) for _, v in 쌍}) > 1
    return " · ".join("%s %s" % (k, _판_번호(v) if 짧게 else v) for k, v in 쌍)


def render_machines(data, 시작, 끝, 까닭):
    """첫 화면 기계 현황 조각 — 기간 입력, 판 다름 경고, 기계마다 한 줄(작업량은 `.bar` 막대)."""
    esc = html.escape
    lines = data["줄"]
    form = ('<form method="get"><input type="date" name="시작" value="%s"> ~ <input type="date" name="끝" value="%s">'
            ' <button type="submit">보기</button></form>' % (시작.date().isoformat(), (끝 - dt.timedelta(days=1)).date().isoformat()))
    why = "".join('<p class="why">%s</p>' % esc(x) for x in (
        ["판 다름 — " + _판_다름_글(data["판 다름"])] if data["판 다름"] else []) + ([까닭] if 까닭 else []) +
        ["%s — 이력을 못 읽어 기기 현황에서 뺐다" % n for n, _ in data["못 읽음"]])
    most = (max(x["시간"] for x in lines) or 0, max(x["카드 수"] for x in lines) or 0) if lines else (0, 0)

    def bar(v, top):
        return '<span class="bar"><span style="width:%d%%"></span></span>' % (v * 100 // top if top else 0)

    def row(x):
        cards = "<br>".join(esc("%s · %s (%s)" % (p, t, s or "단계 모름")) for p, t, s in x["도는 카드"]) or "도는 카드 없음"
        move = x["마지막 움직임"].strftime("%Y-%m-%d %H:%M") if x["마지막 움직임"] else "움직임 없음"
        return ["%s%s" % (esc(_기기_글(x["기계"])), " · 이 기기" if x["이 기계"] else ""), cards, move, _판_글(x["판"]) if x["판"] else "판 모름",
                "%s %s" % (bar(x["시간"], most[0]), _시간_글(x["시간"])), "%s %d" % (bar(x["카드 수"], most[1]), x["카드 수"])]
    table = (_표(["기기", "지금 도는 카드", "마지막 움직임", "플러그인 판", "진행 시간", "돈 카드"], [row(x) for x in lines])
             if lines else '<p class="meta">알려진 기기 없음</p>')
    return '<div class="machines"><h2>기기 (%d)</h2>%s%s%s</div>' % (len(lines), form, why, table)


def running_counts(cards):
    """합친 카드 가운데 상태가 진행인 것을 도는 기계별로 센다 — `([(기계, 수)], 전체)`. 기계는 이름순, 「기기 모름」은 끝."""
    n = {}
    for c in cards:
        if c["상태"] == "진행":
            n[c["도는 기계"]] = n.get(c["도는 기계"], 0) + 1
    return sorted(n.items(), key=lambda kv: (kv[0] == "기기 모름", kv[0])), sum(n.values())


def running_text(per, total):
    return " · ".join(["%s %d" % kv for kv in per] + ["전체 %d" % total]) if total else "지금 도는 실행 없음 · 전체 0"


def element_done(p, 완료때):
    """`precedence` 결과 하나 `p` 의 요소 가운데 카드가 모두 완료인 것 — `[{프로젝트, 시나리오, 요소, 이름, 때}]`. 때는 그 카드들의 가장 늦은 완료 때."""
    out = []
    for e in p["요소"]:
        때들 = [완료때[c["file"]] for c in e["카드"] if c["file"] in 완료때]
        if e["카드"] and all(c["상태"] == "완료" for c in e["카드"]) and 때들:
            out.append({"프로젝트": p["프로젝트"], "시나리오": p["시나리오"], "요소": e["번호"], "이름": e["이름"], "때": max(때들)})
    return out


def read_timeline(items, 시작, 끝, now):
    """보는 목록 모든 프로젝트의 시간 막대 자료. 한 프로젝트의 실패는 `못 읽음` 에 모은다."""
    줄, 작은, 완료, 못, per_all, 선행, 기다림, 병합, 이어 = {}, [], [], [], {}, [], [], [], []
    for item in items:
        try:
            tl = read_timeline_project(item["path"], (REMOTE.get(os.path.abspath(item["path"])) or {}).get("끝"), now)
            cards, scenarios, _, _ = _읽기(item, 합치기=True)
            그림 = precedence(item["name"], cards, scenarios)
        except 계산중:
            continue
        except Exception as e:                           # 한 프로젝트의 실패가 다른 프로젝트 그리기를 막지 않는다
            못.append((item["name"], str(e) or type(e).__name__))
            continue
        for x in tl["구간"]:
            줄.setdefault(x["기계"], []).append({**x, "프로젝트": item["name"]})
        작은 += [(t, item["name"], s) for t, s in tl["작은 수정"]]
        완료 += [e for p in 그림 for e in element_done(p, tl["완료 때"])]
        기다림 += [{**x, "프로젝트": item["name"]} for x in tl["기다림"]]
        병합 += [(t, w, item["name"]) for t, w in tl["병합"]]
        이어 += [(t, item["name"]) for t in tl["이어받기 때"]]
        선행 += 그림
        for m, n in running_counts(cards)[0]:
            per_all[m] = per_all.get(m, 0) + n
    동시 = sorted(per_all.items(), key=lambda kv: (kv[0] == "기기 모름", kv[0]))
    return {"줄": 줄, "작은 수정": sorted(작은), "요소 완료": 완료, "동시": 동시, "전체": sum(per_all.values()), "못 읽음": 못, "선행": 선행,
            "기다림": 기다림, "병합": 병합, "이어받기 때": 이어, "프로젝트": [i["name"] for i in items]}


_시간_CSS = """main { max-width:1320px; }
.tl-top { display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin:0 0 16px; }
.tl-top h1 { margin:0; font-size:20px; font-weight:700; color:var(--fg); }
.tl-pg { display:flex; gap:2px; padding:2px; border-radius:8px; background:var(--soft); }
.tl-pb { display:inline-flex; align-items:center; min-height:30px; padding:0 12px; border-radius:6px; font-size:12px; color:var(--dim); }
.tl-pb[aria-pressed="true"] { background:var(--panel); color:var(--fg); font-weight:600; }
.tl-form { display:flex; flex-wrap:wrap; gap:12px; margin-left:auto; }
.tl-form label { display:flex; align-items:center; gap:6px; font-size:12px; color:var(--dim); }
.tl-form select { min-height:32px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--fg); font:inherit; font-size:12px; padding:0 8px; }
.tl-sum { margin:0 0 16px; }
.tl-sum .tile { padding:12px 14px; gap:0; }
.tl-sum .tl-nt { font-size:11px; color:var(--dim); }
.tl-sum .tile .v { font-size:18px; line-height:1.5; }
.tl-lanes { background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); overflow-x:auto; margin:0 0 16px; }
.tl-in { --lab:280px; position:relative; min-width:1100px; }
.tl-hd, .tl-doneln, .tl-line { display:flex; border-bottom:1px solid var(--line2); }
.tl-hd { font-size:11px; color:var(--dim); }
.tl-doneln { background:var(--side); }
.tl-lab { flex:0 0 var(--lab); padding:10px 16px; font-size:12px; font-weight:600; }
.tl-hd .tl-lab { font-weight:400; font-size:11px; }
.tl-axis { flex-grow:1; position:relative; height:34px; }
.tl-axis span { white-space:nowrap; position:absolute; top:10px; transform:translateX(-50%); }
.tl-trk { flex-grow:1; position:relative; height:32px; }
.tl-dia { position:absolute; top:10px; width:10px; height:10px; transform:translateX(-50%) rotate(45deg); background:var(--teal); }
.tl-row > summary { display:flex; align-items:center; gap:8px; padding:10px 16px; background:var(--lane-head); border-bottom:1px solid var(--soft); font-size:12px; cursor:pointer; }
.tl-mn { font-weight:700; }
.tl-mm { color:var(--dim); }
a.tl-label { flex:0 0 var(--lab); padding:8px 16px; font-size:12px; color:var(--fg); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.tl-line { border-bottom-color:var(--lane-head); }
.tl-track { flex-grow:1; position:relative; height:36px; }
.tl-bar { position:absolute; top:9px; height:18px; min-width:4px; border-radius:4px; overflow:hidden; background:var(--line); display:block; }
.tl-seg { position:absolute; top:0; bottom:0; }
.tl-track > .tl-seg { top:9px; bottom:9px; border-radius:4px; }
.tl-ph-분석 { background:var(--ph-분석); }
.tl-ph-설계 { background:var(--ph-설계); }
.tl-ph-구현 { background:var(--blue); }
.tl-ph-검증, .tl-ph-인계 { background:var(--teal); }
.tl-ph-기다림 { background:var(--orange); }
.tl-ph-멈춤 { background:var(--ph-멈춤); }
.tl-wt-검토 { background:var(--wt-검토); }
.tl-wt-보류 { background:var(--ochre); }
.tl-wt-멈춤 { background:var(--wt-멈춤); }
.tl-wt-오류 { background:repeating-linear-gradient(45deg, var(--wt-오류) 0 4px, var(--panel) 4px 7px); }
.tl-wt-일시 { background:var(--wt-일시); border:1px dashed var(--wt-오류); }
.tl-cut { position:absolute; top:0; bottom:0; width:2px; background:var(--fg); }
.tl-today { position:absolute; top:0; bottom:0; width:2px; background:var(--orange); pointer-events:none; z-index:2; }
.tl-lgd { display:flex; flex-wrap:wrap; gap:16px; align-items:center; font-size:12px; color:var(--ink2); margin:0 0 12px; }
.tl-lg { display:inline-flex; align-items:center; gap:6px; }
.tl-lg i { width:14px; height:10px; border-radius:3px; display:inline-block; }
.tl-hint { margin-left:auto; color:var(--dim); }
.tl-dot { position:absolute; top:8px; width:10px; height:10px; border-radius:5px; background:var(--fg); }
.tl-common { position:relative; border:1px solid var(--line); border-radius:6px; margin:0 0 6px; min-height:26px; }
.tl-run { font-size:12px; color:var(--dim); margin:0 0 8px; }
h3.tl-name { font-size:13px; margin:8px 0 2px; color:var(--dim); }
@media (max-width:700px) { .tl-form { margin-left:0; } .tl-hint { margin-left:0; } }"""

_그림_CSS = """.tl-graph { position:relative; }
.tl-aside { font-size:12px; margin:0 0 12px; }
.tl-wait { display:inline-block; border:1px dashed var(--line); border-radius:4px; padding:2px 4px; margin:0 6px 4px 0; }
.tl-arrows { position:absolute; left:0; top:0; width:100%; height:100%; pointer-events:none; overflow:visible; }
.tl-edge { fill:none; stroke:var(--fg); stroke-width:1.5; }
.tl-겹침 { stroke-dasharray:5 4; }
.tl-head { fill:var(--fg); }
.tl-els > summary { cursor:pointer; font-size:13px; color:var(--dim); margin:8px 0; }
.tl-legend { font-size:12px; color:var(--dim); margin:0 0 8px; }"""


_화살표_스크립트 = """<script>
(function () {
  function draw() {
    var svg = document.querySelector('.tl-arrows');
    if (!svg) return;
    var box = svg.parentNode.getBoundingClientRect(), NS = 'http://www.w3.org/2000/svg';
    Array.prototype.slice.call(svg.querySelectorAll('.tl-head')).forEach(function (h) { svg.removeChild(h); });
    function find(href, last) {
      var l = Array.prototype.filter.call(document.querySelectorAll('a.tl-bar, a.tl-wait'), function (a) { return a.getAttribute('data-card') === href; });
      return l.length ? l[last ? l.length - 1 : 0] : null;
    }
    Array.prototype.slice.call(svg.querySelectorAll('.tl-edge')).forEach(function (p) {
      var a = find(p.getAttribute('data-from'), true), z = find(p.getAttribute('data-to'), false);
      if (!a || !z) return;
      var r = a.getBoundingClientRect(), t = z.getBoundingClientRect();
      var x1 = r.right - box.left, y1 = r.top + r.height / 2 - box.top, x2 = t.left - box.left, y2 = t.top + t.height / 2 - box.top, mx = (x1 + x2) / 2;
      p.setAttribute('d', 'M' + x1 + ' ' + y1 + ' C' + mx + ' ' + y1 + ' ' + mx + ' ' + y2 + ' ' + x2 + ' ' + y2);
      var h = document.createElementNS(NS, 'path');
      h.setAttribute('class', 'tl-head');
      h.setAttribute('d', 'M' + x2 + ' ' + y2 + ' l-8 -4 l0 8 z');
      svg.appendChild(h);
    });
  }
  draw();
  window.addEventListener('resize', draw);
  window.addEventListener('load', draw);
})();
</script>"""


def _요소_목록(선행):
    """시나리오마다 요소 목록 HTML — 요소 번호·이름, 카드 상태와 카드 상세 고리, 표시 글."""
    esc = html.escape
    out = []
    for p in 선행:
        head = "%s · %s %s" % (p["프로젝트"], p["시나리오"], p["이름"])
        if p["오류"]:
            out.append("<p>%s — %s</p>" % (esc(p["시나리오"]), esc(p["오류"])))
            continue
        if not p["요소"]:
            out.append("<p>%s — 요소 없음</p>" % esc(head))
            continue
        rows = []
        for e in p["요소"]:
            if e["없어짐"]:
                card = "없어짐"
            elif e["카드아님"]:
                card = "(카드 아님)"
            elif not e["카드"]:
                card = "카드 없음"
            else:
                card = " ".join('<a href="%s">%s</a> %s' % (esc("/p/%s/%s" % (urllib.parse.quote(p["프로젝트"], safe=""), urllib.parse.quote(c["file"], safe="")), quote=True),
                                                           esc(c["title"]), esc(c["상태"])) for c in e["카드"])
            rows.append('<tr class="tl-el"><td>%s %s</td><td>%s</td><td>%s</td></tr>'
                        % (esc(e["번호"]), esc(e["이름"]), card, esc(" · ".join(e["표시"]))))
        out.append("<h4>%s</h4><table><thead><tr><th>요소</th><th>카드</th><th>표시</th></tr></thead><tbody>%s</tbody></table>" % (esc(head), "".join(rows)))
    return "".join(out)


def _겹침_최대(구간들):
    """`[(시작, 끝, 기계)]` 의 기계별 겹침 최대 가운데 큰 값과 그 기계들(이름 순). 다른 기계의 겹침은 더하지 않는다."""
    기계별 = {}
    for x in 구간들:
        기계별.setdefault(x[2], []).append(x)
    각 = {m: _겹침_하나(xs) for m, xs in 기계별.items()}
    최대 = max(각.values(), default=0)
    return 최대, sorted(m for m, n in 각.items() if n == 최대) if 최대 else []


def _겹침_하나(구간들):
    """한 기계의 구간 `[(시작, 끝, 기계)]` 가 같은 때 겹친 최대 수."""
    ev = sorted([(s, 1, m) for s, e, m in 구간들 if e > s] + [(e, 0, m) for s, e, m in 구간들 if e > s], key=lambda x: (x[0], x[1]))
    지금 = 최대 = 0
    for _, kind, _m in ev:
        지금 += 1 if kind else -1
        최대 = max(최대, 지금)
    return 최대


def render_timeline(data, 시작, 끝, now, 까닭, 고른="", 카드="", 프로젝트=""):
    """시간 막대 화면(목업 `Timeline.dc.html`) — 기간 단추·거르개, 요약 네 칸, 기계 레인(카드 한 줄, 국면 색 조각), 범례, 그 아래 옛 구역.

    `고른`(`프로젝트:SC-nn`)이면 그 시나리오 카드만, `프로젝트`면 그 프로젝트 것만 보인다. `카드`(`프로젝트:카드파일`)를 골라야 그 카드가 한 끝인 선행 화살표만 그려진다."""
    esc = html.escape
    span = (끝 - 시작).total_seconds()
    선행_전체 = data.get("선행") or []
    이름들 = data.get("프로젝트") or sorted({x["프로젝트"] for xs in data["줄"].values() for x in xs})
    프로젝트모름 = ""
    if 프로젝트 and 프로젝트 not in 이름들:
        프로젝트모름, 프로젝트 = "그런 프로젝트 없음 — %s" % 프로젝트, ""
    ok = lambda 이름: not 프로젝트 or 이름 == 프로젝트                                   # noqa: E731
    선행 = [p for p in 선행_전체 if ok(p["프로젝트"])]
    열쇠 = lambda p: "%s:%s" % (p["프로젝트"], p["시나리오"])                              # noqa: E731
    모름, 고른카드 = "", None
    if 선행_전체 and 고른:
        if any(열쇠(p) == 고른 for p in 선행_전체):
            선행 = [p for p in 선행 if 열쇠(p) == 고른]
            고른카드 = {(p["프로젝트"], c["file"]) for p in 선행 for e in p["요소"] for c in e["카드"]}
        else:
            모름 = "그런 시나리오 없음 — %s" % 고른

    def pct(t):
        return min(max((t - 시작).total_seconds() / span * 100, 0.0), 100.0)

    def 기간안(x):
        return x["끝"] >= 시작 and x["시작"] < 끝 and ok(x["프로젝트"])

    def 보임(x):
        return 기간안(x) and (고른카드 is None or (x["프로젝트"], x["카드"]) in 고른카드)

    def 질의(a, z, 더=()):
        q = [("시작", a), ("끝", z)] + ([("p", 프로젝트)] if 프로젝트 else []) + ([("sc", 고른)] if 고른 else []) + list(더)
        return "/timeline?" + urllib.parse.urlencode(q)

    def 상세(프, 카드파일):
        return "/p/%s/%s" % (urllib.parse.quote(프, safe=""), urllib.parse.quote(카드파일, safe=""))

    첫, 끝날 = 시작.date(), (끝 - dt.timedelta(days=1)).date()
    오늘 = now.date()
    단추 = "".join('<a class="tl-pb"%s href="%s">%s</a>' % (
        ' aria-pressed="true"' if (첫, 끝날) == (오늘 - dt.timedelta(days=n), 오늘) else "",
        esc(질의((오늘 - dt.timedelta(days=n)).isoformat(), 오늘.isoformat()), quote=True), 이름)
        for 이름, n in (("오늘", 0), ("48시간", 1), ("7일", 6)))

    def 고르개(이름, 라벨, 값들, 고름):
        opts = '<option value="">모두</option>' + "".join('<option value="%s"%s>%s</option>' % (esc(v, quote=True), " selected" if v == 고름 else "", esc(v)) for v in 값들)
        return '<label>%s <select name="%s" onchange="this.form.submit()">%s</select></label>' % (라벨, 이름, opts)
    form = ('<form class="tl-form" method="get" action="/timeline"><input type="hidden" name="시작" value="%s"><input type="hidden" name="끝" value="%s">%s%s</form>'
            % (첫.isoformat(), 끝날.isoformat(), 고르개("p", "프로젝트", 이름들, 프로젝트),
               고르개("sc", "시나리오", [열쇠(p) for p in 선행_전체], 고른) if 선행_전체 else ""))
    parts = ['<div class="tl-top"><h1>%s</h1><div class="tl-pg" role="group" aria-label="기간">%s</div>%s</div>' % (esc(화면이름["timeline"]), 단추, form)]
    for 글 in (프로젝트모름, 모름, 까닭):
        if 글:
            parts.append("<p>%s</p>" % esc(글))

    # 요약 네 칸 — 기간·프로젝트로 거른다. 자료에 그 키가 없으면 「—」
    안 = [x for xs in data["줄"].values() for x in xs if 기간안(x)]
    최대, 기계들 = _겹침_최대([(max(x["시작"], 시작), min(x["끝"], 끝), x["기계"]) for x in 안])
    기다림들 = [x for x in data.get("기다림", []) if 기간안(x)]
    칸 = [("기간 안 병합", "%d장" % sum(1 for t, _, p in data["병합"] if 시작 <= t < 끝 and ok(p)) if "병합" in data else "—"),
         ("동시에 돈 최대", "%d장 (%s)" % (최대, "·".join(_기기_글(m) for m in 기계들)) if 최대 else "—"),
         ("카드별 기다림 합", _시간_글(int(sum((min(x["끝"], 끝) - max(x["시작"], 시작)).total_seconds() for x in 기다림들))) if "기다림" in data else "—"),
         ("이어받기", "%d번" % sum(1 for t, p in data["이어받기 때"] if 시작 <= t < 끝 and ok(p)) if "이어받기 때" in data else "—")]
    설명 = {"이어받기": "이어받아 다시 시작한 실행(카드·실행 단위)", "카드별 기다림 합": "카드마다 기다린 시간의 합 — 겹친 시간도 카드마다 센다"}
    parts.append('<section class="tiles tl-sum" aria-label="요약">%s</section>' % "".join(
        '<div class="tile"><span class="lb">%s</span><span class="v">%s</span>%s</div>' % (
            esc(a), esc(v), '<span class="tl-nt">%s</span>' % esc(설명[a]) if a in 설명 else "") for a, v in 칸))

    # 기계 레인
    ticks, 앞날 = "", None
    for i in range(7):
        t = 시작 + dt.timedelta(seconds=span * (i * 16 + 2) / 100)
        ticks += '<span style="left:%d%%">%s</span>' % (i * 16 + 2, t.strftime("%m-%d %H시" if t.date() != 앞날 else "%H시"))
        앞날 = t.date()
    inner = ['<div class="tl-hd"><div class="tl-lab">카드</div><div class="tl-axis">%s</div></div>' % ticks]
    if 고른카드 is not None and not 모름:
        dias = "".join('<span class="tl-dia" style="left:%.2f%%" title="%s"></span>' % (pct(e["때"]), esc("%s %s" % (e["요소"], e["이름"]), quote=True))
                       for e in data.get("요소 완료", []) if 열쇠(e) == 고른 and 시작 <= e["때"] < 끝)
        inner.append('<div class="tl-doneln"><div class="tl-lab">%s 요소 완료</div><div class="tl-trk">%s</div></div>' % (esc(고른.partition(":")[2]), dias))
    shown, 줄수 = set(), 0
    접힘 = (끝 - 시작) > dt.timedelta(days=2)               # 48시간보다 긴 기간은 레인을 접고 시작 — 머리줄을 누르면 펼친다
    for name in sorted(data["줄"], key=lambda k: (k == "기기 모름", k)) + [k for k in sorted({x["기계"] for x in data.get("기다림", [])} - set(data["줄"]))]:
        cards = {}
        for x in data["줄"].get(name, []):
            if 보임(x):
                cards.setdefault((x["프로젝트"], x["카드"]), {"제목": x["제목"], "막대": [], "기다림": []})["막대"].append(x)
        for x in data.get("기다림", []):
            if x["기계"] == name and 보임(x):
                cards.setdefault((x["프로젝트"], x["카드"]), {"제목": x["제목"], "막대": [], "기다림": []})["기다림"].append(x)
        if not cards:
            continue
        lines = []
        for (프, 파일), c in sorted(cards.items(), key=lambda kv: min(x["시작"] for x in kv[1]["막대"] + kv[1]["기다림"])):
            주소 = 상세(프, 파일)
            bars = ""
            for x in sorted(c["막대"], key=lambda x: x["시작"]):
                s, e = max(x["시작"], 시작), min(x["끝"], 끝)
                left, width = pct(s), max(pct(e) - pct(s), 0.3)
                len_ = max((e - s).total_seconds(), 1)
                segs = "".join('<span class="tl-seg tl-ph-%s" style="left:%.2f%%;width:%.2f%%" title="%s"></span>' % (
                    g["국면"], (max(g["시작"], s) - s).total_seconds() / len_ * 100, (min(g["끝"], e) - max(g["시작"], s)).total_seconds() / len_ * 100,
                    esc("%s · %s" % (g["국면"], _시간_글(int((min(g["끝"], e) - max(g["시작"], s)).total_seconds()))), quote=True))
                    for g in x.get("국면", []) if min(g["끝"], e) > max(g["시작"], s))
                marks = "".join('<span class="tl-cut" style="left:%.2f%%" title="%s"></span>' % ((t - s).total_seconds() / len_ * 100, esc(kind))
                                for t, kind in x["끊김"] if s <= t <= e)
                notes = [t for t, on in (("구간 기록 없음", x["기록 없음"]), ("기간 앞에서 시작함", x["시작"] < 시작), ("진행 중", x["진행 중"])) if on]
                if x["이어받기"] or x["재인계"]:
                    notes.append("이어받기 %d · 재인계 %d" % (x["이어받기"], x["재인계"]))
                shown.add(주소)
                bars += ('<a class="tl-bar" data-card="%s" href="%s" style="left:%.2f%%;width:%.2f%%" title="%s">%s%s</a>' % (
                    esc(주소, quote=True), esc(질의(첫.isoformat(), 끝날.isoformat(), [("card", "%s:%s" % (프, 파일))]), quote=True), left, width,
                    esc("%s · %s%s" % (프, x["제목"], " [" + "] [".join(notes) + "]" if notes else ""), quote=True), segs, marks))
            for x in c["기다림"]:
                s, e = max(x["시작"], 시작), min(x["끝"], 끝)
                종류 = x.get("종류")                              # 종류 키가 없는 옛 자료는 한 가지 모양
                bars += '<span class="tl-seg tl-ph-기다림%s" style="left:%.2f%%;width:%.2f%%" title="%s"></span>' % (
                    " tl-wt-" + 종류 if 종류 else "", pct(s), max(pct(e) - pct(s), 0.3),
                    esc("%s · %s" % (_기다림_이름.get(종류, "기다림"), _시간_글(int((e - s).total_seconds()))), quote=True))
            전체 = "%s · %s" % (프, c["제목"])
            lines.append('<div class="tl-line"><a class="tl-label" href="%s" title="%s">%s</a><div class="tl-track">%s</div></div>'
                         % (esc(주소, quote=True), esc(전체, quote=True), esc(전체), bars))
        줄수 += len(lines)
        병렬 = _겹침_최대([(max(x["시작"], 시작), min(x["끝"], 끝), name) for c in cards.values() for x in c["막대"]])[0]
        inner.append('<details%s class="tl-row" data-machine="%s"><summary class="tl-mh"><span class="tl-mn">%s</span><span class="tl-mm">카드 %d · 병렬 최대 %d</span></summary>%s</details>'
                     % ("" if 접힘 else " open", esc(name, quote=True), esc(_기기_글(name)), len(cards), 병렬, "".join(lines)))
    if not 줄수:
        inner.append("<p>이 기간에 돈 카드 없음</p>")
    if 시작 <= now < 끝:
        inner.append('<div class="tl-today" style="left:calc(var(--lab) + (100%% - var(--lab)) * %.4f)"></div>' % (pct(now) / 100))
    lanes = '<section class="tl-lanes" aria-label="기기별 레인"><div class="tl-in">%s</div></section>' % "".join(inner)

    legend = '<div class="tl-lgd">%s<span class="tl-hint">줄을 누르면 그 카드의 선행 화살표만 그린다 · 기기 레인은 접을 수 있다</span></div>' % "".join(
        '<span class="tl-lg"><i class="%s"></i>%s</span>' % kv for kv in (
            [("tl-ph-분석", "분석"), ("tl-ph-설계", "설계"), ("tl-ph-구현", "구현"), ("tl-ph-검증", "검증·인계")]
            + [("tl-ph-기다림 tl-wt-" + k, _기다림_이름[k]) for k in _기다림_이름] + [("tl-ph-멈춤", "멈춤(세션 끝남)")]))
    graph = [lanes, legend]
    if 선행:
        graph.append('<p class="tl-legend">실선 결과물 선행 · 점선 겹침 선행</p>')
    graph.append('<p class="tl-run">%s</p>' % esc(_기기_글(running_text(data["동시"], data["전체"]))))
    if 선행:
        돈 = {(x["프로젝트"], x["카드"]) for xs in data["줄"].values() for x in xs}
        waits, seen = [], set()
        for p in 선행:
            for e in p["요소"]:
                for c in e["카드"]:
                    if (p["프로젝트"], c["file"]) not in 돈 and (p["프로젝트"], c["file"]) not in seen:
                        seen.add((p["프로젝트"], c["file"]))
                        href = 상세(p["프로젝트"], c["file"])
                        shown.add(href)
                        waits.append('<a class="tl-wait" href="%s" data-card="%s" title="%s">%s · %s [%s]</a>'
                                     % (esc(href, quote=True), esc(href, quote=True), esc(c["title"], quote=True), esc(p["프로젝트"]), esc(c["title"]), esc(c["상태"])))
        edges, drawn = [], set()
        for p in 선행:
            for a in p["화살표"]:
                앞, 뒤 = 상세(p["프로젝트"], a["앞"]), 상세(p["프로젝트"], a["뒤"])
                if 카드 and 카드 in ("%s:%s" % (p["프로젝트"], a["앞"]), "%s:%s" % (p["프로젝트"], a["뒤"])) and 앞 in shown and 뒤 in shown and (앞, 뒤, a["종류"]) not in drawn:
                    drawn.add((앞, 뒤, a["종류"]))
                    edges.append('<path class="tl-edge tl-%s" data-from="%s" data-to="%s"></path>' % (a["종류"], esc(앞, quote=True), esc(뒤, quote=True)))
        graph.append(('<div class="tl-aside"><h3 class="tl-name">아직</h3>%s</div>' % "".join(waits) if waits else "") + '<svg class="tl-arrows">%s</svg>' % "".join(edges))
    parts.append('<div class="tl-graph">%s</div>' % "".join(graph))
    small = "".join('<span class="tl-dot tl-small" style="left:%.2f%%" title="%s"></span>' % (pct(t), esc("%s %s" % (p, s), quote=True))
                    for t, p, s in data["작은 수정"] if 시작 <= t < 끝 and ok(p))
    parts.append('<h3 class="tl-name">작은 수정</h3><div class="tl-common">%s</div>' % (small or "&nbsp;"))
    for name, why in data["못 읽음"]:
        parts.append("<p>%s — 이력을 못 읽어 막대 없이 그렸다: %s</p>" % (esc(name), esc(why)))
    if 선행:
        parts.append('<details class="tl-els"><summary>요소 목록</summary>' + _요소_목록(선행) + "</details>" + _화살표_스크립트)
    틀 = FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>', '<a href="/">← %s</a>' % 화면이름["home"])
    틀 = 틀.replace("<h1>%(name)s</h1>\n", "", 1)           # 제목은 화면 안 `tl-top` 의 것 하나
    return (틀 % {"name": 화면이름["timeline"], "body": "\n".join(parts)}).replace("</style>", _시간_CSS + ("\n" + _그림_CSS if 선행 else "") + "\n</style>", 1)


# ── 개선 거리 화면 (ISSUE-sc02-e17-improvement-view-2026-11-20, SC-02 E-17) ──
# 소각 커밋이 지운 산출물을 `git log -p` 한 번으로 읽고(이 기계의 모든 참조 + 원격 그림의 `끝`), 신호 폴더는 이력에 없는 것만 보탠다.
# 캐시·색인 없이 요청마다 그 자리에서 읽는다. 읽기만 한다 — 카드를 만들거나 고치지 않는다.
SIGNALS_DIR = os.path.expanduser("~/.stop-loop/signals")   # bin/runner.py 와 같은 자리. 시험은 바꿔 끼운다
IMPROVE_KINDS = ("선택 사항", "측정 추세", "되풀이 신호", "규칙 후보", "지표 제안", "워크플로우 몫", "이연 후보", "사람 결정 미결")
_개선_절 = {      # 산출물 파일 → [(절 제목, 종류, 단계)]. 단계가 None 이면 줄 머리 `- <단계>:` 에서 읽는다
    "02-review.md": [("선택 사항", "선택 사항", "02")],
    "06-design-review.md": [("선택 사항", "선택 사항", "06")],
    "08-qa.md": [("선택 사항", "선택 사항", "08")],
    "09-review-과범위.md": [("선택 사항", "선택 사항", "09")],
    "07-changes.md": [("이연 후보", "이연 후보", "07")],
    "10-handoff.md": [("사람 결정 미결", "사람 결정 미결", None)],
    "11-retro.md": [("3. 되풀이 신호", "되풀이 신호", "11"), ("4. 규칙 후보", "규칙 후보", "11"),
                    ("7. 지표 제안", "지표 제안", "11"), ("8. 워크플로우 몫", "워크플로우 몫", "11")],
}
_짝_초 = 600     # 신호 `when` 뒤 이 초 안에 생긴 같은 카드의 소각 커밋을 그 실행의 소각으로 본다
_표_줄 = re.compile(r"^\|[\s:\-|]+\|?$")


def _없음만(t):
    """「없음」 만 적은 문장(`없음`, `…(「없음」).`)은 지적이 아니다 — 개선 거리의 두 출처가 함께 쓴다."""
    return t.rstrip(".") == "없음" or bool(re.search(r"\(「없음」\)\.?$", t))


def _절_항목(text, 제목):
    """그 `## <제목>` 절의 항목 글 목록(절이 없으면 None). `- ` 줄(이어지는 들여 쓴 줄 포함)과 첫 표의 본문 줄(칸을 ` · ` 로 이음)."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip() == "## " + 제목), None)
    if start is None:
        return None
    sec = []
    for l in lines[start + 1:]:
        if re.match(r"#{1,6} ", l):
            break
        sec.append(l)
    found, cur, block, 닫힘 = [], None, [], False
    for l in sec:
        if l.startswith("- "):
            cur = [l[2:].strip()]
            found.append(cur)
        elif cur is not None and l.startswith((" ", "\t")) and l.strip():
            cur.append(l.strip())
        else:
            cur = None
        if l.strip().startswith("|") and not 닫힘:
            block.append(l.strip())
        elif block:
            닫힘 = True
    texts = [" ".join(x) for x in found]
    for row in block[1:]:
        if _표_줄.match(row):
            continue
        cells = [c.strip() for c in row.strip("|").split("|")]
        if cells and cells[0] != "없음":
            texts.append(" · ".join(c for c in cells if c))
    return [t for t in texts if t and not t.startswith("{") and not _없음만(t)]


def _분초(ms):
    return "%d분 %d초" % divmod(int(round(ms / 1000)), 60)


def _추세_항목(카드, 단계, m, 때, 경로, 커밋, 곳):
    값 = {"ms": _수(m.get("ms")), "cost": _수(m.get("cost")), "토큰": {k: _수(m.get(k)) for k in TOKEN_KEYS}}
    t = 값["토큰"]
    원문 = "시간 %s · 비용 $%.2f · 토큰 입력 %s · 캐시 쓰기 %s · 캐시 읽기 %s · 출력 %s" % (
        _분초(값["ms"]), 값["cost"], t[TOKEN_KEYS[0]], t[TOKEN_KEYS[1]], t[TOKEN_KEYS[2]], t[TOKEN_KEYS[3]])
    return {"종류": "측정 추세", "카드": 카드, "단계": 단계, "때": 때, "원문": 원문, "경로": 경로, "커밋": 커밋,
            "곳": 곳, "값": 값, "카드됨": None}


def _항목(종류, 카드, 단계, 때, 원문, 경로, 커밋, 곳):
    return {"종류": 종류, "카드": 카드, "단계": 단계, "때": 때, "원문": 원문, "경로": 경로, "커밋": 커밋,
            "곳": 곳, "값": None, "카드됨": None}


def _정리(s):
    return " ".join(s.split())


def _소각_산출물(out, 글, 카드, 때, sha):
    """소각 커밋 하나가 지운 산출물 `글`({경로: 글})을 항목으로 풀어 out 에 더한다. 그 소각의 측정 추세 단계 집합을 돌려준다."""
    폴더들 = {}
    for path, text in 글.items():
        m = re.fullmatch(r"\.workflow/([^/]+)/(.+)", path)
        if m:
            폴더들.setdefault(m.group(1), {})[m.group(2)] = text
    단계들 = set()
    for 폴더, files in 폴더들.items():
        if "state.json" not in files:
            out["기록못찾음"].append((카드, sha))
        else:
            try:
                metrics = json.loads(files["state.json"]).get("metrics") or {}
                if not isinstance(metrics, dict):
                    raise ValueError
            except (ValueError, AttributeError):
                out["못읽음"].append((".workflow/%s/state.json" % 폴더, sha, "state.json 을 읽지 못함(JSON 깨짐)"))
                metrics = {}
            for st in sorted(metrics):
                if isinstance(metrics[st], dict):
                    단계들.add(st)
                    out["항목"].append(_추세_항목(카드, st, metrics[st], 때, ".workflow/%s/state.json" % 폴더, sha, "이력"))
        for name, specs in _개선_절.items():
            if name not in files:
                continue
            경로 = ".workflow/%s/%s" % (폴더, name)
            for 절, 종류, 단계 in specs:
                texts = _절_항목(files[name], 절)
                if texts is None:
                    out["못읽음"].append((경로, sha, 절))
                    continue
                for t in texts:
                    st = 단계
                    if st is None:
                        m = re.match(r"(\d{2}):\s*(.*)", t)
                        st, t = (m.group(1), m.group(2)) if m else ("", t)
                    out["항목"].append(_항목(종류, 카드, st, 때, t, 경로, sha, "이력"))
    return 단계들


def _이력_읽기(project, 끝, out):
    """소각 커밋 목록 [{카드, ct, sha, 단계들}]. 못 읽으면 out["이력오류"] 를 채우고 빈 목록."""
    pathspec = [":(glob).workflow/*/" + n for n in list(_개선_절) + ["state.json"]]
    fmt = "\x1e%H\x1f%ad\x1f%(trailers:key=Loop-Issue,valueonly)\x1f%ct"

    def run(tip):
        return _git_읽기(project, "-c", "core.quotepath=false", "log", "--all", *([tip] if tip else []),
                        "--full-history", "--no-renames", "--grep=^Loop-Stage: burn$", "--diff-filter=D", "-p",     # 가지 안 소각도(_소각_로그 참고)
                        "--date=format:%Y-%m-%d", "--format=" + fmt, "--", *pathspec)
    try:
        r = run(끝)
        if r.returncode != 0 and 끝:
            out["원격"] = ("원격을 읽지 못함 — 이 기기의 이력과 신호 폴더만", "원격 끝 커밋이 이 기기에 없음")
            r = run("")
    except (OSError, subprocess.SubprocessError):
        out["이력오류"] = "이력을 읽지 못함"
        return []
    if r.returncode != 0:
        out["이력오류"] = "이력을 읽지 못함"
        return []
    burns = []
    for rec in r.stdout.split("\x1e")[1:]:
        f = rec.split("\x1f", 3)
        if len(f) != 4:
            continue
        sha, 때, 카드, rest = f[0], f[1], f[2].strip(), f[3]
        ct, _, diff = rest.partition("\n")
        글, path, hunk = {}, None, False
        for line in diff.splitlines():
            m = re.match(r"diff --git a/(\.workflow/\S+) b/", line)
            if m:
                path, hunk = m.group(1), False
                글[path] = []
            elif line.startswith("@@"):
                hunk = True
            elif hunk and path and line.startswith("-"):
                글[path].append(line[1:])
        out["소각수"] += 1
        단계들 = _소각_산출물(out, {p: "\n".join(v) for p, v in 글.items()}, 카드, 때, sha)
        burns.append({"카드": 카드, "ct": int(ct.strip() or 0), "sha": sha, "단계들": 단계들})
    return burns


def _신호_읽기(project, burns, out):
    """신호 폴더의 두 파일에서 이력에 없는 것만 out["항목"] 에 보탠다."""
    base = os.path.join(SIGNALS_DIR, os.path.basename(os.path.abspath(project)))
    opt, trend = base + "__options.md", base + "__trend.jsonl"
    out["신호"] = [(opt, os.path.exists(opt)), (trend, os.path.exists(trend))]
    있는 = {(x["카드"], x["단계"], _정리(x["원문"])) for x in out["항목"] if x["종류"] == "선택 사항"}
    try:
        with open(opt, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    except (OSError, UnicodeDecodeError):
        lines = []
        out["못읽음"].append((opt, "", "읽지 못함"))
    카드, 때 = None, ""
    for n, line in enumerate(lines, 1):
        h = re.fullmatch(r"## (.+) · (\d{4}-\d{2}-\d{2})\s*", line)
        m = re.fullmatch(r"- (\d{2}) — (.+)", line)
        if h:
            카드, 때 = h.group(1), h.group(2)
        elif line.startswith("- "):
            if not (m and 카드):
                out["못읽음"].append(("%s:%d" % (opt, n), "", "형식이 다른 줄"))
            elif not _없음만(m.group(2).strip()) and (카드, m.group(1), _정리(m.group(2))) not in 있는:
                있는.add((카드, m.group(1), _정리(m.group(2))))
                out["항목"].append(_항목("선택 사항", 카드, m.group(1), 때, m.group(2).strip(), opt, "", "신호"))
    try:
        with open(trend, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    except (OSError, UnicodeDecodeError):
        lines = []
        out["못읽음"].append((trend, "", "읽지 못함"))
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            d = json.loads(line)
            when, issue, stages = d["when"], d["issue"], d["stages"]
            ts = dt.datetime.fromisoformat(when).timestamp()
            if not isinstance(stages, dict) or not isinstance(issue, str):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            out["못읽음"].append(("%s:%d" % (trend, n), "", "형식이 다른 줄"))
            continue
        짝 = [x for x in burns if x["카드"] == issue and 0 <= x["ct"] - ts <= _짝_초]
        짝 = min(짝, key=lambda x: x["ct"]) if 짝 else None
        for st in sorted(stages):
            if isinstance(stages[st], dict) and not (짝 and st in 짝["단계들"]):
                out["항목"].append(_추세_항목(issue, st, stages[st], when[:10], trend, "", "신호"))


def read_improvements(item, 그림):
    """한 프로젝트의 개선 거리 — {"항목", "못읽음": [(경로, 커밋, 까닭)], "기록못찾음": [(카드, 커밋)], "소각수", "이력오류",
    "신호": [(경로, 있음)], "원격": (상태 글, 까닭)}. 예외를 내지 않는다. `그림` 은 `REMOTE` 의 그림 또는 None."""
    out = {"항목": [], "못읽음": [], "기록못찾음": [], "소각수": 0, "이력오류": "", "신호": [], "원격": ("", "")}
    끝 = ""
    if 그림 is None:
        out["원격"] = ("원격을 아직 읽지 않음 — 이 기기의 이력과 신호 폴더만", "")
    elif 그림.get("없음"):
        out["원격"] = ("원격 없음", "")
    elif 그림.get("오류"):
        out["원격"] = ("원격을 읽지 못함 — 이 기기의 이력과 신호 폴더만", 그림["오류"])
    else:
        끝 = 그림.get("끝") or ""
        out["원격"] = ("원격 끝 " + 끝, "") if 끝 else ("원격 없음", "")
    try:
        burns = _이력_읽기(item["path"], 끝, out)
        _신호_읽기(item["path"], burns, out)
    except Exception as e:          # noqa: BLE001 — 읽기가 화면을 죽이지 않는다
        out["이력오류"] = out["이력오류"] or "읽지 못함: %s" % (str(e) or type(e).__name__)
    return out


회고_몫 = ("되풀이 신호", "규칙 후보", "지표 제안", "워크플로우 몫")     # 탭 「회고 몫」 이 묶는 네 종류
개선_탭 = (("전부", ""), ("선택 사항", "선택 사항"), ("이연 후보", "이연 후보"), ("사람 결정 미결", "사람 결정 미결"), ("회고 몫", "회고 몫"))
개선_쪽 = 20                                                         # 한 쪽에 보이는 묶인 줄 수


def filter_improvements(항목들, qs):
    """(거른 목록, 까닭). 카드 c·단계 st·종류 k·카드 안 됨 made=0 은 겹쳐 걸고, 기간 from·to 는 측정 추세 항목에만 건다. 종류 k 는 여덟 가운데 하나 또는 「회고 몫」(네 종류)."""
    def g(k):
        return (qs.get(k) or [""])[0].strip()
    if g("k") and g("k") not in IMPROVE_KINDS + ("회고 몫",):
        return [], "종류는 여덟 가운데 하나"
    cond, 까닭 = _조건(qs)
    if 까닭:
        return [], 까닭
    종류들 = 회고_몫 if g("k") == "회고 몫" else ((g("k"),) if g("k") else None)
    out = []
    for x in 항목들:
        if (g("c") and x["카드"] != g("c")) or (g("st") and x["단계"] != g("st")) or (종류들 and x["종류"] not in 종류들):
            continue
        if g("made") == "0" and x["카드됨"]:
            continue
        if x["종류"] == "측정 추세" and ((cond["시작"] and x["때"] < cond["시작"]) or (cond["끝"] and x["때"] > cond["끝"])):
            continue
        out.append(x)
    return out, ""


def 줄_열쇠(원문):
    """묶인 줄의 열쇠 — 공백을 정리한 원문의 해시 앞 16자. 화면의 `g` 값이다."""
    return hashlib.sha1(_정리(원문).encode("utf-8")).hexdigest()[:16]


_되풀이_꼴1 = re.compile(r"`?([^\s@`]+)@`?([^\s:`(),]+)")
_되풀이_꼴2 = re.compile(r"파일 `([^`]+)` — \d+회")


def _되풀이_열쇠(x):
    """되풀이 신호 항목이 「종류@파일」 또는 「파일 `경로` — n회」 꼴이면 (단계, 종류, 파일), 아니면 None. 단계는 파일 이름 앞 두 자리 숫자."""
    if x["종류"] != "되풀이 신호":
        return None
    글 = _정리(x["원문"])
    m = _되풀이_꼴1.match(글)
    종류, 파일 = (m.group(1), m.group(2)) if m else ("", "")
    if not m:
        m = _되풀이_꼴2.match(글)
        if not m:
            return None
        파일 = m.group(1)
    단계 = re.match(r"\d\d", os.path.basename(파일))
    return (단계.group(0) if 단계 else "", 종류, 파일)


def 묶음_글(x):
    """같은 줄인지 가르는 글 — 되풀이 신호 두 꼴은 (단계, 종류, 파일), 나머지는 공백을 정리한 원문."""
    k = _되풀이_열쇠(x)
    return "되풀이 신호\x1f" + "\x1f".join(k) if k else _정리(x["원문"])


def _줄_제목(x):
    k = _되풀이_열쇠(x)
    if not k:
        return _정리(x["원문"])
    단계, 종류, 파일 = k
    앞 = ("%s %s — " % (단계, STAGE_NAME[단계])) if 단계 in STAGE_NAME else ""
    return 앞 + (("%s 지적이 %s 에서 되풀이" % (종류, 파일)) if 종류 else ("%s 에서 지적이 되풀이" % 파일))


def _빈_지적(x):
    """「열쇠 단위: 없음 · 해당 없음」 — 콜론 뒤 값이 「없음」·「해당 없음」뿐인 지적."""
    return all(t.strip() in ("없음", "해당 없음") for t in _정리(x["원문"]).rpartition(":")[2].split("·"))


def 개선_후보(항목들):
    """개선 후보로 세는 항목 — 측정 추세(사용량·품질의 몫)와 빈 지적은 뺀다. 측정 추세 접힘은 원 항목을 따로 읽는다."""
    return [x for x in 항목들 if x["종류"] != "측정 추세" and not _빈_지적(x)]


def group_improvements(항목들, 정렬="되풀이"):
    """같은 묶음 글(되풀이 신호 두 꼴은 단계·종류·파일, 나머지는 공백을 정리한 원문)인 항목끼리 한 줄로. 횟수는 서로 다른 카드 수. 정렬 「되풀이」 는 횟수 큰 순, 「최근」 은 마지막 때가 늦은 순(같으면 횟수 큰 순)."""
    묶음 = {}
    for x in 개선_후보(항목들):
        묶음.setdefault(묶음_글(x), []).append(x)
    rows = [{"원문": _정리(v[0]["원문"]), "제목": _줄_제목(v[0]), "열쇠": 줄_열쇠(k), "횟수": len({x["카드"] for x in v}), "카드들": sorted({x["카드"] for x in v}), "낱낱": v,
             "종류들": list(dict.fromkeys(x["종류"] for x in v)), "단계들": sorted({x["단계"] for x in v if x["단계"]}),
             "마지막": max(x["때"] for x in v)}
            for k, v in 묶음.items()]
    rows.sort(key=lambda r: -r["횟수"])
    if 정렬 == "최근":
        rows.sort(key=lambda r: r["마지막"], reverse=True)
    return rows


def 탭_개수(항목들, qs):
    """[(탭 이름, k 값, 묶인 줄 수)] 다섯 — 그 탭을 눌렀을 때 보일 줄 수(다른 거르개는 걸린 채)."""
    return [(이름, k, len(group_improvements(filter_improvements(항목들, dict(qs, k=[k]))[0]))) for 이름, k in 개선_탭]


def _출처_적힘(x):
    """카드됨 항목의 원문 앞 20자(공백 정리)가 그 카드 파일 글에 실제로 있으면 참 — 카드가 이 지적을 담았다는 뜻."""
    return bool(x["카드됨"]) and _정리(x["원문"])[:20] in x.get("카드글", "")


def 비슷한_카드(전체, 줄, 프로젝트):
    """그 줄과 같은 묶음인 항목(거르기 전 전체)이 이미 카드됨이고 그 카드 파일에 원문이 적혀 있고 줄에 고를 항목이 남았으면 {"카드": (파일, 제목, 상태), "곳": 프로젝트 이름, "남은": [항목 열쇠]}, 아니면 None."""
    남은 = [항목_열쇠(x) for x in 줄["낱낱"] if not x["카드됨"] and x["단계"]]
    if not 남은:
        return None
    for x in 전체:
        if _출처_적힘(x) and 줄_열쇠(묶음_글(x)) == 줄["열쇠"]:
            return {"카드": x["카드됨"], "곳": x.get("카드됨곳") or 프로젝트, "남은": 남은}
    return None


def mark_made(항목들, cards, bodies, project, 끝=""):
    """항목의 「카드됨」을 채운다 — 카드 「## 배경」 절 안 한 줄에 카드 이름과 단계 번호(앞뒤가 숫자·영문자가 아닌 것)가 함께 있을 때 —
    단계 번호는 카드 이름을 뺀 나머지 글에서만 찾는다(이름 끝 날짜 `-11-01` 에 맞지 않게).
    `bodies` 에 없는 카드는 이 기계 파일을, 이 기계에 없는 원격 카드는 `끝` 의 `git show` 로 읽는다. 못 읽은 카드 파일 목록을 돌려준다."""
    못 = []
    배경 = []
    글들 = {}
    for c in cards:
        if bodies.get(c["file"]) is not None:
            continue
        try:
            with open(카드_경로(project, c["file"]), encoding="utf-8") as f:
                글들[c["file"]] = f.read()
        except (OSError, UnicodeDecodeError):
            글들[c["file"]] = None
    원격 = [c["file"] for c in cards if 글들.get(c["file"], "") is None and c.get("출처") == "원격"] if 끝 else []
    if 원격:
        읽음 = _카드_내용들(project, [(끝, f) for f in 원격])
        글들.update({f: 읽음.get((끝, f)) for f in 원격})
    for c in cards:
        body = 글들[c["file"]] if c["file"] in 글들 else bodies[c["file"]]
        if body is None:
            못.append(c["file"])
            continue
        lines, on = [], False
        for l in body.splitlines():
            if re.match(r"#{1,6} ", l):
                on = l.strip() == "## 배경"
            elif on:
                lines.append(l)
        배경.append((c, lines, _정리(body), "\n".join(lines)))
    이름있는 = {}                                     # {카드 이름: 배경 어느 줄엔가 그 이름이 든 카드들(카드 순서)}
    for x in 항목들:
        if not x["단계"]:
            continue
        if x["카드"] not in 이름있는:
            이름있는[x["카드"]] = [b for b in 배경 if x["카드"] in b[3]]
        step = re.compile(r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % re.escape(x["단계"]))
        for c, lines, 글, _ in 이름있는[x["카드"]]:
            if any(x["카드"] in l and step.search(l.replace(x["카드"], " ")) for l in lines):
                x["카드됨"] = (c["file"], c["title"], c["상태"])
                x["카드글"] = 글
                break
    return 못


def trend_lines(항목들, 프로젝트, qs):
    """측정 추세 줄 — 단계마다 {단계, 수, 평균ms, 평균cost, 평균토큰, 첫, 끝, 고리}. 기록 값을 그대로 쓴다(보정 없음)."""
    cond, 까닭 = _조건(qs)
    if 까닭:
        return []
    by = {}
    for x in 항목들:
        if x["종류"] != "측정 추세" or not x.get("값"):
            continue
        if (cond["시작"] and x["때"] < cond["시작"]) or (cond["끝"] and x["때"] > cond["끝"]):
            continue
        by.setdefault(x["단계"], []).append(x)
    q = [("p", 프로젝트)] + [(k, v) for k, v in (("from", cond["시작"]), ("to", cond["끝"])) if v]
    rows = []
    for st in sorted(by):
        v = sorted(by[st], key=lambda x: x["때"])
        vals = [(x["값"]["ms"], x["값"]["cost"], sum(x["값"]["토큰"].values())) for x in v]
        n = len(vals)
        rows.append({"단계": st, "수": n, "평균ms": sum(a for a, _, _ in vals) / n, "평균cost": sum(a for _, a, _ in vals) / n,
                     "평균토큰": sum(a for _, _, a in vals) / n, "첫": vals[0], "끝": vals[-1],
                     "고리": "/signals?" + urllib.parse.urlencode(q)})
    return rows


def _항목_html(x, 프로젝트):
    esc = html.escape
    첫 = x["원문"].splitlines()[0] if x["원문"] else ""
    첫 = 첫 if len(첫) <= 60 else 첫[:60] + "…"
    sha = x["커밋"][:7] if x["커밋"] else "커밋 없음(신호 폴더)"
    body = ["<p>%s</p>" % esc(x["원문"]), "<p>종류 %s · 출처 %s · 커밋 %s</p>" % (esc(_종류_글(x["종류"])), esc(x["경로"]), esc(sha))]
    안내 = ""
    if x["카드됨"]:
        file, title, 상태 = x["카드됨"]
        body.append('<p><a href="/p/%s/%s">카드됨 — %s(%s)</a></p>' % (
            urllib.parse.quote(x.get("카드됨곳") or 프로젝트, safe=""), urllib.parse.quote(file, safe=""), esc(title), esc(상태)))
    elif not x["단계"]:
        안내 = "<p>단계가 없어 카드로 이을 수 없음</p>"
    return 안내 + '<details class="항목"><summary>%s · 카드 %s · 단계 %s · 때 %s · 경로 %s</summary>%s</details>' % (
        esc(첫), esc(x["카드"]), esc(x["단계"]), esc(x["때"]), esc(x["경로"]), "".join(body))


# 색은 THEME 변수만 쓴다. 두 칸은 flex-wrap 이라 좁은 폭에서는 오른쪽 상자가 아래로 내려간다.
_개선_CSS = """main { max-width:none; }
.개선 { display:flex; flex-wrap:wrap; gap:16px; align-items:flex-start; font-size:14px; line-height:1.5; color:var(--fg); }
.개선 a { font-size:inherit; color:var(--blue); }
.개선 .본 { flex:999 1 560px; min-width:0; display:flex; flex-direction:column; gap:14px; }
.개선 .머리 { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
.개선 .머리 h1 { margin:0; font-size:20px; font-weight:700; color:var(--fg); }
.개선 .머리 a { color:var(--dim); font-size:13px; }
.개선 .작은 { font-size:12px; color:var(--dim); margin:0; }
.개선 .줄머리 { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
.개선 .탭 { display:flex; flex-wrap:wrap; gap:2px; padding:2px; border-radius:8px; background:var(--soft); }
.개선 .탭 a { min-height:30px; display:inline-flex; align-items:center; padding:0 10px; border-radius:6px; font-size:12px; color:var(--ink2); }
.개선 .탭 a.on { background:var(--panel); font-weight:600; }
.개선 .거르개 { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-left:auto; font-size:12px; color:var(--dim); }
.개선 .거르개 label { display:inline-flex; align-items:center; gap:6px; }
.개선 select, .개선 input[type=text] { min-height:32px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--fg); font:inherit; font-size:12px; padding:0 8px; }
.개선 button { min-height:32px; padding:0 12px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--fg); font:inherit; font-size:12px; }
.개선 button.주 { border:0; background:var(--fg); color:var(--bg); font-weight:600; }
.개선 .목록 { background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); }
.개선 .도구 { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding:10px 16px; border-bottom:1px solid var(--line2); font-size:12px; color:var(--dim); }
.개선 .줄 { display:flex; align-items:center; gap:12px; padding:12px 16px; border-top:1px solid var(--line2); }
.개선 .도구 + .줄 { border-top:0; }
.개선 .줄.고름 { background:var(--blue-bg); }
.개선 .줄 input[type=checkbox] { width:16px; height:16px; flex-shrink:0; }
.개선 .줄 .빈칸 { width:16px; flex-shrink:0; }
.개선 .줄몸 { flex-grow:1; min-width:0; }
.개선 .줄제목 { display:block; font-weight:500; color:var(--fg); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.개선 .줄메타 { display:flex; flex-wrap:wrap; gap:6px; margin-top:4px; font-size:11px; color:var(--dim); }
.개선 .배지 { padding:1px 6px; border-radius:4px; }
.개선 .bg-gray { background:var(--gray-bg); color:var(--ink2); } .개선 .bg-blue { background:var(--blue-bg); color:var(--blue); }
.개선 .bg-orange { background:var(--orange-bg); color:var(--orange); } .개선 .bg-teal { background:var(--teal-bg); color:var(--teal); }
.개선 .횟수 { flex-shrink:0; min-width:48px; text-align:right; font:600 13px var(--mono); }
.개선 .이어짐 { flex-shrink:1; width:120px; min-width:0; font-size:12px; text-align:right; color:var(--dim); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.개선 .발 { padding:10px 16px; border-top:1px solid var(--line2); font-size:12px; color:var(--dim); }
.개선 details { font-size:12px; color:var(--dim); }
.개선 summary { cursor:pointer; min-height:32px; }
.개선 .자세히상자 { flex:1 1 320px; max-width:420px; min-width:0; background:var(--panel); border:1px solid var(--line); border-radius:var(--r-panel); padding:20px; display:flex; flex-direction:column; gap:14px; }
.개선 .자세히상자 h2 { margin:0; font-size:16px; font-weight:600; line-height:1.45; overflow-wrap:anywhere; }
.개선 .자세히상자 ol { margin:0; padding-left:18px; display:flex; flex-direction:column; gap:6px; font-size:13px; }
.개선 .자세히상자 details details { margin:4px 0 4px 8px; overflow-wrap:anywhere; }
.개선 .제안 { padding:12px; border:1px dashed var(--blue); border-radius:var(--r-card); background:var(--blue-bg); display:flex; flex-direction:column; gap:6px; }
.개선 .제안 .표지 { font-size:11px; font-weight:600; color:var(--blue); }
.개선 .제안 .단추줄 { display:flex; gap:6px; align-items:center; }
.개선 .제안 form { margin:0; }
.개선 .제안 button.주 { background:var(--blue); color:var(--panel); }
.개선 .제안 .따로 { min-height:32px; display:inline-flex; align-items:center; padding:0 12px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--fg); font-size:12px; }"""
_종류_배지 = {"선택 사항": "bg-gray", "측정 추세": "bg-gray", "이연 후보": "bg-blue", "사람 결정 미결": "bg-orange",
          "되풀이 신호": "bg-teal", "규칙 후보": "bg-teal", "지표 제안": "bg-teal", "워크플로우 몫": "bg-teal"}


def _정수(값, 기본=1):
    try:
        return int(값)
    except (TypeError, ValueError):
        return 기본


def render_improve(item, 결과, qs, 까닭, 쓰기=None):
    """개선 거리 화면 HTML(목업 `design/proposals/ui-2026-11-22/Improve.dc.html`). `결과` 는 `read_improvements` 의 사전에
    거른 「항목」·거르기 전 「전체항목」·「전체수」·「작업목록오류」를 얹은 것. 값은 모두 escape 한다."""
    esc = html.escape
    name = item["name"]

    def v(k):
        return (qs.get(k) or [""])[0]

    def 주소(**바꿈):
        q = {k: v(k) for k in ("c", "st", "k", "made", "from", "to", "sort") if v(k)}
        for k, 값 in 바꿈.items():
            if 값 in (None, ""):
                q.pop(k, None)
            else:
                q[k] = 값
        return esc("/p/%s/improve" % urllib.parse.quote(name, safe="") + ("?" + urllib.parse.urlencode(q) if q else ""), quote=True)
    쓰기 = 쓰기 or {}
    parts = ["<p>%s</p>" % esc(c) for c in ([쓰기["결과줄"]] if 쓰기.get("결과줄") else []) + 쓰기.get("까닭들", [])]
    항목 = 결과["항목"]
    전체 = 결과.get("전체항목", 항목)
    줄들 = group_improvements(항목, "최근" if v("sort") == "최근" else "되풀이")
    후보 = 개선_후보(항목)
    실행수 = len({(x["카드"], x["커밋"] or x["경로"]) for x in 후보})
    parts.append('<style>%s</style><div class="개선"><div class="본">' % _개선_CSS)
    parts.append('<header class="머리"><a href="/p/%s/board.html">%s</a><span aria-hidden="true">/</span><h1>%s</h1>'
                 '<span class="작은">%d 실행에서 모은 지적 %d건 → 같은 지적끼리 묶어 %d줄</span></header>'
                 % (urllib.parse.quote(name, safe=""), esc(name), esc(화면이름["improve"]), 실행수, len(후보), len(줄들)))
    읽음 = ["이력을 읽지 못함" if 결과["이력오류"] else "이력 소각 커밋 %d건" % 결과["소각수"]]
    읽음 += ["신호 폴더 %s %s" % (p, "있음" if ok else "없음") for p, ok in 결과["신호"]]
    상태글, 원격까닭 = 결과["원격"]
    읽음.append(상태글 + (" (%s)" % 원격까닭 if 원격까닭 else ""))
    parts.append(_프로젝트_탭(name, "improve"))
    parts.append('<details class="도움말"><summary>도움말</summary><p class="작은">읽은 것 — %s</p></details>' % esc(" · ".join(읽음)))
    if 결과["이력오류"] and 결과["이력오류"] != "이력을 읽지 못함":
        parts.append('<p class="작은">%s</p>' % esc(결과["이력오류"]))
    if 결과.get("작업목록오류"):
        parts.append('<p class="작은">%s</p>' % esc(결과["작업목록오류"]))
    탭들 = "".join('<a href="%s"%s>%s %d</a>' % (주소(k=k, g=None, pg=None), ' class="on"' if v("k") == k else "", esc(_종류_글(이름)), n)
                  for 이름, k, n in 탭_개수(전체, qs))
    숨은 = "".join('<input type="hidden" name="%s" value="%s">' % (k, esc(v(k), quote=True)) for k in ("c", "st", "k", "from", "to") if v(k))
    parts.append('<div class="줄머리"><div class="탭" role="tablist" aria-label="종류">%s</div>'
                 '<form method="get" action="/p/%s/improve" class="거르개">%s<label><input type="checkbox" name="made" value="0"%s>아직 카드 안 된 것만</label>'
                 '<label>정렬 <select name="sort"><option value="되풀이"%s>되풀이 많은 순</option><option value="최근"%s>최근 순</option></select></label>'
                 '<button type="submit">보기</button></form></div>'
                 % (탭들, urllib.parse.quote(name, safe=""), 숨은, " checked" if v("made") == "0" else "",
                    "" if v("sort") == "최근" else " selected", " selected" if v("sort") == "최근" else ""))
    골라 = "".join('<option value="%s">%s</option>' % (esc(n, quote=True), esc(n)) for n in 쓰기.get("프로젝트들") or [name])
    parts.append('<form method="post" action="/p/%s/make-card" id="고르기" class="목록"><div class="도구">'
                 '<label>제목 <input type="text" name="title"></label> <label>파일 이름 <input type="text" name="slug"></label> '
                 '<label>만들 프로젝트 <select name="target"><option value="">처음 값(항목이 나온 프로젝트)</option>%s</select></label> '
                 '<button type="submit" class="주">고른 것으로 카드 만들기</button></div>' % (urllib.parse.quote(name, safe=""), 골라))
    고른줄 = None
    if 까닭:
        parts.append('<p class="발">%s</p>' % esc(까닭))
    elif not 줄들:
        parts.append('<p class="발">%s</p>' % ("개선 거리 없음" if not 결과.get("전체수") else "거르개에 맞는 개선 거리 없음"))
    else:
        쪽수 = (len(줄들) + 개선_쪽 - 1) // 개선_쪽
        pg = min(max(_정수(v("pg")), 1), 쪽수)
        시작 = (pg - 1) * 개선_쪽
        쪽 = 줄들[시작:시작 + 개선_쪽]
        고른줄 = next((r for r in 줄들 if r["열쇠"] == v("g")), 쪽[0])
        이어짐 = {}
        for x in 전체:
            if _출처_적힘(x):
                이어짐.setdefault(줄_열쇠(묶음_글(x)), x)
        for r in 쪽:
            골 = [항목_열쇠(x) for x in r["낱낱"] if not x["카드됨"] and x["단계"]]
            칸 = ('<input type="checkbox" name="pick" value="%s" aria-label="고르기">' % ",".join(골)) if 골 else '<span class="빈칸"></span>'
            이 = 이어짐.get(r["열쇠"])
            링크 = ('<a href="/p/%s/%s">%s(%s)</a>' % (urllib.parse.quote(이.get("카드됨곳") or name, safe=""), urllib.parse.quote(이["카드됨"][0], safe=""),
                                                    esc(이["카드됨"][1]), esc(이["카드됨"][2]))) if 이 else "카드 아님"
            배지 = "".join('<span class="배지 %s">%s</span>' % (_종류_배지.get(k, "bg-gray"), esc(_종류_글(k))) for k in r["종류들"])
            parts.append('<div class="줄%s">%s<div class="줄몸"><a class="줄제목" href="%s">%s</a><div class="줄메타">%s<span>%s</span><span>· 마지막 %s</span></div></div>'
                         '<span class="횟수">×%d</span><span class="이어짐">%s</span></div>'
                         % (" 고름" if r is 고른줄 else "", 칸, 주소(g=r["열쇠"], pg=pg if pg > 1 else None), esc(r["제목"].splitlines()[0] if r["제목"] else ""),
                            배지, esc(" · ".join(r["단계들"])), esc(r["마지막"]), r["횟수"], 링크))
        발 = "%d줄 중 %d–%d줄" % (len(줄들), 시작 + 1, 시작 + len(쪽))
        if pg < 쪽수:
            발 += ' · <a href="%s">다음 %d줄</a>' % (주소(pg=pg + 1, g=None), 개선_쪽)
        parts.append('<div class="발">%s</div>' % 발)
    parts.append("</form>")
    줄 = trend_lines(항목, name, qs) if not v("k") else []
    if 줄:
        parts.append('<details class="추세"><summary>측정 추세 — 단계마다 평균·첫값·끝값</summary>%s</details>' % "".join(
            '<p><a href="%s">단계 %s · 실행 %d · 평균 시간 %s · 비용 $%.2f · 토큰 %s · 첫 %s $%.2f 토큰 %s · 마지막 %s $%.2f 토큰 %s</a></p>' % (
                esc(t["고리"]), esc(t["단계"]), t["수"], _분초(t["평균ms"]), t["평균cost"], "{:,.0f}".format(t["평균토큰"]),
                _분초(t["첫"][0]), t["첫"][1], "{:,.0f}".format(t["첫"][2]),
                _분초(t["끝"][0]), t["끝"][1], "{:,.0f}".format(t["끝"][2])) for t in 줄))
    못 = len(결과["못읽음"]) + len(결과["기록못찾음"])
    if 못:
        parts.append('<details class="못읽음"><summary>형식이 맞지 않는 기록 %d — 접어 둠</summary><ul>%s%s</ul></details>' % (
            못, "".join("<li>%s (커밋 %s) — %s</li>" % (esc(p), esc(c[:7] or "없음"), esc(_종류_글(w))) for p, c, w in 결과["못읽음"]),
            "".join("<li>기록 못 찾음 — 카드 %s (커밋 %s)</li>" % (esc(c), esc(s[:7])) for c, s in 결과["기록못찾음"])))
    parts.append("</div>")
    if 고른줄:
        카드별 = {}
        for x in 고른줄["낱낱"]:
            카드별.setdefault(x["카드"], []).append(x)
        실행 = "".join('<li><details class="실행"><summary>%s — 단계 %s · %d번</summary>%s</details></li>' % (
            esc(c), esc(" · ".join(sorted({x["단계"] for x in xs if x["단계"]})) or "—"), len(xs), "".join(_항목_html(x, name) for x in xs))
            for c, xs in 카드별.items())
        상자 = ('<aside class="자세히상자" aria-label="고른 줄 자세히"><span class="작은">고른 줄</span><h2>%s</h2>'
               '<div>%s · 카드 %d곳에서 %d번</div><ol>%s</ol>' % (
                   esc(고른줄["제목"].splitlines()[0] if 고른줄["제목"] else ""), esc(" · ".join(_종류_글(k) for k in 고른줄["종류들"])), 고른줄["횟수"], len(고른줄["낱낱"]), 실행))
        비 = 비슷한_카드(전체, 고른줄, name)
        if 비:
            file, title, 상태 = 비["카드"]
            상자 += ('<div class="제안"><span class="표지">시스템 제안 · 비슷한 카드</span><a href="/p/%s/%s">%s (%s)</a>'
                   '<span class="작은">이미 이 지적을 담은 카드가 있다. 새로 만들지 말고 잇기를 권한다.</span><div class="단추줄">'
                   '<form method="post" action="/p/%s/link-card"><input type="hidden" name="pick" value="%s"><input type="hidden" name="card" value="%s">'
                   '<input type="hidden" name="at" value="%s"><button type="submit" class="주">이 카드에 잇기</button></form>'
                   '<a class="따로" href="#고르기">따로 만들기</a></div></div>' % (
                       urllib.parse.quote(비["곳"], safe=""), urllib.parse.quote(file, safe=""), esc(title), esc(상태),
                       urllib.parse.quote(name, safe=""), ",".join(비["남은"]), esc(file, quote=True), esc(비["곳"], quote=True)))
        parts.append(상자 + "</aside>")
    parts.append("</div>")
    틀 = FILE_TEMPLATE.replace("<h1>%(name)s</h1>\n", "", 1)
    return 틀 % {"name": 화면이름["improve"] + " — " + esc(name), "body": "\n".join(parts)}


def 항목_열쇠(x):
    """항목 하나의 열쇠 — 화면의 고르기 칸 값과 POST 처리가 같은 함수로 만든다."""
    글 = "\x1f".join(str(x[k]) for k in ("종류", "카드", "단계", "경로", "커밋", "원문"))
    return hashlib.sha1(글.encode("utf-8")).hexdigest()[:16]


def _카드됨_잇기(item, 항목들, items):
    """그 프로젝트 카드로 `mark_made` 를 먼저 부르고, 아직 안 이어진 항목은 보는 목록의 다른 프로젝트 카드로 차례로 잇는다
    (다른 프로젝트 카드로 이어지면 `x["카드됨곳"]` 에 그 이름). 이 프로젝트 작업목록을 못 읽었으면 True."""
    못읽음 = False
    for p in [item] + [q for q in items if q["name"] != item["name"]]:
        남은 = [x for x in 항목들 if not x["카드됨"]]
        if not 남은:
            break
        그림 = REMOTE.get(os.path.abspath(p["path"]))
        try:
            backlog = os.path.join(p["path"], "docs", "backlog")
            if not os.path.isdir(backlog):
                raise OSError(backlog)
            cards = merge_cards(read_cards(backlog), 그림, p.get("기기", ""))
            if mark_made(남은, cards, {}, p["path"], (그림 or {}).get("끝") or "") and p is item:
                못읽음 = True
        except OSError:
            못읽음 = 못읽음 or p is item
        if p is not item:
            for x in 남은:
                if x["카드됨"]:
                    x["카드됨곳"] = p["name"]
    return 못읽음


def _개선_읽기(item, items, 기다림=None):
    """`(결과, 작업목록 오류)` — 개선 거리는 뒤에서 계산해 둔 것의 사본에 카드됨을 잇는다. 지난 값이면 `결과["낡음"]` 에 그 계산 때,
    처음 계산 중이라 보일 값이 없으면 빈 결과에 그 까닭."""
    try:
        결과, 낡음 = 뒤값(("improve", os.path.abspath(item["path"])), lambda: _판들([item], 파일=True),
                        lambda: read_improvements(item, REMOTE.get(os.path.abspath(item["path"]))), 기다림)
    except 계산중:
        return {"항목": [], "못읽음": [], "기록못찾음": [], "소각수": 0, "이력오류": 처음_계산중, "신호": [], "원격": ("", "")}, ""
    결과 = dict(copy.deepcopy(결과), 낡음=낡음)
    오류 = "작업목록을 읽지 못함 — 카드됨을 잇지 못했다" if _카드됨_잇기(item, 결과["항목"], items) else ""
    return 결과, 오류


def improve_page(item, qs, items=None, 쓰기=None):
    """`/p/<이름>/improve` 의 화면 한 장. 읽고 → 카드됨 잇고 → 거르고 → 그린다. `쓰기` 는 만든 뒤의 결과 줄·까닭 줄."""
    items = items or [item]
    쓰기 = dict(쓰기 or {})
    결과, 오류 = _개선_읽기(item, items)
    if 결과.get("낡음"):
        쓰기["까닭들"] = list(쓰기.get("까닭들", [])) + [낡음_글(결과["낡음"])]
    전체 = len(결과["항목"])
    항목, 까닭 = filter_improvements(결과["항목"], qs)
    return render_improve(item, dict(결과, 항목=항목, 전체항목=결과["항목"], 전체수=전체, 작업목록오류=오류), qs, 까닭,
                          dict(쓰기, 프로젝트들=[p["name"] for p in items]))


def improve_all_page(items):
    """`/improve` — 모든 프로젝트 목록은 그리지 않는다. 프로젝트를 고르라는 안내와 프로젝트별 `/p/<이름>/improve` 고리만 낸다(ISSUE-ui-19)."""
    esc = html.escape
    고리 = ['<li><a href="/p/%s/improve">%s</a></li>' % (urllib.parse.quote(i["name"], safe=""), esc(i["name"])) for i in items]
    body = "<p>프로젝트를 고르세요</p>\n" + ("<ul>%s</ul>" % "".join(고리) if 고리 else "<p>보는 프로젝트 없음</p>")
    return FILE_TEMPLATE % {"name": 화면이름["improve"], "body": body}


# ── 보드가 파일을 쓰는 단 하나의 길 — 개선 거리를 카드로 (ISSUE-sc02-e18-make-card-2026-11-20) ──
# ── 다섯 화면 가운데 셋: 프로젝트 지도 · 작업 · 워크플로우 개선 (2026-12-09, 승인된 목업) ──
# 셋 다 보는 화면이다 — 새 쓰기 길·단추가 없다. 화면 요청은 하위 프로세스를 띄우지 않는다: git 이 필요한 재료(원격 끝의 시나리오 문서·
# 외부 대장, 카드 이력의 멈춤 기록, 회고)는 뒤 계산(`뒤값`)에서 읽고, 요청은 그 값과 카드 목록(`project_row`·`_읽기`)만 쓴다.
# 시나리오 문서는 `planmap` 으로 읽는다 — 옛 해석기 `_시나리오_풀기` 는 이름·상태만 빌린다(다른 시나리오 요소를 같은 시나리오 것으로 읽는 버릇이 있다).
_셋_CSS = """<style>
.chips2 { display:flex; flex-wrap:wrap; gap:6px; align-items:center; margin:0 0 14px; }
.chips2 .lb { font-size:12px; color:var(--dim); margin-right:4px; }
.chip2 { display:inline-flex; align-items:center; min-height:30px; padding:0 12px; border:1px solid var(--line); border-radius:var(--r-pill);
  background:var(--panel); color:var(--ink2); font-size:12px; text-decoration:none; overflow-wrap:anywhere; }
.chip2:hover { text-decoration:none; border-color:var(--dim); }
.chip2[aria-current="page"] { background:var(--fg); border-color:var(--fg); color:var(--bg); }
.sg-hint { margin:0 0 12px; font-size:12px; color:var(--dim); }
.mapwrap { overflow-x:auto; max-width:100%; padding:12px 14px; }
.mapwrap svg { display:block; max-width:none; font-family:var(--sans); }
.mapwrap svg a:focus { outline:none; } .mapwrap svg a:focus .bx { stroke:var(--blue); stroke-width:3; }
svg .bx { fill:var(--panel); stroke:var(--fg); stroke-width:1.3; }
svg .bx.on { stroke:var(--blue); stroke-width:3; }
svg .bx.sm { stroke:var(--line); }
svg .k-사람 { stroke-dasharray:5 3; } svg .k-없음 { stroke-dasharray:1.5 3; }
svg .t1 { font-size:12px; font-weight:700; fill:var(--fg); } svg .t2 { font-size:13px; font-weight:600; fill:var(--fg); }
svg .t3 { font-size:11.5px; fill:var(--ink2); } svg .t4 { font-size:11px; fill:var(--dim); } svg .t5 { font-size:11px; fill:var(--blue); }
svg .lane { font-size:11px; font-weight:600; fill:var(--dim); letter-spacing:.04em; }
svg .trk { fill:var(--soft); }
svg .c-done, .sw.c-done { fill:var(--teal); background:var(--teal); } svg .c-run, .sw.c-run { fill:var(--blue); background:var(--blue); }
svg .c-wait, .sw.c-wait { fill:var(--gray); background:var(--gray); opacity:.55; }
svg .c-stop, .sw.c-stop { fill:var(--orange); background:var(--orange); } svg .c-hold, .sw.c-hold { fill:var(--ochre); background:var(--ochre); }
svg .c-left, .sw.c-left { fill:var(--line); background:var(--line); }
svg .e1 { stroke:var(--fg); stroke-width:1.6; fill:none; opacity:.7; } svg .e0 { stroke-dasharray:6 4; }
svg .ah { fill:var(--fg); opacity:.7; } svg .guess { opacity:.28; }
svg .e2 { stroke:var(--dim); stroke-width:1; fill:none; } svg .dot2 { fill:var(--dim); } svg .lb2 { paint-order:stroke; stroke:var(--panel); stroke-width:3px; }
.sw { display:inline-block; width:12px; height:12px; border-radius:2px; vertical-align:-1px; }
.legend2 { display:flex; flex-wrap:wrap; gap:6px 16px; padding:10px 18px; font-size:12px; color:var(--dim); border-top:1px solid var(--line2); align-items:center; }
.legend2 span { display:inline-flex; align-items:center; gap:6px; }
.legend2 svg { display:inline-block; }
.note2 { margin:0; padding:10px 18px; font-size:13px; color:var(--ink2); border-top:1px solid var(--line2); overflow-wrap:anywhere; }
.note2.warn { color:var(--orange); }
.rows2 { list-style:none; margin:0; padding:0; }
.r2 { display:grid; grid-template-columns:minmax(0, 1fr) auto; gap:4px 14px; align-items:center; padding:10px 18px; border-top:1px solid var(--line2); font-size:13px; min-width:0; }
.r2:first-child { border-top:0; }
.r2 .t { min-width:0; overflow-wrap:anywhere; } .r2 .t small { display:block; color:var(--dim); font-size:12px; }
.r2 .w { font-size:12px; color:var(--dim); text-align:right; overflow-wrap:anywhere; }
.pj2 { font:600 12px var(--mono); color:var(--dim); margin-right:6px; }
.runs2 { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(100%, 320px), 1fr)); gap:10px; padding:12px 14px; }
.run2 { border:1px solid var(--line); border-left:4px solid var(--blue); border-radius:var(--r-card); padding:10px 12px; display:flex; flex-direction:column; gap:6px; min-width:0; }
.run2.over { border-left-color:var(--orange); }
.run2 .t { font-weight:600; font-size:14px; overflow-wrap:anywhere; }
.meta2 { display:flex; flex-wrap:wrap; gap:2px 12px; font-size:12px; color:var(--dim); } .meta2 b { color:var(--fg); font-weight:600; }
.steps2 { display:grid; grid-template-columns:repeat(13, 1fr); gap:2px; }
.steps2 i { height:7px; background:var(--soft); } .steps2 i.d { background:var(--teal); } .steps2 i.now { background:var(--blue); }
.tbar2 { position:relative; height:8px; background:var(--soft); border-radius:3px; }
.tbar2 i { position:absolute; left:0; top:0; bottom:0; background:var(--blue); border-radius:3px; } .tbar2 i.over { background:var(--orange); }
.tbar2 u { position:absolute; top:-3px; bottom:-3px; width:2px; background:var(--fg); }
.why2 { font-size:12px; color:var(--ink2); } .why2.over { color:var(--orange); font-weight:600; }
.wk { display:grid; grid-template-columns:minmax(0, 1.2fr) minmax(0, 2fr) auto; gap:4px 14px; align-items:center; padding:10px 18px; border-top:1px solid var(--line2); font-size:13px; }
.wk:first-child { border-top:0; }
.wk .nm { font-weight:600; overflow-wrap:anywhere; } .wk .nm small { display:block; font-weight:400; color:var(--dim); font-size:12px; }
.wbars { display:flex; align-items:flex-end; gap:4px; height:52px; }
.wbars span { display:flex; flex-direction:column; align-items:center; justify-content:flex-end; gap:1px; flex:1 1 0; height:100%; font-size:10px; color:var(--dim); }
.wbars i { display:block; width:100%; max-width:28px; background:var(--orange); border-radius:2px 2px 0 0; min-height:1px; }
.wbars i.z { background:var(--line); } .wbars i.now { background:var(--orange); opacity:.45; }
.hb { display:grid; grid-template-columns:minmax(0, 120px) minmax(0, 1fr) 40px; gap:4px 12px; align-items:center; padding:7px 18px; font-size:13px; }
.hb .tr { height:10px; background:var(--soft); border-radius:3px; overflow:hidden; } .hb .tr i { display:block; height:100%; background:var(--orange); }
.hb b { font:600 13px var(--mono); text-align:right; }
.tiles2 { display:grid; grid-template-columns:repeat(auto-fit, minmax(min(100%, 200px), 1fr)); gap:10px; margin:0 0 20px; }
.tile2 { background:var(--panel); border:1px solid var(--line); border-top:4px solid var(--gray); border-radius:var(--r-card); padding:10px 12px; display:flex; flex-direction:column; gap:2px; min-width:0; }
.tile2.bad { border-top-color:var(--orange); } .tile2.good { border-top-color:var(--teal); } .tile2.mid { border-top-color:var(--ochre); }
.tile2 .l { font-size:12px; color:var(--dim); } .tile2 .v { font:600 22px var(--mono); line-height:1.25; } .tile2 .j { font-size:12px; color:var(--ink2); overflow-wrap:anywhere; }
.ef2 { display:grid; grid-template-columns:92px minmax(0, 1.6fr) minmax(0, 1.2fr); gap:4px 14px; align-items:start; padding:10px 18px; border-top:1px solid var(--line2); font-size:13px; }
.ef2:first-child { border-top:0; } .ef2 .d { font:12px var(--mono); color:var(--dim); } .ef2 .w, .ef2 .r { overflow-wrap:anywhere; } .ef2 .r small { display:block; color:var(--dim); font-size:12px; }
@media (max-width:700px) {
  .r2 { grid-template-columns:minmax(0, 1fr); } .r2 .w { text-align:left; }
  .wk { grid-template-columns:minmax(0, 1fr); } .ef2 { grid-template-columns:minmax(0, 1fr); }
  .hb { grid-template-columns:minmax(0, 96px) minmax(0, 1fr) 36px; padding:7px 14px; }
}
</style>"""


def _셋_틀(제목키, 질문, 답, sub, body, 오류="", refresh=0):
    """세 화면이 함께 쓰는 틀 — 전체 현황과 같은 `HOME_TEMPLATE` 에 세 화면의 CSS 를 더한다."""
    return HOME_TEMPLATE % {"refresh": 새로고침(refresh) + _셋_CSS, "title": html.escape(화면이름[제목키]), "question": html.escape(질문),
                            "err": '<p class="why">%s</p>' % html.escape(오류) if 오류 else "", "answer": html.escape(답), "sub": sub, "body": body}


def _글폭(글, 크기):
    """SVG 글자 폭 어림 — 한글·넓은 글자는 크기만큼, 좁은 글자는 6할."""
    return sum(크기 * (0.6 if ord(ch) < 0x1100 else 1.0) for ch in 글)


def _자름(글, 폭, 크기):
    """`폭`(px) 안에 들게 끝을 「…」로 자른다."""
    글 = 글 or ""
    if _글폭(글, 크기) <= 폭:
        return 글
    out = ""
    for ch in 글:
        if _글폭(out + ch + "…", 크기) > 폭:
            break
        out += ch
    return out + "…"


def _두줄(글, 폭, 크기):
    """`폭` 안에서 두 줄로 나눈다 — 둘째 줄이 넘치면 「…」."""
    글 = 글 or ""
    if _글폭(글, 크기) <= 폭:
        return [글]
    첫 = ""
    for ch in 글:
        if _글폭(첫 + ch, 크기) > 폭:
            break
        첫 += ch
    return [첫, _자름(글[len(첫):].lstrip(), 폭, 크기)]


def _층(노드들, 선들):
    """노드 차례와 `(앞, 뒤)` 선 → `{노드: 층}` — 앞선 것이 없으면 0, 있으면 가장 긴 앞 길이. 고리는 먼저 본 쪽을 앞에 두고 끊는다."""
    앞들 = {n: [] for n in 노드들}
    for a, z in 선들:
        if a in 앞들 and z in 앞들 and a != z and a not in 앞들[z]:
            앞들[z].append(a)
    층, 도는중 = {}, set()

    def 깊이(n):
        if n in 층:
            return 층[n]
        if n in 도는중:
            return -1
        도는중.add(n)
        d = 1 + max([깊이(a) for a in 앞들[n]] + [-1])
        도는중.discard(n)
        층[n] = max(d, 0)
        return 층[n]
    for n in 노드들:
        깊이(n)
    return 층


def _배치(노드들, 층, 높이, 폭, 사이x=56, 사이y=14, 머리=22, 여백=14, 줄_상한=4):
    """층마다 한 열 — `{노드: (x, y)}`, 그림 `(전체 폭, 전체 높이)`, 열마다 머리 글(층의 첫 열만 「먼저」·「n번째」, 이어진 열은 빈 글).
    열 안은 노드 차례 그대로 위에서 아래로 쌓고, 한 층이 `줄_상한` 개를 넘으면 옆 열로 이어 쌓는다 — 선행이 적힌 곳이 없어도 한 줄로 길게 늘어지지 않게."""
    층별 = {}
    for n in 노드들:
        층별.setdefault(층[n], []).append(n)
    열들 = []
    for k in sorted(층별):
        xs = 층별[k]
        for j in range(0, len(xs), 줄_상한):
            열들.append(((("먼저" if k == 0 else "%d번째" % (k + 1)) if j == 0 else ""), xs[j:j + 줄_상한]))
    자리, 바닥 = {}, 0
    for i, (_, xs) in enumerate(열들):
        y = 여백 + 머리
        for n in xs:
            자리[n] = (여백 + i * (폭 + 사이x), y)
            y += 높이(n) + 사이y
        바닥 = max(바닥, y)
    return 자리, (여백 * 2 + max(1, len(열들)) * (폭 + 사이x) - 사이x, 바닥 + 여백 - 사이y), [글 for 글, _ in 열들]


def _선_그림(자리, 높이, 폭, 선들):
    """`(앞, 뒤, 겹침인가, 추정인가)` 선들의 SVG — 길은 `_잇는_길`, 끝에 작은 화살촉. 같은 뜻에 같은 모양 하나:
    실선 = 꼭 먼저 끝나야 함, 점선 = 같은 파일을 고쳐 차례만 지킴(겹침), 옅은 색 = 문서에 없어 추정한 관계.
    다른 상자를 가로지르는 선은 부르는 쪽이 미리 걸러 꼬리표로 돌린다(`_선_가르기`)."""
    out = []
    for a, z, 겹, 추정 in 선들:
        if a not in 자리 or z not in 자리:
            continue
        d, _, _, x2, y2, 쪽 = _잇는_길(자리, 높이, 폭, a, z)
        cls = "e1" + (" e0" if 겹 else "") + (" guess" if 추정 else "")
        out.append('<path class="%s" d="%s"/>' % (cls, d))
        out.append('<polygon class="ah%s" points="%.1f,%.1f %.1f,%.1f %.1f,%.1f"/>' % (" guess" if 추정 else "", x2, y2, x2 - 8 * 쪽, y2 - 4, x2 - 8 * 쪽, y2 + 4))
    return "".join(out)


def 곡선_점들(d, n=48):
    """`M x y C x y x y x y` 꼴 길을 `n` 토막으로 나눈 점들."""
    v = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", d)]
    (x0, y0, x1, y1, x2, y2, x3, y3) = v[:8]
    out = []
    for k in range(n + 1):
        t = k / n
        u = 1 - t
        out.append((u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3, u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3))
    return out


def 선이_가로지름(d, 자리, 높이, 폭, 끝들):
    """길 `d` 가 `끝들`(두 끝 상자) 밖의 어떤 상자 사각형 안으로 들어가는가."""
    점들 = 곡선_점들(d)
    for n, (x, y) in 자리.items():
        if n in 끝들:
            continue
        h = 높이(n)
        if any(x + 1 < px < x + 폭 - 1 and y + 1 < py < y + h - 1 for px, py in 점들):
            return True
    return False


def _선_가르기(선들, 자리, 높이, 폭, 그려도=lambda x: True):
    """`(그릴 선, 꼬리표로 돌릴 선)` — 선마다 `(앞, 뒤, …)` 의 앞 둘이 두 끝이다. `그려도` 가 거짓이거나 길이 다른 상자를 가로지르면 꼬리표로."""
    그릴, 못 = [], []
    for x in 선들:
        a, z = x[0], x[1]
        if a not in 자리 or z not in 자리:
            continue
        if 그려도(x) and not 선이_가로지름(_잇는_길(자리, 높이, 폭, a, z)[0], 자리, 높이, 폭, {a, z}):
            그릴.append(x)
        else:
            못.append(x)
    return 그릴, 못


def _꼬리표_그림(x, y, 폭, 꼬리표들):
    """상자 아래 줄의 꼬리표 — `[(글, 주소, 설명)]` 를 왼쪽부터 늘어놓고, 넘치면 「외 n」. 꼬리표마다 그 상자로 가는 고리."""
    esc = html.escape
    out, 왼 = [], x
    for i, (글, 고리, 설명) in enumerate(꼬리표들):
        w = _글폭(글, 11) + 10
        if 왼 + w > x + 폭 - (40 if i < len(꼬리표들) - 1 else 0):
            out.append('<text class="t4" x="%.1f" y="%d">외 %d</text>' % (왼, y, len(꼬리표들) - i))
            break
        out.append('<a href="%s"><title>%s</title><text class="t5" x="%.1f" y="%d">%s</text></a>' % (esc(고리, quote=True), esc(설명), 왼, y, esc(글)))
        왼 += w
    return "".join(out)


def _선_범례():
    """요소 지도의 선 범례 — 앞의 둘은 요소 표에 적힌 것, 옅은 선만 카드 머리말 `선행:` 에만 있어 추정한 것."""
    선 = lambda cls: '<svg width="34" height="10" aria-hidden="true"><line x1="0" y1="5" x2="34" y2="5" class="%s"/></svg>' % cls  # noqa: E731
    return ('<span>%s 앞 요소가 먼저 끝나야 함(요소 표)</span><span>%s 같은 파일을 고쳐 차례만 지킴(요소 표의 겹침)</span>'
            '<span>%s 문서에 없어 추정 — 카드 머리말 선행에만 있음</span>'
            % (선("e1"), 선("e1 e0"), 선("e1 guess")))


# 요소 상태의 갈래 — 색 띠 하나에 글 하나. 색만으로 뜻을 전하지 않게 상자·줄마다 글도 쓴다.
_요소_갈래 = {"완료": "c-done", "끝": "c-done", "진행": "c-run", "검토": "c-run", "대기": "c-wait", "멈춤": "c-stop", "외부 답 기다림": "c-stop",
          "보류": "c-hold", "아이디어": "c-left", "카드 없음": "c-left", "사람이 할 일 남음": "c-left", "카드 없는 일 남음": "c-left",
          "남음": "c-left", "없어짐": "c-left"}
_막대_차례 = (("c-done", "완료"), ("c-run", "진행"), ("c-wait", "대기"), ("c-stop", "막힘"), ("c-hold", "보류"), ("c-left", "남음"))
# 시나리오 판정 — 위에서 먼저 맞는 것(`지도_모양`). 이 차례가 곧 「바로 가기」 차례다.
_지도_판정_클래스 = {"완료": "st-ok", "완료 선언 대기": "st-ok", "막힘": "st-stop", "초안 — 승인 전": "st-rest", "미룸·밖의 답 기다림": "st-warn",
               "진행": "st-warn", "카드가 아직 없음": "st-rest", "카드 밖 일 남음": "st-warn", "시작 전": "st-rest"}
_지도_판정_색 = {"완료": "c-done", "완료 선언 대기": "c-done", "막힘": "c-stop", "초안 — 승인 전": "c-left", "미룸·밖의 답 기다림": "c-hold",
             "진행": "c-run", "카드가 아직 없음": "c-left", "카드 밖 일 남음": "c-hold", "시작 전": "c-left"}
_지도_판정_글 = (("진행", "%d개 진행 중"), ("막힘", "%d개 막힘"), ("초안 — 승인 전", "%d개는 초안(승인 전)"), ("미룸·밖의 답 기다림", "%d개는 미룸·밖의 답 기다림"),
             ("카드가 아직 없음", "%d개는 카드가 아직 없음"), ("카드 밖 일 남음", "%d개는 카드 밖 일만 남음"), ("시작 전", "%d개 시작 전"))


def _지도_글들_읽기(project):
    """뒤 계산 — 원격 끝(거울에서 읽는 프로젝트)이나 작업 사본의 `docs/plan/SC-*.md` 와 `docs/plan/외부.md` 글.
    `{"출처": 글, "글": {파일 이름: 글 또는 None}, "외부": 글 또는 None}`. 거울을 못 읽으면 OSError."""
    pic = REMOTE.get(os.path.abspath(project)) or {}
    mirror = _거울_경로(project)
    if pic.get("끝") and not pic.get("없음") and os.path.isdir(mirror):
        r = subprocess.run(["git", "-C", mirror, "-c", "core.quotepath=false", "ls-tree", "-z", "--name-only", pic["끝"], "--", "docs/plan/"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise OSError("거울에서 계획 폴더를 읽지 못했다")
        names = sorted(os.path.basename(x) for x in r.stdout.split("\0") if x)
        sc = [n for n in names if _시나리오이름.match(n)]
        열쇠 = ["%s:docs/plan/%s" % (pic["끝"], n) for n in sc + (["외부.md"] if "외부.md" in names else [])]
        글들 = _묶음_읽기(mirror, 열쇠)
        return {"출처": "원격 끝 %s" % pic["끝"][:7], "글": {n: 글들.get("%s:docs/plan/%s" % (pic["끝"], n)) for n in sc},
                "외부": 글들.get("%s:docs/plan/외부.md" % pic["끝"]) if "외부.md" in names else None}
    plan = os.path.join(project, "docs", "plan")
    out = {"출처": "이 기기 작업 사본", "글": {}, "외부": None}
    for path in sorted(glob.glob(os.path.join(plan, "SC-*.md"))):
        n = os.path.basename(path)
        if not _시나리오이름.match(n) or not 폴더_안(plan, path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                out["글"][n] = f.read()
        except (OSError, UnicodeDecodeError):
            out["글"][n] = None
    try:
        if 폴더_안(plan, os.path.join(plan, "외부.md")):
            with open(os.path.join(plan, "외부.md"), encoding="utf-8") as f:
                out["외부"] = f.read()
    except (OSError, UnicodeDecodeError):
        pass
    return out


def 지도_자료_계산(project):
    """`_지도_글들_읽기` 를 풀어 둔 것 — `{"출처", "시나리오": [{번호, 이름, 상태, file, 오류, 행위자, 외부, 선행 시나리오, 요소}], "대장": [줄] 또는 None}`.
    요소는 `planmap.scenario` 의 요소 그대로다. 이름·상태는 옛 해석기(`_시나리오_풀기`)에서 빌린다."""
    글들 = _지도_글들_읽기(project)
    out = []
    for n, 글 in sorted(글들["글"].items()):
        s = _시나리오_빈것(_시나리오이름.match(n).group(1), n)
        if 글 is None:
            out.append({"번호": s["번호"], "이름": "", "상태": "상태 모름", "file": n, "오류": "시나리오 파일을 읽지 못했다",
                        "행위자": [], "외부": [], "선행 시나리오": [], "요소": []})
            continue
        _시나리오_풀기(s, 글.splitlines())
        p = planmap.scenario(글)
        out.append({"번호": s["번호"], "이름": _취소선_뺌(s["이름"]), "상태": s["상태"], "file": n, "오류": "", **p})   # 지운 글(`~~…~~`)은 보이지 않는다
    return {"출처": 글들["출처"], "시나리오": out, "대장": planmap.ledger(글들["외부"]) if 글들["외부"] is not None else None}


def 지도_길(project):
    """지도 자료의 `(판 함수, 계산)` — 요청과 데우기가 같은 것을 쓴다. 판은 원격 끝(거울에서 읽으면 그것만 — `_판` 의 해시 자리가 빈 글),
    작업 사본에서 읽으면 참조 해시와 작업 사본 파일들(`_파일판` — 계획 폴더가 든다)."""
    def 판():
        v = _판(project)
        return None if v is None else (v, "" if v[1] == "" else _파일판(project))
    return 판, lambda: 지도_자료_계산(project)


def 지도_자료(project, 기다림=None):
    """`(자료, 낡음)` — 뒤 계산에 올린 `지도_자료_계산`. 처음이면 `계산중`."""
    return 뒤값(("지도", os.path.abspath(project)), *지도_길(project), 기다림)


def _요소_상태(e, 카드들):
    """요소 하나의 상태 글(`_요소_갈래` 열쇠) — 카드가 있으면 카드에서: 모두 완료면 완료, 아니면 보류(러너가 멈춘 것은 멈춤) > 진행 > 검토 > 대기 > 아이디어.
    카드가 없으면 종류에서: 카드 → 카드 없음, 사람 → 사람이 할 일 남음, 외부 대기 → 외부 답 기다림, 그 밖 → 남음. 종류 칸 끝에 「끝 날짜」가 있으면 끝."""
    if e.get("없어짐"):
        return "없어짐"
    if 카드들:
        if all(c["상태"] == "완료" for c in 카드들):
            return "완료"
        for 상태 in ("보류", "진행", "검토", "대기", "아이디어"):
            걸린 = [c for c in 카드들 if c["상태"] == 상태]
            if 걸린:
                return "멈춤" if 상태 == "보류" and any(러너가_멈춤(c) for c in 걸린) else 상태
        return "남음"
    if e.get("끝"):
        return "끝"
    return {"카드": "카드 없음", "사람": "사람이 할 일 남음", "외부 대기": "외부 답 기다림"}.get(e.get("종류"), "카드 없는 일 남음")


def 지도_모양(자료, cards):
    """지도 자료와 합친 카드 목록 → 시나리오마다 요소 상태·판정·까닭·선, 시나리오 사이 선. 그리기와 상관없는 순수 계산이다.
    시나리오 사이 선은 두 종류다 — ① 머리 표 「선행 시나리오」(먼저 끝나야 함, 열 순서는 이것으로만 정한다)
    ② 요소 표의 다른 시나리오 선행(`SC-08/E-1`)을 시나리오 쌍마다 하나로 묶은 「요소가 기다림」(문서에 적힌 사실이고 순서를 정하지 않는다).
    ①이 없거나 고리를 이루면 층은 None 이고 `순서 알림` 이 그 사정을 말한다.
    요소 사이 선: 요소 표 「선행」이 문서에 적힌 선(`(겹침)` 표시면 겹침), 카드 머리말 `선행:` 에만 있는 것은 추정한 선."""
    번호들 = [s["번호"] for s in 자료["시나리오"]]
    by = {s["번호"]: s for s in 자료["시나리오"]}
    out = []
    for s in 자료["시나리오"]:
        mine = [c for c in cards if c["시나리오"] == s["번호"]]
        els, ids = [], [e["번호"] for e in s["요소"]]
        for e in s["요소"]:
            잡은 = [c for c in mine if e["번호"] in c["요소"]]
            els.append(dict(e, 상태=_요소_상태(e, 잡은), 카드=[{"file": c["file"], "title": c["title"], "상태": c["상태"]} for c in 잡은]))
        세는 = [e for e in els if not e["없어짐"]]
        수 = {k: 0 for k, _ in _막대_차례}
        for e in 세는:
            수[_요소_갈래[e["상태"]]] += 1
        def 번호들_(xs):
            return "·".join(e["번호"] for e in xs[:3]) + (" 외 %d" % (len(xs) - 3) if len(xs) > 3 else "")
        멈춤 = [e for e in 세는 if e["상태"] == "멈춤"]                  # 러너가 멈춘 것(`러너가_멈춤`) — 전체 현황의 「멈춤」과 같은 기준
        미룸 = [e for e in 세는 if e["상태"] in ("보류", "외부 답 기다림")]  # 사람이 일부러 미룬 보류(전체 현황의 「미룸」)와 밖의 답을 기다리는 요소
        도는 = [e for e in 세는 if _요소_갈래[e["상태"]] == "c-run"]
        다음 = [e for e in 세는 if e["상태"] == "대기"]
        없음 = [e for e in 세는 if e["상태"] in ("카드 없음", "아이디어")]
        if s.get("오류"):
            판정, 까닭 = "막힘", s["오류"]
        elif s["상태"] == "완료":
            판정, 까닭 = "완료", "문서 상태가 완료입니다"
        elif 세는 and 수["c-done"] == len(세는):
            판정, 까닭 = "완료 선언 대기", "요소 %d개가 모두 끝났습니다 — 완료 선언만 남았습니다" % len(세는)
        elif 멈춤:
            판정, 까닭 = "막힘", "%s 러너가 멈춤" % 번호들_(멈춤)
        elif s["상태"] == "초안":
            판정 = "초안 — 승인 전"                       # 승인 전이라도 요소 진행과 미룬·기다리는·도는 것을 가리지 않는다
            까닭 = " · ".join(["초안 — 승인 전", "끝 %d/%d" % (수["c-done"], len(세는))] + ["%s %d" % (글, len(xs)) for 글, xs in (
                ("미룸(보류)", [e for e in 미룸 if e["상태"] == "보류"]), ("밖의 답 기다림", [e for e in 미룸 if e["상태"] != "보류"]),
                ("도는 것", 도는), ("대기", 다음), ("카드 없음", [e for e in 없음 if e["상태"] == "카드 없음"])) if xs])
        elif 미룸:
            판정 = "미룸·밖의 답 기다림"
            보류 = [e for e in 미룸 if e["상태"] == "보류"]
            밖 = [e for e in 미룸 if e["상태"] != "보류"]
            까닭 = " · ".join(x for x in ("%s 미룸(보류)" % 번호들_(보류) if 보류 else "", "%s 밖의 답 기다림" % 번호들_(밖) if 밖 else "") if x)
        elif 도는 or 다음:
            판정 = "진행"
            까닭 = " · ".join("%s: %s" % (글, 번호들_(xs)) for 글, xs in (("도는 것", 도는), ("다음", 다음)) if xs)
        elif 없음:
            판정 = "카드가 아직 없음"
            n없음 = sum(1 for e in 없음 if e["상태"] == "카드 없음")
            까닭 = " · ".join(x for x in ("카드 없는 요소 %d" % n없음 if n없음 else "", "아이디어 카드 %d" % (len(없음) - n없음) if len(없음) > n없음 else "",
                                         "끝 %d/%d" % (수["c-done"], len(세는))) if x)
        elif 수["c-done"]:                               # 끝난 것이 있고 남은 것은 카드로 하지 않는 일(사람·종류 없는 「(카드 아님)」)뿐
            남 = {}
            for e in 세는:
                if _요소_갈래[e["상태"]] == "c-left":
                    남[e["상태"]] = 남.get(e["상태"], 0) + 1
            판정, 까닭 = "카드 밖 일 남음", "끝 %d/%d — 남은 것: %s" % (수["c-done"], len(세는), " · ".join("%s %d" % kv for kv in 남.items()))
        else:
            판정 = "시작 전"
            까닭 = "요소 표가 비었습니다" if not 세는 else "남은 요소 %d개 — 카드가 아직 돌지 않았습니다" % (len(세는) - 수["c-done"])
        선 = {}
        for e in s["요소"]:
            for p in e["선행"]:
                if p in ids:
                    선[(p, e["번호"])] = (p in e.get("겹침", []), False)
        for c in mine:
            for tok in c["선행"]:
                if tok in ids:
                    for e in c["요소"]:
                        if e in ids and (tok, e) not in 선 and tok != e:
                            선[(tok, e)] = (False, True)
        out.append({"번호": s["번호"], "이름": s["이름"], "상태": s["상태"], "file": s["file"], "오류": s.get("오류", ""),
                    "행위자": s["행위자"], "외부": s["외부"], "선행 시나리오": s["선행 시나리오"], "요소": els, "수": 수, "분모": len(세는),
                    "판정": 판정, "까닭": 까닭, "카드 수": len(mine), "요소 선": [(a, z, 겹, 추정) for (a, z), (겹, 추정) in 선.items()]})
    선행 = [(p, s["번호"]) for s in 자료["시나리오"] for p in dict.fromkeys(s["선행 시나리오"]) if p in by and p != s["번호"]]
    기다림 = {}                                         # {(뒤 시나리오, 앞 시나리오): 요소 관계 수} — 뒤의 요소가 앞의 요소를 기다린다
    for s in 자료["시나리오"]:
        for e in s["요소"]:
            if e["없어짐"]:
                continue
            for ref in dict.fromkeys(e["다른 시나리오 선행"]):
                p = ref.partition("/")[0]
                if p in by and p != s["번호"]:
                    기다림[(s["번호"], p)] = 기다림.get((s["번호"], p), 0) + 1
    선, 본 = [], set()
    for a, z in 선행:                                   # ① 머리 표 「선행 시나리오」 — a 가 먼저 끝나야 z. 같은 쌍의 요소 관계 수를 함께 적는다
        if frozenset((a, z)) in 본:
            continue
        본.add(frozenset((a, z)))
        선.append({"종류": "선행", "앞": a, "뒤": z, "요소": 기다림.get((z, a), 0) + 기다림.get((a, z), 0)})
    for (z, a), n in sorted(기다림.items()):            # ② 요소 표의 다른 시나리오 선행 — 두 상자 사이는 선 하나, 서로 기다리면 「서로」
        if frozenset((a, z)) in 본:
            continue
        본.add(frozenset((a, z)))
        반대 = 기다림.get((a, z), 0)
        선.append({"종류": "기다림", "앞": a, "뒤": z, "요소": n + 반대, "서로": bool(반대), "수": (n, 반대)})
    층, 알림 = None, ""
    if not 선행:
        알림 = "선행 시나리오가 문서에 적히지 않아 순서를 매기지 않았습니다 — 문서 번호 순으로 놓았습니다"
    else:
        고리 = _고리(번호들, 선행)
        if 고리:
            알림 = "선행 시나리오가 고리를 이룹니다(%s) — 순서를 매기지 않고 문서 번호 순으로 놓았습니다" % " → ".join(고리 + 고리[:1])
        else:
            층 = _층(번호들, 선행)
    return {"시나리오": out, "선": 선, "번호들": 번호들, "층": 층, "순서 알림": 알림}


def _고리(노드들, 선들):
    """`(앞, 뒤)` 선이 고리를 이루면 그 고리의 노드 차례(처음 찾은 하나), 아니면 빈 목록."""
    다음 = {n: [] for n in 노드들}
    for a, z in 선들:
        if a in 다음 and z in 다음:
            다음[a].append(z)
    색, 길 = {}, []

    def 찾기(n):
        색[n] = 1
        길.append(n)
        for z in 다음[n]:
            if 색.get(z) == 1:
                return 길[길.index(z):]
            if not 색.get(z):
                got = 찾기(z)
                if got:
                    return got
        색[n] = 2
        길.pop()
        return []
    for n in 노드들:
        if not 색.get(n):
            got = 찾기(n)
            if got:
                return list(got)
    return []


def 지도_한문장(모양, 카드수=0):
    """프로젝트 지도 맨 위 답 한 문장 — 판정마다 센 수, 막힌 곳(없으면 완료 선언을 기다리는 곳)."""
    scs = 모양["시나리오"]
    if not scs:
        return "이 프로젝트에는 시나리오 문서가 없습니다" + (" — 카드 %d장은 모두 시나리오 밖입니다" % 카드수 if 카드수 else "")
    수 = {k: [s for s in scs if s["판정"] == k] for k in _지도_판정_클래스}
    조각 = []
    끝 = len(수["완료"]) + len(수["완료 선언 대기"])
    if 끝:
        조각.append("%d개 완료" % 끝 + (" (선언 대기 %d 포함)" % len(수["완료 선언 대기"]) if 수["완료 선언 대기"] else ""))
    for k, 글 in _지도_판정_글:
        if 수[k]:
            조각.append(글 % len(수[k]))
    말 = "시나리오 %d개 가운데 %s" % (len(scs), ", ".join(조각))
    if 수["막힘"]:
        첫 = 수["막힘"][0]
        말 += " — 지금 막힌 곳은 %s(%s)" % (첫["번호"], 첫["까닭"]) + (" 외 %d곳" % (len(수["막힘"]) - 1) if len(수["막힘"]) > 1 else "")
    elif 수["완료 선언 대기"]:
        말 += " — 완료 선언을 기다리는 곳은 %s" % ", ".join(s["번호"] for s in 수["완료 선언 대기"][:3])
    return 말


def _지도_주소_(name, sc=""):
    return "/map?p=%s" % urllib.parse.quote(name, safe="") + ("&sc=%s#drill" % urllib.parse.quote(sc, safe="") if sc else "")


def _시나리오_그림(name, 모양, 고른):
    """시나리오 지도 SVG — 상자마다 번호·판정·이름·요소 진행 막대·행위자·외부. 상자를 누르면 그 자리에서 요소로 펼친다(`sc=`)."""
    esc = html.escape
    scs = 모양["시나리오"]
    by = {s["번호"]: s for s in scs}
    접기 = len(scs) > 10                                  # 많으면 끝난 시나리오를 낮은 상자로 접는다
    층 = 모양["층"] or {n: 0 for n in 모양["번호들"]}
    기다림 = [x for x in 모양["선"] if x["종류"] == "기다림"]
    선들 = [(x["앞"], x["뒤"], x) for x in 모양["선"]]
    # 번호 순 배치(층 없음)에서는 「요소가 기다림」 선을 그리지 않는다 — 중간 상자 뒤로 지나가 틈의 조각이 없는 관계처럼 읽힌다.
    # 층이 있어도 다른 상자를 가로지르는 선(선행 실선 포함)은 그리지 않고 두 상자에 꼬리표로 단다. 꼬리표 줄이 생기면 상자를 키워 다시 놓는다.
    그려도 = lambda t: t[2]["종류"] == "선행" or (모양["층"] is not None and len(기다림) <= 기다림_그림_상한)  # noqa: E731
    덧 = 0
    for _ in range(2):
        W, H, h작 = 244, 132 + 덧, 46 + 덧
        높이 = lambda n, H=H, h작=h작: h작 if 접기 and by[n]["판정"] in ("완료", "완료 선언 대기") and n != 고른 else H  # noqa: E731
        자리, (폭, 키), 머리들 = _배치(모양["번호들"], 층, 높이, W)
        그릴, 못 = _선_가르기(선들, 자리, 높이, W, 그려도)
        if not 못 or 덧:
            break
        덧 = 16
    꼬리표 = {}
    for a, z, x in 못:
        if x["종류"] == "선행":
            꼬리표.setdefault(z, []).append(("← " + a, a, "%s 이 먼저 끝나야 %s (선행 시나리오)" % (a, z)))
            꼬리표.setdefault(a, []).append(("→ " + z, z, "%s 이 먼저 끝나야 %s (선행 시나리오)" % (a, z)))
        else:
            for n, m in ((a, z), (z, a)):
                꼬리표.setdefault(n, []).append(("↔ " + m, m, 기다림_글(x)))
    몸 = (['<text class="lane" x="%d" y="%d">%s</text>' % (14 + i * (W + 56), 16, 글) for i, 글 in enumerate(머리들) if 글]
         if 모양["층"] and len(set(머리들) - {""}) > 1 else [])        # 순서를 매기지 않았으면 「먼저·n번째」를 달지 않는다
    몸.append(_시나리오_선_그림(자리, 높이, W, [x for _, _, x in 그릴]))
    for n in 모양["번호들"]:
        s, (x, y), h = by[n], 자리[n], 높이(n)
        전 = "%s %s — %s · %s" % (n, s["이름"], s["판정"], s["까닭"])
        g = ['<title>%s</title>' % esc(전)]
        g.append('<rect class="bx%s" x="%d" y="%d" width="%d" height="%d" rx="6"/>' % (" on" if n == 고른 else " sm" if h == h작 else "", x, y, W, h))
        g.append('<rect class="%s" x="%d" y="%d" width="5" height="%d"/>' % (_지도_판정_색[s["판정"]], x, y, h))
        g.append('<text class="t1" x="%d" y="%d">%s</text>' % (x + 12, y + 17, esc(_자름("%s · %s" % (n, s["판정"]), W - 20, 12))))
        g.append('<text class="t2" x="%d" y="%d">%s</text>' % (x + 12, y + 35, esc(_자름(s["이름"] or "이름 없음", W - 20, 13))))
        if h != h작:
            분모 = s["분모"] or 1
            bx = x + 12
            g.append('<rect class="trk" x="%d" y="%d" width="%d" height="7"/>' % (bx, y + 45, W - 24))
            for cls, _ in _막대_차례:
                w = (W - 24) * s["수"][cls] / 분모 if s["분모"] else 0
                if w:
                    g.append('<rect class="%s" x="%.1f" y="%d" width="%.1f" height="7"/>' % (cls, bx, y + 45, w))
                    bx += w
            진행 = "완료 %d/%d" % (s["수"]["c-done"], s["분모"]) + "".join(" · %s %d" % (글, s["수"][cls]) for cls, 글 in _막대_차례[1:] if s["수"][cls])
            g.append('<text class="t3" x="%d" y="%d">%s</text>' % (x + 12, y + 67, esc(_자름(진행 if s["분모"] else "요소 표 없음", W - 20, 11.5))))
            g.append('<text class="t3" x="%d" y="%d">%s</text>' % (x + 12, y + 84, esc(_자름(s["까닭"], W - 20, 11.5))))
            for i, (k, 값) in enumerate((("행위자", s["행위자"]), ("외부", s["외부"]))):
                g.append('<text class="t4" x="%d" y="%d">%s</text>' % (x + 12, y + 102 + i * 16, esc(_자름("%s: %s" % (k, ", ".join(값) if 값 else "문서에 아직 적히지 않음"), W - 20, 11))))
        몸.append('<a href="%s" aria-label="%s">%s</a>' % (esc(_지도_주소_(name, n), quote=True), esc(전, quote=True), "".join(g)))
        if 꼬리표.get(n):
            몸.append(_꼬리표_그림(x + 12, y + h - 7, W - 20, [(글, _지도_주소_(name, m), 설명) for 글, m, 설명 in 꼬리표[n]]))
    return ('<div class="mapwrap"><svg role="group" aria-label="%s" width="%d" height="%d" viewBox="0 0 %d %d">%s</svg></div>'
            % ("시나리오 지도 — 왼쪽일수록 먼저" if 모양["층"] else "시나리오 지도 — 문서 번호 순", 폭, 키, 폭, 키, "".join(몸)))


def _잇는_길(자리, 높이, 폭, a, z):
    """두 상자를 잇는 곡선 `(d, 시작 x, 시작 y, 끝 x, 끝 y, 끝 방향)` — 앞이 왼쪽이면 오른쪽 가운데→왼쪽 가운데, 오른쪽이면 그 거꾸로,
    같은 열이면 오른쪽으로 둥글게 나갔다 들어온다. 방향은 끝 화살촉이 향하는 쪽(1 오른쪽, -1 왼쪽)."""
    (ax, ay), (zx, zy) = 자리[a], 자리[z]
    y1, y2 = ay + min(높이(a) / 2, 40), zy + min(높이(z) / 2, 40)
    if ax + 폭 <= zx:
        x1, x2, d = ax + 폭, zx - 1, 1
    elif zx + 폭 <= ax:
        x1, x2, d = ax, zx + 폭 + 1, -1
    else:
        x1, x2 = ax + 폭, zx + 폭 + 1
        return ("M%.1f %.1f C%.1f %.1f %.1f %.1f %.1f %.1f" % (x1, y1, x1 + 40, y1, x2 + 40, y2, x2 + 7, y2)), x1, y1, x2, y2, -1
    dx = max(18.0, abs(x2 - x1) / 2) * d
    return ("M%.1f %.1f C%.1f %.1f %.1f %.1f %.1f %.1f" % (x1, y1, x1 + dx, y1, x2 - dx, y2, x2 - 7 * d, y2)), x1, y1, x2, y2, d


기다림_그림_상한 = 8          # 요소가 기다리는 시나리오 쌍이 이보다 많으면 그림에서 빼고 글 목록으로만 — 선이 엉켜 진해지면 다른 뜻으로 읽힌다


def 기다림_글(x):
    """「요소가 기다림」 선 하나의 글 — 서로 기다리면 두 방향의 수."""
    if x["서로"]:
        return "%s·%s 서로 기다림 %d·%d" % (x["뒤"], x["앞"], x["수"][0], x["수"][1])
    return "%s 의 요소 %d개가 %s 의 요소를 기다림" % (x["뒤"], x["요소"], x["앞"])


def _시나리오_선_그림(자리, 높이, 폭, 선들):
    """시나리오 사이 선 — 뜻 하나에 모양 하나. ① 선행 시나리오: 실선과 화살촉. ② 요소가 기다림: 가는 선과 양 끝 점, 화살촉 없음.
    같은 두 상자 사이는 선 하나이고, 수는 선에 걸린 설명(`<title>`)과 그림 아래 목록이 말한다."""
    out = []
    for x in 선들:
        a, z = x["앞"], x["뒤"]
        if a not in 자리 or z not in 자리:
            continue
        d, x1, y1, x2, y2, 쪽 = _잇는_길(자리, 높이, 폭, a, z)
        if x["종류"] == "선행":
            글 = "%s 이 먼저 끝나야 %s" % (a, z) + (" — 요소 %d개도 기다림" % x["요소"] if x["요소"] else "")
            out.append('<g><title>%s</title><path class="e1" d="%s"/><polygon class="ah" points="%.1f,%.1f %.1f,%.1f %.1f,%.1f"/></g>'
                       % (html.escape(글), d, x2, y2, x2 - 8 * 쪽, y2 - 4, x2 - 8 * 쪽, y2 + 4))
        else:
            out.append('<g><title>%s</title><path class="e2" d="%s"/><circle class="dot2" cx="%.1f" cy="%.1f" r="3"/><circle class="dot2" cx="%.1f" cy="%.1f" r="3"/></g>'
                       % (html.escape(기다림_글(x)), d, x1, y1, x2, y2))
    return "".join(out)


def _기다림_목록(name, 모양):
    """요소가 다른 시나리오 요소를 기다리는 쌍의 글 목록 — 많은 차례. 쌍이 `기다림_그림_상한` 보다 많아 그림에서 뺐으면 펼쳐 둔다."""
    xs = sorted((x for x in 모양["선"] if x["종류"] == "기다림"), key=lambda x: (-x["요소"], x["뒤"], x["앞"]))
    if not xs:
        return ""
    뺌 = len(xs) > 기다림_그림_상한
    esc = html.escape
    return ('<details class="stay fold"%s><summary>요소가 다른 시나리오 요소를 기다리는 쌍 %d개%s</summary><ul class="rows2">%s</ul></details>'
            % (" open" if 뺌 else "", len(xs), " — 많아서 그림에서는 뺐습니다" if 뺌 else "",
               "".join('<li class="r2"><div class="t">%s</div><div class="w"><a href="%s">%s</a> · <a href="%s">%s</a></div></li>'
                       % (esc(기다림_글(x)), esc(_지도_주소_(name, x["뒤"]), quote=True), esc(x["뒤"]), esc(_지도_주소_(name, x["앞"]), quote=True), esc(x["앞"]))
                       for x in xs)))


def _시나리오_선_범례():
    선 = lambda cls, 덧="": '<svg width="40" height="10" aria-hidden="true"><line x1="4" y1="5" x2="36" y2="5" class="%s"/>%s</svg>' % (cls, 덧)  # noqa: E731
    return ('<span>%s 선행 시나리오(머리 표) — 앞이 먼저 끝나야 함</span><span>%s 요소가 다른 시나리오 요소를 기다림(요소 표) — 순서는 정하지 않음</span>'
            % (선("e1", '<polygon class="ah" points="38,5 31,2 31,8"/>'), 선("e2", '<circle class="dot2" cx="4" cy="5" r="3"/><circle class="dot2" cx="36" cy="5" r="3"/>')))


def _요소_모양(kind, x, y, w, h, 켬):
    """요소 종류마다 다른 상자 모양 — 카드는 네모, 사람은 둥근 점선, 외부 대기는 모서리를 깎은 팔각, 다른 곳의 카드는 겹선, 종류 없음은 점 테두리."""
    on = " on" if 켬 else ""
    if kind == "사람":
        return '<rect class="bx k-사람%s" x="%d" y="%d" width="%d" height="%d" rx="16"/>' % (on, x, y, w, h)
    if kind == "외부 대기":
        c = min(12, h // 3, w // 4)
        return '<polygon class="bx%s" points="%d,%d %d,%d %d,%d %d,%d %d,%d %d,%d %d,%d %d,%d"/>' % (
            on, x + c, y, x + w - c, y, x + w, y + c, x + w, y + h - c, x + w - c, y + h, x + c, y + h, x, y + h - c, x, y + c)
    if kind == "다른 곳의 카드":
        return ('<rect class="bx%s" x="%d" y="%d" width="%d" height="%d" rx="2"/><rect class="bx" x="%d" y="%d" width="%d" height="%d" rx="1" fill="none"/>'
                % (on, x, y, w, h, x + 4, y + 4, w - 8, h - 8))
    if kind == "카드 아님":
        return '<rect class="bx k-없음%s" x="%d" y="%d" width="%d" height="%d" rx="2"/>' % (on, x, y, w, h)
    return '<rect class="bx%s" x="%d" y="%d" width="%d" height="%d" rx="2"/>' % (on, x, y, w, h)


def _종류_범례():
    def 한(kind, 글):
        return '<span><svg width="30" height="18" aria-hidden="true">%s</svg>%s</span>' % (_요소_모양(kind, 1, 1, 28, 16, False), 글)
    return 한("카드", "카드") + 한("사람", "사람이 할 일") + 한("외부 대기", "외부 대기") + 한("다른 곳의 카드", "다른 곳의 카드") + 한("카드 아님", "종류가 적히지 않음")


def _요소_그림(item, s, 전체):
    """시나리오 하나의 요소 지도 SVG — 요소마다 상태·종류·무엇·카드 수, 다른 시나리오 요소에 기대면 그 시나리오로 가는 고리. 요소를 누르면 그 카드 화면."""
    esc = html.escape
    name = item["name"]
    by = {x["번호"]: x for x in 전체["시나리오"]}
    els = [e for e in s["요소"] if not e["없어짐"]]
    접기 = len(els) > 24
    요소 = {e["번호"]: e for e in els}
    ids = list(요소)
    선 = [x for x in s["요소 선"] if x[0] in 요소 and x[1] in 요소]
    층 = _층(ids, [(a, z) for a, z, _, _ in 선])
    덧 = 0
    for _ in range(2):                                  # 다른 상자를 가로지르는 선은 꼬리표로 — 꼬리표 줄이 생기면 상자를 키워 다시 놓는다
        W, H, h작 = 216, 96 + 덧, 40 + 덧
        높이 = lambda n, H=H, h작=h작: h작 if 접기 and 요소[n]["상태"] in ("완료", "끝") else H  # noqa: E731
        자리, (폭, 키), 머리들 = _배치(ids, 층, 높이, W, 사이x=48)
        그릴, 못 = _선_가르기(선, 자리, 높이, W)
        if not 못 or 덧:
            break
        덧 = 14
    꼬리표 = {}
    for a, z, 겹, 추정 in 못:
        뜻 = "%s 이 먼저 끝나야 %s%s" % (a, z, " (겹침)" if 겹 else " (추정 — 카드 머리말에만 있음)" if 추정 else "")
        꼬리표.setdefault(z, []).append(("← " + a, a, 뜻))
        꼬리표.setdefault(a, []).append(("→ " + z, z, 뜻))
    몸 = ['<text class="lane" x="%d" y="%d">%s</text>' % (14 + i * (W + 48), 16, 글) for i, 글 in enumerate(머리들) if 글] if len(set(머리들) - {""}) > 1 else []
    몸.append(_선_그림(자리, 높이, W, 그릴))

    def 요소_고리(n):
        카드 = sorted(요소[n]["카드"], key=lambda c: c["상태"] == "완료")
        return (_주소(name) + urllib.parse.quote(카드[0]["file"])) if 카드 else (_주소(name) + "plan/" + urllib.parse.quote(s["file"]))
    for n in ids:
        e, (x, y), h = 요소[n], 자리[n], 높이(n)
        카드 = sorted(e["카드"], key=lambda c: c["상태"] == "완료")
        고리 = (_주소(name) + urllib.parse.quote(카드[0]["file"])) if 카드 else (_주소(name) + "plan/" + urllib.parse.quote(s["file"]))
        종류글 = e["종류"] + (" — " + e["종류 설명"] if e.get("종류 설명") else "")
        전 = "%s %s — %s · %s · %s" % (n, e["무엇"], e["상태"], 종류글, "카드 %d장" % len(카드) if 카드 else "카드 없음")
        g = ['<title>%s</title>' % esc(전), _요소_모양(e["종류"], x, y, W, h, False)]
        g.append('<rect class="%s" x="%d" y="%d" width="5" height="%d"/>' % (_요소_갈래[e["상태"]], x + 1, y + 1, h - 2))
        g.append('<text class="t1" x="%d" y="%d">%s</text>' % (x + 13, y + 17, esc(_자름("%s · %s" % (n, e["상태"]), W - 22, 12))))
        if h == h작:
            g.append('<text class="t3" x="%d" y="%d">%s</text>' % (x + 13, y + 33, esc(_자름(e["무엇"], W - 22, 11.5))))
        else:
            for i, 줄 in enumerate(_두줄(e["무엇"] or "설명 없음", W - 22, 12)):
                g.append('<text class="t3" x="%d" y="%d">%s</text>' % (x + 13, y + 34 + i * 15, esc(줄)))
            g.append('<text class="t4" x="%d" y="%d">%s</text>' % (x + 13, y + 68, esc(_자름("%s · %s" % (종류글, "카드 %d장" % len(카드) if 카드 else "카드 없음"), W - 22, 11))))
        몸.append('<a href="%s" aria-label="%s">%s</a>' % (esc(고리, quote=True), esc(전, quote=True), "".join(g)))
        if h != h작 and e["다른 시나리오 선행"]:
            ref = e["다른 시나리오 선행"][0]
            sc, _, en = ref.partition("/")
            남 = next((x["상태"] for x in (by.get(sc) or {}).get("요소", []) if x["번호"] == en), "문서에 없음")
            글 = "← %s %s" % (ref, 남) + (" 외 %d" % (len(e["다른 시나리오 선행"]) - 1) if len(e["다른 시나리오 선행"]) > 1 else "")
            몸.append('<a href="%s"><title>%s</title><text class="t5" x="%d" y="%d">%s</text></a>'
                     % (esc(_지도_주소_(name, sc) if sc in by else _지도_주소_(name), quote=True),
                        esc("다른 시나리오에 기댐: " + ", ".join(e["다른 시나리오 선행"])), x + 13, y + 86, esc(_자름(글, W - 22, 11))))
        if 꼬리표.get(n):
            몸.append(_꼬리표_그림(x + 13, y + h - 6, W - 22, [(글, 요소_고리(m), 설명) for 글, m, 설명 in 꼬리표[n]]))
    return ('<div class="mapwrap"><svg role="group" aria-label="%s 요소 지도 — 왼쪽일수록 먼저" width="%d" height="%d" viewBox="0 0 %d %d">%s</svg></div>'
            % (esc(s["번호"], quote=True), 폭, 키, 폭, 키, "".join(몸)))


def render_map(item, items, 모양, 자료, 고른, cards, 낡음글="", 오류=""):
    """「프로젝트 지도」 — 질문은 「이 프로젝트는 무엇으로 이루어져 있고 어디까지 왔는가」. 맨 위 답 한 문장(`지도_한문장`),
    프로젝트 고르개, 시나리오 지도(선행 순 왼쪽에서 오른쪽, 선 범례), 고른 시나리오의 요소 지도(드릴다운), 외부 서비스 대장, 문서에 아직 없는 칸, 시나리오 밖 카드 순.
    `모양` 이 None 이면 문서를 아직 못 읽은 것(처음 계산 중·실패) — `오류` 를 보인다."""
    esc = html.escape
    name = item["name"] if item else ""
    고르개 = '<div class="chips2" role="group" aria-label="프로젝트 고르기"><span class="lb">프로젝트</span>%s</div>' % "".join(
        '<a class="chip2" href="%s"%s>%s</a>' % (esc(_지도_주소_(i["name"]), quote=True), ' aria-current="page"' if i["name"] == name else "", esc(i["name"]))
        for i in items)
    질문 = "이 화면의 질문 — 이 프로젝트는 무엇으로 이루어져 있고 어디까지 왔는가"
    if item is None:
        return _셋_틀("map", 질문, "보는 프로젝트가 없습니다", "", '<p class="none">%s 의 "projects"·"보기" 에 올리면 보인다</p>' % esc(LIST_FILE))
    밖 = [c for c in cards if c["시나리오"] not in {s["번호"] for s in (모양 or {}).get("시나리오", [])}]
    if 모양 is None:
        return _셋_틀("map", 질문, 오류 or 처음_계산중, "", 고르개, refresh=0)
    답 = 지도_한문장(모양, len(cards))
    sub = "문서 기준: %s" % esc(자료["출처"])                   # 맨 위 작은 줄(`<p>` 안)은 글만 — 고르개·계산 중 줄은 본문 머리에 둔다
    scs = 모양["시나리오"]
    by = {s["번호"]: s for s in scs}
    body = 고르개 + ('<p class="sg-hint">%s</p>' % esc(낡음글) if 낡음글 else "")
    if scs:
        막대범례 = "".join('<span><i class="sw %s"></i>%s</span>' % (cls, 글) for cls, 글 in _막대_차례)
        급한 = sorted((x for x in scs if x["판정"] not in ("완료", "완료 선언 대기")), key=lambda x: list(_지도_판정_클래스).index(x["판정"]))
        바로 = ('<div class="legend2"><span>바로 가기</span>%s</div>' % "".join(        # 그림이 가로로 넘쳐도 남은 시나리오를 글로 고른다 — 막힌 것이 먼저
            '<a class="chip2" href="%s">%s · %s</a>' % (esc(_지도_주소_(name, x["번호"]), quote=True), esc(x["번호"]), esc(x["판정"])) for x in 급한)) if 급한 else ""
        안내 = ("왼쪽일수록 먼저 끝나야 하는 것(머리 표 「선행 시나리오」) · " if 모양["층"] else "") + "상자를 누르면 그 안의 요소가 아래에 펼쳐집니다"
        body += ('<section class="panel" aria-labelledby="h-sc"><div class="ph"><h2 id="h-sc">시나리오 %d개</h2>'
                 '<span class="hint">%s</span></div>%s%s%s'
                 '<div class="legend2">%s%s</div>%s</section>' % (len(scs), esc(안내), '<p class="note2">%s</p>' % esc(모양["순서 알림"]) if 모양["순서 알림"] else "",
                                                                 _시나리오_그림(name, 모양, 고른), 바로, 막대범례, _시나리오_선_범례(), _기다림_목록(name, 모양)))
        s = by.get(고른)
        if 고른 and s is None:
            body += '<p class="why">%s — 이 프로젝트에 그런 시나리오가 없습니다</p>' % esc(고른)
        if s:
            남은 = [e for e in s["요소"] if not e["없어짐"] and e["상태"] not in ("완료", "끝")]
            기대 = sorted({r.partition("/")[0] for e in s["요소"] for r in e["다른 시나리오 선행"]})
            남은글 = (" · ".join("%s %s(%s)" % (e["번호"], _자름(e["무엇"], 260, 13), e["상태"]) for e in 남은[:6])
                    + (" 외 %d" % (len(남은) - 6) if len(남은) > 6 else "")) if 남은 else "없음 — 요소가 모두 끝났습니다"
            줄 = ['<p class="note2%s"><b>남은 것</b> %s</p>' % (" warn" if s["판정"] == "막힘" else "", esc(남은글))]
            if 기대:
                줄.append('<p class="note2">기대는 다른 시나리오: %s</p>' % " · ".join(
                    '<a href="%s">%s</a>' % (esc(_지도_주소_(name, x), quote=True), esc(x)) for x in 기대))
            없어짐 = [e["번호"] for e in s["요소"] if e["없어짐"]]
            if 없어짐:
                줄.append('<p class="note2">없어진 요소 %d개(%s)는 그리지 않았습니다</p>' % (len(없어짐), esc(", ".join(없어짐))))
            요소부분 = _요소_그림(item, s, 모양) if [e for e in s["요소"] if not e["없어짐"]] else '<p class="none">요소 표가 비었거나 읽지 못했습니다</p>'
            body += ('<section class="panel" id="drill" aria-labelledby="h-drill"><div class="ph"><h2 id="h-drill"><a href="%s">%s</a> › %s %s</h2>'
                     '<span class="hint">요소 %d개 · 끝 %d · 남은 것 %d · <a href="%s">문서 원문</a></span></div>%s%s'
                     '<div class="legend2">%s</div><div class="legend2">%s</div></section>'
                     % (esc(_지도_주소_(name), quote=True), esc(name), esc(s["번호"]), esc(s["이름"]), s["분모"], s["수"]["c-done"], len(남은),
                        esc(_주소(name) + "plan/" + urllib.parse.quote(s["file"]), quote=True), "".join(줄), 요소부분, _종류_범례(), _선_범례()))
        빈 = [(k, sum(1 for x in scs if not x[k])) for k in ("행위자", "외부", "선행 시나리오")]
        if any(n for _, n in 빈):
            body += ('<p class="meta">문서에 아직 적히지 않은 칸 — %s. 비어 있는 칸은 「문서에 아직 적히지 않음」으로 두고 지어내지 않습니다.</p>'
                     % esc(" · ".join("%s 없는 시나리오 %d/%d" % (k, n, len(scs)) for k, n in 빈)))
    else:
        body += '<p class="none">docs/plan/ 에 SC-*.md 시나리오 문서가 없습니다.</p>'
    대장 = 자료.get("대장")
    if 대장:
        body += ('<section class="panel" aria-labelledby="h-ext"><div class="ph"><h2 id="h-ext">외부 서비스 %d곳</h2><span class="hint">docs/plan/외부.md — 이름·방식·상태·기다리는 것만 보입니다</span></div>'
                 '<ul class="rows2">%s</ul></section>' % (len(대장), "".join(
                     '<li class="r2"><div class="t"><b>%s</b><small>%s</small></div><div class="w"><span class="st %s">%s</span>%s</div></li>'
                     % (esc(x.get("이름", "")), esc(x.get("방식", "") or "방식 모름"),
                        "st-stop" if "기다림" in x.get("상태", "") else "st-ok" if "구현됨" in x.get("상태", "") else "st-rest",
                        esc(x.get("상태", "") or "상태 모름"),
                        ("<br>기다리는 것: %s" % esc(x["기다리는 것"])) if x.get("기다리는 것") not in (None, "", "—", "-") else "") for x in 대장)))
    else:
        이름들 = sorted({n for x in scs for n in x["외부"]})
        body += ('<section class="panel" aria-labelledby="h-ext"><div class="ph"><h2 id="h-ext">외부 서비스</h2></div><p class="none">%s</p></section>'
                 % esc("외부 서비스 대장(docs/plan/외부.md)이 %s" % ("비었습니다" if 대장 == [] else "아직 없습니다")
                       + (" — 시나리오에 적힌 이름: " + ", ".join(이름들) if 이름들 else "")))
    if 밖:
        열림 = [c for c in 밖 if c["상태"] != "완료"]
        body += ('<p class="meta">시나리오 밖 카드 %d장(열린 것 %d장)은 지도에 없습니다 — <a href="%s">%s 칸반</a></p>'
                 % (len(밖), len(열림), esc(_주소(name), quote=True), esc(name)))
    return _셋_틀("map", 질문, 답, sub, body, 오류)


# ── 작업 — 모든 프로젝트를 가로질러 지금 도는 것·기다리는 것·끝난 것 ──
열세_단계 = ("01", "02", "03", "03a", "04", "05", "05u", "06", "07", "08", "09", "10", "11")   # 러너 한 바퀴의 단계 — 묶인 세션과 07a 는 가까운 자리로 본다
_단계_자리 = {"01+03": "03", "02+06": "06", "07a": "07"}
기다림_갈래 = ("앞 카드를 기다림", "겹쳐서 차례를 기다림", "앞 카드 없음 — 지금 배차는 집지 않습니다", "시나리오가 구현 중이 되기를 기다림", "배차가 집기를 기다림")


_기다림_말 = {"앞 카드를 기다림": "앞 카드를 기다립니다", "겹쳐서 차례를 기다림": "겹쳐서 차례를 기다립니다",
           "앞 카드 없음 — 지금 배차는 집지 않습니다": "선행이 가리키는 카드가 없어 지금 배차가 집지 않습니다",
           "시나리오가 구현 중이 되기를 기다림": "초안 시나리오의 승인을 기다립니다"}


def 단계_자리(단계):
    """`단계:` 줄 → `(열세 단계 가운데 몇째(1부터) 또는 None, 이름)`."""
    head = 단계.split()[0] if 단계.strip() else ""
    head = _단계_자리.get(head, head)
    if head not in 열세_단계:
        return None, 단계.strip() or "단계 기록 없음"
    return 열세_단계.index(head) + 1, STAGE_NAME.get(head, head)


def _선행_카드(tok, c, cards):
    """카드 머리말 `선행:` 한 항목이 가리키는 카드 — 배차(`bin/dispatch.py` `_prereq_cards`)와 같은 읽기: 시나리오에 묶인 카드는 `카드:이름`·`SC-04/E-5`·`E-3`, 밖의 카드는 카드 이름.
    「이어지는 이슈」 표 거르기는 하지 않는다(화면 설명용)."""
    if c["시나리오"] in ("", "—", "-"):
        return [x for x in cards if x["file"][:-3] == tok], None, tok
    if tok.startswith("카드:"):
        n = tok[3:].strip()
        return [x for x in cards if n and x["file"][:-3] == n], None, tok
    sc, _, el = tok.partition("/")
    if not (sc and el and "/" not in el):
        sc, el = c["시나리오"], tok
    return [x for x in cards if x["시나리오"] == sc and el in x["요소"]], sc, el


def 끝난_요소(지도들):
    """{시나리오 번호: 카드 아닌 요소 가운데 종류 칸에 「끝 YYYY-MM-DD」가 적힌 번호 집합} — 배차 `dispatch.done_elements` 와 같은 규칙."""
    return {sc: {e["번호"] for e in (m or {}).get("요소", []) if e.get("끝") and e.get("종류") != "카드"}
            for sc, m in (지도들 or {}).items()}


def 선행_판정(c, cards, 끝난=None):
    """카드 머리말 `선행:` 을 배차(`bin/dispatch.py` 의 `_ready`·`missing_prereqs`, 「이어지는 이슈」 표 거르기 없이)와 같이 판정한다 —
    `(없음, 안끝)`. 없음 = 가리키는 카드가 하나도 없고 사람이 「끝」으로 끝냈다고 적지도 않은 항목(원문), 안끝 = `[(항목, 완료 아닌 카드들)]`.
    둘 다 비면 배차가 선행으로는 막지 않는다. `끝난` = `끝난_요소` — 배차의 `Lists.done` 과 같다.
    배차의 판정이 바뀌면 이 함수 하나를 고친다 — 대조 시험(`test_board_screens3` W04)이 둘을 견준다."""
    없음, 안끝 = [], []
    for tok in c["선행"]:
        걸린, sc, el = _선행_카드(tok, c, cards)
        if not 걸린 and sc is not None and el in (끝난 or {}).get(sc, ()):
            continue                                  # 카드 없는 요소를 사람이 끝냈다 — 배차도 끝난 것으로 본다
        if not 걸린:
            없음.append(tok)
        elif any(x["상태"] != "완료" for x in 걸린):
            안끝.append((tok, [x for x in 걸린 if x["상태"] != "완료"]))
    return 없음, 안끝


DISPATCH_MIRROR_DIR = os.path.expanduser("~/.stop-loop/dispatch-mirror")   # 배차 `runner.MIRROR_DIR` 와 같은 자리 — 보드는 읽기만 한다


def 배차_승인_기억(project):
    """이 기기 배차가 원격의 「확정」 시나리오를 승인 처리했다는 기억(`dispatch.approved` 와 같은 파일 `<거울 해시>/승인.json`)의 시나리오 번호 집합.
    없거나 못 읽으면 빈 집합."""
    p = os.path.abspath(project)
    try:
        with open(os.path.join(DISPATCH_MIRROR_DIR, hashlib.sha1(p.encode("utf-8")).hexdigest()[:8], "승인.json"), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return set()
    return {k for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else set()


def 기다림_까닭(c, cards, 지도들, 승인, 승인확인=frozenset()):
    """대기 카드 하나가 왜 기다리는지 — `(갈래, 한 줄)`. 갈래는 `기다림_갈래` 가운데 하나다. 선행은 `선행_판정`(배차와 같은 판정)으로 가른다.
    `지도들` = {시나리오 번호: planmap 시나리오(요소 종류·끝·겹침을 안다)} — 없으면 종류를 모르는 채로 읽는다.
    `승인` = {시나리오 번호: 원격 문서 상태}. 「초안」이면 승인 전이라 배차가 집지 않는다. 「확정」은 배차가 승인을 처리했는지를 배차 기기가 안다 —
    이 기기의 승인 기억이나 작업 사본의 「구현 중」(`승인확인`)이 없으면 그렇다고 한 줄 붙인다."""
    없음, 안끝 = 선행_판정(c, cards, 끝난_요소(지도들))
    if 없음:
        조각 = []
        for tok in 없음:
            sc, _, el = tok.partition("/") if "/" in tok else (c["시나리오"], "", tok)
            e = next((x for x in (지도들.get(sc) or {}).get("요소", []) if x["번호"] == el), None)
            덧 = (" — %s, 끝냈으면 요소 표 종류 칸 끝에 「끝 YYYY-MM-DD」를 적으면 배차가 집습니다" % e["종류"]) if e and e["종류"] != "카드" else ""
            조각.append(tok + 덧)
        return "앞 카드 없음 — 지금 배차는 집지 않습니다", "선행이 가리키는 카드가 없음: " + ", ".join(조각)
    if 안끝:
        요소 = next((e for e in (지도들.get(c["시나리오"]) or {}).get("요소", []) if e["번호"] in c["요소"]), None)
        겹침만 = bool(요소) and all(tok in 요소.get("겹침", []) for tok, _ in 안끝)
        앞 = [x for _, xs in 안끝 for x in xs]
        글 = ", ".join("%s(%s)" % (_자름(x["title"], 260, 12), x["상태"]) for x in 앞[:2]) + (" 외 %d" % (len(앞) - 2) if len(앞) > 2 else "")
        return ("겹쳐서 차례를 기다림", "같은 파일을 고치는 앞 카드: " + 글) if 겹침만 else ("앞 카드를 기다림", "앞: " + 글)
    st = 승인.get(c["시나리오"])
    if st == "초안":
        return "시나리오가 구현 중이 되기를 기다림", "%s 의 문서 상태가 「초안」 — 승인 전입니다" % c["시나리오"]
    if st == "확정" and c["시나리오"] not in 승인확인:
        return "배차가 집기를 기다림", "%s 는 확정 — 승인 처리 여부는 배차 기기가 압니다" % c["시나리오"]
    return "배차가 집기를 기다림", ""


def 작업_자료(items, rows, now=None, 지도들=None):
    """작업 화면 자료 — 프로젝트마다 `project_row` 의 합친 카드에서. 요청마다 새로 계산한다(git 없음).
    `{"도는": [...], "기다림": {갈래: [...]}, "끝": [...], "멈춤": n, "기기들": [...]}`.
    `지도들` = {프로젝트 이름: {시나리오 번호: planmap 시나리오}} — 뒤 계산에 있는 것만(없으면 비어 있다)."""
    now = now or dt.datetime.now()
    지도들 = 지도들 or {}
    월 = (now.date() - dt.timedelta(days=now.date().weekday())).isoformat()
    out = {"도는": [], "기다림": {k: [] for k in 기다림_갈래}, "끝": [], "멈춤": 0, "기기들": set()}
    for item, r in zip(items, rows):
        cards = r.get("카드") or []
        승인 = {s["번호"]: s["상태"] for s in r.get("시나리오들") or []}
        승인확인 = 배차_승인_기억(item["path"]) | {s["번호"] for s in read_scenarios(os.path.join(item["path"], "docs", "plan")) if s["상태"] == "구현 중"}
        for c in cards:
            기기 = _기기_이름(c.get("도는 기계")) or "기기 모름"
            if c["상태"] == "진행":
                out["기기들"].add(기기)
                e = size_estimate(cards, c)
                out["도는"].append({"프로젝트": item["name"], "카드": c, "기기": 기기, "자리": 단계_자리(c["단계"]),
                                   "실제": actual_minutes(c, now), "예상": e["분"], "예상까닭": e["까닭"], "표본": e["표본"]})
            elif c["상태"] == "대기":
                갈래, 글 = 기다림_까닭(c, cards, 지도들.get(item["name"]) or {}, 승인, 승인확인)
                out["기다림"][갈래].append({"프로젝트": item["name"], "카드": c, "글": 글, "기기": _기기_이름(c.get("기기")) or _기기_이름(item.get("기기"))})
            elif c["상태"] == "완료" and (c.get("갱신") or "") >= 월:
                e = size_estimate(cards, c)
                out["끝"].append({"프로젝트": item["name"], "카드": c, "실제": _숫자(c["누적"]), "예상": e["분"], "기기": 기기})
        out["멈춤"] += sum(1 for _, _, 갈래 in _칸_고름([r])["멈춤"] if 갈래 != "예상 넘김")      # 러너가 멈춘 것과 경보 — 예상만 넘긴 도는 카드는 위 「지금 도는 것」이 말한다
    out["도는"].sort(key=lambda x: (-(x["실제"] - x["예상"]) if x["예상"] else 0, x["프로젝트"], x["카드"]["file"]))
    out["끝"].sort(key=lambda x: (x["카드"].get("갱신") or "", x["카드"]["file"]), reverse=True)
    out["기기들"] = sorted(out["기기들"])
    return out


def 작업_한문장(자료):
    """작업 화면 맨 위 답 한 문장 — 도는 수, 대기 수와 그 가운데 가장 큰 까닭(배차가 집기를 기다리는 것 말고)."""
    n = len(자료["도는"])
    대기 = sum(len(v) for v in 자료["기다림"].values())
    앞 = "지금 %d장이 돌고 있고" % n if n else "지금 도는 카드는 없고"
    if not 대기:
        말 = 앞 + ", 대기 카드는 없습니다"
    else:
        큰 = max((k for k in 기다림_갈래[:-1] if 자료["기다림"][k]), key=lambda k: len(자료["기다림"][k]), default=None)
        if 큰 is None:
            말 = 앞 + ", 대기 %d장은 모두 배차가 집기를 기다립니다" % 대기
        else:
            말 = 앞 + ", 대기 %d장 가운데 %d장은 %s" % (대기, len(자료["기다림"][큰]), _기다림_말[큰])
    if 자료["멈춤"]:
        말 += " — 멈춘 카드 %d장은 %s에 있습니다" % (자료["멈춤"], 화면이름["todo"])
    return 말


def _작업_주소(p="", m=""):
    q = [("p", p)] if p else []
    q += [("m", m)] if m else []
    return "/work" + ("?" + urllib.parse.urlencode(q) if q else "")


def render_work(items, 자료, p="", m="", now=None, 낡음글=""):
    """「작업」 — 질문은 「지금 무엇이 돌고 있고, 무엇이 끝났고, 무엇이 기다리는가」. 맨 위 답 한 문장(`작업_한문장`, 거른 뒤의 수),
    프로젝트·기기 거르개, 지금 도는 것(단계 진행 막대·걸린 시간과 예상 대비), 기다리는 것(까닭별로 묶음), 이번 주 끝난 것, 멈춘 것은 수와 고리만, 프로젝트별 칸반 고리."""
    esc = html.escape
    now = now or dt.datetime.now()
    거름 = lambda xs: [x for x in xs if (not p or x["프로젝트"] == p) and (not m or x.get("기기") == m)]  # noqa: E731
    본 = {"도는": 거름(자료["도는"]), "기다림": {k: 거름(v) for k, v in 자료["기다림"].items()}, "끝": 거름(자료["끝"]),
         "멈춤": 자료["멈춤"] if not p and not m else 0}
    칩 = lambda 글, 주소, 켬: '<a class="chip2" href="%s"%s>%s</a>' % (esc(주소, quote=True), ' aria-current="page"' if 켬 else "", esc(글))  # noqa: E731
    거르개 = ('<div class="chips2" role="group" aria-label="프로젝트로 거르기"><span class="lb">프로젝트</span>%s%s</div>'
           % (칩("모두", _작업_주소("", m), not p), "".join(칩(i["name"], _작업_주소(i["name"], m), p == i["name"]) for i in items)))
    기기들 = sorted(set(자료["기기들"]) | {x["기기"] for v in 자료["기다림"].values() for x in v if x["기기"]})
    if 기기들:
        거르개 += ('<div class="chips2" role="group" aria-label="기기로 거르기"><span class="lb">기기</span>%s%s</div>'
                % (칩("모두", _작업_주소(p, ""), not m), "".join(칩(_기기_글(x), _작업_주소(p, x), m == x) for x in 기기들)))
    sub = "모든 프로젝트를 가로질러 — 프로젝트·기기로 거르기"
    머리 = 거르개 + ('<p class="sg-hint">%s</p>' % esc(낡음글) if 낡음글 else "")

    def 도는(x):
        c, (자리, 이름) = x["카드"], x["자리"]
        칸 = "".join('<i class="%s"></i>' % ("d" if 자리 and i < 자리 else "now" if 자리 == i else "") for i in range(1, 14))
        if x["예상"]:
            비 = x["실제"] / x["예상"]
            넘 = 비 >= 1
            시간 = ('<div class="tbar2" role="img" aria-label="예상 대비 %d%%"><i class="%s" style="width:%d%%"></i><u style="left:%d%%"></u></div>'
                  % (비 * 100, "over" if 넘 else "", min(100, 비 * 100), min(99, 100 / max(비, 1))))
            판단 = ("예상 %s을 %s 넘김 — 지켜볼 만함" % (_분글(x["예상"]), _분글(x["실제"] - x["예상"])) if 넘
                  else "예상 %s의 %d%% — 예상 안" % (_분글(x["예상"]), 비 * 100))
            판단 += " (같은 크기 완료 %d장의 중앙값)" % x["표본"]
        else:
            넘, 시간, 판단 = False, "", "예상 없음 — %s" % x["예상까닭"]
        return ('<div class="run2%s"><div><span class="pj2">%s</span><a class="t" href="%s">%s</a></div>'
                '<div class="meta2"><span>기기 <b>%s</b></span><span>단계 <b>%s</b></span><span>걸린 시간 <b>%s</b></span></div>'
                '<div class="steps2" role="img" aria-label="열세 단계 가운데 %s">%s</div>%s<span class="why2%s">%s</span></div>'
                % (" over" if 넘 else "", esc(x["프로젝트"]), esc(_주소(x["프로젝트"]) + urllib.parse.quote(c["file"]), quote=True), esc(c["title"]),
                   esc(_기기_글(x["기기"])), esc("%d/13 %s" % (자리, 이름) if 자리 else 이름), esc(_분글(x["실제"])),
                   "%d째" % 자리 if 자리 else "어디인지 모름", 칸, 시간, " over" if 넘 else "", esc(판단)))
    도는칸 = ('<section class="panel" aria-labelledby="h-run"><div class="ph"><h2 id="h-run">지금 도는 것 %d장</h2>'
            '<span class="hint">예상보다 오래 걸린 것이 위 · 막대 칸 하나가 단계 하나</span></div>%s</section>'
            % (len(본["도는"]), '<div class="runs2">%s</div>' % "".join(도는(x) for x in 본["도는"]) if 본["도는"] else '<p class="none">지금 도는 카드가 없습니다</p>'))

    def 줄(x, 덧=""):
        c = x["카드"]
        return ('<li class="r2"><div class="t"><span class="pj2">%s</span><a href="%s">%s</a>%s</div><div class="w">%s</div></li>'
                % (esc(x["프로젝트"]), esc(_주소(x["프로젝트"]) + urllib.parse.quote(c["file"]), quote=True), esc(c["title"]),
                   '<small>%s</small>' % esc(x["글"]) if x.get("글") else "", 덧))
    대기수 = sum(len(v) for v in 본["기다림"].values())
    묶음들 = []
    for k in 기다림_갈래:
        xs = 본["기다림"][k]
        if not xs:
            continue
        보임, 나머지 = xs[:5], xs[5:]
        덧 = (lambda x: esc(받는_배차_글(x["기기"]) or (x["기기"] and _기기_글(x["기기"])) or "")) if k == "배차가 집기를 기다림" else (lambda x: "")
        묶음들.append('<div class="ph"><h2>%s %d장</h2></div><ul class="rows2">%s</ul>%s'
                    % (esc(k), len(xs), "".join(줄(x, 덧(x)) for x in 보임),
                       '<details class="stay fold"><summary>나머지 %d장</summary><ul class="rows2">%s</ul></details>' % (len(나머지), "".join(줄(x, 덧(x)) for x in 나머지)) if 나머지 else ""))
    기다림칸 = ('<section class="panel" aria-labelledby="h-wait"><div class="ph"><h2 id="h-wait">기다리는 것 %d장</h2>'
              '<span class="hint">왜 기다리는지로 묶음 · 카드 머리말 선행과 시나리오 문서로 가른 것 — 같은 파일 겹침(시작점)은 배차만 압니다</span></div>%s</section>'
              % (대기수, "".join(묶음들) or '<p class="none">대기 카드가 없습니다</p>'))
    끝 = 본["끝"]

    def 끝줄(x):
        c = x["카드"]
        if x["실제"] is not None and x["예상"]:
            비교 = "%s · 크기 %s 예상 %s의 %.1f배" % (_분글(x["실제"]), c["크기"], _분글(x["예상"]), x["실제"] / x["예상"])
        elif x["실제"] is not None:
            비교 = "%s · 크기 %s 예상 없음" % (_분글(x["실제"]), c["크기"] or "모름")
        else:
            비교 = "걸린 시간 기록 없음"
        return 줄(dict(x, 글=c.get("갱신", "")), esc(비교))
    끝칸 = ('<section class="panel" aria-labelledby="h-done"><div class="ph"><h2 id="h-done">이번 주 끝난 것 %d장</h2>'
           '<span class="hint">월요일부터 · 걸린 시간은 멈춘 시간을 뺀 진행 시간</span></div>%s</section>'
           % (len(끝), ('<ul class="rows2">%s</ul>' % "".join(끝줄(x) for x in 끝[:5])
                        + ('<details class="stay fold"><summary>나머지 %d장</summary><ul class="rows2">%s</ul></details>' % (len(끝) - 5, "".join(끝줄(x) for x in 끝[5:])) if len(끝) > 5 else ""))
              if 끝 else '<p class="none">이번 주 끝난 카드가 없습니다</p>'))
    멈춤칸 = ('<p class="meta">멈춘 카드 %d장 — 조치는 <a href="/todo">%s</a>에서 합니다</p>' % (본["멈춤"], esc(화면이름["todo"]))) if 본["멈춤"] else ""
    칸반 = '<p class="meta">프로젝트별 칸반: %s</p>' % " · ".join('<a href="%s">%s</a>' % (esc(_주소(i["name"]), quote=True), esc(i["name"])) for i in items) if items else ""
    return _셋_틀("work", "이 화면의 질문 — 지금 무엇이 돌고 있고, 무엇이 끝났고, 무엇이 기다리는가", 작업_한문장(본), sub,
                 머리 + 도는칸 + 기다림칸 + 끝칸 + 멈춤칸 + 칸반, refresh=30)


# ── 워크플로우 개선 — 어디가 자주 막히고, 고친 것이 효과가 있었는가 ──
개선_주_수 = 4                 # 추세를 보는 주 수(이번 주 포함)
_멈춤_맥락 = 40                # 멈춤 커밋의 카드 diff 맥락 줄 수 — 머리말 `단계:` 줄이 바뀌지 않아도 맥락으로 보이게


def read_stop_events(project):
    """카드 파일 이력에서 러너가 `멈춘종류:` 를 새로 쓴 때마다 한 줄 — `[{때(초), 카드, 종류, 단계}]`. 단계는 그 커밋의 머리말 `단계:` 줄
    (바뀌었으면 새 값, 아니면 맥락의 값), 모르면 빈 글. 같은 카드·같은 때·같은 종류는 한 번만(`read_stop_kinds` 와 같은 셈). 못 읽으면 OSError."""
    r = _전체_log(project, "--no-renames", "-p", "-U%d" % _멈춤_맥락, "--format=\x1e%at", "--", "docs/backlog", 앞=("-c", "core.quotepath=false"))
    if r.returncode != 0:
        raise OSError("커밋 이력을 읽지 못했다")
    본, out = set(), []
    for rec in r.stdout.split("\x1e")[1:]:
        때, _, 몸 = rec.partition("\n")
        for 조각 in re.split(r"(?m)^diff --git ", 몸)[1:]:
            m = re.match(r"a/docs/backlog/(.+?)\.md b/", 조각)
            if not m:
                continue
            종류, 새단계, 옛단계 = "", "", ""
            for line in 조각.splitlines():
                if line.startswith("+멈춘종류:"):
                    종류 = re.sub(r"\s{2,}#.*$", "", line[len("+멈춘종류:"):]).strip()
                elif line.startswith("+단계:"):
                    새단계 = 새단계 or line[len("+단계:"):].strip()
                elif line.startswith(" 단계:"):
                    옛단계 = 옛단계 or line[len(" 단계:"):].strip()
            if 종류 and (m.group(1), 때.strip(), 종류) not in 본:
                본.add((m.group(1), 때.strip(), 종류))
                out.append({"때": int(때.strip() or 0), "카드": m.group(1), "종류": 종류, "단계": re.sub(r"\s{2,}#.*$", "", 새단계 or 옛단계)})
    return out


def 멈춤_길(project):
    """멈춤 사건의 `(판 함수, 계산)` — 판은 원격 끝·작업 사본 참조(`_판`)."""
    def 판():
        v = _판(project)
        return None if v is None else (v,)
    return 판, lambda: read_stop_events(project)


def 멈춤_사건(project, 기다림=None):
    """`read_stop_events` 를 뒤 계산에 올린 것 — `(사건들, 낡음)`. 처음이면 `계산중`. git 저장소가 아니면(판이 없으면) 읽을 이력이 없다 — git 을 띄우지 않고 빈 목록."""
    if _판(project) is None:
        return [], None
    return 뒤값(("멈춤사건", os.path.abspath(project)), *멈춤_길(project), 기다림)


def _주_시작들(today, n=개선_주_수):
    월 = today - dt.timedelta(days=today.weekday())
    return [월 - dt.timedelta(days=7 * i) for i in range(n - 1, -1, -1)]


개선_견줌_최소 = 5              # 견주는 두 주 가운데 하나라도 이보다 적으면 「견주기엔 적음」


def 개선_자료(사건들, today):
    """멈춤 사건 → 지난 `개선_주_수` 주(이번 주 포함, 월요일부터)의 `{"주": [월요일], "주상태": [끝남·진행 중·기록 전], "합": n,
    "종류": [{종류, 수, 주별, 추세, 사례}], "단계": [(단계 이름, 수)]}`.
    추세는 끝난 주 가운데 멈춘종류 기록이 있던 주(첫 기록이 든 주부터)의 마지막 주를 그 앞 주와 견준 것 — 「늘어남」·「줄어듦」·「그대로」.
    이번 주는 진행 중이라 막대만 그리고 견주지 않는다. 견줄 주가 둘이 안 되거나 두 주 가운데 하나라도 `개선_견줌_최소` 건 미만이면 「견주기엔 적음」."""
    주 = _주_시작들(today)
    초 = [dt.datetime.combine(월, dt.time()).timestamp() for 월 in 주]
    처음 = min((x["때"] for x in 사건들), default=None)
    주상태 = ["진행 중" if i == len(주) - 1 else "기록 전" if 처음 is None or 초[i] + 7 * 86400 <= 처음 else "끝남" for i in range(len(주))]
    안 = [x for x in 사건들 if x["때"] >= 초[0]]
    종류 = {}
    for x in 안:
        z = 종류.setdefault(x["종류"], {"종류": x["종류"], "수": 0, "주별": [0] * len(주), "사례": []})
        z["수"] += 1
        z["주별"][max(i for i, t in enumerate(초) if x["때"] >= t)] += 1
        if x["카드"] not in z["사례"] and len(z["사례"]) < 3:
            z["사례"].append(x["카드"])
    견줄 = [i for i, st in enumerate(주상태) if st == "끝남"]
    for z in 종류.values():
        if len(견줄) < 2:
            z["추세"] = "견주기엔 적음"
            continue
        앞, 뒤 = z["주별"][견줄[-2]], z["주별"][견줄[-1]]
        z["추세"] = ("견주기엔 적음" if min(앞, 뒤) < 개선_견줌_최소 else "늘어남" if 뒤 > 앞 else "줄어듦" if 뒤 < 앞 else "그대로")
    단계 = {}
    for x in 안:
        자리, 이름 = 단계_자리(x["단계"])
        k = ("%s %s" % (열세_단계[자리 - 1], 이름)) if 자리 else "단계 기록 없음"
        단계[k] = 단계.get(k, 0) + 1
    차례 = lambda k: (열세_단계.index(k.split()[0]) if k.split()[0] in 열세_단계 else 99)  # noqa: E731
    return {"주": 주, "주상태": 주상태, "합": len(안), "종류": sorted(종류.values(), key=lambda z: (-z["수"], z["종류"])),
            "단계": sorted(단계.items(), key=lambda kv: (차례(kv[0]), kv[0]))}


def _장수(글):
    """`signals_지표` 의 「N장 중 M장」 → `(N, M)`. 아니면 None."""
    m = re.fullmatch(r"(\d+)장 중 (\d+)장", 글 or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


개선_표본_최소 = 20             # 지표 타일이 좋아짐·나빠짐을 말하는 최소 표본(카드 수) — 양쪽 다
개선_차이_최소 = 5              # 비율 차이가 이보다 작으면(%p) 「비슷함」


def 지표_견줌(값, 앞값, 수, 앞수, 높을수록, 차이_최소=개선_차이_최소):
    """회고 지표 하나를 직전 기간과 견준 `(판단, 글)` — 판단은 좋아짐·나빠짐·비슷함·견주기엔 적음·견줄 값 없음. `수`·`앞수` 는 표본 카드 수."""
    a, z = _수치(앞값), _수치(값)
    if a is None or z is None:
        return "견줄 값 없음", "견줄 값 없음 — 직전 30일 %s" % 앞값
    if (수 or 0) < 개선_표본_최소 or (앞수 or 0) < 개선_표본_최소:
        return "견주기엔 적음", "견주기엔 적음 — 직전 30일 %s(%s장), 양쪽 %d장 이상일 때 견줍니다" % (앞값, 앞수 if 앞수 is not None else "—", 개선_표본_최소)
    if abs(z - a) < 차이_최소:
        return "비슷함", "비슷함 — 직전 30일 %s(%d장)" % (앞값, 앞수)
    좋음 = (z > a) == 높을수록
    return ("좋아짐" if 좋음 else "나빠짐"), "%s — 직전 30일 %s(%d장)" % ("좋아짐" if 좋음 else "나빠짐", 앞값, 앞수)


def 제안_수(제안들):
    """회고 제안 묶음을 한 상태로 센다 — 미검토(판정 없는 출처가 있음) > 채택(반영함·작게 반영·카드로 이음) > 넘김 > 지켜봄."""
    수 = {"미검토": 0, "채택": 0, "넘김": 0, "지켜봄": 0}
    for z in 제안들:
        판정들 = [s["판정"] or "" for s in z.get("출처상태") or []]
        if z.get("미검토수"):
            수["미검토"] += 1
        elif z.get("채택") or any(p.startswith(("반영함", "작게 반영")) for p in 판정들):
            수["채택"] += 1
        elif "넘김" in 판정들:
            수["넘김"] += 1
        else:
            수["지켜봄"] += 1
    return 수


def 개선_한문장(개선, 미검토=None):
    """워크플로우 개선 맨 위 답 한 문장 — 지난 몇 주 멈춤 합과 가장 많은 까닭, 미검토 회고 제안 수."""
    if 개선 is None:
        말 = "멈춘 기록을 아직 읽는 중입니다"
    elif not 개선["합"]:
        말 = "지난 %d주 동안 러너가 멈춘 기록이 없습니다" % 개선_주_수
    elif 개선["종류"][0]["종류"] == "기타":                 # 「기타」는 까닭이 아니다 — 갈래를 더 나눠야 한다는 신호로 말하고, 갈린 것 가운데 첫째를 덧붙인다
        갈린 = [z for z in 개선["종류"] if z["종류"] != "기타"]
        말 = ("지난 %d주 멈춤 %d건 가운데 %d건이 「기타」로 남아 까닭이 갈리지 않았습니다" % (개선_주_수, 개선["합"], 개선["종류"][0]["수"])
             + (" — 갈린 것 가운데 가장 많은 것은 %s(%d건)" % (갈린[0]["종류"], 갈린[0]["수"]) if 갈린 else ""))
    else:
        첫 = 개선["종류"][0]
        말 = ("지난 %d주 멈춤 %d건 가운데 %d건이 한 가지 까닭 — %s" % (개선_주_수, 개선["합"], 첫["수"], 첫["종류"]) if len(개선["종류"]) > 1
             else "지난 %d주 멈춤 %d건이 모두 한 가지 까닭 — %s" % (개선_주_수, 개선["합"], 첫["종류"]))
    if 미검토:
        말 += ". 아직 보지 않은 회고 제안이 %d묶음입니다" % 미검토
    return 말


def 변경_줄들(items, 회고변경, today):
    """워크플로우 변경 표(`workflows/metrics/워크플로우-변경.md`)가 있는 프로젝트의 줄 — 새것이 위. 줄마다 결과 한 줄:
    7일이 안 지났으면 「아직 견줄 만큼 쌓이지 않음」, 회고(30일)가 전·뒤 값을 낸 줄은 그 값과 판정, 보드가 재지 않는 지표면 그렇다고, 30일보다 오래면 회고 화면으로.
    변경 표가 있는 프로젝트가 하나도 없으면 None. 표는 작업 사본에서 읽는다(회고 화면과 같다 — git 없음)."""
    out, 있음 = [], False
    견줌 = {(x.get("프로젝트"), x["날짜"], x["변경"]): x for x in 회고변경 or []}
    for item in items:
        try:
            with open(os.path.join(item["path"], _변경표_경로), encoding="utf-8") as f:
                줄들, _ = _변경표_읽기(f.read())
        except (OSError, UnicodeDecodeError):
            continue
        있음 = True
        for x in 줄들:
            d = _날짜(x["날짜"])
            if not d:
                결과, 판정 = "날짜를 읽지 못함", ""
            else:
                일 = (today - dt.datetime.strptime(x["날짜"], "%Y-%m-%d").date()).days
                y = 견줌.get((item["name"], x["날짜"], x["변경"]))
                if 일 < 7:
                    결과, 판정 = "아직 견줄 만큼 쌓이지 않음 (%d일 지남)" % max(0, 일), ""
                elif y and y["판정"] != "—":
                    결과, 판정 = "%s 전 %s → 뒤 %s" % (y["아는지표"][0], y["전"], y["뒤"]), y["판정"]
                elif not x["아는지표"]:
                    결과, 판정 = "겨냥한 지표를 보드가 재지 않음", ""
                elif 일 > 29:
                    결과, 판정 = "30일보다 오래됨 — 회고 화면에서 기간을 골라 견줌", ""
                else:
                    결과, 판정 = "아직 견줄 만큼 쌓이지 않음", ""
            out.append(dict(x, 프로젝트=item["name"], 결과=결과, 판정=판정))
    return sorted(out, key=lambda x: x["날짜"], reverse=True) if 있음 else None


def render_workflow(items, 개선, 회고, 변경, 낡음글="", 오류=()):
    """「워크플로우 개선」 — 질문은 「워크플로우의 어디가 자주 막히고, 고친 것이 효과가 있었는가」. 맨 위 답 한 문장(`개선_한문장`),
    회고(30일)의 지표 두 칸, 멈춘 종류별 건수와 주별 막대·추세, 멈춘 단계, 회고 제안 수와 판정 고리(기존 회고 화면), 워크플로우 변경 표와 결과, 옛 화면 고리.
    `개선` 이 None 이면 멈춘 기록을 아직 못 읽은 것, `회고` 가 None 이면 회고 자료가 아직 없는 것."""
    esc = html.escape
    제안 = 제안_수(회고["제안"]) if 회고 else None
    답 = 개선_한문장(개선, 제안 and 제안["미검토"])
    sub = esc("멈춤은 모든 프로젝트 카드 이력의 「멈춘종류」, 회고는 지난 30일")
    body = '<p class="sg-hint">%s</p>' % esc(낡음글) if 낡음글 else ""
    if 회고:
        지, 앞 = 회고["지표"], 회고["앞지표"]

        def 칸(이름, 값, 앞값, 수글, 앞수글, 높을수록, 차이_최소=개선_차이_최소, 단위=""):
            지금, 직전 = _장수(수글) if isinstance(수글, str) else 수글, _장수(앞수글) if isinstance(앞수글, str) else 앞수글
            판단, 판 = 지표_견줌(값, 앞값, 지금 and 지금[0], 직전 and 직전[0], 높을수록, 차이_최소)
            cls = {"좋아짐": "good", "나빠짐": "bad", "비슷함": "mid"}.get(판단, "")
            분수 = (" — %d장 가운데 %d장" % 지금 if 지금[1] is not None else " — 카드 %d장 평균" % 지금[0]) if 지금 else ""
            return ('<div class="tile2 %s"><span class="l">%s</span><span class="v">%s%s</span><span class="j">%s<br>%s</span></div>'
                    % (cls, esc(이름), esc(값), esc(단위), esc(분수.lstrip(" —")) or "표본 없음", esc(판)))
        개입수 = (지["손커밋표본"][1], None) if 지.get("손커밋표본") else None
        앞개입수 = (앞["손커밋표본"][1], None) if 앞.get("손커밋표본") else None
        body += '<div class="tiles2">%s%s%s</div>' % (
            칸("반려 없이 통과", 지["통과"], 앞["통과"], 지.get("통과수"), 앞.get("통과수"), True),
            칸("자동 병합", 지["자동"], 앞["자동"], 지.get("자동수"), 앞.get("자동수"), True),
            칸("카드당 사람 개입", 지["개입"], 앞["개입"], 개입수, 앞개입수, False, 차이_최소=0.2, 단위="회" if 지["개입"] != "—" else ""))
    if 개선 is None:
        body += '<section class="panel"><div class="ph"><h2>멈춘 종류</h2></div><p class="none">%s</p></section>' % esc(처음_계산중)
    else:
        주글 = [w.strftime("%m-%d") for w in 개선["주"]]
        가장 = max([n for z in 개선["종류"] for n in z["주별"]] + [1])

        상태 = 개선["주상태"]
        주이름 = ["이번 주(진행 중)" if st == "진행 중" else "%s 주%s" % (w, " · 기록 전" if st == "기록 전" else "") for w, st in zip(주글, 상태)]

        def 막대(z):
            return '<div class="wbars" role="img" aria-label="%s">%s</div>' % (
                esc(" · ".join("%s %s" % (이름, "기록 전" if st == "기록 전" else "%d건" % n) for 이름, st, n in zip(주이름, 상태, z["주별"]))),
                "".join('<span title="%s"><i class="%s" style="height:%d%%"></i>%s</span>'
                        % (esc(이름), "z" if not n or st == "기록 전" else "now" if st == "진행 중" else "", max(4, n * 100 // 가장),
                           "—" if st == "기록 전" else ("%d*" % n if st == "진행 중" else "%d" % n)) for 이름, st, n in zip(주이름, 상태, z["주별"])))
        줄 = "".join('<div class="wk"><div class="nm">%s<small>%s</small></div>%s<div class="w">%d건 · %s</div></div>'
                    % (esc(z["종류"]), esc(_멈춤_처방.get(z["종류"], "분류 없음") + " · 예: " + ", ".join(z["사례"])), 막대(z), z["수"],
                       esc({"늘어남": "↑ 늘어남", "줄어듦": "↓ 줄어듦", "그대로": "→ 그대로"}.get(z["추세"], z["추세"]))) for z in 개선["종류"])
        body += ('<section class="panel" aria-labelledby="h-kind"><div class="ph"><h2 id="h-kind">멈춘 종류 — 지난 %d주 %d건</h2>'
                 '<span class="hint">막대는 주마다(%s 주부터, 별표는 진행 중인 이번 주) · 추세는 끝난 마지막 주를 그 앞 주와 견준 것 — 어느 쪽이든 %d건 미만이면 견주지 않음</span></div>%s</section>'
                 % (개선_주_수, 개선["합"], esc(주글[0]), 개선_견줌_최소, 줄 or '<p class="none">멈춘 기록이 없습니다</p>'))
        if 개선["단계"]:
            큰 = max(n for _, n in 개선["단계"])
            body += ('<section class="panel" aria-labelledby="h-stage"><div class="ph"><h2 id="h-stage">어느 단계에서 멈추나</h2>'
                     '<span class="hint">멈춘 때 카드 머리말의 단계</span></div>%s</section>'
                     % "".join('<div class="hb"><span>%s</span><div class="tr"><i style="width:%d%%"></i></div><b>%d</b></div>' % (esc(k), n * 100 // 큰, n)
                               for k, n in 개선["단계"]))
    if 제안 is not None:
        합 = sum(제안.values())
        색 = {"미검토": "c-stop", "채택": "c-done", "넘김": "c-left", "지켜봄": "c-hold"}
        글 = " · ".join("%s %d" % kv for kv in 제안.items())
        막대 = ('<div class="bar4" role="img" aria-label="%s">%s</div>' % (esc(글), "".join(
            '<i class="sw %s" style="width:%d%%;height:100%%;border-radius:0"></i>' % (색[k], n * 100 // 합) for k, n in 제안.items() if n)) if 합 else "")
        body += ('<section class="panel" aria-labelledby="h-prop"><div class="ph"><h2 id="h-prop">회고 제안 — 지난 30일 %d묶음</h2>'
                 '<a href="/retro?period=30">%s</a></div><div class="note2">%s<p class="meta">%s — 판정(반영함·작게 반영·넘김·지켜봄)은 회고 화면에서 합니다</p></div></section>'
                 % (합, "미검토 %d묶음 보고 판정하기" % 제안["미검토"] if 제안["미검토"] else "회고 화면", 막대, esc(글)))
    else:
        body += '<section class="panel"><div class="ph"><h2>회고 제안</h2><a href="/retro?period=30">회고 화면</a></div><p class="none">%s</p></section>' % esc(처음_계산중)
    if 변경 is not None:
        판수 = {k: sum(1 for x in 변경 if x["판정"] == k) for k in ("기대대로", "반대로", "변화 없음")}

        def 효과(x):
            return ('<div class="ef2"><span class="d">%s</span><span class="w"><span class="pj2">%s</span>%s</span><span class="r">%s%s<small>겨냥: %s · 기대: %s</small></span></div>'
                    % (esc(x["날짜"]), esc(x["프로젝트"]), esc(_자름(x["변경"], 900, 13)),
                       '<span class="st %s">%s</span> ' % ("st-ok" if x["판정"] == "기대대로" else "st-stop" if x["판정"] == "반대로" else "st-rest", esc(x["판정"])) if x["판정"] else "",
                       esc(x["결과"]), esc(x["지표"]), esc(x["기대"])))
        body += ('<section class="panel" aria-labelledby="h-chg"><div class="ph"><h2 id="h-chg">바꾼 것의 효과 — 변경 %d건</h2><span class="hint">%s</span></div>%s%s</section>'
                 % (len(변경), esc("기대대로 %d · 반대로 %d · 변화 없음 %d · 나머지는 아직 견줄 수 없음" % (판수["기대대로"], 판수["반대로"], 판수["변화 없음"])),
                    "".join(효과(x) for x in 변경[:6]) or '<p class="none">변경 표에 줄이 없습니다</p>',
                    '<details class="stay fold"><summary>나머지 %d건</summary>%s</details>' % (len(변경) - 6, "".join(효과(x) for x in 변경[6:])) if len(변경) > 6 else ""))
    else:
        body += '<p class="meta">워크플로우 변경 표(workflows/metrics/워크플로우-변경.md)가 있는 프로젝트가 없습니다.</p>'
    body += "".join('<p class="why">%s</p>' % esc(x) for x in 오류)
    body += ('<p class="meta">자세히: <a href="/retro">%s</a> · <a href="/improve">%s</a> · <a href="/signals">%s</a> · <a href="/timeline">%s</a></p>'
             % tuple(esc(화면이름[k]) for k in ("retro", "improve", "usage", "timeline")))
    return _셋_틀("wf", "이 화면의 질문 — 워크플로우의 어디가 자주 막히고, 고친 것이 효과가 있었는가", 답, sub, body)


쓰기_상한 = 64 * 1024


def 쓰기_허락(보낸쪽, 머리, 자리, 테일넷_호스트=None):
    """쓰기 요청(POST)을 받아도 되는가 — (받음, 까닭). 보낸 쪽이 이 기계이고 `Host`·`Origin` 이 이 보드 자리이며
    `Sec-Fetch-Site` 가 있으면 `same-origin` 일 때만. 127.0.0.1 서버에서는 보낸 쪽 검사가 다른 기계를,
    `Origin`·`Host` 검사는 이 기계 브라우저에서 연 다른 사이트 화면(과 DNS 재결합)을 막는다.
    `테일넷_호스트` 가 있으면 Tailscale 자리로 온 요청이다 — 보낸 쪽은 `테일넷_허락` 이 이미 확인했고, `Host`·`Origin` 은 그 호스트들이어야 한다."""
    글 = "이 기기의 보드 화면에서 보낸 요청만 받는다"
    if 테일넷_호스트 is not None:
        hosts = set(테일넷_호스트)
    else:
        hosts = {"127.0.0.1:%d" % 자리, "localhost:%d" % 자리}
        if 보낸쪽 != "127.0.0.1":
            return False, "%s — 보낸 쪽 %s" % (글, 보낸쪽)
    if 머리.get("Host") not in hosts:
        return False, "%s — Host 가 이 보드 자리가 아니다" % 글
    if 머리.get("Origin") not in {"http://" + h for h in hosts}:
        return False, "%s — Origin 이 없거나 이 보드 화면이 아니다" % 글
    if 머리.get("Sec-Fetch-Site") not in (None, "same-origin"):
        return False, "%s — 다른 사이트에서 보낸 요청이다" % 글
    return True, ""


def 처음_둘프로젝트(고른, 나온, 이름들, 고름=""):
    """둘 프로젝트 — 사람이 고르면 그것, 고른 항목이 모두 「워크플로우 몫」이고 목록에 hq 가 있으면 hq, 아니면 항목이 나온 프로젝트."""
    if 고름:
        return 고름
    if 고른 and all(x["종류"] == "워크플로우 몫" for x in 고른) and "hq" in 이름들:
        return "hq"
    return 나온


def 배경_줄들(x):
    """항목 하나의 「## 배경」 출처 줄(카드 이름·단계 번호가 한 줄에 든다 — `mark_made` 가 이 줄로 카드됨을 안다)과 두 칸 들인 원문 줄."""
    return (["- 카드 %s · 단계 %s · 종류 %s · 출처 `%s` · 커밋 %s" % (
        x["카드"], x["단계"], x["종류"], x["경로"], x["커밋"][:7] if x["커밋"] else "없음(신호 폴더)")]
        + ["  " + l for l in x["원문"].splitlines()])


def 배경에_더하기(글, 줄들):
    """카드 글의 「## 배경」 절 마지막 글 줄 뒤(다음 제목 앞)에 `줄들` 을 더한 새 글. 「## 배경」 이 없으면 None. 나머지 바이트는 그대로."""
    ls = 글.splitlines(keepends=True)
    s0 = next((i for i, l in enumerate(ls) if l.strip() == "## 배경"), None)
    if s0 is None:
        return None
    끝 = next((i for i in range(s0 + 1, len(ls)) if re.match(r"#{1,6} ", ls[i])), len(ls))
    자리 = s0 + 1
    for i in range(s0 + 1, 끝):
        if ls[i].strip():
            자리 = i + 1
    if not ls[자리 - 1].endswith("\n"):
        ls[자리 - 1] += "\n"
    return "".join(ls[:자리] + [l + "\n" for l in 줄들] + ls[자리:])


def 카드_초안(제목, 항목들, 오늘, 회고제안=""):
    """카드 틀(`docs/backlog/_템플릿.md`)을 따르는 아이디어 카드 글. 크기·사람이 하면은 비운다. 원문은 두 칸 들여 「## 배경」 안에.
    `회고제안`(`<회고 카드> R-n`)이 있으면 머리말 `우선:` 뒤에 `회고제안:` 한 줄을 더한다 — 회고 화면이 그 제안을 채택으로 센다."""
    배경 = []
    for x in 항목들:
        배경 += 배경_줄들(x)
    return ("---\n상태: 아이디어\n크기:\n갱신: %s\n시나리오:\n갈래:\n요소:\n완료기준:\n선행:\n되돌리기:\n기능:\n우선:\n%s---\n# %s\n\n"
            "## 배경\n\n%s\n\n## 사람이 하면\n\n## 원하는 것 — 최소한\n\n## 시작점 — 실재를 확인한 경로\n\n"
            "## 범위 밖\n\n## 완료 조건\n") % (오늘, "회고제안: %s\n" % 회고제안 if 회고제안 else "", " ".join(제목.split()), "\n".join(배경))


def 픽_펼치기(값들):
    """`pick` 값들(줄 고르기 칸은 항목 열쇠를 쉼표로 이은 것)을 항목 열쇠 목록으로 — 차례대로, 중복은 한 번."""
    return list(dict.fromkeys(k.strip() for v in 값들 or [] for k in v.split(",") if k.strip()))


def 카드_입력_검사(item, 항목들, form, items, 오늘):
    """(까닭 목록, 정리된 값). 까닭이 하나라도 있으면 아무것도 쓰지 않는다. `form` 은 `parse_qs` 모양."""
    def g(k):
        return (form.get(k) or [""])[0]
    까닭, 고른 = [], []
    by = {항목_열쇠(x): x for x in 항목들}
    픽 = 픽_펼치기(form.get("pick"))
    if not 픽:
        까닭.append("고른 항목이 없다")
    for k in 픽:
        x = by.get(k)
        if x is None:
            까닭.append("목록이 바뀌었다 — 화면을 다시 열어 고르라")
        elif x["카드됨"]:
            까닭.append("이미 카드가 된 항목 — %s" % x["카드됨"][0])
        else:
            고른.append(x)
    제목 = " ".join(g("title").split())
    if not 제목:
        까닭.append("제목이 비었다")
    slug = g("slug")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
        까닭.append("파일 이름은 영문 소문자·숫자·붙임표만")
    이름 = 처음_둘프로젝트(고른, item["name"], [p["name"] for p in items], g("target"))
    대상 = next((p for p in items if p["name"] == 이름), None)
    if 대상 is None:
        까닭.append("보는 목록에 없는 프로젝트 — %s" % 이름)
    회고제안 = " ".join(g("retro").split())
    if 회고제안 and not re.fullmatch(r"\S+ R-\d+", 회고제안):
        까닭.append("회고 제안 열쇠는 「<회고 카드> R-n」 모양이어야 한다")
    파일 = "ISSUE-%s-%s.md" % (slug, 오늘)
    if 대상 is not None and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
        그림 = REMOTE.get(os.path.abspath(대상["path"])) or {}
        if os.path.exists(카드_경로(대상["path"], 파일)) or 파일 in (그림.get("카드") or {}):
            까닭.append("같은 이름 카드가 있다 — 이름을 바꾸라")
    return list(dict.fromkeys(까닭)), {"고른": 고른, "제목": 제목, "대상": 대상, "파일": 파일, "회고제안": 회고제안}


def _카드_커밋(project, tip, rel, msg, 내용=None):
    """원격 끝 `tip` 위에 파일 `rel` 하나만 더한(`내용` 이 있으면 그 글로 바꾼) 커밋 — 임시 색인으로 만들어 사본의 색인·`HEAD`·참조를 건드리지 않는다. (커밋, 까닭).
    `rel` 이 `{경로: 글}` 사전이면 그 파일들만 한 커밋에 바꾼다(완료 선언의 시나리오 파일과 색인).
    같은 순서가 `bin/runner.py` `_make_commit` 에 있다 — 보드는 러너를 가져오지 못해 두 벌이다. 한쪽을 고치면 다른 쪽도 본다."""
    파일들 = list(rel.items()) if isinstance(rel, dict) else [(rel, 내용)]
    fd, idx = tempfile.mkstemp(prefix="board-index-")
    os.close(fd)
    os.unlink(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    try:
        r = _원격_git(project, "read-tree", tip, env=env)
        if r.returncode:
            return None, _끝줄(r)
        for 경로, 글 in 파일들:
            if 글 is None:
                r = _원격_git(project, "hash-object", "-w", "--", 경로)
            else:                                       # `_원격_git` 은 표준 입력을 못 받아 임시 파일로 블롭을 만든다
                fd2, tmp = tempfile.mkstemp(prefix="board-card-")
                try:
                    with os.fdopen(fd2, "w", encoding="utf-8", newline="") as f:
                        f.write(글)
                    r = _원격_git(project, "hash-object", "-w", "--", tmp)
                finally:
                    os.unlink(tmp)
            if r.returncode:
                return None, _끝줄(r)
            r = _원격_git(project, "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (r.stdout.strip(), 경로), env=env)
            if r.returncode:
                return None, _끝줄(r)
        r = _원격_git(project, "write-tree", env=env)
        if r.returncode:
            return None, _끝줄(r)
        r = _원격_git(project, "commit-tree", r.stdout.strip(), "-p", tip, "-m", msg, env=env)
        return (r.stdout.strip(), "") if r.returncode == 0 else (None, _끝줄(r))
    finally:
        try:
            os.unlink(idx)
        except OSError:
            pass


def 승격_글(text):
    """카드 글 머리말의 `상태: 아이디어` 한 줄만 `상태: 대기` 로 바꾼 글. 머리말에 그 줄이 없으면 None. 나머지 바이트는 그대로."""
    줄들 = text.splitlines(keepends=True)
    if not 줄들 or 줄들[0].strip() != "---":
        return None
    for i, l in enumerate(줄들[1:], 1):
        if l.strip() == "---":
            return None
        if l.startswith("상태:"):
            줄들[i] = "상태: 대기" + l[len(l.rstrip("\r\n")):]
            return "".join(줄들)
    return None


def 우선_글(text, 값):
    """카드 글 머리말의 `우선:` 한 줄만 `값` 으로 바꾼 글(보통이면 빈 값). 줄이 없으면 닫는 `---` 앞에 더한다. 머리말이 깨졌으면 None.
    나머지 바이트와 줄 끝은 그대로다."""
    줄들 = text.splitlines(keepends=True)
    if not 줄들 or 줄들[0].strip() != "---":
        return None
    닫음 = next((i for i, l in enumerate(줄들[1:], 1) if l.strip() == "---"), None)
    if 닫음 is None:
        return None
    새줄 = "우선:" if 값 == "보통" else "우선: %s" % 값
    i = next((i for i, l in enumerate(줄들[1:닫음], 1) if ":" in l and l.partition(":")[0].strip() == "우선"), None)
    if i is None:
        줄들.insert(닫음, 새줄 + (줄들[0][len(줄들[0].rstrip("\r\n")):] or "\n"))
    else:
        줄들[i] = 새줄 + 줄들[i][len(줄들[i].rstrip("\r\n")):]
    return "".join(줄들)


def 할일_글(text, 조치, 값, 오늘):
    """할 일 카드 글에 보드 조치 하나를 적용한 글. 머리말이 깨졌으면 None.
    「끝냄」은 `상태: 끝` 과 「## 결과」 절에 `오늘 · 값`, 「취소」는 `상태: 취소` 와 결과 절에 `오늘 · 취소 — 값`, 「미루기」는 `기한:`·`다음 확인:` 을 값(날짜)으로.
    셋 다 `갱신:` 을 오늘로. 결과 절의 자리 표시 HTML 주석은 지우고, 절이 없으면 끝에 만든다. 머리말에 없는 열쇠는 닫는 `---` 앞에 더한다."""
    줄들 = text.splitlines(keepends=True)
    if not 줄들 or 줄들[0].strip() != "---":
        return None
    닫음 = next((i for i, l in enumerate(줄들[1:], 1) if l.strip() == "---"), None)
    if 닫음 is None:
        return None
    끝줄 = 줄들[0][len(줄들[0].rstrip("\r\n")):] or "\n"
    바꿀 = {"기한": 값, "다음 확인": 값} if 조치 == "미루기" else {"상태": "끝" if 조치 == "끝냄" else "취소"}
    바꿀["갱신"] = 오늘
    머리 = 줄들[1:닫음]
    for 열쇠, v in 바꿀.items():
        새줄 = "%s: %s%s" % (열쇠, v, 끝줄)
        i = next((i for i, l in enumerate(머리) if ":" in l and l.partition(":")[0].strip() == 열쇠), None)
        if i is None:
            머리.append(새줄)
        else:
            머리[i] = 새줄
    본문 = "".join(줄들[닫음 + 1:])
    if 조치 != "미루기":
        기록 = "%s · %s" % (오늘, 값 if 조치 == "끝냄" else "취소 — " + 값)
        m = re.search(r"^## 결과[ \t]*(?:\r?\n|\Z)(.*?)(?=^## |\Z)", 본문, re.S | re.M)
        if m is None:
            본문 = 본문.rstrip("\r\n") + "%s%s## 결과%s%s%s%s" % (끝줄, 끝줄, 끝줄, 끝줄, 기록, 끝줄)
        else:
            있던 = re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip()
            뒤 = 본문[m.end():]
            본문 = 본문[:m.start()] + "## 결과%s%s%s%s%s" % (끝줄, 끝줄, 있던 + 끝줄 + 끝줄 if 있던 else "", 기록, 끝줄) + (끝줄 + 뒤 if 뒤 else "")
    return 줄들[0] + "".join(머리) + 줄들[닫음] + 본문


쓰기_뒤_기다림 = 15          # 쓰기 뒤 돌아갈 화면의 뒤 계산을 기다리는 상한(초)


def 쓰기_뒤_새로읽기(project, r, 화면=()):
    """단추 쓰기 처리기가 결과(올림이든 아니든)를 정한 뒤 부르는 한 자리. 올렸으면 그 프로젝트의 그림을 바로 새로 읽는다 — 카드 상태의 출처가 원격이라,
    다음 바퀴(최대 1분)를 기다리면 방금 올린 카드가 화면에 안 보인다. 그림이나 요청 결과로 미리 계산해 둔 값(내 할 일 등)을 버리는 일도 여기에 둔다.
    `화면` 은 쓰기 뒤 돌아갈 화면의 뒤 계산 이름(`retro`·`improve`·`signals`) — 그 이름에서 이 프로젝트가 든 것만 지금 판으로 다시 맡기고
    `쓰기_뒤_기다림` 초까지 기다린다(판이 같으면 다시 계산하지 않는다). 모두 끝났으면 True."""
    if r.get("결과") == "올림":
        try:
            refresh_remote([{"path": project}])
        except Exception:                            # noqa: BLE001 — 그림 갱신 실패가 단추의 결과를 바꾸지 않는다
            pass
    return all([뒤_다시_기다림(이름, 쓰기_뒤_기다림, project) for 이름 in 화면])


def 시나리오_상태_글(글, 색인, 번호, 값):
    """시나리오 파일 글의 머리 표와 `README.md` 색인 글(없으면 None) 해당 줄의 「상태」 칸 맨 앞 상태 낱말을 `값` 으로 바꾼 `(새 글, 새 색인 글 또는 None)`.
    규칙은 `bin/dispatch.py` 의 `set_scenario_status` 와 같다 — 보드는 배차를 가져오지 못해 두 벌이다. 바꿀 때 두 곳을 함께 고친다."""
    def swap(cell):
        body = cell.lstrip()
        word = next((w for w in _시나리오상태 if body.startswith(w)), None)
        return cell[:len(cell) - len(body)] + 값 + body[len(word):] if word else cell
    줄들 = 글.splitlines(True)
    for i, l in enumerate(줄들):
        parts = l.split("|")
        if l.strip().startswith("|") and len(parts) > 2 and parts[1].strip() == "상태":
            parts[2] = swap(parts[2])
            줄들[i] = "|".join(parts)
            break
    새색인 = None
    if 색인 is not None:
        ls = 색인.splitlines(True)
        col = next((i for l in ls if l.strip().startswith("|") and "[SC-" not in l for i, c in enumerate(l.split("|")) if c.strip() == "상태"), None)
        for i, l in enumerate(ls):
            parts = l.split("|")
            if col and "[%s]" % 번호 in l and len(parts) > col:
                parts[col] = swap(parts[col])
                ls[i] = "|".join(parts)
        새색인 = "".join(ls)
    return "".join(줄들), 새색인


def _원격끝_시나리오_상태(project, tip, 번호):
    """원격 끝 `tip` 의 시나리오 `번호` 상태(초안·확정·구현 중·완료). 파일이 없거나 읽지 못하면 None."""
    r = _원격_git(project, "-c", "core.quotepath=false", "ls-tree", "--name-only", tip, "--", "docs/plan/")
    if r.returncode:
        return None
    파일 = next((x for x in r.stdout.splitlines() if re.fullmatch(r"docs/plan/%s-[^/]*\.md" % re.escape(번호), x)), None)
    if 파일 is None:
        return None
    r = _원격_git(project, "show", "%s:%s" % (tip, 파일))
    if r.returncode:
        return None
    s0 = _시나리오_빈것(번호, os.path.basename(파일))
    _시나리오_풀기(s0, r.stdout.splitlines())
    return None if s0["오류"] else s0["상태"]


# ── 보드의 PR 검토·병합 (ISSUE-board-merge-declare-2026-11-27) ──
_PR_필드 = "number,url,headRefOid,state,isDraft,mergeable,files,additions,deletions,body"


def _gh(project, *args, env=None):
    """보드가 `gh` 를 부르는 유일한 자리. 묻는 창을 띄우지 않고, 시간 넘김·실행 불가도 실패한 결과로 돌려준다. 시험이 바꿔 끼운다."""
    e = dict(os.environ if env is None else env)
    e["GH_PROMPT_DISABLED"] = "1"
    try:
        return subprocess.run(["gh", *args], cwd=project, env=e, capture_output=True, encoding="utf-8", errors="replace", timeout=REMOTE_GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "시간 초과")
    except OSError as err:
        return subprocess.CompletedProcess(args, 127, "", str(err))


def _gh_계정(project):
    a = _유효_설정(project).get("githubAccount")
    return a.strip() if isinstance(a, str) and a.strip() else ""


def _카드_글_읽기(project, 파일):
    """카드 글 — 원격 끝(거울)에서 읽히면 그것, 아니면 이 기기 사본. 못 읽으면 빈 글."""
    끝 = (REMOTE.get(os.path.abspath(project)) or {}).get("끝")
    if 끝 and os.path.isdir(_거울_경로(project)):
        try:
            글 = _카드_내용들(project, [(끝, 파일)]).get((끝, 파일))
        except Exception:                                # noqa: BLE001
            글 = None
        if isinstance(글, str):
            return 글
    try:
        with open(카드_경로(project, 파일), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def _완료_조건_항목(글):
    """카드 「## 완료 조건」 절의 번호 항목 `[(번호, 글)]`. 절이 없으면 빈 목록."""
    줄들 = 글.splitlines()
    시작 = next((i for i, l in enumerate(줄들) if l.strip() == "## 완료 조건"), None)
    if 시작 is None:
        return []
    out = []
    for l in 줄들[시작 + 1:]:
        if re.match(r"#{1,6} ", l):
            break
        m = re.match(r"\s*(\d+)\.\s+(.*\S)", l)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def 검토_자료(project, 카드):
    """검토 카드 하나의 PR 을 `gh pr view` 한 번으로 읽어 검토 화면·내 할 일 요약이 쓸 자료로 돌려준다. 예외를 내지 않는다 — 못 읽으면 `오류` 에 까닭."""
    자료 = {"PR": None, "주소": "", "머리": "", "상태": "", "초안": False, "충돌": "", "파일": [], "더함": 0, "뺌": 0, "막은 까닭": None,
          "반려": [], "사람 결정": [], "단계": [], "완료 조건": [], "완료 조건 없음": "", "오류": ""}
    try:
        stem = 카드.removesuffix(".md")
        계정 = _gh_계정(project)
        토큰 = _토큰(계정) if 계정 else None
        env = dict(os.environ, GH_TOKEN=토큰) if 토큰 else None
        r = _gh(project, "pr", "view", "loop/" + stem, "--json", _PR_필드, env=env)
        if r.returncode:
            자료["오류"] = _끝줄(r)
        else:
            pr = json.loads(r.stdout)
            본문 = pr.get("body") or ""
            자료.update({"PR": pr.get("number"), "주소": pr.get("url") or "", "머리": pr.get("headRefOid") or "", "상태": pr.get("state") or "",
                       "초안": bool(pr.get("isDraft")), "충돌": pr.get("mergeable") or "",
                       "파일": [{"경로": str(f.get("path", "")), "더함": int(f.get("additions") or 0), "뺌": int(f.get("deletions") or 0)} for f in pr.get("files") or []],
                       "더함": int(pr.get("additions") or 0), "뺌": int(pr.get("deletions") or 0), "막은 까닭": _막은_까닭(본문)})
            판단 = re.search(r"^## 병합 판단\s*$(.*?)(?=^## |^# |\Z)", 본문, flags=re.S | re.M)
            for l in (판단.group(1).splitlines() if 판단 else []):
                칸 = [c.strip() for c in l.strip().strip("|").split("|")]
                if l.strip().startswith("|") and len(칸) >= 3 and re.fullmatch(r"\d+", 칸[0]):
                    자료["반려"].append({"단계": 칸[0], "회차": 칸[1], "지적": 칸[2]})
            자료["사람 결정"] = [x for x in (_절_항목(본문, "사람 결정 미결") or []) if x != "없음"]
            결과 = re.search(r"스테이지 결과:\s*\n((?:- .*\n?)+)", 본문)
            for l in (결과.group(1).splitlines() if 결과 else []):
                m = re.match(r"- (\S+?):\s*(.*)", l)
                if m:
                    자료["단계"].append({"단계": m.group(1), "상태": m.group(2).strip()})
        s08 = next((x["상태"] for x in 자료["단계"] if x["단계"] == "08"), "")
        회차 = next((x["회차"] for x in 자료["반려"] if x["단계"] == "08"), "0")
        근거 = "08 %s · 반려 %s회" % (s08 or "기록 없음", 회차)
        기계 = "통과 — PR 이 열려 있다" if 자료["상태"] == "OPEN" and not 자료["오류"] else "확인 못 함"
        자료["완료 조건"] = [{"번호": n, "글": g, "근거": 근거, "기계 검사": 기계} for n, g in _완료_조건_항목(_카드_글_읽기(project, 카드))]
        if not 자료["완료 조건"]:
            자료["완료 조건 없음"] = "카드에 완료 조건 절이 없다"
    except Exception as e:                               # noqa: BLE001 — 읽기가 화면·바퀴를 죽이지 않는다
        자료["오류"] = 자료["오류"] or str(e) or type(e).__name__
    return 자료


def _병합_사유(자료):
    """병합 단추가 한 번 더 물을 때 보일 채우지 못한 조건 — 막지는 않는다."""
    사유 = []
    if 자료["상태"] != "OPEN" or 자료["초안"]:
        사유.append("기계 검사: PR 이 열려 있지 않거나 초안이다(%s)" % (자료["상태"] or "상태 모름"))
    s08 = next((x["상태"] for x in 자료["단계"] if x["단계"] == "08"), "")
    if not s08.startswith("passed"):
        사유.append("08 판정이 통과가 아니다(%s)" % (s08 or "기록 없음"))
    if 자료["충돌"] and 자료["충돌"] != "MERGEABLE":
        사유.append("충돌 없음 확인 못 함(%s)" % 자료["충돌"])
    if 자료["사람 결정"]:
        사유.append("사람 결정 미결이 있다(%d건)" % len(자료["사람 결정"]))
    return 사유


def _카드_상태_제목(item, 카드):
    """검토 화면용 카드 `(제목, 상태)` — 원격 그림이 있으면 그것, 없으면 이 기기 사본. 없으면 `(카드, "")`."""
    rem = ((REMOTE.get(os.path.abspath(item["path"])) or {}).get("카드") or {}).get(카드)
    if rem and rem.get("머리말") is not None:
        return rem.get("title") or 카드, rem["머리말"].get("상태", "")
    try:
        path = 카드_경로(item["path"], 카드)
        return title(path), front_matter(path).get("상태", "")
    except (OSError, UnicodeDecodeError):
        return 카드, ""


def _카드_머리(item, 카드):
    """검토 화면용 카드 머리말 — `_카드_상태_제목` 과 같은 순서(원격 그림, 없으면 이 기기 사본). 못 읽으면 빈 사전."""
    rem = ((REMOTE.get(os.path.abspath(item["path"])) or {}).get("카드") or {}).get(카드)
    if rem and rem.get("머리말") is not None:
        return rem["머리말"]
    try:
        return front_matter(카드_경로(item["path"], 카드))
    except (OSError, UnicodeDecodeError):
        return {}


def _검토_고리(name, card):
    if card.get("상태") != "검토":
        return ""
    return '<p><a href="/p/%s/review?card=%s">PR 검토</a></p>' % (urllib.parse.quote(name, safe=""), html.escape(urllib.parse.quote(card["file"], safe=""), quote=True))


def render_review(item, 카드, 제목, 상태, 자료, 돈기계="", 요청결과=None, 요청=None):
    """`GET /p/<이름>/review?card=<카드>` — 완료 조건 표·바뀐 파일·지나온 단계와 반려·사람 결정·막은 까닭과 병합 단추,
    검토이고 PR 이 열렸으면 「고칠 점 보내고 이어받기」 폼, 보낸 요청이 있으면 그 지금 줄(`_요청_줄` — 받기를 기다림·올리지 못함·마지막 요청). 모든 값은 이스케이프된다.
    `요청` 은 `보낸_요청` 결과."""
    esc = html.escape
    표 = lambda 머리, 줄들: _표_html(머리, 줄들)                    # noqa: E731
    본 = ['<div class="fx"><p><a href="/">%s</a> / <a href="%s">%s</a></p><h1>PR 검토 — %s</h1>' % (
        esc(화면이름["home"]), esc(_주소(item["name"]), quote=True), esc(item["name"]), esc(제목))]
    if 상태 != "검토":
        본.append("<p>검토 카드가 아니다 — 지금 상태 %s</p>" % esc(상태 or "모름"))
    본.append(_요청_줄({**(요청 or {}), "요청결과": 요청결과, "돈기계": 돈기계}))
    if 자료["오류"]:
        본.append("<p>PR 을 읽지 못함 — %s</p>" % esc(자료["오류"]))
    else:
        본.append('<p>PR #%s · <a href="%s">GitHub 에서 보기</a> · 상태 %s</p>' % (
            esc(str(자료["PR"])), esc(자료["주소"], quote=True), esc(자료["상태"])) if str(자료["주소"]).startswith("https://") else "<p>PR #%s · 상태 %s</p>" % (esc(str(자료["PR"])), esc(자료["상태"])))
        본.append("<h2>완료 조건</h2>")
        본.append(표(("번호", "완료 조건", "근거", "기계 검사"), [(x["번호"], x["글"], x["근거"], x["기계 검사"]) for x in 자료["완료 조건"]]) if 자료["완료 조건"]
                else "<p>%s</p>" % esc(자료["완료 조건 없음"] or "카드에 완료 조건 절이 없다"))
        본.append("<h2>바뀐 파일</h2>")
        본.append(표(("파일", "더함", "뺌"), [(f["경로"], "+%d" % f["더함"], "−%d" % f["뺌"]) for f in 자료["파일"]] + [("합계", "+%d" % 자료["더함"], "−%d" % 자료["뺌"])]) if 자료["파일"]
                else "<p>바뀐 파일 없음</p>")
        본.append("<h2>지나온 단계와 반려</h2>")
        본.append(표(("단계", "상태"), [(x["단계"], x["상태"]) for x in 자료["단계"]]) if 자료["단계"] else "<p>지나온 단계 기록 없음</p>")
        본.append(표(("스테이지", "반려 회차", "지적 수"), [(x["단계"], x["회차"], x["지적"]) for x in 자료["반려"]]) if 자료["반려"] else "<p>반려 표 없음</p>")
        본.append("<h2>사람 결정 남은 것</h2>")
        본.append("<ul>%s</ul>" % "".join("<li>%s</li>" % esc(x) for x in 자료["사람 결정"]) if 자료["사람 결정"] else "<p>없음</p>")
        본.append("<h2>자동 병합 안 된 까닭</h2>")
        까닭 = 자료["막은 까닭"]
        본.append("<ul>%s</ul>" % "".join("<li>%s</li>" % esc(x) for x in 까닭) if 까닭 else "<p>%s</p>" % ("자동 병합을 막은 까닭 없음" if 까닭 is not None else "기록 없음"))
        if 상태 == "검토" and 자료["상태"] == "OPEN" and re.fullmatch(r"[0-9a-f]{40}", 자료["머리"]):
            계정 = _gh_계정(item["path"]) or "gh 기본 계정(프로젝트 설정에 계정 없음)"
            got = _원격_git(item["path"], "remote", "get-url", "origin")
            저장소 = got.stdout.strip() if got.returncode == 0 else "원격 없음"
            사유 = _병합_사유(자료)
            물음 = "저장소 %s 의 PR #%s 을 GitHub 계정 %s 로 병합한다. 채우지 못한 것: %s. 병합하겠습니까?" % (
                저장소, 자료["PR"], 계정, " / ".join(사유) if 사유 else "없음")
            본.append('%s<input type="hidden" name="card" value="%s"><input type="hidden" name="head" value="%s">%s</form>'
                    % (_확인_폼(_주소(item["name"]) + "merge"), esc(카드, quote=True), esc(자료["머리"], quote=True), _확인_단추("병합", 물음, "병합하기")))
        elif 자료["상태"] in ("MERGED", "CLOSED"):
            본.append("<p>%s</p>" % ("이미 병합됨" if 자료["상태"] == "MERGED" else "닫힘"))
        if 상태 == "검토" and 자료["상태"] == "OPEN":
            물음 = "고칠 점을 보내고 %s 배차가 07 부터 이어받게 할까요?" % 돈기계
            본.append('%s<input type="hidden" name="card" value="%s">'
                    '<input type="hidden" name="kind" value="고칠 점">'
                    '<label>고칠 점을 적어 되돌리기<br><textarea rows="3" name="fix" placeholder="예: 공지 목록의 날짜 형식을 다른 화면과 맞춘다"></textarea></label>'
                    '<p>되돌린 말은 그 카드의 요청 파일로 GitHub 에 올라가고, 돌던 기기의 배차가 07 부터 이어받는다.</p>%s</form>'
                    % (_확인_폼(_주소(item["name"]) + "card-request"), esc(카드, quote=True), _확인_단추("고칠 점 보내고 이어받기", 물음)))
    본.append("</div>")
    return _기능_틀() % {"name": esc("PR 검토 — " + 제목), "body": "".join(본)}


def 검토요약_갱신(items):
    """보는 목록 프로젝트마다 원격 그림에서 검토 상태인 카드의 PR 요약을 `검토요약` 에 둔다(검토가 아니게 된 카드는 지운다). 예외를 밖으로 내지 않는다."""
    for item in items:
        try:
            키 = os.path.abspath(item["path"])
            그림 = REMOTE.get(키) or {}
            새 = {}
            for 파일, rem in (그림.get("카드") or {}).items():
                if (rem.get("머리말") or {}).get("상태") != "검토":
                    continue
                자료 = 검토_자료(item["path"], 파일)
                if 자료["오류"]:
                    새[(키, 파일)] = {"오류": 자료["오류"]}
                    continue
                s08 = next((x["상태"] for x in 자료["단계"] if x["단계"] == "08"), "기록 없음")
                새[(키, 파일)] = {"파일 수": len(자료["파일"]), "더함": 자료["더함"], "뺌": 자료["뺌"], "막은 까닭": 자료["막은 까닭"],
                               "반려": [{"단계": x["단계"], "회차": x["회차"]} for x in 자료["반려"] if x["회차"].isdigit() and int(x["회차"]) > 0],
                               "사람 결정 수": len(자료["사람 결정"]), "08": s08, "주소": 자료["주소"], "오류": ""}
            for k in [k for k in 검토요약 if k[0] == 키]:
                del 검토요약[k]
            검토요약.update(새)
        except Exception:                                # noqa: BLE001 — 한 프로젝트의 실패가 바퀴와 다른 프로젝트를 막지 않는다
            pass


def 카드_올리기(project, 파일이름, 글="", 승격=False, 잇기=None, 요청=None, 선언=None, 덧붙이기=None, 할일=None, 우선=None):
    """새 카드 파일 하나만 원격 기준 가지 끝 위에 커밋해 올린다. {"결과": 올림 | 올리지 못함 | 원격 없음, "까닭", "커밋"}.
    `승격=True` 면 새 파일이 아니라 원격 끝의 그 카드(아이디어일 때만)에서 `상태:` 줄만 대기로 바꿔 올린다. `잇기` 가 줄 목록이면 원격 끝의 그 카드 「## 배경」 끝에 그 줄들을 더해 올린다
    (카드가 없으면 「원격에 없음」, 배경 절이 없으면 「올리지 못함」). `선언` 이 `SC-nn` 이면 카드가 아니라 원격 끝의 그 시나리오 파일과 `docs/plan/README.md` 색인의 상태를 「완료」로 바꾼
두 파일만 한 커밋으로 올린다(원격 끝 상태가 확정·구현 중이 아니면 「선언 못 함」). `승격` 은 카드가 시나리오에 묶였으면 원격 끝 시나리오가 확정·구현 중일 때만(아니면 「시나리오 승인 전」). `요청` 이 `(종류, 글)` 이면 카드가 아니라 요청 파일
    `docs/backlog/_요청/<카드>.json` 하나를 그 글로 새로 쓰거나 덮어쓴다(원격 끝의 다른 파일은 그대로). 결과에 「이미 아이디어 아님」(까닭=원격 끝의 상태)·
    「원격에 없음」 이 더 있다. `덧붙이기` 가 줄 목록이면 카드가 아니라 원격 끝의 회고 검토 기록 `docs/retro/reviewed.jsonl`(없으면 빈 글) 끝에 그 줄들을 더한
    그 파일 하나만 올린다(`파일이름` 은 쓰지 않는다). `우선` 이 값(긴급·높음·보통·낮음)이면 원격 끝의 그 카드에서 `우선:` 줄만 `우선_글` 로 바꿔 올린다(원격 끝 상태가 아이디어·대기·보류가 아니면 「이미 고를 수 없음」, 까닭=그 상태). `할일` 이 `(조치, 값, 오늘)` 이면 카드가 아니라 원격 끝의 할 일 카드 `docs/todo/<파일이름>` 에 `할일_글` 을 적용해 올린다(원격 끝에서 이미 조치할 수 없는 카드면 「이미 처리됨」, 까닭=원격 끝의 상태). 예외를 내지 않고, 이 기계의 카드 파일은 건드리지 않는다. 밀리면 다시 받아 최대 3번(원격 이력은 다시 쓰지 않는다)."""
    def 끝(결과, 까닭="", 커밋=""):
        return {"결과": 결과, "까닭": 까닭, "커밋": 커밋}
    try:
        cfg = _유효_설정(project)
        if cfg.get("handoff") == "local":
            return 끝("원격 없음")
        got = _원격_git(project, "remote", "get-url", "origin")
        url = got.stdout.strip() if got.returncode == 0 else ""
        if not url:
            return 끝("원격 없음")
        env = dict(os.environ)
        account = cfg.get("githubAccount")
        if isinstance(account, str) and account.strip():
            token = _토큰(account.strip())
            if not token:
                return 끝("올리지 못함", "GitHub 계정 %s 의 토큰을 얻지 못함" % account.strip())
            env["GH_TOKEN"] = token
        카드 = 파일이름.removesuffix(".md")
        rel = ("docs/plan/" if 선언 is not None else 검토_경로 if 덧붙이기 is not None else "docs/backlog/_요청/%s.json" % 카드 if 요청 is not None
               else "docs/todo/" + 파일이름 if 할일 is not None else "docs/backlog/" + 파일이름)
        제목 = ("시나리오: " + 선언 + " 완료 선언 — 보드의 완료 선언" if 선언 is not None else
              "회고 검토: 검토 기록 %d줄 — 보드의 회고 판정" % len(덧붙이기) if 덧붙이기 is not None else
              "할 일: %s %s — 보드의 할 일 조치" % (카드, 할일[0]) if 할일 is not None else
              "작업목록: %s 요청 — 보드의 " + 요청[0] if 요청 is not None else "작업목록: %s 출처 이음 — 보드의 이 카드에 잇기" if 잇기 is not None else
              "작업목록: %s 대기로 올림 — 보드의 대기로 올리기" if 승격 else
              "작업목록: %s 우선순위 " + 우선 + " — 보드의 우선순위 바꾸기" if 우선 is not None else "작업목록: %s 새 카드 — 보드의 카드로 만들기")
        msg = ((제목 + "\n\nLoop-Scenario: %s\nLoop-Card-Host: %s") % (선언, os.uname().nodename) if 선언 is not None
               else 제목 + "\n\nLoop-Card-Host: %s" % os.uname().nodename if 덧붙이기 is not None or 할일 is not None
               else (제목 + "\n\nLoop-Card: %s\nLoop-Card-Host: %s") % (카드, 카드, os.uname().nodename))
        까닭 = "원격이 계속 움직여 올리지 못함"
        for _ in range(3):
            r = _원격_git(project, "ls-remote", "--heads", url, env=env)
            if r.returncode:
                return 끝("올리지 못함", _끝줄(r))
            heads = {}
            for line in r.stdout.splitlines():
                sha, _, ref = line.partition("\t")
                if ref.startswith("refs/heads/"):
                    heads[ref[len("refs/heads/"):]] = sha.strip()
            base = next((x for x in ("develop", "main", "master") if x in heads), None)
            if base is None:
                return 끝("올리지 못함", "원격에 기준 가지가 없다")
            tip = heads[base]
            r = _원격_git(project, "fetch", "-q", "--no-write-fetch-head", url, "refs/heads/" + base, env=env)
            if r.returncode:
                return 끝("올리지 못함", _끝줄(r))
            r = _원격_git(project, "-c", "core.quotepath=false", "ls-tree", "--name-only", tip, "--", rel)
            if r.returncode:
                return 끝("올리지 못함", _끝줄(r))
            내용, 커밋_rel = None, rel
            if 덧붙이기 is not None:
                옛 = ""
                if r.stdout.strip():
                    r = _원격_git(project, "show", "%s:%s" % (tip, rel))
                    if r.returncode:
                        return 끝("올리지 못함", _끝줄(r))
                    옛 = r.stdout
                내용 = 옛 + ("\n" if 옛 and not 옛.endswith("\n") else "") + "".join(l + "\n" for l in 덧붙이기)
            elif 요청 is not None:
                내용 = 요청[1]
            elif 선언 is not None:
                이름들 = r.stdout.splitlines()
                파일 = next((x for x in 이름들 if re.fullmatch(r"docs/plan/%s-[^/]*\.md" % re.escape(선언), x)), None)
                if 파일 is None:
                    return 끝("원격에 없음", "원격 끝에 그 시나리오가 없다")
                r = _원격_git(project, "show", "%s:%s" % (tip, 파일))
                if r.returncode:
                    return 끝("올리지 못함", _끝줄(r))
                옛 = r.stdout
                s0 = _시나리오_빈것(선언, os.path.basename(파일))
                _시나리오_풀기(s0, 옛.splitlines())
                if s0["상태"] not in ("확정", "구현 중"):
                    return 끝("선언 못 함", s0["상태"])
                색인 = None
                if "docs/plan/README.md" in 이름들:
                    r = _원격_git(project, "show", "%s:docs/plan/README.md" % tip)
                    if r.returncode:
                        return 끝("올리지 못함", _끝줄(r))
                    색인 = r.stdout
                새, 새색인 = 시나리오_상태_글(옛, 색인, 선언, "완료")
                커밋_rel = {파일: 새}
                if 새색인 is not None:
                    커밋_rel["docs/plan/README.md"] = 새색인
            elif 할일 is not None:
                if not r.stdout.strip():
                    return 끝("원격에 없음", "원격 끝에 그 할 일 카드가 없다")
                r = _원격_git(project, "show", "%s:%s" % (tip, rel))
                if r.returncode:
                    return 끝("올리지 못함", _끝줄(r))
                fm = remote_front_matter(r.stdout)
                if fm is not None and not 할일_조치_가능(fm):
                    return 끝("이미 처리됨", fm.get("상태") or "상태 모름")
                내용 = 할일_글(r.stdout, *할일)
                if 내용 is None:
                    return 끝("올리지 못함", "원격 끝 할 일 카드의 머리말이 깨졌다")
            elif 잇기 is not None:
                if not r.stdout.strip():
                    return 끝("원격에 없음", "원격 끝에 그 카드가 없다")
                r = _원격_git(project, "show", "%s:%s" % (tip, rel))
                if r.returncode:
                    return 끝("올리지 못함", _끝줄(r))
                내용 = 배경에_더하기(r.stdout, 잇기)
                if 내용 is None:
                    return 끝("올리지 못함", "원격 끝 카드에 배경 절이 없다")
            elif 승격:
                if not r.stdout.strip():
                    return 끝("원격에 없음", "원격 끝에 그 카드가 없다")
                r = _원격_git(project, "show", "%s:%s" % (tip, rel))
                if r.returncode:
                    return 끝("올리지 못함", _끝줄(r))
                fm = remote_front_matter(r.stdout) or {}
                if fm.get("상태") != "아이디어":
                    return 끝("이미 아이디어 아님", fm.get("상태") or "상태 모름")
                if fm.get("시나리오"):
                    상태 = _원격끝_시나리오_상태(project, tip, fm["시나리오"])
                    if 상태 not in ("확정", "구현 중"):
                        return 끝("시나리오 승인 전", "시나리오 %s 이 승인 전(%s)" % (fm["시나리오"], 상태 or "상태 모름"))
                내용 = 승격_글(r.stdout)
                if 내용 is None:
                    return 끝("올리지 못함", "원격 끝 카드 머리말에 상태 줄이 없다")
            elif 우선 is not None:
                if not r.stdout.strip():
                    return 끝("원격에 없음", "원격 끝에 그 카드가 없다")
                r = _원격_git(project, "show", "%s:%s" % (tip, rel))
                if r.returncode:
                    return 끝("올리지 못함", _끝줄(r))
                상태 = (remote_front_matter(r.stdout) or {}).get("상태")
                if 상태 not in 우선_상태:
                    return 끝("이미 고를 수 없음", 상태 or "상태 모름")
                내용 = 우선_글(r.stdout, 우선)
                if 내용 is None:
                    return 끝("올리지 못함", "원격 끝 카드의 머리말이 깨졌다")
            elif r.stdout.strip():
                return 끝("올리지 못함", "원격에 같은 이름 카드가 있다")
            sha, why = _카드_커밋(project, tip, 커밋_rel, msg, 내용)
            if not sha:
                return 끝("올리지 못함", why)
            r = _원격_git(project, "push", url, "%s:refs/heads/%s" % (sha, base), env=env)
            if r.returncode == 0:
                return 끝("올림", 커밋=sha)
            까닭 = _끝줄(r)
            if "rejected" not in (r.stderr or "") + (r.stdout or "") and "non-fast-forward" not in (r.stderr or ""):
                break
        return 끝("올리지 못함", 까닭)
    except Exception as e:                              # noqa: BLE001 — 올리기가 보드를 죽이지 않는다
        return 끝("올리지 못함", str(e) or type(e).__name__)


def _카드만들기_처리(서버, item, items, form):
    """`POST /p/<이름>/make-card` — 검사 → 카드 파일 쓰기(덮어쓰지 않음) → 올리기 → 개선 거리 화면(맨 위 결과 줄)."""
    오늘 = dt.date.today().isoformat()
    try:
        결과, _ = _개선_읽기(item, items, 기다림=REMOTE_FETCH_TIMEOUT)
        까닭들, 값 = 카드_입력_검사(item, 결과["항목"], form, items, 오늘)
        if 까닭들:
            서버._그리기(improve_page(item, {}, items, {"까닭들": 까닭들}), 400)
            return
        대상, 파일 = 값["대상"], 값["파일"]
        글 = 카드_초안(값["제목"], 값["고른"], 오늘, 값["회고제안"])
        try:
            os.makedirs(os.path.join(대상["path"], "docs", "backlog"), exist_ok=True)
            with open(카드_경로(대상["path"], 파일), "x", encoding="utf-8") as f:
                f.write(글)
        except OSError as e:
            서버._그리기(improve_page(item, {}, items, {"까닭들": ["카드 파일을 쓰지 못함 — %s" % e]}), 500)
            return
        저장_비우기()          # 원격이 없는 프로젝트는 커밋하지 않은 새 카드가 잠깐 저장 열쇠를 바꾸지 않는다 — 회고 화면이 채택을 다시 읽게
        r = 카드_올리기(대상["path"], 파일, 글)
        쓰기_뒤_새로읽기(대상["path"], r, ("retro",))          # 회고 화면에서 만든 카드는 그 제안을 보관함으로 옮긴다
        줄 = "카드를 만들었다 — %s/%s" % (대상["name"], 파일)
        if r["결과"] == "올림":
            줄 += " · 원격 저장소에 올림(커밋 %s)" % r["커밋"][:7]
        elif r["결과"] == "원격 없음":
            줄 += " · 원격 없음 — 커밋하지 않았다"
        else:
            줄 += " · 올리지 못함 — %s(카드는 이 기기에 있다)" % r["까닭"]
        서버._그리기(improve_page(item, {}, items, {"결과줄": 줄}))
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "카드를 만들다 실패 — %s" % (str(e) or type(e).__name__))


def _잇기_처리(서버, item, items, form):
    """`POST /p/<이름>/link-card` — 검사(고른 항목·카드 이름·카드가 있는 프로젝트와 배경 절) → 이 기계 카드 파일에 출처 줄 더하기 → 원격 끝 위에 그 파일 하나만 올리기 → 개선 거리 화면(맨 위 결과 줄).
    검사에서 하나라도 어긋나면 400 과 까닭 줄이고 아무것도 쓰지 않는다."""
    def g(k):
        return (form.get(k) or [""])[0]
    try:
        결과, _ = _개선_읽기(item, items, 기다림=REMOTE_FETCH_TIMEOUT)
        by = {항목_열쇠(x): x for x in 결과["항목"]}
        까닭, 고른 = [], []
        픽 = 픽_펼치기(form.get("pick"))
        if not 픽:
            까닭.append("고른 항목이 없다")
        for k in 픽:
            x = by.get(k)
            if x is None:
                까닭.append("목록이 바뀌었다 — 화면을 다시 열어 고르라")
            elif x["카드됨"]:
                까닭.append("이미 카드가 된 항목 — %s" % x["카드됨"][0])
            elif not x["단계"]:
                까닭.append("단계가 없어 카드로 이을 수 없는 항목")
            else:
                고른.append(x)
        파일 = g("card")
        if not re.fullmatch(r"[^/\\\0]+\.md", 파일) or 파일.startswith("."):
            까닭.append("카드 이름이 이상하다")
        대상 = next((p for p in items if p["name"] == (g("at") or item["name"])), None)
        if 대상 is None:
            까닭.append("보는 목록에 없는 프로젝트 — %s" % (g("at") or item["name"]))
        줄들 = [l for x in 고른 for l in 배경_줄들(x)]
        경로, 옛 = "", None
        if not 까닭:
            경로 = 카드_경로(대상["path"], 파일)
            원격에 = 파일 in ((REMOTE.get(os.path.abspath(대상["path"])) or {}).get("카드") or {})
            try:
                with open(경로, encoding="utf-8", newline="") as f:
                    옛 = f.read()
            except OSError:
                옛 = None
            if 옛 is None and not 원격에:
                까닭.append("그런 카드가 없다 — %s" % 파일)
            elif 옛 is not None and 배경에_더하기(옛, 줄들) is None:
                까닭.append("카드 글에 배경 절이 없다 — %s" % 파일)
        if 까닭:
            서버._그리기(improve_page(item, {}, items, {"까닭들": list(dict.fromkeys(까닭))}), 400)
            return
        if 옛 is not None:
            try:
                with open(경로, "w", encoding="utf-8", newline="") as f:
                    f.write(배경에_더하기(옛, 줄들))
            except OSError as e:
                서버._그리기(improve_page(item, {}, items, {"까닭들": ["카드 파일을 쓰지 못함 — %s" % e]}), 500)
                return
        r = 카드_올리기(대상["path"], 파일, 잇기=줄들)
        쓰기_뒤_새로읽기(대상["path"], r, ("retro",))
        줄 = "카드에 이었다 — %s/%s" % (대상["name"], 파일)
        if r["결과"] == "올림":
            줄 += " · 원격 저장소에 올림(커밋 %s)" % r["커밋"][:7] + (" · 원격 끝에만 더했다" if 옛 is None else "")
        elif r["결과"] == "원격 없음":
            줄 += " · 원격 없음 — 커밋하지 않았다"
        else:
            줄 += " · 올리지 못함 — %s(%s)" % (r["까닭"], "이 기기 파일에는 더했다" if 옛 is not None else "이 기기에는 파일이 없다")
        서버._그리기(improve_page(item, {}, items, {"결과줄": 줄}))
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "카드에 잇다 실패 — %s" % (str(e) or type(e).__name__))


def _승격_처리(서버, item, items, form):
    """`POST /p/<이름>/promote` — 확인 값·카드 이름 검사 → 이 기계 카드가 시나리오 없는 아이디어인지 → 상태 줄만 대기로 → 원격 끝 위에 그 파일 하나만 올리기 → 결과 줄."""
    def g(k):
        return (form.get(k) or [""])[0]

    def 보이기(줄, 상태=200):
        if 상태 == 200:
            서버._돌려보내기(줄)
            return
        본문 = '<p>%s</p><p><a href="%s">← 돌아가기</a></p>' % (html.escape(줄), html.escape(서버._돌아갈_곳(), quote=True))
        서버._그리기(FILE_TEMPLATE % {"name": "대기로 올리기", "body": 본문}, 상태)
    try:
        파일 = g("card")
        if g("confirm") != "1" or not re.fullmatch(r"[^/\\\0]+\.md", 파일) or 파일.startswith("."):
            서버.send_error(400, "Bad Request", "확인한 요청이 아니거나 카드 이름이 이상하다")
            return
        경로 = 카드_경로(item["path"], 파일)
        try:
            with open(경로, encoding="utf-8", newline="") as f:
                옛 = f.read()
        except OSError:
            보이기("카드 파일이 이 기기에 없다 — %s" % 파일)
            return
        fm = remote_front_matter(옛) or {}
        if fm.get("상태") != "아이디어":
            보이기("바꾸지 않았다 — %s 은 지금 상태 %s" % (파일, fm.get("상태") or "모름"))
            return
        if fm.get("시나리오"):
            sc = next((x for x in 시나리오들(item["path"]) if x["번호"] == fm["시나리오"]), None)
            상태 = sc["상태"] if sc and not sc["오류"] else None
            if 상태 not in ("확정", "구현 중"):
                보이기("바꾸지 않았다 — %s 은 시나리오 %s 이 승인 전(%s)에 묶여 있다" % (파일, fm["시나리오"], 상태 or "상태 모름"))
                return
        새 = 승격_글(옛)
        if 새 is None:
            보이기("바꾸지 않았다 — 머리말에 상태 줄이 없다")
            return
        try:
            with open(경로, "w", encoding="utf-8", newline="") as f:
                f.write(새)
        except OSError as e:
            보이기("카드 파일을 쓰지 못함 — %s(상태는 그대로)" % e, 500)
            return
        r = 카드_올리기(item["path"], 파일, 승격=True)
        쓰기_뒤_새로읽기(item["path"], r)
        if r["결과"] in ("이미 아이디어 아님", "원격에 없음", "시나리오 승인 전"):
            try:
                with open(경로, "w", encoding="utf-8", newline="") as f:
                    f.write(옛)
            except OSError:
                pass
            줄 = ("올리지 않았다 — 원격 끝에서는 이미 %s(이 기기 파일은 그대로 아이디어)" % r["까닭"] if r["결과"] == "이미 아이디어 아님"
                  else "올리지 않았다 — %s(이 기기 파일은 그대로 아이디어)" % r["까닭"])
        else:
            줄 = "%s 상태 대기" % 파일
            if r["결과"] == "올림":
                줄 += " · 원격 저장소에 올림(커밋 %s)" % r["커밋"][:7]
            elif r["결과"] == "원격 없음":
                줄 += " · 원격 없음 — 커밋하지 않았다"
            else:
                줄 += " · 올리지 못함 — %s(이 기기 파일은 대기로 바뀌어 있다)" % r["까닭"]
        보이기(줄)
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "대기로 올리다 실패 — %s" % (str(e) or type(e).__name__))


def _우선_처리(서버, item, items, form):
    """`POST /p/<이름>/priority` — 확인 값·카드 이름·우선 값 검사(어긋나면 400) → 이 기기 카드가 아이디어·대기·보류인지 → `우선:` 줄만 바꿔 쓰고
    원격 끝 위에 그 파일 하나만 올리기 → 결과 줄. 원격 끝에 카드가 없거나 고를 수 없는 상태면 이 기기 파일을 되돌린다."""
    def g(k):
        return (form.get(k) or [""])[0]

    def 보이기(줄, 상태=200):
        if 상태 == 200:
            서버._돌려보내기(줄)
            return
        본문 = '<p>%s</p><p><a href="%s">← 돌아가기</a></p>' % (html.escape(줄), html.escape(서버._돌아갈_곳(), quote=True))
        서버._그리기(FILE_TEMPLATE % {"name": "우선순위", "body": 본문}, 상태)
    try:
        파일, 값 = g("card"), g("우선")
        if g("confirm") != "1" or not re.fullmatch(r"[^/\\\0]+\.md", 파일) or 파일.startswith((".", "_")) or 값 not in 우선_값:
            서버.send_error(400, "Bad Request", "확인한 요청이 아니거나 카드 이름·우선 값이 이상하다")
            return
        경로 = 카드_경로(item["path"], 파일)
        try:
            with open(경로, encoding="utf-8", newline="") as f:
                옛 = f.read()
        except OSError:
            보이기("카드 파일이 이 기기에 없다 — %s" % 파일)
            return
        fm = remote_front_matter(옛) or {}
        if fm.get("상태") not in 우선_상태:
            보이기("바꾸지 않았다 — %s 은 지금 상태 %s" % (파일, fm.get("상태") or "모름"))
            return
        새 = 우선_글(옛, 값)
        if 새 is None:
            보이기("바꾸지 않았다 — 머리말이 깨졌다")
            return
        try:
            with open(경로, "w", encoding="utf-8", newline="") as f:
                f.write(새)
        except OSError as e:
            보이기("카드 파일을 쓰지 못함 — %s(우선은 그대로)" % e, 500)
            return
        r = 카드_올리기(item["path"], 파일, 우선=값)
        쓰기_뒤_새로읽기(item["path"], r)
        if r["결과"] in ("이미 고를 수 없음", "원격에 없음"):
            try:
                with open(경로, "w", encoding="utf-8", newline="") as f:
                    f.write(옛)
            except OSError:
                pass
            줄 = ("올리지 않았다 — 원격 끝에서는 이미 %s(이 기기 파일은 그대로)" % r["까닭"] if r["결과"] == "이미 고를 수 없음"
                  else "올리지 않았다 — %s(이 기기 파일은 그대로)" % r["까닭"])
        else:
            줄 = "%s 우선 %s" % (파일, 값)
            if r["결과"] == "올림":
                줄 += " · 원격 저장소에 올림(커밋 %s)" % r["커밋"][:7]
            elif r["결과"] == "원격 없음":
                줄 += " · 원격 없음 — 커밋하지 않았다"
            else:
                줄 += " · 올리지 못함 — %s(이 기기 파일은 바뀌어 있다)" % r["까닭"]
        보이기(줄)
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "우선순위를 바꾸다 실패 — %s" % (str(e) or type(e).__name__))


def _한_줄(v):
    """사람이 쓴 한 줄 — 앞뒤 공백을 걷은 글. 비었거나 줄바꿈·제어 글자(줄 구분 문자 포함)가 들었으면 None — 카드 글의 줄 구조를 깨지 못하게."""
    v = v.strip()
    return v if v and not any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in v) else None


def _할일_처리(서버, item, items, form):
    """`POST /p/<이름>/todo-act` — 확인 값·조치(끝냄·미루기·취소)·할 일 카드 이름(`docs/todo/` 바로 아래 .md, 밑줄로 시작하는 틀 제외)·
    입력(끝냄의 결과·취소의 까닭은 한 줄, 미루기는 오늘 뒤 날짜) 검사 → 이 기기 카드가 조치할 수 있는 직접 할 일인지 → 이 기기 파일을 고치고
    원격 끝 위에 같은 조치를 그 파일 하나에만 적용한 커밋을 올린다 → 보던 화면으로 303. 대기로 올리기와 같은 길이다 —
    원격 끝에서 이미 끝·취소였거나 원격에 그 파일이 없으면 이 기기 파일을 되돌린다. 검사에 어긋나면 400 과 까닭이고 아무것도 쓰지 않는다."""
    def g(k):
        return (form.get(k) or [""])[0]

    def 보이기(줄, 상태=200):
        if 상태 == 200:
            서버._돌려보내기(줄)
            return
        본문 = '<p>%s</p><p><a href="%s">← 돌아가기</a></p>' % (html.escape(줄), html.escape(서버._돌아갈_곳(), quote=True))
        서버._그리기(FILE_TEMPLATE % {"name": "할 일", "body": 본문}, 상태)
    try:
        파일, 조치, 오늘 = g("card"), g("act"), dt.date.today().isoformat()
        if g("confirm") != "1" or not re.fullmatch(r"[^/\\\0]+\.md", 파일) or 파일.startswith((".", "_")) or 조치 not in ("끝냄", "미루기", "취소"):
            보이기("확인한 요청이 아니거나 할 일 카드 이름·조치가 이상하다 — 바꾸지 않았다", 400)
            return
        if 조치 == "미루기":
            값 = _date(g("date").strip())
            if 값 is None or 값 <= 오늘:
                보이기("미룰 날짜는 오늘 뒤의 날짜여야 한다 — 바꾸지 않았다", 400)
                return
        else:
            값 = _한_줄(g("text"))
            if 값 is None:
                보이기("%s 한 줄이 비었거나 줄바꿈이 들었다 — 바꾸지 않았다" % ("결과" if 조치 == "끝냄" else "취소 까닭"), 400)
                return
        경로 = 카드_경로(item["path"], 파일, "todo")
        try:
            with open(경로, encoding="utf-8", newline="") as f:
                옛 = f.read()
        except OSError:
            보이기("할 일 카드가 이 기기에 없다 — %s" % 파일, 400)
            return
        fm = remote_front_matter(옛) or {}
        if not 할일_조치_가능(fm):
            보이기("바꾸지 않았다 — %s 은 지금 %s %s" % (파일, fm.get("종류") or "종류 모름", fm.get("상태") or "상태 모름"))
            return
        새 = 할일_글(옛, 조치, 값, 오늘)
        try:
            with open(경로, "w", encoding="utf-8", newline="") as f:
                f.write(새)
        except OSError as e:
            보이기("할 일 카드를 쓰지 못함 — %s(카드는 그대로)" % e, 500)
            return
        r = 카드_올리기(item["path"], 파일, 할일=(조치, 값, 오늘))
        쓰기_뒤_새로읽기(item["path"], r)
        if r["결과"] in ("이미 처리됨", "원격에 없음"):
            with open(경로, "w", encoding="utf-8", newline="") as f:
                f.write(옛)
            줄 = ("올리지 않았다 — 원격 끝에서는 이미 %s(이 기기 파일은 그대로)" % r["까닭"] if r["결과"] == "이미 처리됨"
                  else "올리지 않았다 — %s(이 기기 파일은 그대로)" % r["까닭"])
        else:
            줄 = "%s %s" % (파일, {"끝냄": "끝냄", "미루기": "%s 로 미룸" % 값, "취소": "취소함"}[조치])
            if r["결과"] == "올림":
                줄 += " · 원격 저장소에 올림(커밋 %s)" % r["커밋"][:7]
            elif r["결과"] == "원격 없음":
                줄 += " · 원격 없음 — 커밋하지 않았다"
            else:
                줄 += " · 올리지 못함 — %s(이 기기 파일은 바뀌어 있다)" % r["까닭"]
        보이기(줄)
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "할 일을 적다 실패 — %s" % (str(e) or type(e).__name__))


def _요청_처리(서버, item, items, form):
    """`POST /p/<이름>/card-request` — 확인 값·카드 이름·원격 거울의 그 카드 상태와 단추 종류·(답이면) 정할 것 일치와 고른 안·(고칠 점이면) 검토 상태·돈기계·글을 검사 →
    원격 끝 위에 요청 파일 하나만 올리기 → 보낸 화면으로 303(그 줄이 「요청 보냄」이나 「올리지 못함」을 보인다). 이 기기 파일은 쓰지 않는다.
    검사에 어긋나면 400 과 까닭 줄(보낸 화면으로 돌아가는 고리)이고 아무것도 올리지 않는다."""
    def g(k):
        return (form.get(k) or [""])[0]

    def 보이기(줄, 상태=200):
        본문 = '<p>%s</p><p><a href="%s">← 돌아가기</a></p>' % (html.escape(줄), html.escape(서버._돌아갈_곳(), quote=True))
        서버._그리기(FILE_TEMPLATE % {"name": "카드 요청", "body": 본문}, 상태)
    try:
        파일, 종류 = g("card"), g("kind")
        if g("confirm") != "1" or not re.fullmatch(r"[^/\\\0]+\.md", 파일) or 파일.startswith(".") or 종류 not in ("답", "이어받기", "보류로 두기", "고칠 점"):
            보이기("확인한 요청이 아니거나 카드 이름·종류가 이상하다 — 올리지 않았다", 400)
            return
        그림 = REMOTE.get(os.path.abspath(item["path"])) or {}
        rem = (그림.get("카드") or {}).get(파일)
        if not rem or rem.get("머리말") is None:
            보이기("원격 거울에 그 카드가 없다 — 화면을 다시 열라", 400)
            return
        c = _카드_만들기(파일, rem["title"], rem["머리말"])
        고칠 = None
        if 종류 == "고칠 점":                      # PR 검토 화면 — 보류 카드의 단추가 아니라 검토 카드에 대한 요청이다
            고칠 = g("fix")
            if c["상태"] != "검토":
                보이기("원격 거울에서 그 카드가 검토 상태가 아니다(지금 %s) — 화면을 다시 열라" % (c["상태"] or "모름"), 400)
                return
            if not c["돈기계"].strip():
                보이기("그 카드를 돌던 기기를 모른다 — 올리지 않았다", 400)
                return
            if not 고칠.strip():
                보이기("고칠 점이 비었다 — 올리지 않았다", 400)
                return
        단추 = 단추_종류(c)
        허락 = {"답": ("답하기",), "이어받기": ("이어받기",), "보류로 두기": ("답하기", "이어받기", "보류로 두기")}.get(종류)
        if 허락 is not None and 단추 not in 허락:
            보이기("이 카드에는 그 단추가 없다 — 지금 단추: %s — 화면을 다시 열라" % (단추 or "없음"), 400)
            return
        답 = None
        if 종류 == "답":
            정할 = c["정할것"]
            if g("n") != str(len(정할)):
                보이기("정할 것이 바뀌었다 — 화면을 다시 열라", 400)
                return
            답 = []
            for i, x in enumerate(정할):
                문장 = x.get("정할 것", "")
                if " ".join(g("q%d" % i).split()) != 문장:
                    보이기("정할 것이 바뀌었다 — 화면을 다시 열라", 400)
                    return
                pick = g("pick%d" % i)
                고른 = pick if pick in (x.get("안") or []) or pick in 안_가르기(x)[1] else (" ".join(g("own%d" % i).split()) if pick == "직접 쓰기" else "")
                if not 고른:
                    보이기("고른 안이나 직접 쓴 글이 없다 — %s" % 문장, 400)
                    return
                답.append({"정할 것": 문장, "고른 것": 고른, "덧붙인 말": " ".join(g("note%d" % i).split())})
        번호 = "%s-%s" % (dt.datetime.now().strftime("%Y%m%dT%H%M%S"), os.urandom(3).hex())
        body = {"카드": 파일, "종류": 종류, "번호": 번호, "때": dt.datetime.now().isoformat(timespec="seconds"), "보낸곳": os.uname().nodename}
        if 답 is not None:
            body["답"] = 답
        if 고칠 is not None:
            body["고칠 점"] = 고칠
        r = 카드_올리기(item["path"], 파일, 요청=(종류, json.dumps(body, ensure_ascii=False, indent=1) + "\n"))
        열쇠 = (os.path.abspath(item["path"]), 파일)
        if r["결과"] == "올림":
            요청_못올림.pop(열쇠, None)
            소식 = "요청을 올렸다 — %s %s · %s 가 받기를 기다림" % (파일, 종류, c["돈기계"] or "받을 기기")
        else:
            요청_못올림[열쇠] = {"까닭": "원격 없음" if r["결과"] == "원격 없음" else r["까닭"] or r["결과"], "때": body["때"]}
            소식 = "요청을 올리지 못함 — %s %s · %s" % (파일, 종류, 요청_못올림[열쇠]["까닭"])
        쓰기_뒤_새로읽기(item["path"], r)
        서버._돌려보내기(소식)
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "요청을 올리다 실패 — %s" % (str(e) or type(e).__name__))


def _병합_처리(서버, item, items, form):
    """`POST /p/<이름>/merge` — 확인 값·카드 이름·머리 커밋 모양 → 원격 그림에서 그 카드가 검토인지 → 설정 계정의 토큰 → `gh pr merge <가지> --merge --match-head-commit <머리>` 한 번 → 결과 줄.
    어긋나면 400 과 까닭이고 `gh` 를 병합으로 부르지 않는다. 다시 시도하지 않는다."""
    def g(k):
        return (form.get(k) or [""])[0]

    def 보이기(줄, 상태=200):
        if 상태 == 200:
            서버._돌려보내기(줄)
            return
        본문 = '<p>%s</p><p><a href="%s">← 돌아가기</a></p>' % (html.escape(줄), html.escape(서버._돌아갈_곳(), quote=True))
        서버._그리기(FILE_TEMPLATE % {"name": "병합", "body": 본문}, 상태)
    try:
        파일, 머리 = g("card"), g("head")
        if g("confirm") != "1" or not re.fullmatch(r"[^/\\\0]+\.md", 파일) or 파일.startswith(".") or not re.fullmatch(r"[0-9a-f]{40}", 머리):
            보이기("확인한 요청이 아니거나 카드 이름·머리 커밋이 이상하다 — 병합하지 않았다", 400)
            return
        rem = ((REMOTE.get(os.path.abspath(item["path"])) or {}).get("카드") or {}).get(파일)
        if not rem or (rem.get("머리말") or {}).get("상태") != "검토":
            보이기("원격 거울에서 그 카드가 검토 상태가 아니다 — 화면을 다시 열라", 400)
            return
        env = None
        계정 = _gh_계정(item["path"])
        if 계정:
            토큰 = _토큰(계정)
            if not 토큰:
                보이기("GitHub 계정 %s 의 토큰을 얻지 못함 — 병합하지 않았다" % 계정)
                return
            env = dict(os.environ, GH_TOKEN=토큰)
        자료 = 검토_자료(item["path"], 파일)
        if 자료["오류"] or 자료["상태"] != "OPEN":
            보이기("병합하지 않았다 — %s" % (자료["오류"] or "PR 이 열려 있지 않다(%s)" % 자료["상태"]))
            return
        r = _gh(item["path"], "pr", "merge", "loop/" + 파일.removesuffix(".md"), "--merge", "--match-head-commit", 머리, env=env)
        if r.returncode == 0:
            쓰기_뒤_새로읽기(item["path"], {"결과": "올림"})
            보이기("병합했다 — PR #%s" % 자료["PR"])
        else:
            보이기("병합하지 못함 — %s" % _끝줄(r))
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "병합하다 실패 — %s" % (str(e) or type(e).__name__))


def _완료선언_처리(서버, item, items, form):
    """`POST /p/<이름>/declare` — 확인 값·시나리오 번호 검사 → 원격 끝에서 시나리오 파일과 색인의 상태만 「완료」로 바꾼 커밋 하나를 올리기 → 결과 줄. 이 기기 사본은 쓰지 않는다."""
    def g(k):
        return (form.get(k) or [""])[0]

    def 보이기(줄, 상태=200):
        if 상태 == 200:
            서버._돌려보내기(줄)
            return
        본문 = '<p>%s</p><p><a href="%s">← 돌아가기</a></p>' % (html.escape(줄), html.escape(서버._돌아갈_곳(), quote=True))
        서버._그리기(FILE_TEMPLATE % {"name": "완료 선언", "body": 본문}, 상태)
    try:
        번호 = g("scenario")
        if g("confirm") != "1" or not re.fullmatch(r"SC-\d{2}", 번호):
            보이기("확인한 요청이 아니거나 시나리오 번호가 이상하다 — 올리지 않았다", 400)
            return
        r = 카드_올리기(item["path"], "", 선언=번호)
        쓰기_뒤_새로읽기(item["path"], r)
        if r["결과"] == "올림":
            보이기("%s 완료 선언 — 원격 저장소에 올림(커밋 %s)" % (번호, r["커밋"][:7]))
        elif r["결과"] == "선언 못 함":
            보이기("올리지 않았다 — 원격 끝에서는 지금 %s(확정·구현 중일 때만 선언한다)" % r["까닭"])
        elif r["결과"] == "원격 없음":
            보이기("원격 없음 — 올리지 않았다 %s" % r["까닭"])
        else:
            보이기("올리지 못함 — %s" % r["까닭"])
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "완료 선언 실패 — %s" % (str(e) or type(e).__name__))


def _회고검토_처리(서버, item, items, form):
    """`POST /p/hq/retro-review` — 회고 화면 칸 4 의 「넘김」·「지켜봄」. 검사(확인 값·판정·까닭·출처 모양·주소가 hq) → hq 원격 끝 위에
    검토 기록 한 파일만, 고른 묶음의 미검토 출처마다 한 줄씩 덧붙인 커밋 하나를 올린다 → 결과 한 줄과 회고 화면 고리. 이 기기 사본은 쓰지 않는다.
    검사에서 하나라도 어긋나면 400 과 까닭이고 아무것도 올리지 않는다."""
    esc = html.escape

    def 보이기(줄들, status=200):
        if status == 200:
            서버._돌려보내기(" · ".join(줄들))
            return
        본문 = "".join("<p>%s</p>" % esc(x) for x in 줄들) + '<p><a href="/retro">← %s</a></p>' % esc(화면이름["retro"])
        서버._그리기(FILE_TEMPLATE.replace('<a href="board.html">← 보드</a>', '<a href="/">← %s</a>' % 화면이름["home"]) % {
            "name": esc(화면이름["retro"]), "body": 본문}, status)
    try:
        g = lambda k: (form.get(k) or [""])[0].strip()          # noqa: E731
        까닭, 줄들 = [], []
        if g("confirm") != "1":
            까닭.append("확인한 요청이 아니다 — 화면에서 「올리기」를 눌러 보내라")
        if item["name"] != "hq":
            까닭.append("검토 기록은 hq 에만 쓴다 — 주소의 프로젝트가 %s" % item["name"])
        판정 = g("판정")
        if 판정 not in ("넘김", "지켜봄"):
            까닭.append("판정은 넘김·지켜봄 중 하나여야 한다 — %s" % (판정 or "비었음"))
        출처들 = [x for x in form.get("출처") or [] if x.strip()]
        if not 출처들:
            까닭.append("출처가 없다")
        for x in 출처들:
            칸 = x.split("\x1f")
            if len(칸) != 3 or not all(c.strip() for c in 칸) or not re.fullmatch(r"R-\d+|\d+#\d+", 칸[2].strip()):
                까닭.append("출처 모양이 틀렸다 — 프로젝트·실행 폴더·제안 열쇠 셋이어야 한다")
                continue
            d = {"프로젝트": 칸[0].strip(), "폴더": 칸[1].strip(), "열쇠": 칸[2].strip(), "날": dt.date.today().isoformat(), "판정": 판정 or "지켜봄"}
            for k in ("까닭", "묶음"):
                if g(k):
                    d[k] = g(k)
            틀림 = 검토_줄_검사(d) if 판정 in ("넘김", "지켜봄") else ""
            if 틀림:
                까닭.append(틀림)
            줄들.append(검토_줄_글(d))
        if 까닭:
            보이기(list(dict.fromkeys(까닭)), 400)
            return
        r = 카드_올리기(item["path"], 검토_경로, 덧붙이기=줄들)
        if not 쓰기_뒤_새로읽기(item["path"], r, ("retro",)):
            회고_반영중.update(dict.fromkeys(출처들, time.monotonic()))
        if r["결과"] == "올림":
            보이기(["검토 기록에 %d줄을 원격 저장소에 올림(커밋 %s)" % (len(줄들), r["커밋"][:7])])
        elif r["결과"] == "원격 없음":
            보이기(["원격 없음 — 올리지 않았다"])
        else:
            보이기(["올리지 못함 — %s" % r["까닭"]])
    except Exception as e:                              # noqa: BLE001
        서버.send_error(500, "Internal Error", "회고 판정 실패 — %s" % (str(e) or type(e).__name__))


_쓰기_잠금 = threading.Lock()
쓰기_소식 = {}               # {돌아갈 주소: 결과 한 줄} — 쓰기 뒤 303 으로 돌아간 화면이 처음 그려질 때 한 번 보이고 지운다
쓰기_길 = {"make-card": _카드만들기_처리, "promote": _승격_처리, "link-card": _잇기_처리, "card-request": _요청_처리,
       "merge": _병합_처리, "declare": _완료선언_처리, "retro-review": _회고검토_처리, "todo-act": _할일_처리,
       "priority": _우선_처리}      # 보드가 파일을 바꾸는 길의 유일한 목록


class 보드서버(작업파일서버):
    """`/` 첫 화면, `/p/<이름>/…` 그 프로젝트 보드와 카드 화면. 요청마다 그 자리에서 그린다. 파일을 쓰는 길은 회고 화면의 「넘김」·「지켜봄」(`POST /p/hq/retro-review`, 회고 검토 기록에 줄을 덧붙여 판정한 묶음을 보관함으로)과 「병합」(`POST /p/<이름>/merge`)·「완료 선언」(`POST /p/<이름>/declare`)·직접 할 일 카드의 「끝냄」·「미루기」·「할 일 취소」(`POST /p/<이름>/todo-act`)와 카드 상세의 「우선순위」 바꾸기(`POST /p/<이름>/priority`)를 더한 아홉이고 — 「카드로 만들기」
    (`POST /p/<이름>/make-card`)·「대기로 올리기」(`POST /p/<이름>/promote`)·「이 카드에 잇기」(`POST /p/<이름>/link-card`)·내 할 일의 「답 보내고 이어받기」·「이어받기」·「보류로 두기」와 PR 검토 화면의 「고칠 점 보내고 이어받기」(`POST /p/<이름>/card-request`) 넷이고, 이 기계(127.0.0.1)의 보드 화면이 보낸 요청만 받는다."""
    extra = None

    def end_headers(self):
        self.send_header(BOARD_HEADER, "1")
        super().end_headers()

    def parse_request(self):
        """모든 요청(읽기·쓰기·그 밖의 방법)의 첫 관문 — Tailscale 자리로 온 요청은 `테일넷_허락` 을 지나야 처리한다. 127.0.0.1 서버는 그대로."""
        if not super().parse_request():
            return False
        호스트들 = getattr(self.server, "테일넷_호스트", None)
        if 호스트들 is None:
            return True
        try:
            ok, why = 테일넷_허락(self.client_address[0], self.headers, 호스트들)
        except Exception:                             # noqa: BLE001 — 판단이 서지 않으면 거절
            ok, why = False, "확인 중 오류"
        if not ok:
            self.close_connection = True
            self.send_error(403, "Forbidden", why)
        return ok

    def _그리기(self, page, status=200, 틀=None):
        """HTML 화면의 유일한 출구 — 왼쪽 사이드바를 씌워 보낸다. `틀` = (items, rows, turns) 이미 계산한 것, 없으면 여기서 읽는다.
        사이드바를 못 그려도 본문은 보낸다(최소 사이드바)."""
        path = urllib.parse.urlsplit(self.path).path
        try:
            if 틀 is None:
                items, _ = _보는목록(self.extra)
                rows = [project_row(p) for p in items]
                틀 = (items, rows, my_turns(rows, all_turns(items)))
            nav = render_shell(*틀, path)
        except Exception:
            nav = 최소_사이드바(path)
        page = with_shell(page, nav)
        소식 = 쓰기_소식.pop(self.path, "") if self.command == "GET" else ""
        if 소식:
            page = page.replace('<div class="page">', '<div class="page"><p class="flash" role="status">%s</p>' % html.escape(소식), 1)
        data = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _돌아갈_곳(self):
        """쓰기 뒤 돌아갈 이 보드 안 주소 — 보낸 화면(`Referer`)의 경로와 쿼리(탭 포함). 이 보드 자리가 아니거나 없으면 첫 화면."""
        u = urllib.parse.urlsplit(self.headers.get("Referer") or "")
        if u.scheme != "http" or u.netloc != self.headers.get("Host") or not u.path.startswith("/") or u.path.startswith("//"):
            return "/"
        return u.path + ("?" + u.query if u.query else "")

    def _돌려보내기(self, 소식=""):
        """쓰기 결과를 보던 화면으로 303 — `소식` 은 그 화면을 처음 다시 그릴 때 맨 위에 한 번 보인다(`쓰기_소식`)."""
        곳 = self._돌아갈_곳()
        if 소식:
            쓰기_소식[곳] = 소식
        self.send_response(303)
        self.send_header("Location", 곳)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        _요청길.중 = True                                  # 쓰기 처리 길도 화면 요청과 같이 `ps` 를 띄우지 않는다(`_요청_중`)
        try:
            self._POST()
        finally:
            _요청길.중 = False

    def _POST(self):
        ok, why = 쓰기_허락(self.client_address[0], self.headers, self.server.server_address[1], getattr(self.server, "테일넷_호스트", None))
        if not ok:
            self.close_connection = True
            self.send_error(403, "Forbidden", why)
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > 쓰기_상한:
            self.close_connection = True
            self.rfile.read(max(0, min(n, 1 << 20)))
            self.send_error(413, "Payload Too Large", "본문은 64KB 까지")
            return
        body = self.rfile.read(n).decode("utf-8", "replace")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/x-www-form-urlencoded":
            self.send_error(415, "Unsupported Media Type", "양식 본문만 받는다")
            return
        m = re.fullmatch(r"/p/([^/]+)/([^/]+)", urllib.parse.urlsplit(self.path).path)
        items, _ = _보는목록(self.extra)
        item = next((p for p in items if m and p["name"] == urllib.parse.unquote(m.group(1))), None)
        if item is None or urllib.parse.unquote(m.group(2)) not in 쓰기_길:
            self.send_error(404, "Not Found", "쓰는 길이 아니다")
            return
        with _쓰기_잠금:                                 # 쓰기는 한 번에 하나 — 검사는 잠금 밖, 읽기는 잠금과 무관
            쓰기_길[urllib.parse.unquote(m.group(2))](self, item, items, urllib.parse.parse_qs(body, keep_blank_values=True))

    def _plan_문서(self, item, name, 폴더="plan"):
        """`docs/<폴더>/<name>` 을 카드 본문처럼 그려 낸다(폴더는 plan 또는 todo). 이름에 `/`·`\\`·`..` 이 들거나 .md 가 아니거나 파일이 없으면 404 — 폴더 밖 글은 나오지 않는다."""
        plan = os.path.realpath(os.path.join(item["path"], "docs", 폴더))
        path = os.path.realpath(os.path.join(plan, name))
        if (not name.endswith(".md") or any(x in name for x in ("/", "\\")) or ".." in name
                or os.path.dirname(path) != plan or not os.path.isfile(path)):
            self.send_error(404, "Not Found", "그런 문서 없음")
            return
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        if 폴더 == "plan" and _시나리오이름.match(name) and not (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("원본") or [""])[0]:
            try:                                          # 정리 화면 — 읽지 못한 시나리오이거나 그리기가 실패하면 아래 원문 그리기로 간다
                cards, scenarios, _, _ = _읽기(item, 합치기=True)
                s = next((x for x in scenarios if x["file"] == name), None)
                page = render_scenario(item, cards, scenarios, s, text) if s and not s["오류"] else None
            except Exception:                             # noqa: BLE001
                page = None
            if page is not None:
                self._그리기(page)
                return
        try:
            shown = render_todo_card(item["name"], name, text, dt.date.today().isoformat()) if 폴더 == "todo" else 본문_그리기(text)
        except Exception:                                # 그리기가 무엇으로 실패하든 원문이 보인다
            shown = "<pre>%s</pre>" % html.escape(text)
        page = FILE_TEMPLATE % {"name": html.escape(name), "body": shown}
        self._그리기(page.replace('href="board.html"', 'href="../board.html"', 1))

    def do_GET(self):
        _마감.때 = time.monotonic() + 뒤_기다림
        _요청길.중 = True
        try:
            self._GET()
        finally:
            _마감.때 = None
            _요청길.중 = False

    def _GET(self):
        path = urllib.parse.urlsplit(self.path).path
        items, err = _보는목록(self.extra)
        if path == "/search":
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            계산 = lambda: search(items, qs)
            시작 = time.monotonic()
            cond = _조건(qs)[0]
            # 찾을 것이 없는 화면(쿼리 없음, `p`·`kind` 만)은 git 을 부르지 않는다 — 잠깐저장의 열쇠도 git 을 읽는다
            결과, 까닭 = _잠깐저장("search", items, qs, 계산) if cond["낱말"] or _거르개_글(cond) else 계산()
            걸린 = time.monotonic() - 시작
            if (qs.get("as") or [""])[0] == "json":
                data = search_json(items, 결과, 까닭, _조건(qs)[0]["낱말"]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self._그리기(render_search(qs, 결과, 까닭, 걸린, [p["name"] for p in items]))
            return
        if path == "/machine-state.json":
            data = json.dumps(이기기 or {"기기": 이_기기_이름(items), "까닭": "아직 모으지 않음"}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/improve":
            self._그리기(improve_all_page(items))
            return
        if path == "/cards":
            보기 = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("보기") or [""])[0]
            if 보기 not in 카드_보기:
                self._그리기(render_cards(보기, [], ["보기는 진행·대기·병합·멈춤·보류 중 하나"]), status=404)
                return
            rows = [project_row(p) for p in items]
            병합줄, 모름 = _이번주_병합(items, dt.date.today()) if 보기 == "병합" else (None, 0)
            덧 = ["%s: 못 읽음 — %s" % (r["name"], r["까닭"]) for r in rows if r["까닭"]] + (["원격 모름 %d곳" % 모름] if 병합줄 is not None and 모름 else [])
            self._그리기(render_cards(보기, 카드_목록(rows, 보기, 병합줄, dt.datetime.now()), 덧), 틀=(items, rows, my_turns(rows, all_turns(items))))
            return
        if path == "/signals":
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            qs = _비용품질_인자(qs)                                  # period 가 이기고, 아무것도 없으면 이번 주 — 읽기에는 날짜로 풀어 넘겨 캐시 열쇠에 날짜가 든다
            try:
                (결과, 까닭), 낡음 = _비용품질("signals", items, qs)
            except 계산중:
                (결과, 까닭), 낡음 = ([], 처음_계산중), None
            self._그리기(render_signals(qs, copy.deepcopy(결과), 까닭, 낡음))
            return
        if path == "/retro/text":
            글 = 회고_원문(items, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
            if 글 is None:
                self.send_error(404, "Not Found", "그런 회고 원문 없음")
                return
            data = 글.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/retro":
            qs = _비용품질_인자(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
            try:
                (자료, 까닭), 낡음 = _비용품질("retro", items, qs)
            except 계산중:
                (자료, 까닭), 낡음 = (_회고_빈것(items, qs), 처음_계산중), None
            self._그리기(render_retro(qs, copy.deepcopy(자료), 까닭, 낡음))
            return
        if path == "/timeline":
            시작, 끝, 까닭 = timeline_period(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query), dt.date.today(), 2)
            now = dt.datetime.now()
            쿼리 = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            고른, 카드, 프로젝트 = ((쿼리.get(k) or [""])[0].strip() for k in ("sc", "card", "p"))
            # 진행 중 구간의 끝이 now 라 열쇠에 분 단위로 넣는다 — 같은 분 안에서만 재사용(막대 끝이 최대 59초 늦을 수 있다)
            with 뒤_살핌() as 모은:
                막대 = _잠깐저장("timeline", items, {"시작": 시작, "끝": 끝, "분": now.strftime("%Y-%m-%d %H:%M")}, lambda: read_timeline(items, 시작, 끝, now))
            self._그리기(render_timeline(막대, 시작, 끝, now, 까닭, 고른, 카드, 프로젝트).replace("<main>", "<main>" + 살핌_줄(모은), 1))
            return
        if path == "/map":
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            고른, sc = ((qs.get(k) or [""])[0].strip() for k in ("p", "sc"))
            rows = [project_row(p) for p in items]
            item = next((i for i in items if i["name"] == 고른), None) or (items[0] if items else None)
            오류 = "보는 목록에 없는 프로젝트 — %s" % 고른 if 고른 and item is not None and item["name"] != 고른 else ""
            cards = rows[items.index(item)]["카드"] if item is not None else []
            자료 = 모양 = None
            with 뒤_살핌() as 모은:
                try:
                    if item is not None:
                        자료 = 지도_자료(item["path"])[0]
                        모양 = 지도_모양(자료, cards)
                except 계산중:
                    pass
                except Exception as e:                       # noqa: BLE001 — 문서를 못 읽어도 화면은 뜬다
                    오류 = "시나리오 문서를 읽지 못했다 — %s" % (str(e) or type(e).__name__)
            self._그리기(render_map(item, items, 모양, 자료, sc, cards, 살핌_글(모은), 오류), 틀=(items, rows, my_turns(rows, all_turns(items))))
            return
        if path == "/work":
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            고른, 기기 = ((qs.get(k) or [""])[0].strip() for k in ("p", "m"))
            rows = [project_row(p) for p in items]                    # 카드는 요청마다 새로 읽는다(전체 현황과 같다)
            지도들 = {}
            with 뒤_살핌() as 모은:
                for i in items:
                    try:
                        지도들[i["name"]] = {x["번호"]: x for x in 지도_자료(i["path"])[0]["시나리오"]}
                    except Exception:                                # noqa: BLE001 — 못 읽은 프로젝트는 요소 종류를 모르는 채로 가른다
                        pass
            self._그리기(render_work(items, 작업_자료(items, rows, 지도들=지도들), 고른, 기기, 낡음글=살핌_글(모은)),
                         틀=(items, rows, my_turns(rows, all_turns(items))))
            return
        if path == "/workflow":
            today = dt.date.today()
            사건, 오류, 읽은 = [], [], 0
            회고 = None
            with 뒤_살핌() as 모은:
                for i in items:
                    try:
                        사건 += 멈춤_사건(i["path"])[0]
                        읽은 += 1
                    except 계산중:
                        pass
                    except Exception as e:                           # noqa: BLE001
                        오류.append("%s: 멈춘 기록을 못 읽음 — %s" % (i["name"], str(e) or type(e).__name__))
                try:
                    (회고, 까닭), _ = _비용품질("retro", items, _비용품질_인자({"period": ["30"]}))
                    오류 += list(회고.get("오류") or []) + ([까닭] if 까닭 else [])
                except 계산중:
                    회고 = None
                except Exception as e:                               # noqa: BLE001
                    회고 = None
                    오류.append("회고 자료를 못 읽음 — %s" % (str(e) or type(e).__name__))
            개선 = 개선_자료(사건, today) if 읽은 or not items else None
            self._그리기(render_workflow(items, 개선, 회고, 변경_줄들(items, (회고 or {}).get("변경", {}).get("줄"), today), 살핌_글(모은), 오류))
            return
        if path in ("/", "/todo"):
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            tab = (qs.get("tab") or [""])[0]
            rows = [project_row(p) for p in items]                    # 카드·사람 차례는 요청마다 새로 읽는다 — 결정 화면이 낡은 값을 보이지 않게
            turns = my_turns(rows, all_turns(items))
            처음_본_정리(turns)                                         # 풀린 항목의 처음 본 때를 지운다 — 전체 목록을 읽은 이 자리에서만
            if path == "/todo" or tab in ("old", "done"):              # 옛 주소 `/?tab=old`·`/?tab=done` 은 내 할 일 화면을 그대로 낸다
                고른 = (qs.get("p") or [""])[0]
                self._그리기(render_todo(rows, turns, err, read_resolved(items), 프로젝트=고른, tab=tab,
                                         알림=시스템_알림(items, rows, 프로젝트=고른)), 틀=(items, rows, turns))
                return
            with 뒤_살핌() as 모은:
                기계 = read_machines(items, rows, *timeline_period(qs, dt.date.today())[:2], dt.datetime.now())
            self._그리기(render_home(rows, turns, err, machines=살핌_줄(모은) + render_machine_pills(기계, 기기_전체_상태()) + render_unpushed(items),
                                     병합=week_merges(items, dt.date.today()), feed=_홈_피드(items, rows, qs)), 틀=(items, rows, turns))
            return
        name, _, sub = path[3:].partition("/") if path.startswith("/p/") else ("", "", "")
        item = next((p for p in items if p["name"] == urllib.parse.unquote(name)), None)
        if item is None:
            self.send_error(404, "Not Found", "보는 목록에 없는 프로젝트")   # 상태 줄은 latin-1 이라 한글은 본문 설명으로
            return
        if sub in ("", "board.html"):
            try:
                cards, scenarios, todo, turns = _읽기(item, 합치기=True)
            except OSError as e:
                self.send_error(500, "Internal Error", str(e))
                return
            turns = [{**t, "열어 볼 곳": _서버_고리(t["열어 볼 곳"])} for t in _알림결과(item["path"], turns)]
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            반려된, 까닭 = None, ""
            if (qs.get("반려") or [""])[0] == "1":              # 반려 칩 — 커밋 이력의 반려 판정이 있었던 카드만(검색의 반려 거르기와 같은 읽기)
                try:
                    커밋 = _커밋들(item["path"])
                    반려된 = {c["file"] for c in cards if any(x[3] and os.path.splitext(c["file"])[0] in x[2] for x in 커밋)}
                except Exception:                              # noqa: BLE001
                    까닭 = "반려 이력을 읽지 못해 거르지 않았다"
            page = render_html(cards, item["name"], 10, scenarios, turns,
                               os.path.join(item["path"], "docs", "plan"),
                               경보_알림결과(item["path"], stalled_alarms(item, cards, REMOTE.get(os.path.abspath(item["path"])))),
                               단추=True, 거르개={"qs": qs, "반려된": 반려된, "까닭": 까닭})
            feed = _피드_구역([item], [{"까닭": "", "카드": cards}], qs, item["name"], 폼=False)
            전체 = [project_row(p) for p in items]                    # 첫 화면에서 옮겨 온 것 — 이 프로젝트의 칸별 수, 보는 목록 전체의 기계 현황
            행 = 전체[items.index(item)]
            시작, 끝, 까닭 = timeline_period(qs, dt.date.today())
            with 뒤_살핌() as 모은:
                기계 = 살핌_줄(모은) + render_machines(read_machines(items, 전체, 시작, 끝, dt.datetime.now()), 시작, 끝, 까닭)
            줄 = ('<p class="meta">%s · 사람 차례 %d · 마지막 움직임 %s</p>'
                 % (html.escape(" · ".join("%s %d" % (c, n) for c, n in 행["수"].items())), 행["차례 수"], html.escape(행["마지막 움직임"])))
            page = page.replace("</body>", '<details class="extra"><summary>칸별 수 · 기기 현황 · 최근 활동</summary>%s</details>' % (줄 + 기계 + feed) + "</body>", 1)
            self._그리기(page)
            return
        if sub == "features":
            try:
                cards, scenarios, _, _ = _읽기(item, 합치기=True)
            except OSError as e:
                self.send_error(500, "Internal Error", str(e))
                return
            self._그리기(render_features(item, items, cards, scenarios))
            return
        if sub == "graph":
            try:
                cards, scenarios, _, _ = _읽기(item, 합치기=True)
            except OSError as e:
                self.send_error(500, "Internal Error", str(e))
                return
            self._그리기(render_relmap(item, items, 연관_자료(item["path"], cards, scenarios, read_featuremap(item["path"])),
                                       urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)))
            return
        if sub == "review":
            카드 = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("card") or [""])[0]
            if not re.fullmatch(r"[^/\\\0]+\.md", 카드) or 카드.startswith("."):
                self.send_error(404, "Not Found", "검토할 카드 이름이 이상하다")
                return
            제목, 상태 = _카드_상태_제목(item, 카드)
            머리 = _카드_머리(item, 카드)
            self._그리기(render_review(item, 카드, 제목, 상태, 검토_자료(item["path"], 카드),
                                       돈기계=머리.get("돈기계", ""), 요청결과=_머리말_json(머리.get("요청결과"), dict) or None,
                                       요청=보낸_요청(item["path"], 카드, 머리.get("돈기계", ""))))
            return
        if sub == "improve":
            self._그리기(improve_page(item, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query), items))
            return
        card_file = urllib.parse.unquote(sub)
        if card_file.startswith("plan/"):                          # 끝 보고·시나리오 문서 — `docs/plan/` 안의 .md 만, 카드 본문처럼
            self._plan_문서(item, card_file[len("plan/"):])
            return
        if card_file.startswith("todo/"):                          # 할 일 카드 — `docs/todo/` 안의 .md 만
            self._plan_문서(item, card_file[len("todo/"):], "todo")
            return
        if card_file.endswith(".md") and "/" not in card_file:     # 카드 고리 — 상세 화면. 폴더 밖 주소는 아래로 간다
            try:
                cards, scenarios, _, turns = _읽기(item, 합치기=True)
            except OSError as e:
                self.send_error(500, "Internal Error", str(e))
                return
            card = next((c for c in cards if c["file"] == card_file), None)
            if card is None:
                self._그리기(_없는_카드(card_file), 404)
                return
            remote = ((REMOTE.get(os.path.abspath(item["path"])) or {}).get("카드") or {}).get(card_file) or {}
            fm = remote.get("머리말") if card.get("출처") == "원격" else None
            본문 = None
            끝 = (REMOTE.get(os.path.abspath(item["path"])) or {}).get("끝")
            if card.get("출처") == "원격" and 끝:         # 본문도 머리말과 같은 끝에서 — 거울의 로컬 `cat-file`, 원격에는 닿지 않는다
                if not os.path.isdir(_거울_경로(item["path"])):
                    본문 = ("못읽음", "거울 폴더가 없음")
                else:
                    글 = _카드_내용들(item["path"], [(끝, card_file)]).get((끝, card_file))
                    본문 = 글 if 글 is not None else ("못읽음", "거울의 원격 끝에 그 카드 글이 없음")
            self._그리기(render_card_detail(item, card, cards, scenarios, read_card_history(item["path"], card_file), fm,
                                            read_size_medians(item, cards, card), read_card_review(item["path"], card_file),
                                            _원격_웹(item["path"]), 본문,
                                            next((t for t in turns if t["열쇠"] in ("멈춤:" + card_file, "사람이 병합할 PR:" + card_file)), None)))
            return
        self.directory = os.path.join(item["path"], "docs", "backlog")
        self.path = "/" + sub
        super().do_GET()


def serve(backlog=None, project=None, port=0):
    """보드 서버 하나를 127.0.0.1 에 연다. (주소, 서버) 또는 (None, None).

    project 를 주면 그 프로젝트는 보는 목록에 없어도 내보내고 주소는 그 프로젝트 보드다.
    자리가 막혔으면 다른 번호를 보지 않는다. backlog 는 옛 부름 모양을 위해 받을 뿐 쓰지 않는다."""
    extra = {"name": _이름(project), "path": project, "표시": []} if project else None
    handler = type("보드서버", (보드서버,), {"extra": extra})
    httpd = _서버_열기("127.0.0.1", port, handler)
    if not httpd:
        return None, None
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % httpd.server_address[1]
    return (base + _주소(extra["name"]) + "board.html" if extra else base + "/"), httpd


def _서버_열기(주소, port, handler):
    """`주소:port` 에 묶은 서버(아직 돌리지 않음) 또는 None. 테일넷 서버도 이것으로 연다 — 그때 `테일넷_호스트` 를 붙인다."""
    try:
        # 요청마다 스레드 — 아무것도 안 보내는 연결이 서버를 붙잡지 않는다. 시험이 TCPServer 를 바꿔치기하므로 호출 때 만든다.
        서버클래스 = type("스레드서버", (socketserver.ThreadingMixIn, socketserver.TCPServer), {"daemon_threads": True, "request_queue_size": 64})   # 기본 5 는 동시 요청 여섯에 연결이 끊긴다
        httpd = 서버클래스((주소, port), handler, bind_and_activate=False)
        httpd.allow_reuse_address = True    # 방금 내린 서버의 닫힌 연결(TIME_WAIT)이 남아도 같은 자리에 다시 묶인다
        try:
            httpd.server_bind()
            httpd.server_activate()
        except OSError:
            httpd.server_close()
            raise
    except OSError:
        return None
    return httpd


def who_holds(port):
    """고정 자리를 쓰는 프로그램을 알리는 글 한 줄."""
    알림 = "127.0.0.1:%d 을 다른 프로그램이 쓰고 있다 — " % port
    try:
        r = subprocess.run(["lsof", "-nP", "-iTCP:%d" % port, "-sTCP:LISTEN", "-Fpc"],
                           capture_output=True, text=True, timeout=5)
        f = {l[0]: l[1:] for l in r.stdout.splitlines() if l[:1] in "pc"}
        if f.get("p"):
            return 알림 + "%s (프로세스 %s)" % (f.get("c", "이름 모름"), f["p"])
    except (OSError, subprocess.SubprocessError, AttributeError):
        pass
    return 알림 + "무엇이 쓰는지 알아내지 못했다"


def _보드인가(port):
    """고정 자리에서 우리 보드가 답하는가 — 응답 머리 표시로 가린다."""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        conn.request("GET", "/")
        return conn.getresponse().getheader(BOARD_HEADER) == "1"
    except (OSError, http.client.HTTPException):
        return False


def 상주(project=None, every=10):
    """보드 서버를 띄우고 every 초마다 모든 프로젝트의 사람 차례를 알린다. 자리가 막혔으면 알리고 1."""
    extra = {"name": _이름(project), "path": project, "표시": []} if project else None
    원격_불러오기(_보는목록(extra)[0])         # 첫 원격 확인 전에도 마지막 그림으로 시작한다
    이기기_불러오기()
    다른기기_불러오기()
    뒤_옛폴더_지우기()
    threading.Thread(target=데우기, args=(_보는목록(extra)[0],), name="데우기", daemon=True).start()   # 첫 원격 바퀴를 기다리지 않고 마지막 그림으로 데운다
    url, httpd = serve(project=project, port=PORT_BASE)
    if not httpd:
        print(who_holds(PORT_BASE))
        return 1
    print(url, flush=True)
    stop = threading.Event()
    threading.Thread(target=원격바퀴, args=(extra, stop), name="원격바퀴", daemon=True).start()
    threading.Thread(target=테일넷바퀴, args=(stop, httpd), name="테일넷바퀴", daemon=True).start()
    try:
        while True:
            all_turns(_보는목록(extra)[0], sync=True)
            time.sleep(every)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        테일넷_닫기()
        httpd.shutdown()
        httpd.server_close()
    return 0


def _launchctl(args):
    """launchctl 한 번 — (종료 코드, 오류 글). 시험이 바꿔 끼운다."""
    try:
        r = subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=30)
        return r.returncode, (r.stderr or r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def _상주_등록(domain, path):
    """로그인 항목 등록 — (종료 코드, 오류 글). `bootout` 은 앞 서비스가 다 내려가기 전에 돌아오므로, 오류 5 면 잠깐 기다렸다 다시 한다."""
    for 남은 in reversed(range(등록_시도)):
        rc, err = _launchctl(["bootstrap", domain, path])
        if rc != 5 or not 남은:
            break
        time.sleep(등록_간격)
    return rc, err


def _상주_PATH():
    """등록 파일에 적을 PATH — 켜는 순간의 PATH 에 지금 파이썬의 폴더가 빠져 있으면 앞에 더한다. launchd 의 기본 PATH 는 gh 가 있는 폴더를 담지 않는다."""
    경로 = os.environ.get("PATH") or os.defpath
    폴더 = os.path.dirname(sys.executable)
    return 경로 if 폴더 in 경로.split(os.pathsep) else 폴더 + os.pathsep + 경로


def 상주_켜기():
    """로그인 항목 파일 하나를 쓰고 등록한다 — 지금 이 board.py 를 가리킨다. 다시 켜면 경로를 덮어쓴다."""
    path = os.path.join(LAUNCH_DIR, LAUNCH_LABEL + ".plist")
    os.makedirs(LAUNCH_DIR, exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump({"Label": LAUNCH_LABEL, "ProgramArguments": [sys.executable, os.path.abspath(__file__), "--상주"],
                       "RunAtLoad": True, "KeepAlive": True,
                       "EnvironmentVariables": {"PATH": _상주_PATH()}}, f)
    domain = "gui/%d" % os.getuid()
    _launchctl(["bootout", "%s/%s" % (domain, LAUNCH_LABEL)])      # 이미 있으면 내린다 — 없어서 실패해도 무방
    rc, err = _상주_등록(domain, path)
    if rc:
        print("로그인 항목을 등록하지 못했다: %s" % err)
        return 1
    print("켰다 — 로그인 때 보드가 뜬다: %s" % path)
    return 0


def 상주_끄기():
    """떠 있는 것을 내리고 로그인 항목 파일을 지운다."""
    _launchctl(["bootout", "gui/%d/%s" % (os.getuid(), LAUNCH_LABEL)])
    try:
        os.remove(os.path.join(LAUNCH_DIR, LAUNCH_LABEL + ".plist"))
    except FileNotFoundError:
        pass
    print("껐다")
    return 0


def 따라가기(project):
    """새 서버를 띄우지 않고 보드 주소를 알린다. 고정 자리가 비어 있으면 모든 프로젝트를 보는 서버를 띄운다."""
    if not _보드인가(PORT_BASE):
        return 상주(project)
    print("http://127.0.0.1:%d%sboard.html" % (PORT_BASE, _주소(_이름(project))))
    if not any(os.path.abspath(p["path"]) == project for p in watched_projects()[0]):
        print("보는 목록에 없다 — 보기 목록에 올리면 보인다(%s)" % LIST_FILE)
    return 0


def _알림결과(project, turns):
    """저장 목록의 알림 실패 표시만 붙인다 (쓰지 않는다)."""
    try:
        with open(os.path.join(HUMAN_DIR, os.path.basename(os.path.abspath(project)) + ".json"), encoding="utf-8") as f:
            old = json.load(f)
        for t in turns:
            t["알림"] = old.get(t["열쇠"], {}).get("알림")
    except (OSError, ValueError, AttributeError):
        pass
    return turns


def write_once(backlog, project, every=0, turns_out=None):
    cards = read_cards(backlog)
    scenarios = read_scenarios(os.path.join(project, "docs", "plan"))
    turns = human_turns(cards, scenarios, project, read_todo_cards(os.path.join(project, "docs", "todo")))
    # 알림·저장·기록은 따라가기에서만 — 한 번 찍기는 보이기만 한다. 마지막 한 번(every=0)도 건드리지 않는다.
    turns = sync_turns(project, turns) if every else _알림결과(project, turns)
    out = os.path.join(backlog, "board.html")
    item = next((p for p in watched_projects()[0] if os.path.abspath(p["path"]) == os.path.abspath(project)),
                {"name": os.path.basename(project), "path": project, "기기": ""})
    # 정적 화면은 원격을 읽지 않으므로 이 기계 경보만 — 합친 카드의 「출처」를 이 기계로 채우려고 그림 없이 합친다
    alarms = 경보_알림결과(project, stalled_alarms(item, merge_cards(cards, None, item.get("기기", "")), None))
    with open(out, "w", encoding="utf-8") as f:
        f.write(render_html(cards, os.path.basename(project), every, scenarios, turns,
                              os.path.join(project, "docs", "plan"), alarms))
    if turns_out is not None:
        turns_out[:] = turns
    return cards, out


def 회고검토_채우기(입력, 저장소="."):
    """`--회고검토-채우기 <입력.json> [저장소]` — 입력 JSON 배열의 항목마다 검토 기록 한 줄을 그 저장소 `docs/retro/reviewed.jsonl` 끝에 덧붙인다.
    항목 하나라도 틀리면 한 줄도 쓰지 않고 틀린 항목 번호와 까닭을 찍고 1. 커밋·push 는 하지 않는다(사람이나 세션이 한다)."""
    try:
        with open(입력, encoding="utf-8") as f:
            항목들 = json.load(f)
    except (OSError, ValueError) as e:
        print("입력을 읽지 못함 — %s" % e)
        return 1
    if not isinstance(항목들, list):
        print("입력은 JSON 배열이어야 한다")
        return 1
    틀림 = [(i, 검토_줄_검사(d)) for i, d in enumerate(항목들, 1)]
    틀림 = [(i, 까닭) for i, 까닭 in 틀림 if 까닭]
    if 틀림:
        for i, 까닭 in 틀림:
            print("항목 %d: %s" % (i, 까닭))
        print("아무것도 쓰지 않았다")
        return 1
    경로 = os.path.join(저장소, 검토_경로)
    os.makedirs(os.path.dirname(경로), exist_ok=True)
    옛 = ""
    if os.path.exists(경로):
        with open(경로, encoding="utf-8") as f:
            옛 = f.read()
    with open(경로, "a", encoding="utf-8") as f:
        f.write(("\n" if 옛 and not 옛.endswith("\n") else "") + "".join(검토_줄_글(d) + "\n" for d in 항목들))
    print("%d줄을 덧붙였다 — %s" % (len(항목들), 경로))
    return 0


HELP = """사용법: python3 board.py [프로젝트 경로] [--따라가기]
        python3 board.py --연결 [프로젝트 경로] [--배차] [--기기 이름]
        python3 board.py --회고검토-채우기 <입력.json> [저장소]
        python3 board.py --상주 | --상주-켜기 | --상주-끄기 | --테일넷-기기

작업 보드. 옵션이 없으면 터미널에 칸반을 찍고 docs/backlog/board.html 을 쓴다.

  프로젝트 경로       볼 프로젝트 폴더 (없으면 지금 폴더)
  --따라가기          이 기계의 보드 주소를 알린다 (보드 서버가 없으면 띄운다)
  --연결              프로젝트의 원격을 읽어 연결을 확인하고 보는 목록에 올린다
  --배차              --연결 에 붙이면 배차 목록에도 올린다
  --기기 이름         --연결 에 붙여 그 프로젝트를 돌리는 기기 이름을 적는다
  --회고검토-채우기   입력 JSON 의 검토 기록을 저장소 docs/retro/reviewed.jsonl 끝에 덧붙인다
  --상주              모든 프로젝트를 보는 보드 서버를 띄우고 사람 차례를 알린다
  --상주-켜기         로그인 때 보드 서버가 뜨게 하는 항목을 쓴다
  --상주-끄기         로그인 자동 실행 항목을 내리고 지운다
  --테일넷-기기       같은 Tailscale 사용자의 기기와 고정 값을 찍는다
  -h, --help          이 사용법을 찍고 끝난다 (아무 일도 하지 않는다)"""


def main(argv):
    argv = list(argv)
    if "-h" in argv or "--help" in argv:
        print(HELP)
        return 0
    if "--연결" in argv:
        rest = [x for x in argv if x != "--연결"]
        배차 = "--배차" in rest
        rest = [x for x in rest if x != "--배차"]
        기기 = ""
        if "--기기" in rest:
            i = rest.index("--기기")
            if i + 1 >= len(rest):
                print("--기기 뒤에 기기 이름이 없다")
                return 2
            기기 = rest[i + 1]
            del rest[i:i + 2]
        rest = [x for x in rest if not x.startswith("--")]
        return 연결(rest[0] if rest else ".", 기기, 배차)
    if "--회고검토-채우기" in argv:
        rest = [x for x in argv if x != "--회고검토-채우기"]
        if not rest:
            print("--회고검토-채우기 뒤에 입력 JSON 파일이 없다")
            return 1
        return 회고검토_채우기(rest[0], rest[1] if len(rest) > 1 else ".")
    for flag, run in (("--상주-켜기", 상주_켜기), ("--상주-끄기", 상주_끄기), ("--상주", 상주), ("--테일넷-기기", 테일넷_기기_목록)):
        if flag in argv:
            return run()
    follow = "--따라가기" in argv
    argv = [x for x in argv if not x.startswith("--")]
    project = os.path.abspath(os.path.expanduser(argv[0] if argv else "."))
    backlog = os.path.join(project, "docs", "backlog")
    if not os.path.isdir(backlog):
        print("작업목록 폴더가 없다: %s" % backlog)
        return 1
    if follow:
        return 따라가기(project)

    turns = []
    cards, out = write_once(backlog, project, 0, turns)
    print(render_turns_text(turns))
    print(render_text(cards, read_scenarios(os.path.join(project, "docs", "plan"))))
    print("보드: %s" % out)
    for w in todo_warnings(read_todo_cards(os.path.join(project, "docs", "todo")), backlog):
        print(w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
