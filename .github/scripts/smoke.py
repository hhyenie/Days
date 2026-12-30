#!/usr/bin/env python3
"""#5 배포 후 Playwright 스모크 테스트 (모바일 390×844).

흐름
  1) 저장소 HTML(index/stats/viewer/start)에서 표시 버전(`<span class="ver">v.NNN</span>`)을 읽는다.
  2) 라이브 GitHub Pages 가 그 버전을 내려줄 때까지 짧게 재시도하며 기다린다 (기본 최대 300초, 10초 간격).
     (Pages 배포가 CI 보다 늦게 끝나는 경우를 흡수)
  3) 390×844 모바일 뷰포트로 네 페이지를 열어 확인:
       - HTTP 200
       - 버전 배지가 보이고 저장소 HTML 의 버전과 같음
       - 잡히지 않은 pageerror 0건 (키·설정 누락 안내성 오류만 필터)
       - 가로 오버플로 없음: documentElement.scrollWidth <= innerWidth + 1
       - index: #cfgBtn 설정 팝오버, #calTitleBtn 연월 선택 토글이 정상 동작 (aria-expanded·패널 표시)
       - viewer: #menuTop 설정 메뉴 토글이 정상 동작
  4) 결과 표를 출력하고 하나라도 실패하면 종료코드 1.
"""
from __future__ import annotations

import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = os.environ.get("SMOKE_BASE_URL", "https://hhyenie.github.io/Days/").rstrip("/") + "/"
WAIT_SECONDS = int(os.environ.get("SMOKE_WAIT_SECONDS", "300"))
POLL_SECONDS = int(os.environ.get("SMOKE_POLL_SECONDS", "10"))
PAGES = ["index.html", "stats.html", "viewer.html", "start.html"]
BADGE_RE = re.compile(r"""<span\s+class=["']ver["'][^>]*>\s*(v\.\d+)\s*</span>""")

# 키·설정이 없는 공개 페이지에서 "설정이 없어서" 나올 수 있는 안내성 오류만 걸러낸다.
# (예: "API 키가 없습니다", "unauthorized", "gmap key missing" 등)
EXPECTED_CONFIG_ERROR_RE = re.compile(
    r"(?i)("
    r"unauthor|invalid[_ ]?key|missing[_ ]?(api|key)|no[_ ]?(api|key)|"
    r"(api|키|key)[^\n]{0,15}(없|필요|입력|설정되지|missing|not set|not configured)|"
    r"apps script[^\n]{0,25}(missing|not set|설정|없)|"
    r"(gmap|google maps)[^\n]{0,30}(key|키)"
    r")"
)

VIS_JS = (
    "s => { const e = document.querySelector(s); if (!e) return null;"
    " const cs = getComputedStyle(e);"
    " return !e.hidden && cs.display !== 'none' && cs.visibility !== 'hidden'; }"
)


