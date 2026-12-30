#!/usr/bin/env python3
"""#2 캐시 쿼리·표시 버전 검사 (push 전후 비교).

push 이벤트에서 직전 커밋(BASE_SHA = github.event.before)과 현재 커밋(HEAD_SHA = github.sha)을
비교해 "코드가 바뀌었는데 캐시 무효화(버전)가 빠진" 경우를 잡는다.

규칙
  A. start-core.js 가 바뀌면
      - start-core.js 의 `VERSION` 상수가 바뀌어야 한다.            (아니면 ERROR)
      - start.html 의 `start-core.js?v=NNN` 쿼리가 바뀌어야 한다.    (아니면 ERROR)
  B. scenes/top.js (또는 scenes/*.js) 가 바뀌면
      - start-core.js 의 VERSION 이 바뀌어야 한다.                  (아니면 WARNING)
  C. index.html / stats.html / viewer.html / start.html 중 하나가
     "주석·공백만 바뀐 게 아니라 실제 코드가 바뀌었다면"
      - 그 화면의 표시 버전 `<span class="ver">v.NNN</span>` 이 바뀌어야 한다. (아니면 ERROR)
      - 주석·공백만 바뀐 경우는 조용히 넘어간다 (skip).
  skip 조건: workflow_dispatch 등 BASE_SHA 없음, 최초 커밋(0000…), BASE_SHA 를 git 에서 찾을 수 없음,
             해당 파일이 이전 커밋에 없던 새 파일.
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
ZERO = "0" * 40
PAGES = ["index.html", "stats.html", "viewer.html", "start.html"]
BADGE_RE = re.compile(r"""<span\s+class=["']ver["'][^>]*>\s*(v\.\d+)\s*</span>""")
START_CORE_VER_RE = re.compile(r"""\bVERSION\s*=\s*['"]([^'"]+)['"]""")
START_HTML_QUERY_RE = re.compile(r"""start-core\.js\?v=([^"'\s>]+)""")

errors: list[str] = []
warnings: list[str] = []


def git(*args: str) -> tuple[int, str]:
    p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return p.returncode, (p.stdout or "")


def show(rev: str, path: str) -> str | None:
    rc, out = git("show", f"{rev}:{path}")
    return out if rc == 0 else None


def err(file: str | None, msg: str) -> None:
    errors.append(msg)
    print(f"::error file={file}::{msg}" if file else f"::error::{msg}")


def warn(file: str | None, msg: str) -> None:
    warnings.append(msg)
    print(f"::warning file={file}::{msg}" if file else f"::warning::{msg}")


# ---------------------------------------------------------------------------
# 주석·공백만 바뀐 것인지 판별하기 위한 간단한 렉서.
# 따옴표(' " `) 안의 // · /* 는 주석으로 보지 않는다. (URL 문자열 보호)
# ---------------------------------------------------------------------------
def strip_comments(text: str) -> str:
    out: list[str] = []
    i, n = 0, len(text)
    state: str | None = None  # None | "'" | '"' | '`' | '/*' | '//' | '<!--'
    while i < n:
        c = text[i]
        if state is None:
            if text.startswith("<!--", i):
                state = "<!--"
                i += 4
                continue
            if text.startswith("/*", i):
                state = "/*"
                i += 2
                continue
            if text.startswith("//", i):
                state = "//"
                i += 2
                continue
            if c in "'\"`":
                state = c
                out.append(c)
                i += 1
                continue
            out.append(c)
            i += 1
            continue
        if state == "<!--":
            if text.startswith("-->", i):
                state = None
                i += 3
            else:
                i += 1
            continue
        if state == "/*":
            if text.startswith("*/", i):
                state = None
                i += 2
            else:
                i += 1
            continue
        if state == "//":
            if c == "\n":
                state = None
                out.append("\n")
            i += 1
            continue
        # 문자열 상태
        out.append(c)
        if c == "\\" and i + 1 < n:
            out.append(text[i + 1])
            i += 2
            continue
        if c == state:
            state = None
        i += 1
    return "".join(out)


def normalize_code(text: str) -> str:
    """주석 제거 + 줄 끝 공백·빈 줄 제거. '의미 없는 공백/주석 변경'을 흡수한다."""
    s = strip_comments(text)
    lines = [ln.rstrip() for ln in s.split("\n") if ln.strip() != ""]
    return "\n".join(lines).strip()


def badge_version(html: str) -> str | None:
    m = BADGE_RE.search(html)
    return m.group(1) if m else None


def main() -> int:
    base = (os.environ.get("BASE_SHA") or os.environ.get("GITHUB_EVENT_BEFORE") or "").strip()
    head = (os.environ.get("HEAD_SHA") or os.environ.get("GITHUB_SHA") or "HEAD").strip()

    if not base or set(base) == {"0"}:
        print("::notice::수동 실행(workflow_dispatch) 또는 최초 커밋 — 비교할 이전 커밋이 없어 버전·캐시 검사를 건너뜁니다.")
        return 0

    rc, _ = git("cat-file", "-e", f"{base}^{{commit}}")
    if rc != 0:
        print(f"::warning::이전 커밋 {base[:10]} 을(를) 이 클론에서 찾을 수 없어 검사를 건너뜁니다. (fetch-depth: 0 확인)")
        return 0
    rc, _ = git("cat-file", "-e", f"{head}^{{commit}}")
    if rc != 0:
        print(f"::warning::현재 커밋 {head[:10]} 을(를) 찾을 수 없어 HEAD 로 대체합니다.")
        head = "HEAD"

    rc, out = git("diff", "--name-only", base, head)
    if rc != 0:
        print("::error::git diff 실패 — 이전 커밋과 비교하지 못했습니다.")
        return 1
    changed = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if not changed:
        print("::notice::변경된 파일이 없습니다.")
        return 0

    print(f"비교 범위: {base[:10]}..{head[:10]} — 변경 {len(changed)}개 파일")

    # ---- A. start-core.js 변경 ----
    if "start-core.js" in changed:
        old_core = show(base, "start-core.js")
        new_core = show(head, "start-core.js")
        if old_core is None or new_core is None:
            print("SKIP start-core.js: 이전/현재 내용을 읽을 수 없어 건너뜁니다.")
        else:
            om = START_CORE_VER_RE.search(old_core)
            nm = START_CORE_VER_RE.search(new_core)
            if not nm:
                err("start-core.js", "start-core.js 에서 VERSION 상수를 찾지 못했습니다")
            elif not om:
                print("SKIP start-core.js VERSION: 이전 커밋에 VERSION 이 없어 비교하지 않습니다.")
            elif om.group(1) == nm.group(1):
                err("start-core.js", f"start-core.js 가 바뀌었는데 VERSION 이 '{om.group(1)}' 그대로입니다 — VERSION 을 올려 주세요")
            else:
                print(f"OK   start-core.js: VERSION {om.group(1)} → {nm.group(1)}")

            old_html = show(base, "start.html")
            new_html = show(head, "start.html")
            oq = START_HTML_QUERY_RE.search(old_html) if old_html else None
            nq = START_HTML_QUERY_RE.search(new_html) if new_html else None
            if not nq:
                err("start.html", "start.html 에서 start-core.js?v= 쿼리를 찾지 못했습니다")
            elif not oq:
                print("SKIP start.html ?v=: 이전 커밋에 쿼리가 없어 비교하지 않습니다.")
            elif oq.group(1) == nq.group(1):
                err("start.html", f"start-core.js 가 바뀌었는데 start.html 의 start-core.js?v={oq.group(1)} 쿼리가 그대로입니다 — 캐시된 옛 start-core.js 가 계속 로드됩니다")
            else:
                print(f"OK   start.html: start-core.js?v={oq.group(1)} → {nq.group(1)}")

    # ---- B. scenes/*.js 변경 ----
    scene_changed = [c for c in changed if c.startswith("scenes/") and c.endswith(".js")]
    if scene_changed:
        old_core = show(base, "start-core.js")
        new_core = show(head, "start-core.js")
        ov = START_CORE_VER_RE.search(old_core) if old_core else None
        nv = START_CORE_VER_RE.search(new_core) if new_core else None
        if ov and nv and ov.group(1) == nv.group(1):
            for c in scene_changed:
                warn(c, f"{c} 가 바뀌었는데 start-core.js VERSION 이 '{ov.group(1)}' 그대로입니다 — 장면 모듈 주소(?v=)가 그대로라 캐시가 갱신되지 않을 수 있습니다")
        elif ov and nv:
            print(f"OK   scenes: {', '.join(scene_changed)} 변경 + start-core.js VERSION {ov.group(1)} → {nv.group(1)}")
        else:
            print("INFO scenes: VERSION 비교를 건너뜁니다 (start-core.js 이전/현재 VERSION 없음).")

    # ---- C. HTML 4개 표시 버전 ----
    for page in PAGES:
        if page not in changed:
            continue
        old = show(base, page)
        new = show(head, page)
        if old is None or new is None:
            print(f"SKIP {page}: 새 파일이거나 내용을 읽을 수 없어 표시 버전 검사를 건너뜁니다.")
            continue
        if normalize_code(old) == normalize_code(new):
            print(f"SKIP {page}: 주석·공백만 변경 → 표시 버전 검사 생략")
            continue
        ov = badge_version(old)
        nv = badge_version(new)
        if not nv:
            err(page, f'{page} 코드가 바뀌었는데 표시 버전 배지(<span class="ver">v.NNN</span>)를 찾지 못했습니다')
        elif not ov:
            print(f"SKIP {page}: 이전 커밋에 표시 버전 배지가 없어 비교하지 않습니다.")
        elif ov == nv:
            err(page, f"{page} 코드가 바뀌었는데 표시 버전이 {ov} 그대로입니다 — 표시 버전을 올려 주세요")
        else:
            print(f"OK   {page}: 표시 버전 {ov} → {nv}")

        # start.html: 표시 버전과 start-core.js?v= 쿼리가 같은 번호인지 (참고 경고)
        if page == "start.html" and nv:
            nq = START_HTML_QUERY_RE.search(new)
            if nq and nq.group(1).lstrip("vV.") != nv.lstrip("vV."):
                warn(page, f"표시 버전 {nv} 와 start-core.js?v={nq.group(1)} 번호가 다릅니다")

    # ---- 요약 ----
    print()
    if errors:
        print(f"버전·캐시 검사 실패 — 오류 {len(errors)}건, 경고 {len(warnings)}건")
        return 1
    print(f"버전·캐시 검사 통과 — 오류 0건, 경고 {len(warnings)}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
