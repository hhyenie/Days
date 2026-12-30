#!/usr/bin/env python3
"""#4 주간 Days 데이터 이상치 점검.

동작
  - 환경변수 DAYS_API / DAYS_KEY (GitHub Actions Secrets)로 Apps Script JSONP API를 조회한다.
  - 둘 중 하나라도 없으면 아무것도 조회하지 않고 ::notice:: 로 안내만 남긴 뒤 정상 종료(0)한다.
    (URL·키를 코드에 하드코딩하지 않는다. 키는 로그·이슈 본문에 절대 쓰지 않는다.)
  - action=stats(전체 연도·전체 차량), action=month(최근 3개월), 최근 주행 상세(지난달 1일~오늘)를 점검.
  - 이상치가 있으면 GitHub Issue `Days 데이터 이상치 점검 리포트` 를 만들거나,
    같은 제목의 열린 이슈가 있으면 댓글을 단다. 없으면 "이상치 없음" 을 출력하고 끝낸다.
  - API 호출 자체가 실패하면 ::error:: 와 함께 종료코드 1.

디버그: DAYS_AUDIT_DRY_RUN=1 이면 gh 호출 없이 이슈 제목/본문만 출력한다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
ISSUE_TITLE = "Days 데이터 이상치 점검 리포트"
ERROR_STRING_RE = re.compile(r"(#(?:DIV/0!|VALUE!|REF!|N/A|NAME\?|NUM!|NULL!)|\bErr:|\bNaN\b|\bInfinity\b)")
CALLBACK = "__days_audit_cb"
MAX_ISSUE_ROWS = 80


# ---------------------------------------------------------------------------
# HTTP / JSONP
# ---------------------------------------------------------------------------
class ApiError(Exception):
    pass


def sanitize(msg: str, api: str, key: str) -> str:
    s = str(msg)
    if key:
        s = s.replace(key, "***")
    if api:
        s = s.replace(api, "<DAYS_API>")
        host = urllib.parse.urlparse(api).netloc
        if host:
            s = s.replace(host, "<DAYS_API_HOST>")
    return s


def api_call(api: str, key: str, params: dict, timeout: int = 60, max_bytes: int = 25_000_000) -> dict:
    """Apps Script JSONP(format=json&callback=…) 호출. 실패 시 ApiError (키·주소 미노출)."""
    q = {"format": "json", "src": "days", "k": key, "callback": CALLBACK}
    for k, v in params.items():
        if v is not None and v != "":
            q[k] = v
    url = api + ("&" if "?" in api else "?") + urllib.parse.urlencode(q)

    last_err = ""
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "days-data-audit/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ApiError(f"응답이 {max_bytes}바이트를 넘어 생략했습니다")
            text = raw.decode("utf-8-sig", errors="replace")
            return parse_jsonp(text)
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
            # 4xx 는 재시도해도 같을 가능성이 커서 바로 중단
            if 400 <= e.code < 500:
                break
        except urllib.error.URLError as e:
            last_err = f"URLError: {e.reason}"
        except ApiError:
            raise
        except (TimeoutError, OSError) as e:
            last_err = f"{type(e).__name__}: {e}"
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}"
        if attempt < 3:
            time.sleep(3 * attempt)
    raise ApiError(sanitize(f"API 호출 실패 ({last_err})", api, key))


def parse_jsonp(text: str):
    t = (text or "").strip()
    try:
        return json.loads(t)
    except Exception:  # noqa: BLE001
        pass
    m = re.match(r"^\s*[\w$.]+\s*\((.*)\)\s*;?\s*$", t, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:  # noqa: BLE001
            pass
    raise ApiError(f"JSON/JSONP 응답을 해석하지 못했습니다 (앞부분: {t[:60]!r})")


def is_api_failure(res) -> bool:
    return not isinstance(res, dict) or res.get("ok") is False or res.get("ok") == "false"


# ---------------------------------------------------------------------------
# 값 도우미
# ---------------------------------------------------------------------------
def num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if v == v and abs(v) != float("inf") else None
    s = str(v).strip()
    if s == "":
        return None
    try:
        f = float(s.replace(",", ""))
    except ValueError:
        return None
    return f if f == f and abs(f) != float("inf") else None


def fmt_num(v) -> str:
    if v is None:
        return "?"
    v = float(v)
    if v.is_integer():
        return f"{int(v):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def walk_strings(obj, path="", out=None, limit=200):
    """에러 문자열(#DIV/0!, Err:, NaN …)을 포함한 문자열 값을 (path, value) 로 모은다."""
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            walk_strings(v, f"{path}.{k}" if path else str(k), out, limit)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:200]):
            walk_strings(v, f"{path}[{i}]", out, limit)
    elif isinstance(obj, str):
        if ERROR_STRING_RE.search(obj):
            out.append((path, obj.strip()))
    return out