def short(e, n: int = 160) -> str:
    s = " ".join(str(e).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def http_get(url: str, timeout: int = 20):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "days-smoke/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:  # noqa: BLE001
        return None, ""


def wait_live_versions(expected: dict[str, str], wait_seconds: int):
    """라이브 HTML 이 저장소 버전과 같아질 때까지 재시도. (ok, got, attempts)"""
    deadline = time.time() + max(0, wait_seconds)
    attempts = 0
    got: dict[str, dict] = {}
    while True:
        attempts += 1
        ok_all = True
        for p in PAGES:
            url = f"{BASE}{p}?smoke={int(time.time() * 1000)}-{attempts}"
            status, text = http_get(url)
            m = BADGE_RE.search(text) if text else None
            got[p] = {"status": status, "badge": m.group(1) if m else None}
            if status != 200 or got[p]["badge"] != expected[p]:
                ok_all = False
        if ok_all:
            return True, got, attempts
        if time.time() >= deadline:
            return False, got, attempts
        time.sleep(POLL_SECONDS)


# ---------------------------------------------------------------------------
# 토글 검사
# ---------------------------------------------------------------------------
def toggle_test(page, btn: str, panel: str, label: str, js_click: bool = False, leave_closed: bool = False):
    """버튼을 두 번 눌러 aria-expanded 와 패널 표시가 함께 뒤집혔다가 돌아오는지 확인한다."""
    errs: list[str] = []
    before = page.get_attribute(btn, "aria-expanded")
    if before not in ("true", "false"):
        return [f"{label}: aria-expanded 값을 찾을 수 없음 ({before!r})"], before

    def click():
        if js_click:
            page.eval_on_selector(btn, "el => el.click()")  # 포인터를 가리는 설정 오버레이가 있어도 핸들러 동작 검증
        else:
            page.click(btn, timeout=8000)

    def visible() -> bool:
        return bool(page.evaluate(VIS_JS, panel))

    try:
        click()
        page.wait_for_timeout(450)
        after = page.get_attribute(btn, "aria-expanded")
        if after == before:
            errs.append(f"{label}: 클릭 후 aria-expanded 가 {before} 그대로")
        v1 = visible()
        if v1 != (after == "true"):
            errs.append(f"{label}: 클릭 후 패널 {panel} 표시={v1}, aria-expanded={after}")

        click()
        page.wait_for_timeout(450)
        back = page.get_attribute(btn, "aria-expanded")
        if back != before:
            errs.append(f"{label}: 두 번째 클릭 후 aria-expanded {back!r} != 처음 {before!r}")
        v2 = visible()
        if v2 != (before == "true"):
            errs.append(f"{label}: 두 번째 클릭 후 패널 {panel} 표시={v2}, aria-expanded={back}")

        if leave_closed and page.get_attribute(btn, "aria-expanded") == "true":
            click()
            page.wait_for_timeout(450)
            if page.get_attribute(btn, "aria-expanded") != "false":
                errs.append(f"{label}: 닫기 클릭 후에도 aria-expanded 가 false 가 아님")
    except Exception as e:  # noqa: BLE001
        errs.append(f"{label}: 클릭 실패 — {short(e)}")
    return errs, before


def test_index(page):
    errs: list[str] = []
    # 설정 팝오버: API 키가 없는 첫 방문에서는 열린 상태로 시작하므로, 먼저 두 번 토글하고 열려 있으면 닫아 둔다.
    e, before = toggle_test(page, "#cfgBtn", "#setupCard", "설정(#cfgBtn)", leave_closed=True)
    errs += e
    # 연월 선택 팝오버
    e, _ = toggle_test(page, "#calTitleBtn", "#ymPicker", "연월 선택(#calTitleBtn)")
    errs += e
    notes = [f"#cfgBtn 초기 aria-expanded={before}"]
    return errs, notes


def test_viewer(page):
    errs: list[str] = []
    # Google 지도 키가 없는 첫 방문에서는 #gmapSetup 오버레이가 버튼을 가리므로 JS click 으로 토글 핸들러를 검증한다.
    e, _ = toggle_test(page, "#menuTop", "#topMenu", "설정 메뉴(#menuTop)", js_click=True)
    errs += e
    return errs, []


# ---------------------------------------------------------------------------
# 페이지 검사
# ---------------------------------------------------------------------------
def test_page(browser, name: str, expected_badge: str) -> dict:
    res = {
        "page": name,
        "expected": expected_badge,
        "status": None,
        "badge": None,
        "overflow": None,
        "pageerrors": [],
        "failures": [],
        "notes": [],
    }
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        is_mobile=True,
        has_touch=True,
        device_scale_factor=2,
    )
    page = ctx.new_page()
    pageerrors: list[str] = []

    def on_pageerror(e):
        pageerrors.append(str(e))

    page.on("pageerror", on_pageerror)
    try:
        url = f"{BASE}{name}?smoke={int(time.time() * 1000)}"
        resp = page.goto(url, wait_until="load", timeout=45000)
        res["status"] = resp.status if resp else None
        if res["status"] != 200:
            res["failures"].append(f"HTTP {res['status']} (200 기대)")
        page.wait_for_timeout(1800)

        # 1) 버전 배지
        try:
            page.wait_for_selector(".ver", state="visible", timeout=10000)
            got = (page.locator(".ver").first.inner_text() or "").strip()
            res["badge"] = got
            if got != expected_badge:
                res["failures"].append(f'버전 배지 불일치: 화면 "{got}" vs 저장소 "{expected_badge}"')
        except Exception as e:  # noqa: BLE001
            res["failures"].append(f"버전 배지를 찾지 못함 — {short(e)}")

        # 2) 가로 오버플로
        try:
            ov = page.evaluate(
                "() => ({ sw: document.documentElement.scrollWidth,"
                " iw: window.innerWidth,"
                " bsw: document.body ? document.body.scrollWidth : 0 })"
            )
            res["overflow"] = ov
            if ov["sw"] > ov["iw"] + 1 or ov["bsw"] > ov["iw"] + 1:
                res["failures"].append(
                    f"가로 오버플로: scrollWidth {ov['sw']}px (body {ov['bsw']}px) > innerWidth {ov['iw']}px"
                )
        except Exception as e:  # noqa: BLE001
            res["failures"].append(f"오버플로 측정 실패 — {short(e)}")

        # 3) 상호작용
        if name == "index.html":
            e, notes = test_index(page)
            res["failures"] += e
            res["notes"] += notes
        elif name == "viewer.html":
            e, notes = test_viewer(page)
            res["failures"] += e
            res["notes"] += notes

        # 4) 잡히지 않은 예외 (설정 누락 안내성 오류만 필터)
        unexpected = [m for m in pageerrors if not EXPECTED_CONFIG_ERROR_RE.search(m)]
        res["pageerrors"] = pageerrors[:20]
        if unexpected:
            res["failures"].append(
                f"pageerror {len(unexpected)}건 — " + " | ".join(short(m, 120) for m in unexpected[:3])
            )
    except Exception as e:  # noqa: BLE001
        res["failures"].append(f"페이지 검사 중 예외 — {short(e)}")
    finally:
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass
    return res


