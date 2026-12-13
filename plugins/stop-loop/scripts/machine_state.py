#!/usr/bin/env python3
"""기기 상태 — 이 기기의 상태(배차·플러그인 판·프로젝트마다 올리지 않은 작업)를 모아 사전 하나로 돌려준다.

  python3 bin/machine_state.py [프로젝트 경로 ...]     경로가 없으면 `~/.stop-loop/projects.json` 에 등록된 프로젝트

git 에 아무것도 쓰지 않고 원격에도 닿지 않는다. 앞섬·뒤처짐은 이 기기에 이미 있는 `origin/<기준 가지>` 추적 참조와
비교하고, 원격을 마지막으로 받은 때(`FETCH_HEAD` 의 수정 시각)를 함께 싣는다. git 이 실패한 칸은 숫자 대신 None 과 「까닭」. 고친 파일은 경로만 싣고 내용은 읽지 않는다.
보드는 표준 라이브러리만 가져오므로 이 스크립트를 따로 띄워 결과(JSON)를 받는다. 표준 라이브러리만 쓴다.
"""
import datetime as dt
import json
import os
import socket
import subprocess
import sys

PROJECTS_JSON = os.path.expanduser("~/.stop-loop/projects.json")          # 배차의 `PROJECTS_JSON` 과 같은 파일
DISPATCH_STATUS = os.path.expanduser("~/.stop-loop/status/dispatch.json")  # 배차의 `STATUS_FILE` 과 같은 파일
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DISPATCH_STALE_SEC = 300     # 보드의 `DISPATCH_STALE_SEC` 와 같다 — 이보다 오래 쓰지 않은 살아 있음 파일은 「꺼짐」
GIT_TIMEOUT = 10
LIST_MAX = 30
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
BASE_BRANCHES = ("develop", "main", "master")
_가지_서식 = "%(refname)%00%(objectname)%00%(upstream)%00%(upstream:track,nobracket)"


def _git(cwd, *args):
    e = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        return subprocess.run(["git", *args], cwd=cwd, env=e, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "시간 초과")
    except OSError as err:
        return subprocess.CompletedProcess(args, 127, "", str(err))