# ---------------------------------------------------------------------------
# 점검: action=stats
# ---------------------------------------------------------------------------
def audit_stats(res: dict) -> tuple[list[tuple[str, str, str]], dict]:
    A: list[tuple[str, str, str]] = []

    for path, val in walk_strings(res):
        if path.startswith("meta.") and "updated" in path.lower():
            continue
        A.append(("오류 문자열", path, f"값이 오류 문자열입니다: {val!r}"))

    s = res.get("summary") or {}
    trips = num(s.get("trips"))
    tkm = num(s.get("totalKm"))
    fee = num(s.get("totalFee"))
    chgc = num(s.get("chgCount"))
    fsdp = num(s.get("fsdPct"))
    fsdkm = num(s.get("fsdKmTotal"))
    avgspeed = num(s.get("avgSpeed"))
    avgkm = num(s.get("avgKm"))
    maxspeed = num(s.get("maxSpeed"))
    avgeff = num(s.get("avgEff"))
    totalmin = num(s.get("totalMin"))

    if trips is not None and trips > 0 and tkm is not None and tkm <= 0:
        A.append(("0km", "summary", f"주행 {fmt_num(trips)}건인데 총 주행거리 {fmt_num(tkm)}km"))
    if tkm is not None and tkm > 0 and trips == 0:
        A.append(("건수 불일치", "summary", f"총 주행거리 {fmt_num(tkm)}km인데 주행 건수 0건"))
    if fee is not None and fee < 0:
        A.append(("음수", "summary.totalFee", f"충전 총액이 음수: {fmt_num(fee)}원"))
    if fee is not None and fee > 0 and chgc == 0:
        A.append(("충전 불일치", "summary", f"충전 총액 {fmt_num(fee)}원인데 충전 횟수 0회"))
    if totalmin is not None and totalmin < 0:
        A.append(("음수", "summary.totalMin", f"총 소요시간이 음수: {fmt_num(totalmin)}분"))
    if fsdp is not None and (fsdp < -0.01 or fsdp > 100.5):
        A.append(("범위 초과", "summary.fsdPct", f"FSD 비율 {fmt_num(fsdp)}% (0~100 범위 밖)"))
    if fsdkm is not None and tkm is not None and tkm > 0 and fsdkm > tkm + 0.5:
        A.append(("범위 초과", "summary.fsdKmTotal", f"FSD 거리 {fmt_num(fsdkm)}km > 총 주행거리 {fmt_num(tkm)}km"))
    if maxspeed is not None and maxspeed > 250:
        A.append(("극단값", "summary.maxSpeed", f"최고 속도 {fmt_num(maxspeed)} km/h"))
    if avgspeed is not None and avgspeed > 150:
        A.append(("극단값", "summary.avgSpeed", f"평균 속도 {fmt_num(avgspeed)} km/h"))
    if avgkm is not None and avgkm > 500:
        A.append(("극단값", "summary.avgKm", f"건당 평균 주행거리 {fmt_num(avgkm)} km"))
    if avgeff is not None and avgeff > 15:
        A.append(("극단값", "summary.avgEff", f"평균 전비 {fmt_num(avgeff)} km/kWh"))

    trends = res.get("trends") or {}
    for row in trends.get("monthly") or []:
        if not isinstance(row, dict):
            continue
        ym = str(row.get("ym") or "?")
        rt = num(row.get("trips"))
        rk = num(row.get("km"))
        rf = num(row.get("fee"))
        loc = f"trends.monthly[{ym}]"
        if rt is not None and rt > 0 and rk is not None and rk <= 0:
            A.append(("0km 월", loc, f"주행 {fmt_num(rt)}건인데 월 주행거리 {fmt_num(rk)}km"))
        if rk is not None and rk > 0 and rt == 0:
            A.append(("건수 불일치", loc, f"월 주행거리 {fmt_num(rk)}km인데 주행 건수 0건"))
        if rk is not None and rk > 8000:
            A.append(("극단값", loc, f"월 주행거리 {fmt_num(rk)}km"))
        if rf is not None and rf < 0:
            A.append(("음수", loc, f"월 충전요금이 음수: {fmt_num(rf)}원"))
    for row in trends.get("yearly") or []:
        if not isinstance(row, dict):
            continue
        yr = str(row.get("year") or "?")
        rt = num(row.get("trips"))
        rk = num(row.get("km"))
        loc = f"trends.yearly[{yr}]"
        if rt is not None and rt > 0 and rk is not None and rk <= 0:
            A.append(("0km 년", loc, f"주행 {fmt_num(rt)}건인데 연 주행거리 {fmt_num(rk)}km"))
        if rk is not None and rk > 80000:
            A.append(("극단값", loc, f"연 주행거리 {fmt_num(rk)}km"))

    health = res.get("health") or {}
    pk = health.get("parking") or {}
    if isinstance(pk, dict):
        pk_count = num(pk.get("count"))
        pk_avg = num(pk.get("avgMin"))
        pk_max = num(pk.get("maxMin"))
        if pk_count is not None and pk_count > 0 and pk_max is not None and pk_max > 30 * 24 * 60:
            A.append(("극단값", "health.parking.maxMin", f"최장 주차 {fmt_num(pk_max)}분 ({pk_max / 1440:.1f}일)"))
        if pk_avg is not None and pk_max is not None and pk_max > 0 and pk_avg > pk_max:
            A.append(("불일치", "health.parking", f"평균 주차 {fmt_num(pk_avg)}분 > 최장 주차 {fmt_num(pk_max)}분"))
        if pk_avg is not None and pk_avg < 0:
            A.append(("음수", "health.parking.avgMin", f"평균 주차가 음수: {fmt_num(pk_avg)}분"))

    charging = res.get("charging") or {}
    for row in charging.get("monthlyCostPer100km") or []:
        if not isinstance(row, dict):
            continue
        ym = str(row.get("ym") or "?")
        rf = num(row.get("fee"))
        cost = num(row.get("costPer100km"))
        if rf is not None and rf < 0:
            A.append(("음수", f"charging.monthlyCostPer100km[{ym}]", f"월 충전요금이 음수: {fmt_num(rf)}원"))
        if cost is not None and cost > 200000:
            A.append(("극단값", f"charging.monthlyCostPer100km[{ym}]", f"100km당 충전비 {fmt_num(cost)}원"))

    meta = res.get("meta") or {}
    info = {
        "trips": trips,
        "totalKm": tkm,
        "updatedAt": meta.get("updatedAt"),
        "months": len(trends.get("monthly") or []),
    }
    return A, info


