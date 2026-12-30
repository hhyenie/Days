#!/usr/bin/env python3
"""#1 JS 구문 검사.

- index.html / stats.html / viewer.html / start.html 의 인라인 <script> 블록을 꺼내
  node --check 로 구문만 검사한다.
  * src= 속성이 있는 외부 스크립트는 제외
  * application/ld+json 같은 데이터 블록(JS 타입이 아닌 type=)은 제외
  * type="module" 인라인 블록은 .mjs 로 저장해 검사
- 독립 JS 파일(start-core.js, scenes/*.js, 루트의 *.js)도 node --check 로 검사한다.
  (export/import 문이 있는 파일은 .mjs 사본으로 검사)
- 앱 코드는 전혀 수정하지 않는다. 임시 폴더에 사본을 만들어 검사만 한다.
"""
from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
HTML_FILES = ["index.html", "stats.html", "viewer.html", "start.html"]
JS_TYPES = {
    "",
    "module",
    "text/javascript",
    "application/javascript",
    "text/ecmascript",
    "application/ecmascript",
}
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
SRC_RE = re.compile(r"\bsrc\s*=", re.I)
TYPE_RE = re.compile(r"""\btype\s*=\s*["']?([^"'\s>]+)""", re.I)
ESM_RE = re.compile(r"^\s*(export|import)\b", re.M)


def first_lines(text: str, n: int = 3) -> str:
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    return " / ".join(lines[:n])


def run_node_check(node: str, path: pathlib.Path) -> tuple[int, str]:
    p = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    return p.returncode, (p.stderr or p.stdout or "").strip()


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("::error::node 실행 파일을 찾을 수 없습니다. actions/setup-node 로 Node.js 를 설치해 주세요.")
        return 2

    errors: list[str] = []
    ok_blocks = 0

    with tempfile.TemporaryDirectory(prefix="days-syntax-") as td:
        tmpdir = pathlib.Path(td)

        for name in HTML_FILES:
            f = ROOT / name
            if not f.exists():
                msg = f"{name} 파일이 없습니다."
                print(f"::error file={name}::{msg}")
                errors.append(msg)
                continue

            html = f.read_text(encoding="utf-8")
            block_no = 0
            for m in SCRIPT_RE.finditer(html):
                attrs, body = m.group(1), m.group(2)
                if SRC_RE.search(attrs):
                    continue  # 외부 스크립트
                tm = TYPE_RE.search(attrs)
                typ = tm.group(1).lower() if tm else ""
                if typ not in JS_TYPES:
                    continue  # application/ld+json 등 데이터 블록
                if not body.strip():
                    continue
                block_no += 1
                start_line = html.count("\n", 0, m.start(2)) + 1
                ext = ".mjs" if typ == "module" else ".js"
                tmp = tmpdir / f"{name}.{block_no}{ext}"
                tmp.write_text(body, encoding="utf-8")
                rc, out = run_node_check(node, tmp)
                if rc == 0:
                    ok_blocks += 1
                    nlines = body.count("\n") + 1
                    print(
                        f"OK   {name} 인라인 script #{block_no} "
                        f"({typ or 'classic'}, {nlines}줄, HTML {start_line}행~)"
                    )
                else:
                    # node 오류 출력의 첫 줄은 보통 "<임시파일>:<줄번호>"
                    line_no = None
                    lm = re.search(r":(\d+)", out.splitlines()[0]) if out else None
                    if lm:
                        line_no = start_line + int(lm.group(1)) - 1
                    detail = first_lines(out)
                    loc = f"file={name}" + (f",line={line_no}" if line_no else "")
                    msg = f"JS 구문 오류 (인라인 script #{block_no}): {detail}"
                    print(f"::error {loc}::{msg}")
                    errors.append(f"{name} 인라인 script #{block_no}: {detail}")

            if block_no == 0:
                print(f"INFO {name}: 검사할 인라인 JS 블록이 없습니다.")

        # 독립 JS 파일: 루트 *.js + scenes/*.js
        standalone = sorted(ROOT.glob("*.js")) + sorted((ROOT / "scenes").glob("*.js"))
        seen = set()
        for f in standalone:
            rel = f.relative_to(ROOT).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            src = f.read_text(encoding="utf-8")
            ext = ".mjs" if ESM_RE.search(src) else ".js"
            tmp = tmpdir / ("standalone_" + rel.replace("/", "_") + ext)
            tmp.write_text(src, encoding="utf-8")
            rc, out = run_node_check(node, tmp)
            if rc == 0:
                ok_blocks += 1
                print(f"OK   {rel} ({'module' if ext == '.mjs' else 'script'}, {src.count(chr(10)) + 1}줄)")
            else:
                detail = first_lines(out)
                print(f"::error file={rel}::JS 구문 오류: {detail}")
                errors.append(f"{rel}: {detail}")

    if errors:
        print(f"\nJS 구문 검사 실패 — 오류 {len(errors)}건")
        return 1
    print(f"\nJS 구문 검사 통과 — 블록/파일 {ok_blocks}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