def _목록():
    try:
        data = json.load(open(PROJECTS_JSON, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _등록된_프로젝트들(목록):
    return [p for p in 목록.get("projects") or [] if isinstance(p, dict) and isinstance(p.get("path"), str)]


def 기기_이름(목록=None):
    """보드·러너와 같은 규칙 — `"이 기계"` → 등록된 프로젝트의 `기기` 가 하나뿐이면 그것 → 호스트 이름."""
    목록 = _목록() if 목록 is None else 목록
    v = 목록.get("이 기계")
    if isinstance(v, str) and v.strip():
        return v.strip()
    names = {str(p.get("기기") or "").strip() for p in _등록된_프로젝트들(목록)} - {"", "—", "-"}
    return names.pop() if len(names) == 1 else socket.gethostname()


def _프로젝트_이름(project, 목록):
    real = os.path.realpath(project)
    for p in _등록된_프로젝트들(목록):
        if os.path.realpath(os.path.expanduser(p["path"])) == real:
            return str(p.get("name") or os.path.basename(real))
    return os.path.basename(real)


def _pid_살아있나(pid):
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (ProcessLookupError, OSError, OverflowError):
        return False
    return True


def 배차_상태(now=None):
    """이 기기 상주 배차의 살아 있음 파일 — `(배차, [{"프로젝트", "카드"}])`. 파일이 없거나 프로세스가 없으면 「꺼짐」."""
    now = now or dt.datetime.now()
    try:
        data = json.load(open(DISPATCH_STATUS, encoding="utf-8"))
    except FileNotFoundError:
        return {"상태": "꺼짐"}, []
    except (OSError, ValueError):
        return {"상태": "못 읽음"}, []
    try:
        때 = dt.datetime.strptime(data["때"], TIME_FORMAT)
        pid = int(data["pid"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"상태": "못 읽음"}, []
    if (now - 때).total_seconds() > DISPATCH_STALE_SEC or not _pid_살아있나(pid):
        return {"상태": "꺼짐", "때": data["때"]}, []
    건너뜀 = data.get("건너뜀") if isinstance(data.get("건너뜀"), dict) else {}
    카드 = [{"프로젝트": c["프로젝트"], "카드": c["카드"]} for c in data.get("카드") or []
          if isinstance(c, dict) and c.get("프로젝트") and c.get("카드")]
    return {"상태": "멈춤" if data.get("멈춤") else "켜짐", "때": data["때"], "바퀴": data.get("바퀴"),
            "건너뜀": {str(k): str(v) for k, v in 건너뜀.items()}, "판바뀜": str(data.get("판바뀜") or "")}, 카드


def 플러그인_판():
    try:
        v = json.load(open(os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return v if isinstance(v, str) and v else None


def _끝줄(r):
    rows = [x.strip() for x in ((r.stderr or "") or (r.stdout or "")).strip().splitlines() if x.strip()]
    return rows[-1] if rows else "git 이 실패했다 (종료 %s)" % r.returncode


def _변경(project):
    """`(고친 경로들, 새 파일 수, 까닭)` — 경로만 읽는다. 색인을 다시 쓰지 않게 `--no-optional-locks`. 실패하면 `(None, None, 까닭)`."""
    r = _git(project, "--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if r.returncode:
        return None, None, "작업 사본 상태를 읽지 못함: " + _끝줄(r)
    고친, 새 = [], 0
    조각 = r.stdout.split("\0")
    i = 0
    while i < len(조각):
        x = 조각[i]
        i += 1
        if len(x) < 4:
            continue
        if x[:2] == "??":
            새 += 1
            continue
        if x[0] in "RC":
            i += 1
        고친.append(x[3:])
    return 고친, 새, ""


def _앞뒤(track):
    """`upstream:track,nobracket` 글(「ahead 3, behind 2」·「gone」·빈 글)을 `(앞섬, 뒤처짐)` 으로."""
    n = {"ahead": 0, "behind": 0}
    for part in track.split(","):
        word, _, num = part.strip().partition(" ")
        if word in n and num.isdigit():
            n[word] = int(num)
    return n["ahead"], n["behind"]


def _받은때(project):
    """원격을 마지막으로 받은 때 — 공용 git 폴더의 `FETCH_HEAD` 수정 시각. 파일이 없으면 None."""
    r = _git(project, "rev-parse", "--git-common-dir")
    if r.returncode:
        return None
    try:
        t = os.path.getmtime(os.path.join(project, r.stdout.strip(), "FETCH_HEAD"))
    except OSError:
        return None
    return dt.datetime.fromtimestamp(t).strftime(TIME_FORMAT)


def 모으기(project):
    """프로젝트 하나의 작업 사본 상태. git 에 쓰지 않고 원격에 닿지 않는다."""
    project = os.path.abspath(project)
    if not os.path.exists(os.path.join(project, ".git")):
        return {"경로": project, "까닭": "git 저장소가 아님"}
    r = _git(project, "for-each-ref", "--format=" + _가지_서식, "refs/heads", "refs/remotes/origin")
    if r.returncode:
        return {"경로": project, "까닭": "가지를 읽지 못함"}
    로컬, 원격 = {}, {}
    for line in r.stdout.splitlines():
        ref, sha, upstream, track = (line.split("\0") + ["", "", ""])[:4]
        if ref.startswith("refs/heads/"):
            로컬[ref[len("refs/heads/"):]] = (sha, upstream, track)
        elif ref.startswith("refs/remotes/origin/"):
            원격[ref[len("refs/remotes/origin/"):]] = sha
    base = next((b for b in BASE_BRANCHES if b in 원격), "")
    앞섬 = 뒤처짐 = None
    if base and base in 로컬:
        n = _git(project, "rev-list", "--left-right", "--count", "refs/heads/%s...refs/remotes/origin/%s" % (base, base))
        if n.returncode == 0 and len(n.stdout.split()) == 2:
            앞섬, 뒤처짐 = (int(x) for x in n.stdout.split())
    미병합 = set(로컬)
    if base:
        m = _git(project, "for-each-ref", "--format=%(refname)", "--no-merged", "refs/remotes/origin/" + base, "refs/heads")
        미병합 = {x[len("refs/heads/"):] for x in m.stdout.split()} if m.returncode == 0 else 미병합
    가지들 = []
    for name, (sha, upstream, track) in sorted(로컬.items()):
        if name == base:
            continue
        if upstream and track != "gone":
            앞, _ = _앞뒤(track)
            if 앞:
                가지들.append({"이름": name, "앞섬": 앞, "원격에": name in 원격})
        elif 원격.get(name) != sha and name in 미병합:
            가지들.append({"이름": name, "앞섬": None, "원격에": name in 원격})
    고친, 새, 까닭 = _변경(project)
    wt = _git(project, "worktree", "list", "--porcelain")
    작업폴더 = None
    if wt.returncode:
        까닭 = " · ".join(x for x in (까닭, "작업 폴더를 읽지 못함: " + _끝줄(wt)) if x)
    else:
        작업폴더 = max(0, sum(1 for x in wt.stdout.splitlines() if x.startswith("worktree ")) - 1)
    out = {"경로": project, "가지": base, "앞섬": 앞섬, "뒤처짐": 뒤처짐, "추적때": _받은때(project),
           "고친": None if 고친 is None else len(고친), "고친경로": (고친 or [])[:LIST_MAX], "새": 새,
           "가지들": 가지들[:LIST_MAX], "올리지않은가지": len(가지들), "작업폴더": 작업폴더}
    if 까닭:
        out["까닭"] = 까닭
    return out


def 기기_모으기(projects=None, now=None):
    """이 기기 전체 — 기기 이름·때·플러그인 판·배차 상태·도는 카드와 프로젝트마다의 `모으기`. `projects` 가 없으면 등록된 프로젝트."""
    now = now or dt.datetime.now()
    목록 = _목록()
    if projects is None:
        projects = [os.path.expanduser(p["path"]) for p in _등록된_프로젝트들(목록)]
    배차, 카드 = 배차_상태(now)
    return {"기기": 기기_이름(목록), "때": now.strftime(TIME_FORMAT), "플러그인": 플러그인_판(), "배차": 배차, "카드": 카드,
            "프로젝트들": {_프로젝트_이름(p, 목록): 모으기(p) for p in projects}}


HELP = """사용법: python3 machine_state.py [프로젝트 경로 ...]

이 기기의 배차·플러그인 판·프로젝트마다 올리지 않은 작업을 JSON 으로 찍는다. 읽기만 한다.

  프로젝트 경로       상태를 모을 프로젝트 폴더들 (없으면 ~/.stop-loop/projects.json 에 등록된 프로젝트)
  -h, --help          이 사용법을 찍고 끝난다 (아무 일도 하지 않는다)"""


if __name__ == "__main__":
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print(HELP)
        sys.exit(0)
    print(json.dumps(기기_모으기(sys.argv[1:] or None), ensure_ascii=False, indent=1))
