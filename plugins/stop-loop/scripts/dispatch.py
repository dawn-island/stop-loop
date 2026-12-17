#!/usr/bin/env python3
"""배차 — 한 번 띄우면 빌 때까지 도는 대기열 집기 (SC-01 E-3).

프로젝트 목록(hq 는 `projects.yaml` 의 `workflow: stop-loop`, 플러그인은 `~/.stop-loop/projects.json`)의 프로젝트마다 `docs/backlog/*.md` 카드를 읽어,
`상태: 대기` 카드를 러너(`bin/runner.py`)에 한 장씩 넘긴다. 동시 상한은 기계 전체에 하나(기본 CAP=4,
`~/.stop-loop/projects.json` 맨 위 `"maxParallel"` 로 바꾼다). 상주 배차와 `bin/ship_cards.py` 는 도는 카드를 넘김 표지로 세어 서로의 몫과 손으로 띄운 러너도 든다.
고르는 순서는 머리말 `우선:`(긴급 > 높음 > 보통 > 낮음) → 대기로 먼저 온 것(상주만) → 파일 이름이다.
상주 배차는 프로젝트를 돌아가며 한 장씩 집고(긴급 카드 먼저, 다음은 돌고 있는 카드가 없는 프로젝트),
남은 메모리가 `"minFreeMemoryGB"`(기본 3) 보다 적으면 새 카드를 띄우지 않는다. 같은 프로젝트에서는 선행이 끝난 카드가 함께 돌되,
카드 본문 「## 시작점」의 저장소 경로가 돌고 있는 카드와 하나라도 같으면 그 카드가 끝날 때까지 기다린다.
더 돌 것이 없으면 한 줄 요약을 찍고 끝난다.

    python3 bin/dispatch.py

`--상주` 는 끝나지 않는다 — 60초마다 한 바퀴씩 원격을 받고, 병합된 카드를 정리하고, 대기 카드를 집고, 살아 있음 파일을 쓴다.
`--상주-켜기`·`--상주-끄기` 는 로그인 자동 실행을 등록·해제한다. 멈춤 파일 `~/.stop-loop/dispatch.stop` 이 있으면 새 카드를 집지 않는다.

    python3 bin/dispatch.py --상주
"""
import datetime as dt
import hashlib
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backlog  # noqa: E402
import board  # noqa: E402
import endreport  # noqa: E402
import planmap  # noqa: E402
import runner  # noqa: E402

PROJECTS_YAML = os.path.join(os.path.dirname(HERE), "projects.yaml")
PROJECTS_JSON = os.path.expanduser("~/.stop-loop/projects.json")   # 플러그인 안의 목록. setup_project.py 와 같아야 한다 — 시험이 지킨다
RUNNER = os.path.join(HERE, "runner.py")
CAP = 4          # 이 기계의 동시 상한 기본값. 바꾸려면 projects.json 의 maxParallel(max_parallel)
REHANDOFF_CAP = 3  # 기준 가지 탓으로 멈춘 카드를 카드당 다시 인계하는 횟수. CAP 과 독립이다
POLL = 1.0       # 실행이 끝났는지 보는 간격(초)
MIN_FREE_GB = 3  # 새 카드를 띄우려면 남아 있어야 하는 메모리(GB) 기본값. 바꾸려면 projects.json 의 minFreeMemoryGB
PRIORITY = {"긴급": 0, "높음": 1, "": 2, "낮음": 3}      # 카드 머리말 `우선:` 의 등급 — 작을수록 먼저. 모르는 값은 보통("")
RESIDENT_EVERY = 60      # 상주 배차의 바퀴 간격(초) — 시험이 바꿔 끼운다
AUTO_RESUME_WAIT = 600   # 일시적 실패 카드를 자동으로 이어받기 전에 기다리는 초 — 시험이 바꿔 끼운다
AUTO_MARK = "자동-이어받음.json"   # 실행 폴더 안 표지 — 그 실행이 자동 이어받기를 한 번 받았다는 유일한 근거
STOP_FILE = os.path.expanduser("~/.stop-loop/dispatch.stop")             # 있으면 상주 배차는 새 카드를 집지 않는다(내용은 읽지 않는다)
STATUS_FILE = os.path.expanduser("~/.stop-loop/status/dispatch.json")    # 상주 배차의 살아 있음 파일 — 보드가 읽는다
PLUGIN_JSON = os.path.join(runner.HQ, ".claude-plugin", "plugin.json")   # 자기 코드가 든 플러그인 폴더의 판 파일
CONFIG_DIR = "~/.claude"                                                 # 설치 기록을 읽는 설정 폴더
MIRROR_PATHS = ("docs/backlog", "docs/plan", runner.CONFIG_NAME)
LAUNCH_LABEL = "dawn-island.stop-loop.dispatch"
WAIT_PR = "앞 카드 PR 병합 기다림"
# 넘김 표지와 기기 단위 배차 잠금 — 가져오기만 해서는 꺼져 있다(시험이 진짜 ~/.stop-loop 를 건드리지 않게). 맨 아래 진입점이 켠다.
HANDED_DIR = None        # `<프로젝트 경로 해시>/<카드 파일>.json` — 러너가 도는 동안 같은 카드를 다른 배차가 넘기지 않게
LOCK_FILE = None         # 배차끼리(상주·한 번짜리) 카드를 고르고 넘기는 자리를 한 번에 하나만 지나게
LOCK_WAIT = 120          # 잠금을 기다리는 최대 초 — 넘으면 그 프로젝트를 이번 바퀴에 쉰다
LOCK_BUSY = "다른 배차가 잠금을 쥐고 있어 쉼"

gh_token = runner.gh_token      # 시험이 바꿔 끼운다


def list_path():
    """플러그인 안(`runner.PLUGIN`)이면 목록 파일, hq 면 projects.yaml. 호출 때 정한다 — 시험이 바꿔 끼운다."""
    return PROJECTS_JSON if runner.PLUGIN else PROJECTS_YAML


def load_projects(path=None, devices=None):
    """(이름, 펼친 경로) 를 적힌 순서대로. `.json` 이면 목록 파일의 전부, 아니면 projects.yaml 의
    `workflow` 가 정확히 stop-loop 인 것. `yaml` 은 YAML 을 읽을 때만 가져온다 — 플러그인은 표준 라이브러리만 쓴다.
    devices 가 사전이면 이름 → 항목의 `기기` 값(문자열이 아니면 빈 값)을 채운다 — 반환 모양은 그대로다.
    읽기 실패는 OSError, 내용 오류는 ValueError, 모양 오류는 KeyError·TypeError."""
    path = path or list_path()
    with open(path, encoding="utf-8") as f:
        if path.endswith(".json"):
            items = json.load(f)["projects"]
        else:
            import yaml
            try:
                data = yaml.safe_load(f)
            except yaml.YAMLError as e:
                raise ValueError(e)
            items = [p for p in data["projects"] if p.get("workflow") == "stop-loop"]
    if devices is not None:
        for p in items:
            v = p.get("기기", "")
            devices[p["name"]] = v.strip() if isinstance(v, str) else ""
    return [(p["name"], os.path.expanduser(p["path"])) for p in items]


def this_machine():
    """이 기계의 이름 — `PROJECTS_JSON` 맨 위 `"이 기계"`(비지 않은 글), 없거나 잘못이면 빈 값. 알리지 않는다."""
    try:
        with open(PROJECTS_JSON, encoding="utf-8") as f:
            v = json.load(f).get("이 기계")
    except (OSError, ValueError, AttributeError):
        return ""
    return v.strip() if isinstance(v, str) else ""


def is_my_card(run):
    """카드 `돈기계` 가 이 기기의 카드인가 — 이 기기 이름(`"이 기계"`)이거나 이 기기 호스트 이름과 같을 때. 빈 값은 아니다(받을 기기를 모른다)."""
    run = (run or "").strip()
    return bool(run) and (run == this_machine() or run == socket.gethostname())


def _mono():
    """기다림을 재는 시계(초). 시험이 바꿔 끼운다."""
    return time.monotonic()


def auto_resume_candidate(head):
    """보류이고 `멈춘종류` 가 다시 돌리면 풀릴 수 있는 종류(`runner.AUTO_RESUME_KINDS` — 일시적 실패·시간 초과)이고 돈 기기가 이 기기인가.
    머리말만 본다(`요청결과` 는 보지 않는다). 입력을 바꾸지 않는다."""
    return (head.get("상태") == "보류" and head.get("멈춘종류") in runner.AUTO_RESUME_KINDS
            and is_my_card(head.get("돈기계")))


def has_auto_mark(wd):
    """이 실행 폴더가 자동 이어받기를 이미 한 번 받았는가."""
    return os.path.exists(os.path.join(wd, AUTO_MARK))