# ---------------------------------------------------------------------------
# 점검: action=month
# ---------------------------------------------------------------------------
def audit_month(res: dict, ym: str) -> tuple[list[tuple[str, str, str]], dict]:
    A: list[tuple[str, str, str]] = []
    days = res.get("days") or {}
    n_days = 0
    n_trips = 0
    for dt, st in sorted(days.items()):
        if not isinstance(st, dict):
            continue
        n_days += 1
        cnt = num(st.get("count")) or 0
        n_trips += int(cnt)
        km = num(st.get("km"))
        fee = num(st.get("fee")) or 0
        has = bool(st.get("hasChg"))
        loc = f"month {ym} {dt}"
        if fee > 0 and not has:
            A.append(("충전 표시 누락", loc, f"충전요금 {fmt_num(fee)}원인데 hasChg=false"))
        if cnt > 0 and km is not None and km <= 0:
            A.append(("0km 날짜", loc, f"주행 {fmt_num(cnt)}건인데 {fmt_num(km)}km"))
        if cnt == 0 and km is not None and km > 0:
            A.append(("건수 불일치", loc, f"주행거리 {fmt_num(km)}km인데 건수 0건"))
        if fee < 0:
            A.append(("음수", loc, f"충전요금이 음수: {fmt_num(fee)}원"))
    return A, {"ym": ym, "days": n_days, "trips": n_trips}


