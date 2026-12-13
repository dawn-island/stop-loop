"""프로젝트 지도가 읽는 칸 — 시나리오 문서(`docs/plan/SC-*.md`)와 외부 서비스 대장(`docs/plan/외부.md`).

순수 함수 둘. 글을 받아 사전을 돌려주고, 파일·거울은 부르는 쪽이 읽는다. 칸이 없는 옛 문서는 빈 값이 된다.
`~~지운 글~~` 은 버린다.

    scenario(글) -> {"행위자": [이름], "외부": [이름], "선행 시나리오": ["SC-08"],
                     "요소": [{"번호": "E-2", "무엇": 글, "종류": 종류, "종류 설명": 글, "끝": bool, "없어짐": bool,
                              "선행": ["E-1"], "다른 시나리오 선행": ["SC-08/E-1"], "겹침": ["E-3"]}]}
    ledger(글)   -> [{"이름": 글, "주고받는 것": 글, "방식": 글, "상태": 글, "상대 담당": 글, "기다리는 것": 글, "갱신": 글}]

종류는 「카드」·「사람」·「외부 대기」·「다른 곳의 카드」·「카드 아님」(정한 낱말 없이 `(카드 아님)` 만 적힌 줄) 가운데 하나다.
「끝」은 종류 칸 끝에 `끝 YYYY-MM-DD` 가 적혔는가다 — 카드 없는 요소를 사람이 끝냈다고 적은 표시.
「겹침」은 선행 가운데 바로 뒤에 `(겹침)` 이 붙은 것(같은 파일을 고쳐 차례만 지키는 관계) — 이름은 「선행」·「다른 시나리오 선행」과 같은 꼴이다.
"""
import re
import sys

NOT_CARD = "(카드 아님)"
KINDS = {k.replace(" ", ""): k for k in ("외부 대기", "다른 곳의 카드", "사람", "카드")}
_KIND = re.compile(r"(외부\s*대기|다른\s*곳의\s*카드|사람|카드)\s*(?:[—–:-]\s*(.*))?$")
_DONE = re.compile(r"\s*끝\s*\d{4}-\d{2}-\d{2}\s*$")
_STRIKE = re.compile(r"~~.*?~~")
_PAREN = re.compile(r"\([^()]*\)")
_RANGE = re.compile(r"E-(\d+)\s*(?:~\s*(?:E-)?|[–—]\s*E-)(\d+)")
_REF = re.compile(r"SC-\d+|E-\d+")
_OVERLAP = re.compile(r"(?:(SC-\d+)\s*/\s*)?(E-\d+)\s*\(겹침\)")
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def _clean(cell):
    return re.sub(r"\s+", " ", _STRIKE.sub("", cell).replace("~~", "")).strip()


def _cells(line):
    line = line.strip()[1:]
    return [c.strip() for c in (line[:-1] if line.endswith("|") else line).split("|")]


def _tables(lines):
    out, rows = [], []
    for line in lines + [""]:
        if line.strip().startswith("|"):
            if not _SEPARATOR.match(line):
                rows.append(_cells(line))
        elif rows:
            out.append((rows[0], rows[1:]))
            rows = []
    return out


def _names(value):
    names = [n.strip() for n in _clean(value).split(",")]
    return [n for n in names if n and n not in ("없음", "—", "-")]


def _prereqs(cell, own):
    same, other = [], []
    text = _clean(cell)
    overlap = list(dict.fromkeys(e if sc in ("", own) else "%s/%s" % (sc, e) for sc, e in _OVERLAP.findall(text)))
    while _PAREN.search(text):
        text = _PAREN.sub("", text)
    text = _RANGE.sub(_expand, text)
    for chunk in text.split(","):
        scenario = None
        for ref in _REF.findall(chunk):
            if ref.startswith("SC-"):
                scenario = ref
                continue
            target, name = (same, ref) if scenario in (None, own) else (other, "%s/%s" % (scenario, ref))
            if name not in target:
                target.append(name)
    return same, other, [x for x in overlap if x in same or x in other]


def _expand(m):
    first, last = int(m.group(1)), int(m.group(2))
    return "·".join("E-%d" % n for n in (range(first, last + 1) if first <= last else (first, last)))


def _kind(kind_cell, cells):
    text = _clean(kind_cell)
    done = bool(_DONE.search(text))
    text = _DONE.sub("", text).replace(NOT_CARD, "").strip()
    m = _KIND.match(text)
    if m:
        return KINDS[re.sub(r"\s+", "", m.group(1))], (m.group(2) or "").strip(), done
    return ("카드 아님" if any(NOT_CARD in c for c in cells[1:]) else "카드"), text, done


def _at(cells, col, name):
    return cells[col[name]] if name in col and col[name] < len(cells) else ""


def scenario(text):
    lines = text.splitlines()
    title = re.search(r"^# .*?(SC-\d+)", text, re.M)
    own = title.group(1) if title else None
    head = {}
    first_section = next((i for i, l in enumerate(lines) if l.startswith("## ")), len(lines))
    for _, rows in _tables(lines[:first_section]):
        for cells in rows:
            if len(cells) >= 2:
                head.setdefault(cells[0], cells[1])
    out = {"행위자": _names(head.get("행위자", "")), "외부": _names(head.get("외부", "")),
           "선행 시나리오": list(dict.fromkeys(re.findall(r"SC-\d+", _clean(head.get("선행 시나리오", ""))))),
           "요소": []}
    section, start = [], None
    for i, l in enumerate(lines):
        if l.startswith("## "):
            if start is not None:
                break
            if l[3:].strip() == "요소":
                start = i
        elif start is not None:
            section.append(l)
    for header, rows in _tables(section):
        col = {name: i for i, name in enumerate(header)}
        for cells in rows:
            if not re.fullmatch(r"E-\d+", cells[0]):
                continue
            same, other, overlap = _prereqs(_at(cells, col, "선행"), own)
            kind, note, done = _kind(_at(cells, col, "종류"), cells)
            out["요소"].append({"번호": cells[0], "무엇": _clean(_at(cells, col, "무엇")), "종류": kind, "종류 설명": note,
                              "끝": done,
                              "없어짐": any(_clean(c).startswith("없어짐") for c in cells[1:]),
                              "선행": same, "다른 시나리오 선행": other, "겹침": overlap})
    return out


def ledger(text):
    for header, rows in _tables(text.splitlines()):
        if header and header[0] == "이름":
            return [{name: _clean(cells[i]) if i < len(cells) else "" for i, name in enumerate(header)}
                    for cells in rows if cells[0] and not cells[0].startswith("{")]
    return []


HELP = """사용법: python3 planmap.py [-h | --help]

planmap.py 는 명령으로 부르는 것이 아니라 보드·배차가 가져다 쓰는 모듈이다.

  scenario(글)        시나리오 문서(docs/plan/SC-*.md)에서 행위자·외부·요소를 읽는 함수
  ledger(글)          외부 서비스 대장(docs/plan/외부.md)의 표를 읽는 함수
  -h, --help          이 사용법을 찍고 끝난다 (아무 일도 하지 않는다)"""


if __name__ == "__main__":
    if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]:
        print(HELP)