def write_auto_mark(wd):
    """실행 폴더에 표지를 쓴다. 썼으면 True, 못 쓰면 False."""
    row = {"카드": os.path.basename(wd.rstrip("/")), "때": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}
    try:
        with open(os.path.join(wd, AUTO_MARK), "w", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        return False
    return True


def _mark_path(project_path, card_file):
    return runner.mark_path(HANDED_DIR, project_path, card_file)


def claim(project_path, card_file):
    """카드를 넘기기 직전에 넘김 표지를 원자적으로 만든다 — 만들었으면 True. 산 프로세스의 표지가 이미 있으면 False
    (같은 배차 프로세스의 것이어도 — 배차는 이어받지 않는다). 표지 자리가 꺼져 있으면 늘 True. 규칙은 `runner.claim_mark`."""
    return runner.claim_mark(HANDED_DIR, project_path, card_file)


def claim_origin(name, project_path, card, device):
    """새 대기 카드를 러너에 넘기기 전에 원격 카드를 `진행`·이 기기로 먼저 올린다. 띄워도 되면 True.
    원격에서 다른 기기가 이미 집었으면 넘김 표지를 풀고 한 줄을 남기고 False. 원격에 닿지 못하면 지금처럼 True."""
    kind, why = runner.claim_remote(card["path"], this_machine() or device)
    if kind != "남이 집음":
        return True
    release(project_path, card["file"])
    print("선점 못 함 — %s/%s: %s" % (name, card["file"], why))
    return False


def mark_runner(project_path, card_file, pid):
    """넘김 표지의 주인을 띄운 러너로 바꾼다 — 배차가 죽어도 러너가 도는 동안 표지가 산다."""
    if HANDED_DIR:
        runner.write_mark(_mark_path(project_path, card_file), pid)


def release(project_path, card_file, pid=None):
    """러너가 끝났거나 띄우지 못했을 때 넘김 표지를 지운다 — 주인이 그 러너(`pid`)나 이 배차일 때만.
    그 사이 다른 러너가 같은 카드의 표지를 쥐었으면 지우지 않는다."""
    runner.drop_mark(HANDED_DIR, project_path, card_file,
                     pid=(os.getpid(),) if pid is None else (pid, os.getpid()))


def marked(project_path):
    """산 넘김 표지가 있는 카드 파일 이름 집합 — 다른 배차·손으로 띄운 러너가 넘겨 아직 도는 카드다."""
    return runner.live_marks(HANDED_DIR, project_path)


def spawn(project_path, card_file, args, env):
    """표지를 쥔 카드의 러너를 띄우고 표지 주인을 러너로 바꾼다. 못 띄우면 표지를 지우고 예외를 그대로 낸다."""
    try:
        proc = subprocess.Popen(args, env=env)
    except OSError:
        release(project_path, card_file)
        raise
    mark_runner(project_path, card_file, proc.pid)
    return proc


class machine_lock:
    """기기 단위 배차 잠금 — `with machine_lock() as ok:`. `LOCK_WAIT` 초 안에 못 쥐면 ok 가 False.
    프로세스가 죽으면 운영체제가 풀어 낡은 잠금이 남지 않는다. 잠금 자리가 꺼져 있으면 늘 ok."""

    def __enter__(self):
        self.f = None
        if not LOCK_FILE:
            return True
        import fcntl
        try:
            os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
            self.f = open(LOCK_FILE, "a")
        except OSError:
            return False
        end = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                if time.monotonic() >= end:
                    self.f.close()
                    self.f = None
                    return False
                time.sleep(0.2)

    def __exit__(self, *exc):
        if self.f:
            self.f.close()          # 닫으면 풀린다
        return False


HUMAN_ANSWERS = "사람의 답"


def append_human_answers(wd, number, answers):
    """실행 폴더 `07-answers.md` 「## 사람의 답」 절 끝에 정할 것마다 답 한 줄을 덧붙인다 — 절이나 파일이 없으면 파일 끝에 절을 만든다.
    「## 답」 표와 「## 사람 결정」 절은 건드리지 않는다. 같은 요청 번호·정할 것의 줄이 이미 있으면 덧붙이지 않는다. 못 쓰면 OSError."""
    path = os.path.join(wd, "07-answers.md")
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    sec = re.search(r"^## %s[ \t]*$(.*?)(?=^#{1,2} |\Z)" % HUMAN_ANSWERS, text, re.S | re.M)
    lines = []
    for a in answers:
        head = "- [사람 답 %s] %s — " % (number, a["정할 것"])
        if sec and head in sec.group(1):
            continue
        lines.append("%s고른 것: %s — 덧붙인 말: %s\n" % (head, a["고른 것"], a.get("덧붙인 말") or "없음"))
    if not lines:
        return
    if sec:
        end = sec.end(1)
        body = text[:end].rstrip("\n") + "\n" + "".join(lines) + ("\n" if text[end:] else "")
        text = body + text[end:].lstrip("\n") if text[end:].strip() else body
    else:
        text = (text.rstrip("\n") + "\n\n" if text.strip() else "") + "## %s\n\n" % HUMAN_ANSWERS + "".join(lines)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def max_parallel():
    """이 기계의 동시 상한 — `PROJECTS_JSON` 맨 위 `maxParallel`(1 이상 정수), 없으면 CAP.
    잘못된 값·깨진 파일이면 한 줄 알리고 CAP. 파일이 없으면 조용히 CAP."""
    try:
        with open(PROJECTS_JSON, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("맨 위가 JSON 객체가 아니다")
    except FileNotFoundError:
        return CAP
    except (OSError, ValueError) as e:
        print("maxParallel 을 읽지 못해 %d 로 돈다 — %s 를 고친다 (%s)" % (CAP, PROJECTS_JSON, e))
        return CAP
    if "maxParallel" not in data:
        return CAP
    v = data["maxParallel"]
    if isinstance(v, int) and not isinstance(v, bool) and v >= 1:
        return v
    print("maxParallel 값 %r 은 쓸 수 없어 %d 로 돈다 — %s 맨 위의 \"maxParallel\" 을 1 이상 정수로 고친다"
          % (v, CAP, PROJECTS_JSON))
    return CAP


def min_free_memory_gb():
    """새 카드를 띄우려면 남아 있어야 하는 메모리(GB) — `PROJECTS_JSON` 맨 위 `minFreeMemoryGB`(0 보다 큰 수), 없으면 MIN_FREE_GB.
    잘못된 값·깨진 파일이면 한 줄 알리고 MIN_FREE_GB. 파일이 없으면 조용히 MIN_FREE_GB."""
    try:
        with open(PROJECTS_JSON, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("맨 위가 JSON 객체가 아니다")
    except FileNotFoundError:
        return MIN_FREE_GB
    except (OSError, ValueError) as e:
        print("minFreeMemoryGB 를 읽지 못해 %g 로 돈다 — %s 를 고친다 (%s)" % (MIN_FREE_GB, PROJECTS_JSON, e))
        return MIN_FREE_GB
    if "minFreeMemoryGB" not in data:
        return MIN_FREE_GB
    v = data["minFreeMemoryGB"]
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        return v
    print("minFreeMemoryGB 값 %r 은 쓸 수 없어 %g 로 돈다 — %s 맨 위의 \"minFreeMemoryGB\" 를 0 보다 큰 수로 고친다"
          % (v, MIN_FREE_GB, PROJECTS_JSON))
    return MIN_FREE_GB


_memory_why = ""        # `free_memory_gb` 가 「모름」을 돌려준 까닭 — 알림 줄에 싣는다


def _vm_stat():
    """`vm_stat` 의 출력 — 메모리 명령을 부르는 유일한 자리(시험이 바꿔 끼운다). 실패하면 예외."""
    return subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10, check=True).stdout


def free_memory_gb():
    """이 기기의 남은 메모리(GB) — `vm_stat` 의 free + inactive + speculative 쪽 수 × 쪽 크기. 명령이 없거나 실패하거나
    출력을 해석하지 못하면 None(모름)."""
    global _memory_why
    try:
        out = _vm_stat()
    except (OSError, subprocess.SubprocessError) as e:
        _memory_why = str(e)
        return None
    size = re.search(r"page size of (\d+) bytes", out)
    pages = [re.search(r"^Pages %s:\s+(\d+)\." % k, out, re.M) for k in ("free", "inactive", "speculative")]
    if not size or not all(pages):
        _memory_why = "vm_stat 출력을 해석하지 못함"
        return None
    return sum(int(m.group(1)) for m in pages) * int(size.group(1)) / 2 ** 30


def _live_mark_paths(folder):
    """표지 폴더 하나의 산 표지 경로 집합(파일 이름은 `runner.mark_path` 와 같은 NFC). 못 읽으면 빈 집합."""
    try:
        names = os.listdir(folder)
    except OSError:
        return set()
    return {os.path.join(folder, unicodedata.normalize("NFC", n)) for n in names
            if n.endswith(".md.json") and runner.mark_live(os.path.join(folder, n))}


def machine_running(own=()):
    """이 기기에서 돌고 있는 카드 수 — 넘김 표지 자리의 모든 프로젝트의 산 표지에 `own`(자기가 띄운 `(프로젝트 경로, 카드 파일)`)을
    겹치지 않게 더한다. 표지 자리가 꺼져 있으면 `own` 만 센다."""
    if not HANDED_DIR:
        return len(set(own))
    got = {_mark_path(p, f) for p, f in own}
    try:
        folders = os.listdir(HANDED_DIR)
    except OSError:
        folders = []
    for name in folders:
        got |= _live_mark_paths(os.path.join(HANDED_DIR, name))
    return len(got)


def project_running(project_path, own=()):
    """프로젝트 하나에서 돌고 있는 카드 수 — `machine_running` 과 같은 방식."""
    mine = {(p, f) for p, f in own if os.path.abspath(p) == os.path.abspath(project_path)}
    if not HANDED_DIR:
        return len(mine)
    folder = os.path.dirname(_mark_path(project_path, "x"))
    return len({_mark_path(p, f) for p, f in mine} | _live_mark_paths(folder))


def priority_rank(value):
    """카드 `우선:` 값의 등급(작을수록 먼저). 비었거나 모르는 값은 보통."""
    return PRIORITY.get((value or "").strip(), PRIORITY[""])


def waited_since(src):
    """`{카드 파일: 대기로 온 때(초)}` — 그 파일의 `상태:` 대기 줄이 바뀐 가장 최근 커밋의 때. 지금 대기인 카드에게는 대기가 된 때다.
    git 이 실패하거나 기록에 없으면 그 카드는 없다(모름). 예외를 내지 않는다."""
    try:
        res = subprocess.run(["git", "-C", src, "-c", "core.quotepath=false", "log", "-G^상태: *대기 *$", "--format=@%ct",
                              "--name-only", "--relative", "--", "docs/backlog"],
                             capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return {}
    if res.returncode:
        return {}
    out, when = {}, None
    for line in res.stdout.splitlines():
        if line.startswith("@"):
            when = int(line[1:])
        elif when is not None and os.path.dirname(line) == "docs/backlog":
            out.setdefault(unicodedata.normalize("NFC", os.path.basename(line)), when)   # 로그는 새 것부터다
    return out


_PATH_EXT = r"\.(?:md|py|json|yaml|yml|sh|js|ts|html|txt)"


def start_paths(text):
    """카드 본문 「## 시작점」(뒤에 「 — …」가 붙어도 된다) 절(다음 `## ` 전까지)의 백틱 조각 가운데 저장소 경로. 끝의 `:줄번호` 는 뗀다.
    경로 = 공백·`(` 없이 `/` 를 품었거나 `이름.확장자` 꼴. 절이 없으면 빈 목록.
    절 안에 「고치는 파일」 줄(`- 고치는 파일: …` 또는 `| 고치는 파일 | … |`)이 있고 거기 경로가 있으면 그 줄들의 경로만 —
    읽기만 하는 인용 문서가 겹침으로 세지 않게 한다."""
    inside, out, fixed = False, [], []
    for line in text.splitlines():
        if line.startswith("## "):
            inside = re.match(r"시작점(\s|$)", line[3:].strip()) is not None   # 「시작점」·「시작점 — 실재를 확인한 경로」
            continue
        if not inside:
            continue
        mine = re.match(r"\s*(?:[-*]\s*고치는 파일\s*:|\|\s*고치는 파일\s*\|)", line) is not None
        for frag in re.findall(r"`([^`]+)`", line):
            frag = re.sub(r":\d+(?:-\d+)?$", "", frag.strip())
            if " " in frag or "(" in frag:
                continue
            if "/" in frag or re.fullmatch(r"[^/\s]+" + _PATH_EXT, frag):
                out.append(frag)
                if mine:
                    fixed.append(frag)
    return fixed or out


def read_cards(project_path):
    """(카드 목록, 건너뛴 까닭). 까닭이 있으면 그 프로젝트는 이번 훑기에서 뺀다."""
    if not os.path.isdir(project_path):
        return [], "경로 없음"
    folder = os.path.join(project_path, "docs", "backlog")
    if not os.path.isdir(folder):
        return [], "docs/backlog 없음"
    cards = []
    for fname in sorted(os.listdir(folder)):
        if not fname.endswith(".md") or fname.startswith("_"):
            continue
        path = os.path.join(folder, fname)
        try:
            head = board.front_matter(path)
            with open(path, encoding="utf-8") as f:
                starts = start_paths(f.read())
        except (OSError, UnicodeDecodeError):
            return [], "카드를 읽지 못함: %s" % fname
        cards.append({"file": fname, "path": path, "시작점": starts, **{k: head.get(k, "")
                      for k in ("상태", "시나리오", "요소", "선행", "기기", "우선")}})
    return cards, None


def blocked_cards(project_path, src, conflicted=()):
    """거울(`src`)에서 집기·승격·이어받기·요청 처리의 대상에서 뺄 카드 파일 이름 — 거울이 추적하지 않는 카드(사람이 승격한 적이
    없는 카드: 회고가 거울에 쓴 것, 원격에서 지워진 것)와 머리말이 원격과 맞물리지 않은 카드(`mirror` 가 돌려준 `conflicted`).
    판정(돌고 있는 카드·선행·승인)은 이 카드들까지 본다. `src` 가 작업 사본이면 빈 집합."""
    if os.path.abspath(src) == os.path.abspath(project_path):
        return set()
    folder = os.path.join(src, "docs", "backlog")
    return (runner.list_cards(folder) - runner._tracked_cards(folder)) | set(conflicted)


CARD_PREFIX = "카드:"


def _prereq_cards(token, card, cards, lists):
    """`선행:` 항목 하나가 가리키는 카드 목록. 묶인 카드는 `카드:이름`(시나리오와 상관없이 파일 이름)·`SC-04/E-5`(그 시나리오의 요소)·
    `E-3`(같은 시나리오의 요소)로 읽고, 접두 없는 이름은 읽지 않는다. 시나리오 밖 카드는 카드 이름으로만 읽는다."""
    if not _bound(card):
        return [c for c in cards if c["file"][:-3] == token]
    if token.startswith(CARD_PREFIX):
        name = token[len(CARD_PREFIX):].strip()
        return [c for c in cards if name and c["file"][:-3] == name]
    sc, _, el = token.partition("/")
    if not (sc and el and "/" not in el):
        sc, el = card["시나리오"], token
    names = (lists or {}).get(sc)
    return [c for c in cards if c["시나리오"] == sc and el in board.list_value(c["요소"])
            and (names is None or c["file"][:-3] in names)]


def _tokens(card):
    raw = card["선행"].strip()
    if raw in ("", "—", "-"):
        return []
    return [e.strip() for e in raw.split(",") if e.strip()]


class Lists(dict):
    """`lists` 의 값 — 시나리오 번호 → 「이어지는 이슈」 표의 카드 이름 집합 또는 None. `done` 은 시나리오 번호 → 카드 없이 사람이
    「끝 YYYY-MM-DD」로 끝냈다고 적은 요소 번호 집합(`done_elements`)이다."""

    def __init__(self, items=(), done=None):
        super().__init__(items)
        self.done = done or {}


def _element_done(token, card, lists):
    """카드가 하나도 없는 선행 요소를 사람이 시나리오 요소 표에 「끝 YYYY-MM-DD」로 끝냈다고 적었는가. 묶인 카드의 요소 항목만 본다."""
    if not _bound(card) or token.startswith(CARD_PREFIX):
        return False
    sc, _, el = token.partition("/")
    if not (sc and el and "/" not in el):
        sc, el = card["시나리오"], token
    return el in getattr(lists, "done", {}).get(sc, ())


def _ready(card, cards, lists=None):
    """앞선 카드가 모두 완료인가. 항목을 읽는 법은 `_prereq_cards`.

    lists = {시나리오 번호: 「이어지는 이슈」 표의 카드 이름 집합 또는 None}. 표가 있으면 표 밖 카드(회고 카드)는 선행을 막지 않는다.
    가리키는 카드가 없는 요소는 사람이 끝냈다고 적었을 때(`Lists.done`)만 끝난 것으로 본다 — 표시가 없으면 지금처럼 기다린다.
    """
    for token in _tokens(card):
        same = _prereq_cards(token, card, cards, lists)
        if not same and _element_done(token, card, lists):
            continue
        if not same or any(c["상태"] != "완료" for c in same):
            return False
    return True


def missing_prereqs(card, cards, lists=None):
    """`선행:` 항목 가운데 가리키는 카드가 하나도 없고 사람이 끝냈다고 적지도 않은 것(원문). 카드가 있기만 하면(완료가 아니어도) 없는 것이 아니다."""
    return [t for t in _tokens(card) if not _prereq_cards(t, card, cards, lists) and not _element_done(t, card, lists)]


def prereq_notes(name, cards, lists=None):
    """대기 카드마다 가리키는 선행 카드가 없으면 알림 한 줄."""
    out = []
    for c in cards:
        gone = missing_prereqs(c, cards, lists) if c["상태"] == "대기" else []
        if gone:
            out.append("선행 %s 의 카드가 없다 — %s/%s" % (", ".join(gone), name, c["file"]))
    return out


def _bound(card):
    """시나리오에 묶인 카드인가 (`시나리오:` 칸이 비었거나 `—`·`-` 이면 아니다)."""
    return card["시나리오"].strip() not in ("", "—", "-")


OTHER_DEVICE = "다른 기기 카드만 남음"


def _other_device(card, device):
    """이 기기(device)와 다른 기기의 카드인가. device 가 비었거나 카드 `기기` 가 비었거나 `—`·`-` 이면 아니다."""
    dev = card.get("기기", "").strip()
    return bool(device) and dev not in ("", "—", "-") and dev != device


def shared_files(project):
    """프로젝트 설정 `sharedFiles` 의 규칙 `[{"file": str, "touchedBy": [str, ...]}]`. 못 읽거나 모양이 틀린 것은 빼고, 없으면 `[]`.
    빈 접두(`""`)는 모든 경로에 닿으므로 버린다."""
    text = runner.read_config(project)
    try:
        raw = json.loads(text)["sharedFiles"] if text else []
    except (ValueError, KeyError, TypeError):
        return []
    rules = []
    for r in raw if isinstance(raw, list) else []:
        if not (isinstance(r, dict) and isinstance(r.get("file"), str) and r["file"]
                and isinstance(r.get("touchedBy"), list)):
            continue
        rules.append({"file": r["file"], "touchedBy": [t for t in r["touchedBy"] if isinstance(t, str) and t]})
    return rules


def effective_starts(card, shared):
    """겹침 판정에 쓰는 카드 경로 — 시작점에, 규칙의 `touchedBy` 접두로 시작하거나 `file` 과 같은 시작점이 있으면 그 규칙의 `file` 을 더한 것."""
    starts = list(card.get("시작점", []))
    for r in shared:
        if r["file"] not in starts and any(s == r["file"] or s.startswith(tuple(r["touchedBy"])) for s in starts):
            starts.append(r["file"])
    return starts


def pick_next(cards, handed, live=frozenset(), held=frozenset(), lists=None, device="", opened=frozenset(), shared=(), since=None):
    """(집을 카드 또는 None, 건너뛴 까닭 또는 None).

    live = 이번 배차가 넘겨 아직 끝나지 않은 카드 경로. 돌고 있는 카드 = 상태 진행 또는 live.
    held = 승인되지 않은 시나리오 번호 — 그 시나리오의 대기 카드는 집지 않는다(E-2).
    lists = 선행 판정에 쓰는 시나리오별 카드 목록(`_ready`).
    device = 이 기기 이름. 다른 기기 카드는 집지도, 돌고 있는 카드로 세지도 않는다(상태는 건드리지 않는다). 선행 판정은 전체 카드를 본다.
    opened = PR 이 열린 채 병합을 기다리는 카드 경로. 그 카드의 시작점은 겹침에 넣지만 돌고 있는 카드로는 세지 않는다 —
    겹치지 않는 다른 카드와 재인계는 막지 않는다. 그것 때문에만 못 집으면 까닭은 `WAIT_PR`.
    돌고 있는 카드와 `시작점` 경로가 하나라도 같은 카드는 집지 않는다(시작점이 비면 겹치지 않는다) — 낱장·시나리오 카드 모두.
    shared = 설정 `sharedFiles` 규칙(`shared_files`). 있으면 겹침 경로를 `effective_starts` 로 넓혀 센다.
    since = `waited_since` 결과. 고를 수 있는 카드 사이의 순서는 `우선:` 등급 → 대기로 먼저 온 것(모르면 뒤) → 파일 이름이다.
    """
    mine = [c for c in cards if not _other_device(c, device)]
    running = [c for c in mine if c["상태"] == "진행" or c["path"] in live]
    skip = "진행 카드 있어 건너뜀"
    busy = {p for c in running for p in effective_starts(c, shared)}
    waiting = {p for c in mine if c["path"] in opened and c not in running for p in effective_starts(c, shared)}
    pending = [c for c in mine if c["상태"] == "대기" and c["path"] not in handed and _ready(c, cards, lists)
               and c["시나리오"] not in held and not busy.intersection(effective_starts(c, shared))]
    ready = [c for c in pending if not waiting.intersection(effective_starts(c, shared))]
    if ready:
        since = since or {}
        return min(ready, key=lambda c: (priority_rank(c.get("우선")), _waited(since, c), c["file"])), None
    if running:
        return None, skip
    if len(pending) > len(ready):
        return None, WAIT_PR
    others = any(_other_device(c, device) and c["상태"] == "대기" and c["path"] not in handed for c in cards)
    return (None, OTHER_DEVICE) if others else (None, None)


def _waited(since, card):
    """그 카드가 대기로 온 때. 모르면 무한대 — 아는 카드보다 뒤다."""
    return since.get(unicodedata.normalize("NFC", card["file"]), float("inf"))


def set_scenario_status(plan_dir, no, value):
    """시나리오 파일 머리 표와 `README.md` 색인 해당 줄의 「상태」 칸 맨 앞 상태 낱말을 `value` 로 바꾼다."""
    def swap(cell):
        body = cell.lstrip()
        word = next((w for w in board._시나리오상태 if body.startswith(w)), None)
        return cell[:len(cell) - len(body)] + value + body[len(word):] if word else cell

    def rewrite(path, fix):
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines(True)
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(fix(lines))

    def head(lines):
        for i, l in enumerate(lines):
            parts = l.split("|")
            if l.strip().startswith("|") and len(parts) > 2 and parts[1].strip() == "상태":
                parts[2] = swap(parts[2])
                lines[i] = "|".join(parts)
                break
        return lines

    def index(lines):
        col = next((i for l in lines if l.strip().startswith("|") and "[SC-" not in l
                    for i, c in enumerate(l.split("|")) if c.strip() == "상태"), None)
        for i, l in enumerate(lines):
            parts = l.split("|")
            if col and "[%s]" % no in l and len(parts) > col:
                parts[col] = swap(parts[col])
                lines[i] = "|".join(parts)
        return lines
    for sc in board.read_scenarios(plan_dir):
        if sc["번호"] == no:
            rewrite(os.path.join(plan_dir, sc["file"]), head)
    readme = os.path.join(plan_dir, "README.md")
    if os.path.exists(readme):
        rewrite(readme, index)


def listed(plan_dir, scenario):
    """시나리오 「## 이어지는 이슈」 표 첫 칸의 카드 이름 집합. 절이 없거나 데이터 줄이 없으면 None."""
    with open(os.path.join(plan_dir, scenario["file"]), encoding="utf-8") as f:
        lines = f.read().splitlines()
    names, inside, header = set(), False, True
    for l in lines:
        if l.startswith("## "):
            inside = l[3:].strip() == "이어지는 이슈"
            header = True
            continue
        if not inside or not l.strip().startswith("|"):
            continue
        if header:                       # 첫 표줄은 머리줄
            header = False
            continue
        first = board._칸(l)[0].strip("` ")
        if not first or "{" in first or set(first) <= set("-: "):
            continue
        names.add(os.path.basename(first)[:-3] if first.endswith(".md") else os.path.basename(first))
    return frozenset(names) if names else None


def _mine(scenario, cards):
    """그 시나리오의 요소 카드. 시나리오에 목록(`이슈`)이 있으면 목록에 이름이 있는 카드만."""
    listed_names = scenario.get("이슈")
    return [c for c in cards if c["시나리오"] == scenario["번호"]
            and (listed_names is None or c["file"][:-3] in listed_names)]


def judge(scenario, cards, board_cards):
    """확정 시나리오의 승인 판정 `(거부 까닭 목록, 올릴 카드 목록)`. 까닭이 있으면 올릴 카드는 없다."""
    no = scenario["번호"]
    mine = _mine(scenario, cards)
    why = []
    if scenario["남은질문"]:
        why.append("「확인 필요」에 질문이 남음 (%s)" % " / ".join(scenario["남은질문"]))
    if not mine:
        why.append("요소 카드 초안 없음")
    else:
        loose = scenario["요소"] - scenario["카드아님"] - {e for c in mine for e in board.list_value(c["요소"])}
        if loose:
            why.append("카드에 담기지 않은 요소: " + ", ".join(sorted(loose)))
        loop = [f for f, m in board.card_marks(board_cards, [scenario]).items()
                if any("고리" in x for x in m)]
        if loop:
            why.append("앞선 관계가 고리를 이룸: " + ", ".join(sorted(loop)))
    if why:
        return why, []
    return why, [c for c in mine if c["상태"] == "아이디어"
                 and _ready(c, cards, Lists({no: scenario.get("이슈")}, scenario.get("끝난요소")))]


def approved_path(project):
    """배차가 거울에서 승인을 처리한 시나리오의 기억 파일 — 거울 옆(`mirror_path` 의 부모 폴더)의 `승인.json`."""
    return os.path.join(os.path.dirname(mirror_path(project)), "승인.json")


def approved(project):
    """{시나리오 번호: {"때": 처리한 때, "해시": 그때 원격 시나리오 글의 `scenario_sig`}}. 없거나 못 읽으면 빈 사전.
    승인의 근거가 아니라 「이 판의 승인을 이미 처리했다」의 기억이다."""
    try:
        with open(approved_path(project), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    return {no: v for no, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}


def _save_approved(project, got):
    path = approved_path(project)
    tmp = "%s.tmp%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(got, f, ensure_ascii=False)
    os.replace(tmp, path)


def scenario_sig(path):
    """시나리오 글에서 「상태」 표 줄을 뺀 내용의 해시. 못 읽으면 None. 상태 칸을 빼는 까닭은 배차가 상태를 「구현 중」으로 바꿔도
    같은 판으로 보려는 것이고, 그 밖의 글이 하나라도 바뀌면(되돌림·다시 확정·번호 재사용) 다른 판이다."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    body = [l for l in lines if not (l.strip().startswith("|") and board._칸(l)[:1] == ["상태"])]
    return hashlib.sha1("\n".join(body).encode("utf-8")).hexdigest()


def scenario_states(project, src=None):
    """시나리오 번호 → 상태. 시나리오는 `src`(배차의 `source` 자리, 없으면 `project`)에서 읽는다.
    `src` 가 거울이면 원격 끝의 「확정」 시나리오를, 지금 원격 판(`scenario_sig`)의 승인을 배차가 이미 처리했거나(`approved`)
    작업 사본의 같은 시나리오가 상태 칸 말고는 원격 판과 같고 「구현 중」일 때만 「구현 중」으로 본다. 판단이 서지 않으면 승인 안 됨 쪽이다."""
    src = src or project
    found = board.read_scenarios(os.path.join(src, "docs", "plan"))
    out = {sc["번호"]: sc["상태"] for sc in found}
    if os.path.abspath(src) == os.path.abspath(project):
        return out
    memory = approved(project)
    local = {sc["번호"]: sc for sc in board.read_scenarios(os.path.join(project, "docs", "plan"))}
    for sc in found:
        no = sc["번호"]
        if sc["상태"] != "확정":
            continue
        sig = scenario_sig(os.path.join(src, "docs", "plan", sc["file"]))
        mine = local.get(no)
        if sig and (memory.get(no, {}).get("해시") == sig or (
                mine and mine["상태"] == "구현 중" and scenario_sig(os.path.join(project, "docs", "plan", mine["file"])) == sig)):
            out[no] = "구현 중"
    return out


def promote(project, name=None, src=None, blocked=None):
    """승인된 시나리오의 요소 카드를 대기로 올린다. 찍을 줄 목록(거부·쓰기 실패)을 돌려준다.
    시나리오와 카드는 `src`(없으면 `project`)에서 읽고 카드 머리말도 거기 쓴다. 승인 표시(시나리오 상태·사람 손 기록)는 `project` 에 쓴다.
    판정은 모든 카드를 보고, `blocked`(없으면 `blocked_cards`) 카드는 올리지 않는다."""
    name = name or os.path.basename(os.path.abspath(project))
    src = src or project
    plan = os.path.join(src, "docs", "plan")
    if not os.path.isdir(plan):
        return []
    cards, why = read_cards(src)
    if why:
        return []
    blocked = blocked_cards(project, src) if blocked is None else blocked
    bcards = board.read_cards(os.path.join(src, "docs", "backlog"))
    states = scenario_states(project, src)
    if os.path.abspath(src) != os.path.abspath(project):
        memory = approved(project)
        stale = [no for no in memory if states.get(no) not in ("확정", "구현 중")]
        if stale:
            _save_approved(project, {no: v for no, v in memory.items() if no not in stale})
    mark = os.path.join(project, "docs", "plan")
    lines = []
    ended = done_elements(plan)
    for sc in board.read_scenarios(plan):
        no = sc["번호"]
        sc = dict(sc, 상태=states.get(no, sc["상태"]))
        if sc["오류"] or sc["상태"] not in ("확정", "구현 중"):
            continue
        try:
            sc = dict(sc, 이슈=listed(plan, sc), 끝난요소=ended)
        except OSError:                  # 목록을 못 읽으면 회고 카드가 오르는 쪽으로 넘어지지 않게 건너뛴다
            continue
        if sc["상태"] == "구현 중":
            lift = [c for c in _mine(sc, cards) if c["상태"] == "아이디어"
                    and _ready(c, cards, Lists({no: sc["이슈"]}, sc["끝난요소"]))]
            why = []
        else:
            why, lift = judge(sc, cards, bcards)
        lift = [c for c in lift if c["file"] not in blocked]
        if why:
            lines.append("승인 거부 — %s/%s: %s" % (name, no, "; ".join(why)))
            continue
        try:
            for c in lift:
                backlog.set_status(c["path"], "대기")
            if sc["상태"] == "확정":
                log = os.path.join(mark, "사람손-%s.md" % no)
                seen = os.path.exists(log) and "· 승인 ·" in open(log, encoding="utf-8").read()
                board.record_resolved(project, {
                    "시나리오": no, "종류": "승인", "열어 볼 곳": sc["file"],
                    "기다리는 것": "요소 카드 %d장 대기로" % len(lift),
                    "생긴 때": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    "셈": "사람 손" if seen else "시작"})
                set_scenario_status(mark, no, "구현 중")   # 마지막 — 이것이 승인을 받아들인 표시다
                if os.path.abspath(src) != os.path.abspath(project):
                    _save_approved(project, dict(approved(project), **{no: {
                        "때": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                        "해시": scenario_sig(os.path.join(plan, sc["file"]))}}))
        except OSError as e:
            lines.append("승격하지 못함 — %s/%s: %s" % (name, no, e))
    return lines


def held(project, src=None):
    """시나리오 파일이 있고 상태(`scenario_states`)가 「구현 중」이 아닌 시나리오 번호 집합."""
    return {no for no, st in scenario_states(project, src).items() if st != "구현 중"}


def done_elements(plan_dir):
    """시나리오 번호 → 요소 표의 종류 칸 끝에 「끝 YYYY-MM-DD」가 적힌 카드 아닌 요소(사람·외부 대기·다른 곳의 카드·카드 아님) 번호 집합(`planmap.scenario` 의 `"끝"`).
    못 읽는 시나리오는 빠진다 — 끝난 요소가 없는 쪽(기다리는 쪽)이다."""
    out = {}
    for s in board.read_scenarios(plan_dir):
        try:
            with open(os.path.join(plan_dir, s["file"]), encoding="utf-8") as f:
                got = planmap.scenario(f.read())
        except (OSError, UnicodeDecodeError):
            continue
        done = {e["번호"] for e in got["요소"] if e["끝"] and e["종류"] != "카드"}     # 카드 요소는 그 카드의 상태로만 본다
        if done:
            out[s["번호"]] = done
    return out


def lists(project):
    """시나리오 번호 → 「이어지는 이슈」 표의 카드 이름 집합(`listed`). 못 읽으면 None — 선행을 거르지 않는다.
    돌려주는 `Lists` 의 `done` 에 사람이 끝냈다고 적은 카드 없는 요소(`done_elements`)를 싣는다."""
    plan = os.path.join(project, "docs", "plan")
    out = Lists(done=done_elements(plan))
    for s in board.read_scenarios(plan):
        try:
            out[s["번호"]] = listed(plan, s)
        except OSError:
            out[s["번호"]] = None
    return out


def check_account(project_path, card_path):
    """계정 토큰을 얻으면 True. 못 얻으면 카드를 보류로 고치고 False. 계정 칸이 없으면 묻지 않는다."""
    account = runner.load_models(project_path).get("_githubAccount")
    if not account or gh_token(account):
        return True
    old = runner._backlog_path
    runner._backlog_path = card_path
    try:
        runner.backlog_set(("상태", "멈춘이유"), 상태="보류",
                           멈춘이유="GitHub 계정 %s 의 토큰을 얻지 못해 배차가 시작하지 않음" % account)
    finally:
        runner._backlog_path = old
    return False


def _set_head(card_path, **fields):
    """카드 머리말을 러너의 `backlog_set` 으로 고친다(`check_account` 와 같은 방식). 썼으면 True. 원격에는 고친 열쇠만 올린다."""
    old = runner._backlog_path
    runner._backlog_path = card_path
    try:
        return runner.backlog_set(tuple(fields), **fields)
    finally:
        runner._backlog_path = old


def _count(card):
    try:
        return int(card["head"].get("재인계", "0") or 0)
    except ValueError:
        return 0


def rehandoff_candidates(cards):
    """재인계 후보 — 머리말이 `상태: 보류`·`차례: 러너` 인 카드(기준 가지를 기다리는 카드). 머리말은 따로 읽는다."""
    out = []
    for c in cards:
        if c["상태"] != "보류":
            continue
        try:
            head = board.front_matter(c["path"])
        except (OSError, UnicodeDecodeError):
            continue
        if head.get("차례") == "러너":
            out.append(dict(c, head=head))
    return out


def failed_checks(project_path, card_file):
    """카드 작업 폴더 최신 실행 디렉터리 `10-merge.md` 의 「기계 검사 실패」 명령 목록. 못 읽으면 빈 목록."""
    stem = os.path.splitext(card_file)[0]
    run, _ = runner.pick_run_dir("%s.%s" % (project_path.rstrip("/"), stem), stem)
    if not run:
        return []
    try:
        with open(os.path.join(run, "10-merge.md"), encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return []
    seen = []
    for cmd, rc in runner.MACHINE_FAIL_RE.findall(text):
        if cmd not in [x["cmd"] for x in seen]:
            seen.append({"cmd": cmd, "rc": int(rc), "tail": ""})
    return seen


def base_fixed(project_path, failed):
    """원격 기준 가지 최신 판에서 실패했던 검사가 모두 통과하면 True. 읽지 못하거나 판을 못 만들면 False."""
    try:
        models = runner.load_models(project_path)
        if any(x["cmd"] not in {c["cmd"] for c in models.get("_checks") or []} for x in failed):
            return False                 # 설정에서 사라진 검사는 다시 돌릴 수 없다 — 고쳐졌다고 보지 않는다
        sha = runner.start_point(project_path)
        if sha is None:
            return False
        split = runner.classify_failures(project_path, sha, failed, models)
    except (SystemExit, OSError):        # start_point 는 원격을 못 읽으면 종료한다 — 배차를 죽이지 않는다
        return False
    return not split["error"] and not split["base"]


def pick_rehandoff(project_path, cards, handed, live, device=""):
    """다시 인계할 카드 또는 None. 상한 도달 카드는 `차례` 를 비워 사람 차례로 올린다. 본 카드는 handed 에 넣는다.
    다른 기기 카드는 후보에도 돌고 있는 카드에도 넣지 않는다."""
    cards = [c for c in cards if not _other_device(c, device)]
    name = os.path.basename(os.path.abspath(project_path))
    cands = rehandoff_candidates(cards)
    keep = []
    for c in cands:
        if _count(c) >= REHANDOFF_CAP and c["path"] not in live:
            if _set_head(c["path"], 차례=""):
                print("내가 할 일로 올림 — %s/%s: 재인계 %d회 소진" % (name, c["file"], _count(c)))
            continue
        keep.append(c)
    running = [c for c in cards if c["상태"] == "진행" or c["path"] in live]
    if any(not _bound(c) for c in running):
        return None
    for c in sorted(keep, key=lambda c: c["file"]):
        if c["path"] in handed or c["path"] in live or (running and not _bound(c)):
            continue
        handed.add(c["path"])            # 프로브는 카드당 배차 한 번
        failed = failed_checks(project_path, c["file"])
        if not failed:
            print("재인계 안 함 — %s/%s: 실패한 검사를 읽지 못함" % (name, c["file"]))
        elif not base_fixed(project_path, failed):
            print("재인계 안 함 — %s/%s: 기준 가지에서 아직 실패" % (name, c["file"]))
        else:
            return c
    return None


def _run(cmd, cwd, env):
    return subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)


def latest_pr(root, card, env):
    """(PR 또는 None, 오류 문구). `--state all` 이 없으면 gh 는 열린 PR 만 내놓아 병합된 것이 안 보인다.
    정리 스크립트(`bin/ship_cards.py`)와 상주 배차가 이 한 곳을 함께 쓴다."""
    res = _run(["gh", "pr", "list", "--head", "loop/" + card, "--state", "all",
                "--json", "number,state,url,createdAt"], root, env)
    if res.returncode:
        return None, "PR 상태를 읽지 못함: " + (res.stderr or res.stdout).strip()
    try:
        prs = json.loads(res.stdout)
        if any(p["state"] not in ("OPEN", "MERGED", "CLOSED") for p in prs):
            raise ValueError("알 수 없는 상태")
    except (ValueError, KeyError, TypeError) as e:
        return None, "PR 상태를 읽지 못함: %s" % e
    return (max(prs, key=lambda p: p["createdAt"]) if prs else None), None


def align_cards(root, env):
    """pull 이 거부되지 않게: 원격 기준 가지가 기계 열쇠 줄만 바꾼 카드 가운데 작업 파일이 고쳐진 채인 것의
    색인 항목만 원격 내용으로 맞춘다. 작업 파일은 건드리지 않는다. 본문·사람 열쇠까지 바뀐 카드는 맞추지 않는다."""
    git = lambda *a, **k: runner._card_git(root, *a, env=env, **k)       # noqa: E731
    url = git("remote", "get-url", "origin").stdout.strip()
    if not url:
        return
    _, tip, err = runner._remote_tip(root, url, env)
    if err:
        return
    for rel in git("diff", "--name-only", "HEAD", tip, "--", "docs/backlog").stdout.splitlines():
        runner.align_card_index(root, rel, tip, env)


def open_prs(project_path, cards, env):
    """`(PR 을 기다리는 카드 경로 집합, {경로: 까닭})`. `검토` 카드에만 PR 을 묻는다 — 열린 PR 이거나 읽지 못한 카드(막는 쪽으로 넘어진다)."""
    opened, why = set(), {}
    for c in cards:
        if c["상태"] != "검토":
            continue
        try:
            pr, err = latest_pr(project_path, c["file"][:-3], env)
        except OSError as e:
            pr, err = None, "PR 상태를 읽지 못함: %s" % e
        if err:
            opened.add(c["path"])
            why[c["path"]] = err
        elif pr and pr["state"] == "OPEN":
            opened.add(c["path"])
    return opened, why


def _project_env(project_path):
    """자식 프로세스에만 넣는 계정 토큰. 계정 칸이 없거나 토큰이 없으면 그대로."""
    env = dict(os.environ)
    try:
        account = runner.load_models(project_path).get("_githubAccount")
    except Exception:                # noqa: BLE001 — 설정을 못 읽어도 바퀴는 돈다
        account = None
    token = gh_token(account) if account else None
    if token:
        env["GH_TOKEN"] = token
    return env


def sync_remote(project_path):
    """원격 기준 가지를 빨리감기로만 받는다. `(건너뛴 까닭, 받은 원격 끝 sha)` — 받았거나 받을 것이 없으면 까닭이 None,
    원격이 없거나 받지 못하면 끝이 None. 예외를 내지 않는다.
    받는 조건: 작업 사본이 기준 가지에 있고 · 커밋 안 된 변경이 없거나 카드 기계 열쇠 줄뿐이고 · 빨리감기가 된다.
    병합·되감기·덮어쓰기는 하지 않는다."""
    try:
        if not os.path.exists(os.path.join(project_path, ".git")):
            return None, None
        env = _project_env(project_path)
        git = lambda *a, **k: runner._card_git(project_path, *a, env=env, **k)       # noqa: E731
        url = git("remote", "get-url", "origin").stdout.strip()
        if not url:
            return None, None
        base, tip, err = runner._remote_tip(project_path, url, env)
        if err:
            return "원격을 받지 못함: " + err, None
        cur = git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip() or "(분리된 HEAD)"
        if cur != base:
            return "기준 가지가 아닌 가지 %s 에 있음" % cur, tip
        for line in git("status", "--porcelain", "--untracked-files=no").stdout.splitlines():
            rel = line[3:].strip().strip('"')
            if line[:2] in (" M", "M ", "MM") and rel.startswith("docs/backlog/") and rel.endswith(".md"):
                old = git("show", "HEAD:" + rel)
                try:
                    with open(os.path.join(project_path, rel), encoding="utf-8") as f:
                        new = f.read()
                except (OSError, UnicodeDecodeError):
                    return "커밋 안 된 변경: " + rel, tip
                if old.returncode == 0 and runner.card_without_keys(old.stdout) == runner.card_without_keys(new):
                    continue
            return "커밋 안 된 변경: " + rel, tip
        if git("merge-base", "--is-ancestor", tip, "HEAD").returncode == 0:
            return None, tip
        if git("merge-base", "--is-ancestor", "HEAD", tip).returncode:
            return "빨리감기가 안 됨: 작업 사본 %s 에 원격에 없는 커밋이 있음" % base, tip
        align_cards(project_path, env)
        res = git("merge", "--ff-only", tip)
        if res.returncode:
            return "빨리감기가 안 됨: " + ((res.stderr or res.stdout).strip().splitlines() or ["?"])[-1], tip
        return None, tip
    except Exception as e:                # noqa: BLE001 — 원격 맞추기가 바퀴를 죽이지 않는다
        return "원격을 받지 못함: %s" % e, None


def mirror_path(project_path):
    """그 프로젝트의 거울 작업 폴더 — `runner.MIRROR_DIR/<경로 해시>/<프로젝트 폴더 이름>`. 폴더 이름은 머리말 올리기 결과 파일 이름(`card_push`)과 같게 둔다."""
    p = os.path.abspath(project_path)
    return os.path.join(runner.MIRROR_DIR, hashlib.sha1(p.encode("utf-8")).hexdigest()[:8], os.path.basename(p))


def _last_pushed(dest, rel, tip):
    """원격 끝 `tip` 의 이력에서 이 기기가 마지막으로 올린 그 카드 판의 머리말(`Loop-Card-Host` 꼬리표 커밋). 없으면 None —
    `runner._base_map` 과 달리 공통 조상으로 물러나지 않는다(물러나면 사람이 원격에서 고친 열쇠와의 맞물림을 놓친다)."""
    sha = runner._card_git(dest, "log", tip, "-n1", "--format=%H",
                           "--grep=^Loop-Card-Host: %s$" % re.escape(socket.gethostname()), "--", rel).stdout.strip()
    if not sha:
        return None
    shown = runner._card_git(dest, "show", "%s:%s" % (sha, rel))
    return runner._head_map(shown.stdout) if shown.returncode == 0 else None


def _rebase_card(dest, rel, base_text, tip):
    """이 기기가 쓴 흔적이 있는 거울 카드(`base_text` = 쓰기 전 색인 판)를 원격 끝 판 위에 이 기기의 머리말 열쇠만 얹어 다시 쓴다.
    합치기는 `runner._merge_keys` 다 — 색인 판을 기준으로 맞물리지 않으면 이 기기가 마지막으로 올린 판(`_last_pushed`)을 기준으로
    한 번 더 본다(러너의 마지막 쓰기만 못 올라간 카드가 영영 맞물리지 않음으로 남지 않게). 본문이 쓰기 전과 다르거나 원격에 카드가 없으면 그대로 둔다. 같은 열쇠를 양쪽이 다르게 고쳤으면
    그대로 두고 그 열쇠를 돌려준다(아니면 None)."""
    path = os.path.join(dest, rel)
    shown = runner._card_git(dest, "show", "%s:%s" % (tip, rel))
    with open(path, encoding="utf-8") as f:
        mine = f.read()
    if shown.returncode or runner.card_without_keys(mine) != runner.card_without_keys(base_text):
        return None
    m, t, b = runner._head_map(mine), runner._head_map(shown.stdout), runner._head_map(base_text)
    if m is None or t is None or b is None:
        return None
    values, conflict = runner._merge_keys(m, t, b)
    if conflict:
        pushed = _last_pushed(dest, rel, tip)
        if pushed is not None:
            values, conflict = runner._merge_keys(m, t, pushed)
    if conflict:
        return conflict
    tmp = path + ".dispatch.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(runner._apply_keys(shown.stdout, values) if values else shown.stdout)
    os.replace(tmp, path)
    return None


def _rescue(dest, rel, project_path):
    """원격 끝이 더한 파일과 이름이 같은, 거울에만 있던(추적하지 않던) 카드를 작업 사본 `docs/backlog` 로 아이디어로 옮긴다 —
    회고가 거울에 쓴 카드를 원격 판으로 덮어 잃지 않게. 같은 이름이 있으면 `<이름>-2.md` … 로. 옮긴 이름, 카드가 아니거나 못 옮기면 None."""
    if not (rel.startswith("docs/backlog/") and rel.endswith(".md") and "/" not in rel[len("docs/backlog/"):]):
        return None
    home = os.path.join(project_path, "docs", "backlog")
    stem, n, new = os.path.splitext(os.path.basename(rel))[0], 1, os.path.basename(rel)
    while os.path.exists(os.path.join(home, new)):
        n += 1
        new = "%s-%d.md" % (stem, n)
    try:
        before = runner.list_cards(home)
        os.makedirs(home, exist_ok=True)
        shutil.move(os.path.join(dest, rel), os.path.join(home, new))
        runner.demote_new_cards(home, before)
    except OSError:
        return None
    return new


def mirror(project_path, tip, keep=()):
    """원격 끝 `tip` 에 맞춘 배차 몫 거울 작업 폴더 `(경로, 알릴 까닭 목록, 맞물리지 않은 카드 파일 이름 집합)` — 못 맞추면 경로가 None 이고 까닭이 하나.
    `mirror_path` 에 분리된 HEAD 의 작업 폴더로 두고 `MIRROR_PATHS` 만 꺼낸다(처음 한 번 만들고 바퀴마다 끝을 옮긴다).
    `keep`(돌고 있거나 막 넘긴 카드 파일 이름)은 파일도 색인 판도 건드리지 않는다 — 원격에서 지워졌어도 끝난 뒤 바퀴에 정리한다.
    이 기기가 쓴 흔적이 있는 파일(색인 판과 다른 파일)은 원격 판으로 덮지 않고 `_rebase_card` 로 합친다. 같은 열쇠를 양쪽이 다르게 고친
    카드는 색인 판을 쓰기 전 판으로 두어 바퀴마다 다시 맞물림을 알린다(조용히 이 기기 값으로 굳지 않게).
    원격에서 지운 파일은 지운다 — 이 기기가 쓴 흔적이 머리말뿐이면 함께 지우고, 본문까지 다르면 남기고 알린다. 사람의 작업 사본은 건드리지 않는다."""
    dest = mirror_path(project_path)
    git = lambda *a, **k: runner._card_git(dest, *a, **k)       # noqa: E731
    if not os.path.isdir(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        res = runner._card_git(project_path, "worktree", "add", "-f", "--detach", "--no-checkout", dest, tip)
        if res.returncode:
            return None, ["거울 작업 폴더를 만들지 못함: " + ((res.stderr or res.stdout).strip().splitlines() or ["?"])[-1]], set()
    listed = lambda: set(filter(None, git("ls-files", "-z", "--", *MIRROR_PATHS).stdout.split("\0")))  # noqa: E731
    keep = {"docs/backlog/" + f for f in keep if os.path.exists(os.path.join(dest, "docs", "backlog", f))}
    mix = runner.mixed(dest)
    mixed_rels = {"docs/backlog/" + n for n in mix}
    written = {}
    for rel in filter(None, git("diff", "--name-only", "-z", "--", *MIRROR_PATHS).stdout.split("\0")):
        if rel not in keep and rel not in mixed_rels and os.path.exists(os.path.join(dest, rel)):
            written[rel] = git("show", ":" + rel).stdout
    entries = {e.split("\t", 1)[1]: e for e in git("ls-files", "-s", "-z", "--", *(keep | set(written))).stdout.split("\0")
               if "\t" in e} if keep or written else {}
    before = listed()
    old = git("rev-parse", "-q", "--verify", "HEAD").stdout.strip()
    res = git("reset", "-q", tip)
    if not old or res.returncode:
        return None, ["거울 작업 폴더를 원격 끝으로 옮기지 못함: " + ((res.stderr or res.stdout).strip().splitlines() or ["?"])[-1]], set()
    gone = before - listed()
    notes, hold, conflicted = [], set(keep), set()
    for rel in sorted(gone - keep):
        path = os.path.join(dest, rel)
        if rel in written:
            with open(path, encoding="utf-8") as f:
                if runner.card_without_keys(f.read()) != runner.card_without_keys(written[rel]):
                    notes.append("원격에서 지운 카드에 이 기기가 고친 본문이 있어 거울에 남김: %s" % rel)
                    continue
        if os.path.exists(path):
            os.remove(path)
    for rel, base_text in written.items():
        if rel in gone:
            continue
        key = _rebase_card(dest, rel, base_text, tip)
        if key:
            hold.add(rel)
            conflicted.add(os.path.basename(rel))
            notes.append("머리말 %s 을 이 기기와 원격이 다르게 고쳐 맞물리지 않음: %s" % (key, rel))
    for name, entry in sorted(mix.items()):
        rel, path = "docs/backlog/" + name, os.path.join(dest, "docs", "backlog", name)
        if rel in keep:
            conflicted.add(name)
            notes.append("올린 뒤 거울을 맞추지 못함: %s" % rel)
            continue
        if not os.path.exists(path):
            runner.mark_mixed(dest, name, None)
            continue
        shown = git("show", "%s:%s" % (tip, rel))
        if shown.returncode == 0 and isinstance(entry, dict) and runner.file_sig(path) == entry.get("파일"):
            tmp = path + ".dispatch.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(shown.stdout)
            os.replace(tmp, path)
            runner.mark_mixed(dest, name, None)
            continue
        conflicted.add(name)
        notes.append("올린 뒤 거울을 맞추지 못함: %s" % rel)
    restore = "".join(entries[rel] + "\0" for rel in hold if rel in entries)
    if restore and git("update-index", "-z", "--index-info", input=restore).returncode:
        return None, ["거울 작업 폴더의 색인 판을 되돌리지 못함"], set()
    todo = []
    for rel in git("diff", "--name-only", "-z", "--", *MIRROR_PATHS).stdout.split("\0"):
        if not rel or rel in keep or rel in written or rel in mixed_rels:
            continue
        if rel not in before and os.path.exists(os.path.join(dest, rel)):
            moved = _rescue(dest, rel, project_path)
            if not moved:
                notes.append("원격이 더한 파일과 이름이 같은 거울의 파일을 덮지 않음: %s" % rel)
                continue
            notes.append("원격이 더한 파일과 이름이 같은 거울의 카드를 작업 사본으로 옮김: %s → %s" % (rel, moved))
        todo.append(rel)
    if todo and git("checkout-index", "-f", "-z", "--stdin", input="\0".join(todo)).returncode:
        return None, ["거울 작업 폴더에 원격 끝의 파일을 꺼내지 못함"], set()
    return dest, notes, conflicted


def source(project_path, keep=()):
    """`(카드·요청·시나리오를 읽고 카드 머리말을 쓰는 프로젝트 자리, 건너뛴 까닭 목록, 이 바퀴에 일해도 되는가, 뺄 카드)`.
    뺄 카드는 `blocked_cards` — 작업 사본이면 빈 집합. 상주·한 번짜리 배차가 함께 쓴다.
    원격을 빨리감기로 받는다(`sync_remote`). 머리말 고침이 원격에 올라가지 않는 배차(`runner.CARD_PUSH_DIR` 없음, 인계 방식 local)는
    작업 사본이 참이라 늘 작업 사본이다. 아니면 작업 사본이 원격 끝을 못 따라가거나 거울이 이미 있을 때 원격 끝으로 옮긴 거울(`mirror`)이다 —
    한 번 거울로 돈 프로젝트는 작업 사본으로 물러나지 않는다. 받기나 옮기기가 실패한 바퀴에는 옮기지 않은 거울과 「일하지 않음」을 돌려준다."""
    why, tip = sync_remote(project_path)
    whys = [why] if why else []
    if not (runner.MIRROR_DIR and runner.CARD_PUSH_DIR) or runner.load_models(project_path).get("_handoff") == "local":
        return project_path, whys, True, set()
    dest = mirror_path(project_path)
    had = os.path.isdir(dest)
    if tip and (why or had):
        try:
            got, notes, conflicted = mirror(project_path, tip, keep)
        except OSError as e:
            got, notes, conflicted = None, ["거울 작업 폴더를 쓰지 못함: %s" % e], set()
        whys += notes
        if got:
            return got, whys, True, blocked_cards(project_path, got, conflicted)
    return (dest, whys, False, set()) if had else (project_path, whys, True, set())


def _head(project_path):
    """작업 사본 `HEAD` 의 sha. 못 읽으면 빈 값."""
    try:
        res = _run(["git", "rev-parse", "HEAD"], project_path, None)
        return res.stdout.strip() if res.returncode == 0 else ""
    except OSError:
        return ""


def version_drift():
    """상주 배차 자신의 판과 지금 설치된 판이 다르면 「<자기 판> → <설치된 판>」. 플러그인이 아니거나 한쪽이라도 못 읽으면 None."""
    if not runner.PLUGIN:
        return None
    try:
        with open(PLUGIN_JSON, encoding="utf-8") as f:
            mine = json.load(f)["version"]
        with open(os.path.join(os.path.expanduser(CONFIG_DIR), "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            plugins = json.load(f)["plugins"]
        key = next(k for k in sorted(plugins) if k.split("@", 1)[0] == runner.PLUGIN)
        # 한 열쇠 아래 사용자 범위와 다른 프로젝트의 프로젝트 범위 항목이 섞인다 — 사용자 범위(또는 옛 모양)만 본다.
        theirs = next(e["version"] for e in plugins[key]
                      if isinstance(e, dict) and (e.get("scope") == "user" or ("scope" not in e and "projectPath" not in e)))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration):
        return None
    if not (isinstance(mine, str) and mine and isinstance(theirs, str) and theirs) or mine == theirs:
        return None
    return "%s → %s" % (mine, theirs)


def 상주_켜기():
    """로그인 항목 파일 하나를 쓰고 등록한다 — 지금 이 dispatch.py 를 가리킨다. 보드의 등록은 건드리지 않는다."""
    path = os.path.join(board.LAUNCH_DIR, LAUNCH_LABEL + ".plist")
    os.makedirs(board.LAUNCH_DIR, exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump({"Label": LAUNCH_LABEL, "ProgramArguments": [sys.executable, os.path.abspath(__file__), "--상주"],
                       "RunAtLoad": True, "KeepAlive": True, "AbandonProcessGroup": True,
                       "EnvironmentVariables": {"PATH": board._상주_PATH()}}, f)
    domain = "gui/%d" % os.getuid()
    board._launchctl(["bootout", "%s/%s" % (domain, LAUNCH_LABEL)])      # 이미 있으면 내린다 — 없어서 실패해도 무방
    rc, err = board._상주_등록(domain, path)
    if rc:
        print("로그인 항목을 등록하지 못했다: %s" % err)
        return 1
    print("켰다 — 로그인 때 상주 배차가 뜬다: %s" % path)
    return 0


def 상주_끄기():
    board._launchctl(["bootout", "gui/%d/%s" % (os.getuid(), LAUNCH_LABEL)])
    try:
        os.remove(os.path.join(board.LAUNCH_DIR, LAUNCH_LABEL + ".plist"))
    except FileNotFoundError:
        pass
    print("껐다")
    return 0


def _key(name, card):
    """넘긴·돌고 있는 카드의 열쇠 — (프로젝트 이름, 카드 파일 이름). 작업 사본과 거울 어느 쪽에서 읽어도 같은 카드다."""
    return name, card["file"]


def _at(src, name, keys):
    """열쇠 가운데 그 프로젝트 것을 `src` 의 카드 경로 집합으로 — 경로로 비교하는 `pick_next`·`pick_rehandoff` 에 넘긴다."""
    return {os.path.join(src, "docs", "backlog", f) for n, f in keys if n == name}


class _Why(dict):
    """프로젝트 이름 → 건너뛴 까닭. 같은 바퀴에 까닭이 둘 이상이면 덮어쓰지 않고 「 · 」 로 잇는다."""

    def __setitem__(self, name, why):
        old = self.get(name)
        if old and why not in old.split(" · "):
            why = "%s · %s" % (old, why)
        elif old:
            why = old
        super().__setitem__(name, why)


class _Resident:
    """상주 배차 — 바퀴마다 프로젝트를 원격과 맞추고, 병합된 카드를 정리하고, 대기 카드를 집고, 살아 있음 파일을 쓴다.
    인자 없는 배차가 「한 번」 동안만 들고 있던 상태(handed·dead·shown)는 여기서 바퀴마다 풀린다."""

    def __init__(self):
        self.handed = set()      # 넘긴 카드 열쇠(`_key`) — 러너가 돌지 않고 디스크 상태가 대기가 아니게 된 것을 보면 풀린다
        self.running = {}        # 카드 열쇠 → (프로젝트 이름, 프로세스, 카드)
        self.dead = set()        # 토큰을 못 얻어 더 보지 않는 프로젝트 — 바퀴마다 토큰을 다시 묻는다
        self.probed = {}         # 재인계 후보 카드 열쇠 → 판정한 때의 카드 자리 HEAD
        self.prev_shown, self.cur_shown = set(), set()
        self.skipped, self.skipwheel = _Why(), set()
        self.paths = {}
        self.srcs = {}
        self.blocked = {}        # 프로젝트 이름 → 이 바퀴에 집기·승격·이어받기·요청에서 뺄 카드 파일 이름(`blocked_cards`)
        self.seen = {}           # 자동 이어받기 후보 카드 열쇠 → 처음 본 때(`_mono`) — 메모리에만 둔다
        self.marked = {}         # 프로젝트 이름 → 산 넘김 표지가 있는 카드 파일 이름(`marked`) — 잠금 안에서 바퀴마다 다시 읽는다
        self.wheel, self.stop, self.drift = 0, False, ""
        self.cap = max_parallel()
        self.turn = None         # 마지막으로 카드를 받은 프로젝트 이름 — 바퀴를 넘어 이어진다
        self.since = {}          # 프로젝트 이름 → `waited_since` 결과, 바퀴마다 새로
        self.lowmem = False      # 이 바퀴에 메모리가 모자라 새 카드를 더 띄우지 않는다
        self.memory_told = False # 메모리를 못 읽었다는 줄을 이 바퀴에 찍었는가

    def own(self):
        """이 배차가 띄워 아직 거두지 않은 `(프로젝트 경로, 카드 파일)` 들."""
        return [(self.paths[name], card["file"]) for name, _, card in self.running.values()]

    def full(self):
        """기기 전체에서 도는 카드가 상한에 닿았는가."""
        return machine_running(self.own()) >= self.cap

    def write(self):
        data = {"기기": this_machine(), "때": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "바퀴": self.wheel,
                "pid": os.getpid(), "멈춤": self.stop, "판바뀜": self.drift,
                "카드": [{"프로젝트": name, "카드": card["file"]} for name, _, card in self.running.values()],
                "건너뜀": dict(self.skipped)}
        tmp = "%s.tmp%d" % (STATUS_FILE, os.getpid())
        try:
            os.makedirs(os.path.dirname(STATUS_FILE), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, STATUS_FILE)
        except OSError:
            pass

    def reap(self):
        for key, (name, proc, card) in list(self.running.items()):
            if proc.poll() is None:
                continue
            del self.running[key]
            release(self.paths[name], card["file"], proc.pid)
            if board.front_matter(card["path"]).get("상태", "") != "대기":
                self.handed.discard(key)
            with machine_lock() as ok:       # 거울·카드를 쓰는 자리 — 못 쥐면 다음 바퀴의 `visit` 가 정리한다
                if ok:
                    backlog.tidy(self.paths[name], 실행=True, src=self.srcs.get(name))     # 병합된 카드를 완료로, 끝 보고 방아쇠
                    endreport.auto(self.paths[name], src=self.srcs.get(name))

    def prepare(self, name, path, device):
        """프로젝트 하나를 원격과 맞추고 요청·정리·승격·자동 이어받기를 마친다. 새 카드를 집을 수 있으면 카드 자리(`source`), 아니면 None."""
        if name in self.dead:
            account = runner.load_models(path).get("_githubAccount")
            if account and not gh_token(account):
                self.skipped[name] = "계정 토큰 없음"
                return None
            self.dead.discard(name)
        src, whys, live, self.blocked[name] = source(path, keep={f for n, f in self.running if n == name} | marked(path))
        self.marked[name] = marked(path)
        for why in whys:
            self.skipped[name] = why
        self.srcs[name] = src
        if not live:
            return None
        self.requests(name, path, src)
        backlog.tidy(path, 실행=True, src=src)
        for line in promote(path, name, src, self.blocked[name]):
            self.cur_shown.add(line)
            if line not in self.prev_shown:
                print(line)
        cards, why = read_cards(src)
        for line in ([] if why else prereq_notes(name, cards, lists(src))):
            self.cur_shown.add(line)
            if line not in self.prev_shown:
                print(line)
        self.auto_resume(name, path, src)
        self.since[name] = waited_since(src)        # 승격까지 마친 뒤에 읽는다
        return src

    def fill(self, pool, order):
        """자리가 남는 동안 프로젝트를 돌아가며 한 번에 한 장씩 집는다. `pool` = {이름: (경로, 카드 자리, 기기)} — 집을 것이 없다고
        답한 프로젝트는 빠진다. `order` = 프로젝트 목록 순서."""
        while pool:
            with machine_lock() as ok:
                if not ok:
                    for name in pool:
                        self.skipped[name] = LOCK_BUSY
                    return
                if self.full():
                    return
                for name, (path, _, _) in pool.items():
                    self.marked[name] = marked(path)
                name = self.next_project(pool, order)
                before = len(self.running)
                try:
                    more = self.take(name, *pool[name])
                except Exception as e:        # noqa: BLE001 — 한 프로젝트의 탈이 상주를 죽이지 않는다
                    self.skipped[name] = "오류: %s" % e
                    more = False
                if len(self.running) > before:
                    self.turn = name
                if not more:
                    del pool[name]
            self.write()
            if self.lowmem:
                return

    def next_project(self, pool, order):
        """다음에 집을 프로젝트 — ① 고를 수 있는 긴급 카드가 있는 프로젝트(그 카드가 대기로 먼저 온 것부터, 모르면 목록 순)
        ② 돌고 있는 카드가 없는 프로젝트 ③ 그 밖. ②·③ 안에서는 `turn` 의 다음부터 목록 순."""
        start = order.index(self.turn) + 1 if self.turn in order else 0

        def key(name):
            path, src, device = pool[name]
            try:
                urgent = self.urgent(name, path, src, device)
            except Exception:             # noqa: BLE001 — 훑기의 탈은 `take` 가 다시 만나 까닭을 남긴다
                urgent = None
            if urgent is not None:
                return 0, urgent, order.index(name)
            busy = 1 if project_running(path, self.own()) else 0
            return 1, busy, (order.index(name) - start) % len(order)
        return min(pool, key=key)

    def urgent(self, name, path, src, device):
        """지금 집을 수 있는 긴급 카드가 있으면 그 카드가 대기로 온 때(모르면 무한대), 없으면 None."""
        cards, why = read_cards(src)
        if why or not any(c["상태"] == "대기" and priority_rank(c["우선"]) == PRIORITY["긴급"] for c in cards):
            return None
        card, _ = self.pick(name, path, src, device, cards)
        if card is None or priority_rank(card["우선"]) != PRIORITY["긴급"]:
            return None
        return _waited(self.since.get(name, {}), card)

    def pick(self, name, path, src, device, cards):
        """`cards` 에서 지금 집을 대기 카드 `(카드, 건너뛴 까닭)`."""
        at = lambda keys: _at(src, name, keys)        # noqa: E731
        blocked = _at(src, name, {(name, f) for f in self.blocked.get(name, ())})
        others = {(name, f) for f in self.marked.get(name, ())} - set(self.running)   # 다른 배차가 넘겨 도는 카드
        opened, pr_why = set(), {}
        if any(c["상태"] == "검토" for c in cards):
            opened, pr_why = open_prs(path, cards, _project_env(path))
        card, why = pick_next(cards, at(self.handed | self.skipwheel | others) | blocked, at(set(self.running) | others),
                              held(path, src), lists(src),
                              device=device, opened=opened, shared=shared_files(src), since=self.since.get(name))
        if why == WAIT_PR and pr_why:
            why = next(iter(pr_why.values()))
        return card, why

    def memory_short(self):
        """남은 메모리가 기준보다 적으면 까닭을 건너뜀에 남기고 True. 모르면 바퀴에 한 번 알리고 False."""
        free = free_memory_gb()
        if free is None:
            if not self.memory_told:
                self.memory_told = True
                print("남은 메모리를 읽지 못해 maxParallel 만으로 돈다 — %s" % (_memory_why or "까닭 모름"), flush=True)
            return False
        need = min_free_memory_gb()
        if free >= need:
            return False
        self.lowmem = True
        self.skipped["남은 메모리"] = "남은 메모리 %.1fGB 가 기준 %gGB 보다 적어 새 카드를 띄우지 않음" % (free, need)
        return True

    def visit(self, name, path, device):
        """프로젝트 하나만 맞추고 집는다 — 바퀴(`run`)의 두 단계를 한 프로젝트에 대해."""
        src = self.prepare(name, path, device)
        if src:
            self.fill({name: (path, src, device)}, [name])

    def auto_resume(self, name, path, src):
        """일시적 실패로 멈춘 이 기기의 보류 카드를 AUTO_RESUME_WAIT 초 기다린 뒤 실행마다 한 번 `--resume` 으로 잇는다.
        「한 번」은 실행 폴더의 표지 파일만으로 센다. 사람 요청(`requests`)이 먼저 돌고, 돌고 있는 카드·동시 상한이 찬 바퀴는 미룬다.
        카드는 `src`(`source`)에서 읽고, 실행 폴더는 프로젝트 `path` 옆에서 찾는다 — 이 둘은 다른 자리일 수 있다."""
        folder = os.path.join(src, "docs", "backlog")
        live = set()
        for fname in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            card_path = os.path.join(folder, fname)
            if not (fname.endswith(".md") and os.path.isfile(card_path)):
                continue
            key = (name, fname)
            if key in self.running or fname in self.marked.get(name, ()):
                continue
            head = board.front_matter(card_path)
            if fname in self.blocked.get(name, ()) or not auto_resume_candidate(head):
                continue
            live.add(key)
            first = self.seen.setdefault(key, _mono())
            if _mono() - first < AUTO_RESUME_WAIT or self.full():
                continue
            stem = os.path.splitext(fname)[0]
            wd, _ = runner.pick_run_dir("%s.%s" % (path.rstrip("/"), stem), stem)
            if not wd:
                self.skipped[name] = "이어받을 실행 폴더가 없다: %s" % fname
                continue
            if has_auto_mark(wd):
                continue
            if not check_account(path, card_path):
                self.dead.add(name)
                self.skipped[name] = "계정 토큰 없음"
                break
            if not claim(path, fname):
                continue                       # 다른 배차가 넘겨 도는 카드다
            if not write_auto_mark(wd):
                release(path, fname)
                print("자동 이어받기 안 함 — %s/%s: 표지를 쓰지 못함" % (name, fname))
                continue
            try:
                prev = json.loads(head.get("요청결과") or "{}")
            except ValueError:
                prev = {}
            number = prev.get("번호") if isinstance(prev, dict) else None
            if not (isinstance(number, str) and number) or number.startswith("자동:"):
                number = None                  # 사람 요청 번호만 그대로 둔다 — 지난 자동 번호는 이번 실행 것으로 바꾼다
            row = {"번호": number or "자동:%s" % os.path.basename(wd.rstrip("/")), "종류": "자동 이어받기", "결과": "이어받음",
                   "까닭": "%s로 멈춘 뒤 10분 기다려 배차가 스스로 이어받음" % head.get("멈춘종류"),
                   "때": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}
            if not _set_head(card_path, 요청결과=json.dumps(row, ensure_ascii=False)):
                print("자동 이어받기 보임칸을 쓰지 못함 — %s/%s" % (name, fname))
            print("자동 이어받음 — %s/%s" % (name, fname))
            self.seen.pop(key, None)
            self.handed.add(key)
            env = dict(os.environ, STOP_LOOP_DEVICE=this_machine())
            self.running[key] = (name, spawn(path, fname, [sys.executable, RUNNER, path, card_path, "--resume"], env),
                                 {"file": fname, "path": card_path})
        for key in [k for k in self.seen if k[0] == name and k not in live]:
            del self.seen[key]

    def requests(self, name, path, src):
        """원격에서 받은 `docs/backlog/_요청/*.json`(보드가 올린 답·이어받기·보류로 두기·고칠 점)를 이 기기가 돌던 카드에 대해서만 처리한다.
        요청과 카드는 `src`(`source`)에서 읽고 쓴다.
        답·이어받기·보류로 두기는 보류 카드만, 고칠 점은 PR 이 열린 검토 카드만 받는다 — 고칠 점은 `runner.start_fix` 로 07 입력을 두고
        07 부터 이어받게 한다. PR 상태를 못 읽으면 아무것도 쓰지 않고 다음 바퀴에 다시 본다.
        처리했는가는 카드 머리말 `요청결과` 의 번호로 가른다. 띄우기 전에 그 값을 쓰고 못 쓰면 띄우지 않는다. 동시 상한이 찼거나
        그 카드가 이미 돌고 있으면 아무것도 쓰지 않고 다음 바퀴로 미룬다."""
        folder = os.path.join(src, "docs", "backlog", "_요청")
        if not os.path.isdir(folder):
            return
        for fname in sorted(os.listdir(folder)):
            if not fname.endswith(".json"):
                continue
            try:
                with open(os.path.join(folder, fname), encoding="utf-8") as f:
                    req = json.load(f)
                card_file, kind, number = req["카드"], req["종류"], req["번호"]
                if not (isinstance(card_file, str) and re.fullmatch(r"[^/\\\0]+\.md", card_file) and kind in ("답", "이어받기", "보류로 두기", "고칠 점")
                        and isinstance(number, str) and number):
                    raise ValueError("모양이 맞지 않음")
                if kind == "고칠 점" and not (isinstance(req.get("고칠 점"), str) and req["고칠 점"].strip()):
                    raise ValueError("고칠 점 글이 없음")
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.skipped[name] = "요청 파일을 읽지 못함: %s (%s)" % (fname, e)
                continue
            card_path = os.path.join(src, "docs", "backlog", card_file)
            if not os.path.isfile(card_path):
                self.skipped[name] = "요청 카드가 없다: %s" % card_file
                continue
            head = board.front_matter(card_path)
            try:
                done = json.loads(head.get("요청결과") or "{}")
            except ValueError:
                done = {}
            if isinstance(done, dict) and done.get("번호") == number:
                continue
            if card_file in self.blocked.get(name, ()) or not is_my_card(head.get("돈기계")):
                continue
            key = (name, card_file)
            if key in self.running or card_file in self.marked.get(name, ()) or self.full():
                continue

            def result(결과, 까닭="", **more):
                row = {"번호": number, "종류": kind, "결과": 결과, "까닭": 까닭, "때": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")}
                return _set_head(card_path, 요청결과=json.dumps(row, ensure_ascii=False), **more)
            why = None
            if kind == "고칠 점":
                if head.get("상태") != "검토":
                    why = "카드가 검토가 아님(지금 %s)" % (head.get("상태") or "모름")
            elif head.get("상태") != "보류":
                why = "카드가 보류가 아님(지금 %s)" % (head.get("상태") or "모름")
            elif kind == "이어받기" and head.get("멈춘종류") not in runner.AUTO_RESUME_KINDS:
                why = "멈춘종류가 일시적 실패가 아님(시간 초과도 아님, 지금 %s)" % (head.get("멈춘종류") or "없음")
            if why:
                result("못 받음", why)
                continue
            if kind == "보류로 두기":
                if result("보류로 둠", 단계=""):
                    print("보류로 둠 — %s/%s" % (name, card_file))
                continue
            if kind == "답":
                stem = os.path.splitext(card_file)[0]
                wd, _ = runner.pick_run_dir("%s.%s" % (path.rstrip("/"), stem), stem)
                if not wd:
                    result("못 받음", "이어받을 실행 폴더가 없다")
                    continue
                try:
                    append_human_answers(wd, number, req.get("답") or [])
                except (OSError, KeyError, TypeError) as e:
                    result("못 받음", "답을 쓰지 못함: %s" % e)
                    continue
            if kind == "고칠 점":
                stem = os.path.splitext(card_file)[0]
                try:
                    pr, err = latest_pr(path, stem, _project_env(path))
                except OSError as e:
                    pr, err = None, "PR 상태를 읽지 못함: %s" % e
                if err:
                    self.skipped[name] = "%s: %s" % (card_file, err)      # 쓰지 않는다 — 다음 바퀴에 다시 본다
                    continue
                if pr is None or pr.get("state") != "OPEN":
                    result("못 받음", "열린 PR 이 없다" if pr is None else "PR 이 이미 병합되었거나 닫혔다")
                    continue
                wd, fix_why = runner.start_fix(path, stem, number, req["고칠 점"])
                if not wd:
                    result("못 받음", fix_why)
                    continue
            if not check_account(path, card_path):
                self.dead.add(name)
                self.skipped[name] = "계정 토큰 없음"
                return
            if not claim(path, card_file):
                continue                       # 다른 배차가 넘겨 도는 카드다 — 쓰지 않고 다음 바퀴에 다시 본다
            if not result("이어받음"):
                release(path, card_file)
                print("요청 안 받음 — %s/%s: 요청 결과를 쓰지 못함" % (name, card_file))
                continue
            print("요청 받음 — %s/%s: %s" % (name, card_file, kind))
            self.handed.add(key)
            env = dict(os.environ, STOP_LOOP_DEVICE=this_machine())
            self.running[key] = (name, spawn(path, card_file, [sys.executable, RUNNER, path, card_path, "--resume"], env),
                                 {"file": card_file, "path": card_path})

    def take(self, name, path, src, device):
        """카드 하나를 `src`(`source`)에서 집어 러너를 띄웠으면(또는 그 카드를 빼고 다시 볼 것이 있으면) True."""
        cards, why = read_cards(src)
        at = lambda keys: _at(src, name, keys)        # noqa: E731
        blocked = _at(src, name, {(name, f) for f in self.blocked.get(name, ())})
        others = {(name, f) for f in self.marked.get(name, ())} - set(self.running)   # 다른 배차가 넘겨 도는 카드
        for c in cards:
            if _key(name, c) in self.handed and _key(name, c) not in self.running and c["상태"] != "대기":
                self.handed.discard(_key(name, c))
        card = None
        if not why:
            card, why = self.pick(name, path, src, device, cards)
        again = False
        if card is None and not (why and why not in (None, "진행 카드 있어 건너뜀", OTHER_DEVICE, WAIT_PR)):
            head = _head(src)
            probe = at(self.handed | others | {k for k, h in self.probed.items() if h == head}) | blocked
            before = set(probe)
            card = pick_rehandoff(path, cards, probe, at(set(self.running) | others), device=device)
            self.probed.update({(name, os.path.basename(p)): head for p in probe - before})
            again = card is not None
            if again:
                why = None
        if why:
            self.skipped[name] = why
            return False
        if card is None:
            stale = [c["file"] for c in cards if _key(name, c) in self.handed and _key(name, c) not in self.running and c["상태"] == "대기"]
            if stale:
                self.skipped[name] = "다시 넘기지 않음 — 러너가 상태를 바꾸지 않고 끝남: " + ", ".join(stale)
            return False
        key = _key(name, card)
        if board.front_matter(card["path"]).get("상태", "") != ("보류" if again else "대기"):
            self.skipwheel.add(key)        # 그 사이 다른 배차가 집었다 — 띄우지 않는다
            return True
        if self.memory_short():            # 넘김 표지·재인계 횟수를 쓰기 전에 본다
            if again:
                self.probed.pop((name, card["file"]), None)     # 메모리가 돌아온 바퀴에 다시 판정한다
            return False
        if not check_account(path, card["path"]):
            self.dead.add(name)
            self.skipped[name] = "계정 토큰 없음"
            return False
        if not claim(path, card["file"]):
            self.skipwheel.add(key)        # 다른 배차가 넘겨 도는 카드다 — 띄우지 않는다
            return True
        if not again and not claim_origin(name, path, card, device):
            self.skipwheel.add(key)        # 원격에서 다른 기기가 먼저 집었다 — 띄우지 않는다
            return True
        if again:
            n = _count(card) + 1
            if not _set_head(card["path"], 재인계=n):
                release(path, card["file"])
                print("재인계 안 함 — %s/%s: 재인계 횟수를 쓰지 못함" % (name, card["file"]))
                self.skipwheel.add(key)
                return True
            print("재인계 — %s/%s: 기준 가지가 고쳐짐, %d회째" % (name, card["file"], n))
        self.handed.add(key)
        args = [sys.executable, RUNNER, path, card["path"]] + (["--resume"] if again else [])
        env = dict(os.environ, STOP_LOOP_DEVICE=this_machine() or device)
        self.running[key] = (name, spawn(path, card["file"], args, env), card)
        return True

    def run(self, wheels):
        self.drift = version_drift() or ""
        self.write()                                  # 뜰 때 한 번 — 바퀴 0
        while True:
            self.wheel += 1
            t0 = time.time()
            self.drift = version_drift() or ""
            self.stop = os.path.exists(STOP_FILE)
            self.skipped, self.skipwheel, self.cur_shown = _Why(), set(), set()
            self.since, self.lowmem, self.memory_told = {}, False, False
            self.reap()
            self.write()
            if not (self.stop or self.drift):
                devices = {}
                try:
                    projects = load_projects(PROJECTS_JSON, devices)
                except (OSError, ValueError, KeyError, TypeError) as e:
                    self.skipped["프로젝트 목록"] = "프로젝트 목록을 읽지 못함: %s (%s)" % (PROJECTS_JSON, e)
                    projects = []
                self.paths.update(dict(projects))
                pool = {}             # 모든 프로젝트를 맞춘 뒤에 집는다 — 뒤 프로젝트의 긴급 카드를 먼저 알아야 한다
                for name, path in projects:
                    try:
                        with machine_lock() as ok:
                            if ok:
                                src = self.prepare(name, path, devices.get(name, ""))
                                if src:
                                    pool[name] = (path, src, devices.get(name, ""))
                            else:
                                self.skipped[name] = LOCK_BUSY
                    except Exception as e:        # noqa: BLE001 — 한 프로젝트의 탈이 상주를 죽이지 않는다
                        self.skipped[name] = "오류: %s" % e
                    self.write()
                try:
                    self.fill(pool, [name for name, _ in projects])
                except Exception as e:            # noqa: BLE001
                    self.skipped["배차"] = "오류: %s" % e
            self.prev_shown = self.cur_shown
            self.write()
            if wheels is not None and self.wheel >= wheels:
                break
            while time.time() < t0 + RESIDENT_EVERY:
                self.reap()
                time.sleep(POLL)
        while self.running:
            self.reap()
            time.sleep(POLL)
        self.write()
        return 0


def _summary(started, results, skipped):
    now = dt.datetime.now()
    if results:
        body = "돌린 카드 %d장: %s" % (len(results), ", ".join(
            "%s/%s=%s(종료 %s)" % r for r in results))
    else:
        body = "돌 것 없음"
    line = "배차 끝 — 띄움 %s · 끝남 %s · %s" % (
        started.strftime("%Y-%m-%d %H:%M"), now.strftime("%H:%M"), body)
    if skipped:
        line += " · 건너뜀: " + ", ".join("%s(%s)" % kv for kv in skipped.items())
    return line


HELP = """사용법: python3 dispatch.py [--상주 | --상주-켜기 | --상주-끄기]

배차 — 등록된 프로젝트의 대기 카드를 러너에 넘긴다. 옵션이 없으면 빌 때까지 한 번 돌고 끝난다.

  --상주              끝나지 않고 60초마다 원격을 받아 병합 카드를 정리하고 대기 카드를 띄운다
  --상주-켜기         로그인 때 상주 배차가 뜨게 하는 항목을 쓰고 등록한다
  --상주-끄기         로그인 자동 실행 항목을 내리고 지운다
  -h, --help          이 사용법을 찍고 끝난다 (아무 일도 하지 않는다)"""


def main(argv=None, wheels=None):
    argv = list(argv or [])
    if "-h" in argv or "--help" in argv:
        print(HELP)
        return 0
    if "--상주-켜기" in argv:
        return 상주_켜기()
    if "--상주-끄기" in argv:
        return 상주_끄기()
    if "--상주" in argv:
        return _Resident().run(wheels)         # `wheels` 는 시험 전용 — 바퀴를 그만큼 돌고 러너를 기다린 뒤 돌아온다
    started = dt.datetime.now()
    try:
        devices = {}
        projects = load_projects(devices=devices)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("배차를 시작하지 않는다 — 프로젝트 목록을 읽지 못함: %s (%s)" % (list_path(), e))
        return 2

    handed = set()       # 이번 배차가 넘긴 카드 열쇠(`_key`) — 러너가 시작 전에 끝나 대기로 남아도 다시 안 넘긴다
    running = {}         # 카드 열쇠 → (프로젝트 이름, 프로세스, 카드)
    dead = set()         # 이번 배차에서 더 보지 않는 프로젝트(토큰 없음)
    skipped = {}         # 프로젝트 이름 → 마지막 까닭
    results = []
    shown = set()        # 이미 찍은 승인 거부·승격 실패 줄 — 같은 줄은 배차 한 번에 한 번
    paths = dict(projects)
    srcs = {}            # 프로젝트 이름 → (`source` 의 자리, 일해도 되는가) — 처음과 그 프로젝트의 러너가 끝날 때마다 다시 정한다
    cap = max_parallel()   # 배차가 시작할 때 한 번 읽는다(경고도 한 번)

    def _one(name, path):
        """프로젝트 하나를 보고 카드를 하나 넘긴다 — 기기 단위 잠금 안에서 부른다."""
        nonlocal handed
        others = marked(path)                         # 다른 배차가 넘겨 도는 카드(넘김 표지)
        if name not in srcs:
            src, whys, live, blocked = source(path, keep={f for n, f in running if n == name} | others)
            srcs[name] = (src, live, blocked)
            if whys:
                skipped[name] = " · ".join(whys)
        src, live, blocked = srcs[name]
        barred = _at(src, name, {(name, f) for f in blocked})
        if not live:
            return
        at = lambda keys: _at(src, name, keys)    # noqa: E731
        others = {(name, f) for f in others} - set(running)
        for line in promote(path, name, src, blocked):
            if line not in shown:
                shown.add(line)
                print(line)
        cards, why = read_cards(src)
        card = None
        if not why:
            for line in prereq_notes(name, cards, lists(src)):
                if line not in shown:
                    shown.add(line)
                    print(line)
            card, why = pick_next(cards, at(handed | others) | barred, at(set(running) | others), held(path, src), lists(src),
                                  device=devices.get(name, ""), shared=shared_files(src))
        again = False
        if card is None and not (why and why not in (None, "진행 카드 있어 건너뜀", OTHER_DEVICE, WAIT_PR)):
            probe = at(handed | others) | barred
            card = pick_rehandoff(path, cards, probe, at(set(running) | others), device=devices.get(name, ""))
            handed |= {(name, os.path.basename(p)) for p in probe - barred}
            again = card is not None
            if again:
                why = None
        if why:
            skipped[name] = why
            return
        skipped.pop(name, None)
        if card is None:
            return
        if not check_account(path, card["path"]):
            dead.add(name)
            skipped[name] = "계정 토큰 없음"
            return
        if not claim(path, card["file"]):
            handed.add(_key(name, card))  # 다른 배차가 넘겨 도는 카드다 — 이번 배차는 다시 보지 않는다
            return
        if not again and not claim_origin(name, path, card, devices.get(name, "")):
            handed.add(_key(name, card))  # 원격에서 다른 기기가 먼저 집었다 — 이번 배차는 다시 보지 않는다
            return
        if again:
            n = _count(card) + 1     # 띄우기 전에 올린다 — 못 쓰면 상한이 안 먹으므로 띄우지 않는다
            if not _set_head(card["path"], 재인계=n):
                release(path, card["file"])
                print("재인계 안 함 — %s/%s: 재인계 횟수를 쓰지 못함" % (name, card["file"]))
                return
            print("재인계 — %s/%s: 기준 가지가 고쳐짐, %d회째" % (name, card["file"], n))
        handed.add(_key(name, card))
        args = [sys.executable, RUNNER, path, card["path"]] + (["--resume"] if again else [])
        env = dict(os.environ, STOP_LOOP_DEVICE=this_machine() or devices.get(name, ""))     # 러너가 머리말에 돈 기계로 쓴다
        running[_key(name, card)] = (name, spawn(path, card["file"], args, env), card)

    while True:
        for key, (name, proc, card) in list(running.items()):
            rc = proc.poll()
            if rc is not None:
                del running[key]
                release(paths[name], card["file"], proc.pid)
                status = board.front_matter(card["path"]).get("상태", "")
                results.append((name, card["file"], status, rc))
                src = srcs.pop(name, (None,))[0]
                with machine_lock() as ok:   # 거울·카드를 쓰는 자리 — 못 쥐면 상주 배차가 다음 바퀴에 정리한다
                    if ok:
                        backlog.tidy(paths[name], 실행=True, src=src)     # 병합된 카드를 완료로, 끝 보고 방아쇠(E-2 F-6)
                        endreport.auto(paths[name], src=src)
        for name, path in projects:
            if len(running) >= cap:
                break
            if name in dead:
                continue
            with machine_lock() as ok:
                if not ok:
                    skipped[name] = LOCK_BUSY
                    continue
                _one(name, path)
        if not running:
            break
        time.sleep(POLL)
    print(_summary(started, results, skipped))
    return 0


if __name__ == "__main__":
    runner.CARD_PUSH_DIR = os.path.expanduser("~/.stop-loop/card-push")   # 명령으로 띄울 때만 켠다
    runner.MIRROR_DIR = os.path.expanduser("~/.stop-loop/dispatch-mirror")
    HANDED_DIR = runner.HANDED_DIR = os.path.expanduser("~/.stop-loop/handed")
    LOCK_FILE = os.path.expanduser("~/.stop-loop/dispatch.lock")
    sys.exit(main(sys.argv[1:]))