def main() -> int:
    expected: dict[str, str] = {}
    for p in PAGES:
        f = ROOT / p
        if not f.exists():
            print(f"::error::{p} 파일이 저장소에 없습니다")
            return 1
        m = BADGE_RE.search(f.read_text(encoding="utf-8"))
        if not m:
            print(f"::error file={p}::표시 버전 배지(v.NNN)를 찾지 못했습니다")
            return 1
        expected[p] = m.group(1)

    print(f"대상: {BASE}")
    print("저장소 버전: " + ", ".join(f"{p}={expected[p]}" for p in PAGES))

    live_ok, got, attempts = wait_live_versions(expected, WAIT_SECONDS)
    print(f"라이브 버전 대기: {attempts}회 시도 — " + ("일치" if live_ok else "시간 안에 일치하지 않음"))
    if not live_ok:
        for p in PAGES:
            g = got.get(p, {})
            print(f"  live {p}: HTTP {g.get('status')} / {g.get('badge')} (저장소 {expected[p]})")

    from playwright.sync_api import sync_playwright  # 지연 import (설치 전 문법 확인용)

    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        try:
            for p in PAGES:
                r = test_page(browser, p, expected[p])
                results.append(r)
        finally:
            browser.close()

    print()
    print("=== 스모크 테스트 결과 (390×844) ===")
    failed = 0
    for r in results:
        status = "PASS" if not r["failures"] else "FAIL"
        if r["failures"]:
            failed += 1
        ov = r["overflow"] or {}
        print(
            f"[{status}] {r['page']} — HTTP {r['status']}, 배지 {r['badge']} (기대 {r['expected']}), "
            f"overflow {ov.get('sw')}/{ov.get('iw')}, pageerror {len(r['pageerrors'])}"
        )
        for f in r["failures"]:
            print(f"    - {f}")
        for n in r["notes"]:
            print(f"    · {n}")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write("## 배포 후 스모크 테스트 (390×844)\n\n")
                fh.write(f"- 대상: {BASE}\n")
                fh.write(f"- 라이브 버전 대기: {attempts}회 시도 ({'일치' if live_ok else '불일치'})\n\n")
                fh.write("| 페이지 | 결과 | HTTP | 배지(기대) | pageerror | overflow |\n|---|---|---|---|---|---|\n")
                for r in results:
                    ov = r["overflow"] or {}
                    fh.write(
                        f"| {r['page']} | {'PASS' if not r['failures'] else 'FAIL'} | {r['status']} | "
                        f"{r['badge']} ({r['expected']}) | {len(r['pageerrors'])} | "
                        f"{ov.get('sw')}/{ov.get('iw')} |\n"
                    )
                for r in results:
                    for f in r["failures"]:
                        fh.write(f"- **{r['page']}**: {f}\n")
        except OSError:
            pass

    if failed:
        print(f"\n스모크 테스트 실패 — {failed}/{len(results)}개 페이지")
        print("::error::스모크 테스트 실패 — 위 실패 항목을 확인하세요.")
        return 1
    print(f"\n스모크 테스트 통과 — {len(results)}개 페이지 모두 정상")
    return 0


if __name__ == "__main__":
    sys.exit(main())
