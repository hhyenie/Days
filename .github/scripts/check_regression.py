#!/usr/bin/env python3
"""#1 회귀 가드 — 한 번 정리한 스타일·요소가 되돌아가지 않았는지 HTML 을 검사한다.

검사 항목 (2026-12-31 HEAD 기준으로 모두 통과하는 상태):
  1) index.html / stats.html / viewer.html / start.html 에 `Pretendard` 가 없다.
     (네 화면은 system-ui 계열 글꼴 스택으로 통일됨. stats.html 은 CHART_FONT 도 같은 스택)
  2) viewer.html 에 `topMenuVer` / `datePill` 이 없다. (제거된 상단 메뉴 버전 표시·날짜 알약)
  3) 팝오버 화살표 의사요소 `#setupCard::before`(index.html), `#topMenu::before`(viewer.html) 이
     `background:#fff` / `background: #fff` 를 하드코딩하지 않는다. (background:inherit 사용)

앱 코드는 수정하지 않고 읽어서 검사만 한다.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
HTML_FILES = ["index.html", "stats.html", "viewer.html", "start.html"]

PRETENDARD_RE = re.compile(r"pretendard", re.I)
CHART_FONT_RE = re.compile(r"""\bCHART_FONT\s*=\s*(["'])(.*?)\1""", re.S)
TOP_MENU_VER_RE = re.compile(r"\btopMenuVer\b")
DATE_PILL_RE = re.compile(r"\bdatePill\b")
POPOVER_RULES = [
    ("index.html", "#setupCard::before"),
    ("viewer.html", "#topMenu::before"),
]
WHITE_BG_RE = re.compile(r"background(?:-color)?\s*:\s*#f{3,6}\b", re.I)

errors: list[str] = []
passed = 0


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def fail(file: str, line: int | None, msg: str) -> None:
    errors.append(f"{file}:{line}: {msg}" if line else f"{file}: {msg}")
    loc = f"file={file}" + (f",line={line}" if line else "")
    print(f"::error {loc}::{msg}")


def ok(msg: str) -> None:
    global passed
    passed += 1
    print(f"OK   {msg}")


def check_pretendard(texts: dict[str, str]) -> None:
    for name in HTML_FILES:
        text = texts[name]
        hits = list(PRETENDARD_RE.finditer(text))
        if hits:
            for h in hits[:5]:
                fail(name, line_of(text, h.start()), "`Pretendard` 언급이 남아 있습니다 — system-ui 계열 글꼴 스택으로 통일된 상태여야 합니다")
        else:
            ok(f"{name}: Pretendard 없음")

    # stats.html 차트 글꼴 상수
    stats = texts["stats.html"]
    m = CHART_FONT_RE.search(stats)
    if not m:
        fail("stats.html", None, "CHART_FONT 정의를 찾지 못했습니다")
    elif PRETENDARD_RE.search(m.group(2)):
        fail("stats.html", line_of(stats, m.start()), "CHART_FONT 에 Pretendard 가 있습니다")
    else:
        ok(f"stats.html: CHART_FONT 정의됨 (Pretendard 없음) — {m.group(2)[:60]}…")


def check_viewer_removed(text: str) -> None:
    for label, rx in (("topMenuVer", TOP_MENU_VER_RE), ("datePill", DATE_PILL_RE)):
        hits = list(rx.finditer(text))
        if hits:
            for h in hits[:5]:
                fail("viewer.html", line_of(text, h.start()), f"제거된 `{label}` 식별자가 viewer.html 에 다시 들어왔습니다")
        else:
            ok(f"viewer.html: {label} 없음")


def check_popover_rules(texts: dict[str, str]) -> None:
    for name, selector in POPOVER_RULES:
        text = texts[name]
        rule_re = re.compile(re.escape(selector) + r"\s*\{([^{}]*)\}")
        rules = list(rule_re.finditer(text))
        if not rules:
            fail(name, None, f"팝오버 화살표 규칙 `{selector}` 을(를) 찾지 못했습니다")
            continue
        for r in rules:
            body = r.group(1)
            line = line_of(text, r.start())
            wm = WHITE_BG_RE.search(body)
            if wm:
                fail(name, line, f"`{selector}` 가 `{wm.group(0)}` 로 흰색을 하드코딩합니다 — background:inherit 를 쓰세요")
            else:
                bg = re.search(r"background(?:-color)?\s*:\s*([^;]+)", body)
                val = bg.group(1).strip() if bg else "(background 선언 없음)"
                ok(f"{name}: {selector} 흰색 하드코딩 없음 (background: {val})")


def main() -> int:
    texts: dict[str, str] = {}
    for name in HTML_FILES:
        f = ROOT / name
        if not f.exists():
            fail(name, None, f"{name} 파일이 없습니다")
            continue
        texts[name] = f.read_text(encoding="utf-8")

    if len(texts) == len(HTML_FILES):
        check_pretendard(texts)
        check_viewer_removed(texts["viewer.html"])
        check_popover_rules(texts)

    if errors:
        print(f"\n회귀 가드 실패 — 오류 {len(errors)}건")
        return 1
    print(f"\n회귀 가드 통과 — 검사 {passed}개 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