# ---------------------------------------------------------------------------
# 점검: 최근 주행 상세 (day/range)
# ---------------------------------------------------------------------------
def audit_trips(trips: list, period_label: str) -> tuple[list[tuple[str, str, str]], dict]:
    A: list[tuple[str, str, str]] = []
    n = 0
    for t in trips:
        if not isinstance(t, dict):
            continue
        n += 1
        dt = str(t.get("dt") or "?")
        st = str(t.get("st") or "")
        et = str(t.get("et") or "")
        a = str(t.get("aa") or t.get("a") or "")[:18]
        b = str(t.get("ba") or t.get("b") or "")[:18]
        label = f"{dt} {st}~{et} {a}→{b}".strip()
        tid = str(t.get("id") or "")
        key = f"{label} (id {tid})" if tid else label

        km = num(t.get("k") if t.get("k") not in (None, "") else t.get("km"))
        d = num(t.get("d"))
        fee = num(t.get("chgFee"))
        fsd = num(t.get("fsdKm"))
        sb = num(t.get("sb"))
        eb = num(t.get("eb"))

        if km is not None and km <= 0 and d is not None and d >= 30:
            A.append(("0km 장시간", key, f"주행거리 {fmt_num(km)}km인데 소요 {fmt_num(d)}분"))
        if km is not None and km > 1000:
            A.append(("극단값", key, f"한 건 주행거리 {fmt_num(km)}km"))
        if km is not None and km > 0 and d is not None and d > 0:
            speed = km / (d / 60.0)
            if speed > 220:
                A.append(("극단값", key, f"평균 속도 {speed:.0f} km/h ({fmt_num(km)}km / {fmt_num(d)}분)"))
        if d is not None and d < 0:
            A.append(("음수", key, f"소요시간이 음수: {fmt_num(d)}분"))
        if fee is not None and fee < 0:
            A.append(("음수", key, f"충전요금이 음수: {fmt_num(fee)}원"))
        if fee is not None and fee > 500000:
            A.append(("극단값", key, f"한 번 충전요금 {fmt_num(fee)}원"))
        if fsd is not None and km is not None and km > 0 and fsd > km + 0.5:
            A.append(("범위 초과", key, f"FSD 거리 {fmt_num(fsd)}km > 주행거리 {fmt_num(km)}km"))
        if sb is not None and (sb < 0 or sb > 100):
            A.append(("범위 초과", key, f"출발 배터리 {fmt_num(sb)}%"))
        if eb is not None and (eb < 0 or eb > 100):
            A.append(("범위 초과", key, f"도착 배터리 {fmt_num(eb)}%"))

        for field in ("d", "k", "km", "st", "et", "sb", "eb", "fsdKm", "chgFee", "park"):
            val = t.get(field)
            if isinstance(val, str) and ERROR_STRING_RE.search(val):
                A.append(("오류 문자열", f"{key} · {field}", val.strip()))

        raw = t.get("raw")
        if isinstance(raw, dict):
            for rk, rv in raw.items():
                if isinstance(rv, str) and ERROR_STRING_RE.search(rv):
                    A.append(("오류 문자열", f"{key} · raw[{rk}]", rv.strip()[:60]))
            # 주차(분) 원본 값: 숫자로 읽히는데 30일을 넘으면 극단값
            pv = raw.get("주차(분)")
            pn = num(pv)
            if pn is not None and pn > 30 * 24 * 60:
                A.append(("극단값", f"{key} · raw[주차(분)]", f"{fmt_num(pn)}분 ({pn / 1440:.1f}일)"))

    return A, {"trips": n, "period": period_label}


# ---------------------------------------------------------------------------
# 이슈 본문
# ---------------------------------------------------------------------------
def cell(s: str) -> str:
    s = str(s).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    return s if len(s) <= 220 else s[:217] + "…"


def build_issue_body(anomalies, checked, now_kst, run_url) -> str:
    lines = [
        "## Days 데이터 이상치 점검 결과",
        "",
        f"- 실행 시각: {now_kst.strftime('%Y-%m-%d %H:%M')} KST (주간 자동 점검 `data-audit.yml`)",
    ]
    if run_url:
        lines.append(f"- 워크플로 실행: {run_url}")
    lines += [
        f"- 점검 범위: action=stats 전체 / action=month {', '.join(checked.get('months', []))} / "
        f"최근 주행 상세 {checked.get('trip_period', '?')} ({fmt_num(checked.get('trip_count'))}건)",
        f"- 기준: 주행 {fmt_num(checked.get('trips'))}건 · 총 {fmt_num(checked.get('total_km'))} km · "
        f"데이터 기준 {checked.get('updated_at') or '?'}",
        "",
        f"### 발견된 이상치 — {len(anomalies)}건",
        "",
        "| # | 분류 | 위치 | 내용 |",
        "|---:|---|---|---|",
    ]
    for i, (cat, loc, detail) in enumerate(anomalies[:MAX_ISSUE_ROWS], 1):
        lines.append(f"| {i} | {cell(cat)} | {cell(loc)} | {cell(detail)} |")
    if len(anomalies) > MAX_ISSUE_ROWS:
        lines.append("")
        lines.append(f"… 외 {len(anomalies) - MAX_ISSUE_ROWS}건 (Actions 로그 참고)")
    lines += [
        "",
        "### 점검 항목",
        "- `#DIV/0!`, `Err:`, `#VALUE!`, `NaN` 등 엑셀 오류 문자열 (stats 전체 · 최근 주행 raw 포함)",
        "- 주행건수는 있는데 0km인 날/월/년, 반대로 거리만 있고 건수가 0인 경우",
        "- 충전요금(`fee`/`chgFee`) > 0 인데 `hasChg=false` 인 날 (충전 표시 누락)",
        "- 0km 주행인데 소요시간 30분 이상, 평균 속도 220km/h 초과, 건당 1000km 초과 등 극단값",
        "- 배터리 %가 0~100 밖, FSD 거리 > 주행거리, 음수 요금/시간",
        "- `health.parking` 최장 주차 30일 초과 · 평균>최장 등 불일치, `raw[주차(분)]` 30일 초과",
        "",
        "_이 이슈는 `data-audit.yml` 이 자동으로 만든 것입니다. 이상치가 없으면 새로 만들지 않습니다._",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 이슈 생성/댓글 (gh CLI)
# ---------------------------------------------------------------------------
def gh(*args: str, input_text: str | None = None):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, input=input_text)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def report_issue(body: str, repo: str, api: str, key: str) -> bool:
    title = ISSUE_TITLE
    rc, out, errout = gh(
        "issue", "list", "-R", repo, "--state", "open", "--limit", "100",
        "--json", "number,title,url",
    )
    if rc != 0:
        print(f"::error::열린 이슈 목록 조회 실패: {sanitize(errout, api, key)[:300]}")
        return False
    try:
        issues = json.loads(out or "[]")
    except Exception:  # noqa: BLE001
        issues = []
    existing = None
    for it in issues:
        if str(it.get("title", "")).strip() == title:
            existing = it
            break

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tf:
        tf.write(body)
        body_path = tf.name

    if existing:
        rc, out, errout = gh("issue", "comment", "-R", repo, str(existing["number"]), "--body-file", body_path)
        if rc != 0:
            print(f"::error::이슈 댓글 추가 실패: {sanitize(errout, api, key)[:300]}")
            return False
        print(f"기존 열린 이슈 #{existing['number']} 에 댓글을 추가했습니다: {existing.get('url', '')}")
        return True

    rc, out, errout = gh("issue", "create", "-R", repo, "--title", title, "--body-file", body_path)
    if rc != 0:
        print(f"::error::이슈 생성 실패: {sanitize(errout, api, key)[:300]}")
        return False
    print(f"새 이슈를 만들었습니다: {out}")
    return True


# ---------------------------------------------------------------------------
def main() -> int:
    api = (os.environ.get("DAYS_API") or "").strip()
    key = (os.environ.get("DAYS_KEY") or "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY") or "hhyenie/Days"
    server = (os.environ.get("GITHUB_SERVER_URL") or "https://github.com").rstrip("/")
    run_id = os.environ.get("GITHUB_RUN_ID") or ""
    run_url = f"{server}/{repo}/actions/runs/{run_id}" if run_id else ""
    dry = os.environ.get("DAYS_AUDIT_DRY_RUN") == "1"

    if not api or not key:
        missing = [n for n, v in (("DAYS_API", api), ("DAYS_KEY", key)) if not v]
        print(
            "::notice title=DAYS_API·DAYS_KEY Secrets 필요::"
            "저장소 Settings → Secrets and variables → Actions 에서 "
            "`DAYS_API`(Apps Script 웹 앱 /exec 주소)와 `DAYS_KEY`(API 키)를 등록하면 "
            "주간 데이터 이상치 점검이 시작됩니다. 지금은 건너뜁니다."
        )
        print(f"건너뜀 — 없는 Secret: {', '.join(missing)}")
        return 0

    now = datetime.now(KST)
    months = []
    y, m = now.year, now.month
    for _ in range(3):
        months.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    # 최근 주행 상세 기간: 지난달 1일 ~ 오늘(KST)
    prev_y, prev_m = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    trip_from = f"{prev_y:04d}-{prev_m:02d}-01"
    trip_to = now.strftime("%Y-%m-%d")

    anomalies: list[tuple[str, str, str]] = []
    api_errors: list[str] = []
    checked: dict = {"months": months, "trip_period": f"{trip_from}~{trip_to}"}

    # 1) stats (전체)
    try:
        st = api_call(api, key, {"action": "stats", "year": "all", "car": "all"})
        if is_api_failure(st):
            raise ApiError(f"action=stats 오류: {st.get('error') or st.get('message') or 'ok=false'}" if isinstance(st, dict) else "action=stats 응답 형식 오류")
        a, info = audit_stats(st)
        anomalies += a
        checked.update({
            "trips": info.get("trips"),
            "total_km": info.get("totalKm"),
            "updated_at": info.get("updatedAt"),
        })
        print(f"stats 점검 완료 — 이상치 {len(a)}건 (주행 {fmt_num(info.get('trips'))}건, {fmt_num(info.get('totalKm'))}km)")
    except ApiError as e:
        api_errors.append(sanitize(str(e), api, key))
        print(f"::error::{sanitize(str(e), api, key)}")

    # 2) 최근 3개월 month
    month_checked = []
    for ym in months:
        try:
            mr = api_call(api, key, {"action": "month", "ym": ym})
            if is_api_failure(mr):
                raise ApiError(f"action=month({ym}) 오류: {mr.get('error') or mr.get('message') or 'ok=false'}" if isinstance(mr, dict) else "action=month 응답 형식 오류")
            a, info = audit_month(mr, ym)
            anomalies += a
            month_checked.append(f"{ym} ({info['days']}일/{info['trips']}건)")
            print(f"month {ym} 점검 완료 — 이상치 {len(a)}건 ({info['days']}일, {info['trips']}건)")
        except ApiError as e:
            api_errors.append(sanitize(str(e), api, key))
            print(f"::warning::{sanitize(str(e), api, key)}")
    checked["months_detail"] = month_checked

    # 3) 최근 주행 상세 (raw 포함 → 실패하면 lite=1 로 재시도)
    trips_res = None
    try:
        trips_res = api_call(api, key, {"from": trip_from, "to": trip_to})
        if is_api_failure(trips_res):
            trips_res = None
    except ApiError:
        trips_res = None
    if trips_res is None:
        try:
            trips_res = api_call(api, key, {"from": trip_from, "to": trip_to, "lite": "1"})
            if is_api_failure(trips_res):
                trips_res = None
        except ApiError as e:
            api_errors.append(sanitize(str(e), api, key))
            print(f"::warning::{sanitize(str(e), api, key)}")

    if isinstance(trips_res, dict):
        trips = trips_res.get("trips") or []
        a, info = audit_trips(trips, f"{trip_from}~{trip_to}")
        anomalies += a
        checked["trip_count"] = info.get("trips")
        print(f"주행 상세 점검 완료 — {info['trips']}건, 이상치 {len(a)}건")
    else:
        checked["trip_count"] = None
        print("::warning::주행 상세(action=day/range) 응답을 받지 못해 이번 실행에서는 건너뜁니다.")

    # 요약 출력
    print()
    print(f"점검 시각: {now.strftime('%Y-%m-%d %H:%M')} KST")
    print(f"최근 3개월: {', '.join(months)} / 주행 상세: {trip_from}~{trip_to}")
    print(f"이상치 {len(anomalies)}건, API 오류 {len(api_errors)}건")
    for i, (cat, loc, detail) in enumerate(anomalies[:30], 1):
        print(f"  {i}. [{cat}] {loc} — {detail}")
    if len(anomalies) > 30:
        print(f"  … 외 {len(anomalies) - 30}건")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write("## Days 데이터 이상치 점검\n\n")
                fh.write(f"- 시각: {now.strftime('%Y-%m-%d %H:%M')} KST\n")
                fh.write(f"- 이상치 **{len(anomalies)}건**, API 오류 {len(api_errors)}건\n")
                for cat, loc, detail in anomalies[:20]:
                    fh.write(f"- **[{cat}]** `{loc}` — {cell(detail)}\n")
                if len(anomalies) > 20:
                    fh.write(f"- … 외 {len(anomalies) - 20}건\n")
        except OSError:
            pass

    if api_errors and not anomalies:
        # API 조회 자체가 실패한 경우 — 데이터 이상치 판정이 아니라 실행 실패
        print("::error::API 조회 실패로 점검을 완료하지 못했습니다.")
        return 1

    if anomalies:
        body = build_issue_body(anomalies, checked, now, run_url)
        print("\n----- 이슈 본문 -----")
        print(body)
        print("---------------------")
        if dry:
            print("DRY_RUN — gh 호출 생략")
        else:
            if not report_issue(body, repo, api, key):
                return 1
    else:
        print("이상치 없음 — 확인한 stats·월별·주행 상세에서 문제를 찾지 못했습니다.")

    if api_errors:
        print("::error::일부 API 조회가 실패했습니다: " + " | ".join(api_errors[:3]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
