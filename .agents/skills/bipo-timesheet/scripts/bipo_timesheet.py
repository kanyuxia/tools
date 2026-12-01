#!/usr/bin/env python3
"""BIPO HRMS Timesheet HTTP API client (Python 3.7+ stdlib only).

Reads credentials & defaults from environment variables or a local JSON config
(~/.config/bipo-timesheet/config.json by default; run `--init` to set up).
Auto-detects EmployeeCode after login.

Safety: Only saves drafts via TimesheetAddSave; NEVER calls any Submit endpoint.
"""

from __future__ import annotations

import argparse
import atexit
import datetime
import getpass
import gzip
import html as html_lib
import http.client
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_BASE_URL = "https://ap23.bipocloud.com"
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "bipo-timesheet" / "config.json"
FALLBACK_CONFIG_PATH = Path.home() / ".bipo-hrms.json"

PROJECT_CODES: Dict[str, str] = {
    "DK Bank Core Banking": "P0001",
    "SGB Production Support": "P0002",
    "DVV Production Support": "P0003",
    "Pre-sales Activities": "P0004",
    "R&D Activities": "P0005",
    "Agentic commerce": "P0006",
    "Super Gateway": "P0007",
    "Others": "P0008",
    "Merchant Acquiring": "P0009",
    "CapitalPay Payment Product": "P0010",
}

CATEGORY_CODES: Dict[str, str] = {
    "System Architecture": "C0001",
    "Software Development": "C0002",
    "Quality Assurance (QA) / Testing": "C0003",
    "UI/UX Design": "C0004",
    "Project Management / Scrum": "C0005",
    "Business Analysis": "C0006",
    "System Engineering / Infrastructure": "C0007",
    "Support & Maintenance": "C0008",
    "R&D / Internal Improvement": "C0009",
    "Training & Knowledge Sharing": "C0010",
    "Meetings / Administration": "C0011",
    "Others (Specify)": "C0012",
}

SUBCATEGORY_CODES: Dict[str, str] = {
    "Architecture Planning": "SC0001",
    "Architecture Documentation": "SC0002",
    "Others": "SC0003",
    "Feature Development": "SC0004",
    "API / Integration": "SC0005",
    "Bug Fixing": "SC0006",
    "Code Quality / Improvement": "SC0007",
    "Test Preparation": "SC0008",
    "Manual Testing": "SC0009",
    "Automation": "SC0010",
    "Performance & UAT": "SC0011",
    "Design Planning": "SC0012",
    "Design Creation": "SC0013",
    "Design Handover": "SC0014",
    "Scrum Activities": "SC0015",
    "Project Administration": "SC0016",
    "Client Engagement": "SC0017",
    "Requirement Gathering": "SC0018",
    "Documentation": "SC0019",
    "Analysis Support": "SC0020",
    "System Setup & Maintenance": "SC0021",
    "Network & Security": "SC0022",
    "Deployment & Monitoring": "SC0023",
    "Incident Handling": "SC0024",
    "Maintenance Tasks": "SC0025",
    "Monitoring": "SC0026",
    "Research": "SC0027",
    "Prototype Development": "SC0028",
    "Internal Tools": "SC0029",
    "Internal Learning": "SC0030",
    "Knowledge Sharing": "SC0031",
    "Onboarding": "SC0032",
    "Internal Meetings": "SC0033",
    "Client Meetings": "SC0034",
    "Documentation & Admin": "SC0035",
    "Miscellaneous": "SC0036",
}

BILLABLE_CODES: Dict[str, str] = {"Non-Billable": "0", "Billable": "1"}
LOCATION_CODES: Dict[str, str] = {"Office": "1", "Remote": "2", "Client Site": "3"}


def resolve_config_path() -> Tuple[Optional[Path], Optional[Path]]:
    """Return (resolved_config_path, permission_blocked_path)."""
    env_path = os.environ.get("BIPO_CONFIG", "").strip()
    candidates = [Path(env_path).expanduser()] if env_path else [DEFAULT_CONFIG_PATH, FALLBACK_CONFIG_PATH]
    blocked_path: Optional[Path] = None

    for candidate in candidates:
        try:
            # 显式调用 stat 以便区分沙箱权限拒绝与文件不存在
            if candidate.is_file():
                return candidate, None
        except PermissionError:
            if blocked_path is None:
                blocked_path = candidate
        except OSError:
            continue
    return None, blocked_path


def load_settings(require_credentials: bool = True) -> Dict[str, str]:
    """Load settings from config JSON overlaid by environment variables."""
    cfg: Dict[str, Any] = {}
    cfg_path, blocked_path = resolve_config_path()
    if cfg_path:
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except PermissionError as exc:
            blocked_path = cfg_path
            if require_credentials:
                raise RuntimeError(
                    f"Permission denied reading BIPO config at {cfg_path} "
                    "(likely running inside a restricted sandbox). "
                    "Run outside the sandbox or set BIPO_LOGIN_ID and BIPO_PASSWORD."
                ) from exc

    def pick(env_key: str, cfg_key: str, default: str = "") -> str:
        val = os.environ.get(env_key)
        if val is not None and val.strip() != "":
            return val.strip()
        cval = cfg.get(cfg_key)
        if cval is not None and str(cval).strip() != "":
            return str(cval).strip()
        return default

    settings = {
        "base_url": pick("BIPO_BASE_URL", "base_url", DEFAULT_BASE_URL).rstrip("/"),
        "login_id": pick("BIPO_LOGIN_ID", "login_id"),
        "password": pick("BIPO_PASSWORD", "password"),
        "employee_code": pick("BIPO_EMPLOYEE_CODE", "employee_code"),
        "project": pick("BIPO_PROJECT", "project", "DK Bank Core Banking"),
        "billable": pick("BIPO_BILLABLE", "billable", "Billable"),
        "location": pick("BIPO_LOCATION", "location", "Remote"),
        "start_time": pick("BIPO_START_TIME", "start_time", "09:00"),
        "end_time": pick("BIPO_END_TIME", "end_time", "18:00"),
        "hours": pick("BIPO_HOURS", "hours", "9"),
    }

    if require_credentials and (not settings["login_id"] or not settings["password"]):
        if blocked_path is not None:
            raise RuntimeError(
                f"Permission denied reading BIPO config at {blocked_path} "
                "(likely running inside a restricted sandbox). "
                "Run outside the sandbox or set BIPO_LOGIN_ID and BIPO_PASSWORD."
            )
        raise RuntimeError(
            "Missing BIPO credentials. Run `python3 bipo_timesheet.py --init` "
            "to create ~/.config/bipo-timesheet/config.json, or set BIPO_LOGIN_ID and BIPO_PASSWORD."
        )
    return settings


def run_init(args: argparse.Namespace) -> None:
    """Create local config JSON with 0600 permissions."""
    target = Path(args.config_path).expanduser() if args.config_path else DEFAULT_CONFIG_PATH
    login_id = (args.login_id or "").strip() or input("BIPO Login ID (email): ").strip()
    password = args.password or getpass.getpass("BIPO Password: ")
    if not login_id or not password:
        raise SystemExit("Error: login_id and password are required.")

    employee_code = (getattr(args, "employee_code", None) or "").strip()
    project = (args.project or "").strip() or "DK Bank Core Banking"
    location = (args.location or "").strip() or "Remote"
    billable = (args.billable or "").strip() or "Billable"
    start_time = (args.start_time or "").strip() or "09:00"
    end_time = (args.end_time or "").strip() or "18:00"
    hours = (args.hours or "").strip() or "9"

    payload: Dict[str, str] = {
        "base_url": DEFAULT_BASE_URL,
        "login_id": login_id,
        "password": password,
        "project": project,
        "billable": billable,
        "location": location,
        "start_time": start_time,
        "end_time": end_time,
        "hours": hours,
    }
    if employee_code:
        payload["employee_code"] = employee_code

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(target, 0o600)

    masked = login_id[:3] + "***" + login_id[login_id.find("@") :] if "@" in login_id else "***"
    print(
        json.dumps(
            {
                "ok": True,
                "config_path": str(target),
                "permissions": "0600",
                "login_id": masked,
                "employee_code": employee_code,
                "defaults": {
                    "project": project,
                    "billable": billable,
                    "location": location,
                    "start_time": start_time,
                    "end_time": end_time,
                    "hours": hours,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def dx_format_state(pairs: List[Tuple[str, Optional[str]]]) -> str:
    """Format DevExpress ASPxClientGridView callback state string."""
    parts = []
    for k, v in pairs:
        if v is not None and v != "":
            parts.append(f"{k}|{len(v)};{v};")
    return "c0:" + "".join(parts)


def dx_ser_args(args: List[str]) -> str:
    """Serialize DevExpress callback command arguments."""
    return "".join(f"{len(str(a))}|{a}" for a in args)


def dx_unwrap_result(resp_text: str) -> Tuple[bool, str]:
    """Detect DevExpress /*DX*/ error or redirect responses."""
    head = resp_text[:300]
    if "'error':" in head:
        m = re.search(r"'error'\s*:\s*\{'message'\s*:\s*'([^']*)'", resp_text[:600])
        return False, m.group(1) if m else head
    if "'redirect':" in head:
        return False, head
    return True, resp_text


def _calc_hours_str(start_time: str, end_time: str) -> Optional[str]:
    """Calculate duration in hours from HH:MM start/end strings."""
    try:
        t_start = datetime.datetime.strptime(start_time, "%H:%M")
        t_end = datetime.datetime.strptime(end_time, "%H:%M")
    except ValueError:
        return None
    diff_minutes = int((t_end - t_start).total_seconds() // 60)
    if diff_minutes <= 0:
        return None
    hours_val = diff_minutes / 60.0
    if hours_val.is_integer():
        return str(int(hours_val))
    return f"{hours_val:.2f}".rstrip("0").rstrip(".")


def normalize_and_group_entries(
    raw_entries: List[Dict[str, Any]],
    defaults: Dict[str, str],
    project_codes: Dict[str, str],
    category_codes: Dict[str, str],
    subcategory_codes: Dict[str, str],
    billable_codes: Dict[str, str],
    location_codes: Dict[str, str],
) -> Dict[str, Dict[str, Dict[str, str]]]:
    """Validate entries, apply defaults, and group by YYYY-MM period."""
    if not isinstance(raw_entries, list) or not raw_entries:
        raise ValueError("Input JSON must be a non-empty list of timesheet entry objects.")

    grouped: Dict[str, Dict[str, Dict[str, str]]] = defaultdict(dict)
    for idx, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise ValueError(f"Entry #{idx} must be a JSON object.")

        for req in ("date", "category", "subcategory", "description"):
            if not str(item.get(req, "")).strip():
                raise ValueError(f"Entry #{idx} missing required field '{req}'.")

        date_str = str(item["date"]).strip()
        try:
            dt = datetime.datetime.strptime(date_str, "%d/%m/%Y")
        except ValueError as exc:
            raise ValueError(f"Entry #{idx} invalid date '{date_str}'; expected DD/MM/YYYY.") from exc

        project = str(item.get("project") or defaults["project"]).strip()
        category = str(item["category"]).strip()
        subcategory = str(item["subcategory"]).strip()
        billable = str(item.get("billable") or defaults["billable"]).strip()
        location = str(item.get("location") or defaults["location"]).strip()
        raw_start = str(item.get("start_time") or "").strip()
        raw_end = str(item.get("end_time") or "").strip()
        raw_hours = str(item.get("hours") or "").strip()

        start_time = raw_start or defaults["start_time"]
        end_time = raw_end or defaults["end_time"]
        if raw_hours:
            hours = raw_hours
        elif raw_start or raw_end:
            # 仅覆盖起止时间但未显式传 hours 时，按起止时间自动推算工时
            hours = _calc_hours_str(start_time, end_time) or defaults["hours"]
        else:
            hours = defaults["hours"]

        description = str(item["description"]).strip()

        for name, table, label in [
            (project, project_codes, "project"),
            (category, category_codes, "category"),
            (subcategory, subcategory_codes, "subcategory"),
            (billable, billable_codes, "billable"),
            (location, location_codes, "location"),
        ]:
            if name not in table:
                raise ValueError(f"Entry #{idx} ({date_str}) unknown {label} '{name}'. Valid: {list(table)}")

        period = dt.strftime("%Y-%m")
        if date_str in grouped[period]:
            raise ValueError(f"Duplicate date '{date_str}' in input.")

        grouped[period][date_str] = {
            "project": project,
            "category": category,
            "subcategory": subcategory,
            "start_time": start_time,
            "end_time": end_time,
            "hours": hours,
            "description": description,
            "billable": billable,
            "location": location,
        }
    return dict(grouped)


class BipoClient:
    """HTTP client for BIPO HRMS timesheet operations."""

    RETRYABLE_CURL_CODES = {18, 28, 35, 52, 55, 56, 92}
    RETRYABLE_HTTP_STATUSES = {502, 503, 504}
    USER_AGENT = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )

    def __init__(self, settings: Dict[str, str]) -> None:
        self.settings = settings
        self.base_url = settings["base_url"]
        self.employee_code = settings.get("employee_code", "")
        self.project_codes = dict(PROJECT_CODES)
        self.category_codes = dict(CATEGORY_CODES)
        self.subcategory_codes = dict(SUBCATEGORY_CODES)
        self.billable_codes = dict(BILLABLE_CODES)
        self.location_codes = dict(LOCATION_CODES)
        self._cached_ts_html: Optional[str] = None

        backend_pref = os.environ.get("BIPO_HTTP_BACKEND", "").strip().lower()
        self._curl_bin = None if backend_pref == "urllib" else shutil.which("curl")
        self._cookie_file: Optional[str] = None

        if self._curl_bin:
            fd, cookie_path = tempfile.mkstemp(prefix="bipo_cookies_", suffix=".txt")
            os.close(fd)
            os.chmod(cookie_path, 0o600)
            self._cookie_file = cookie_path
            atexit.register(self.close)
        else:
            self.cj = http.cookiejar.CookieJar()
            self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
            self.opener.addheaders = [
                ("User-Agent", self.USER_AGENT),
                ("Accept-Encoding", "gzip, deflate"),
            ]

    def close(self) -> None:
        """Remove temporary cookie jar file if created."""
        if self._cookie_file:
            try:
                os.unlink(self._cookie_file)
            except OSError:
                pass
            self._cookie_file = None

    @staticmethod
    def _decode_urllib_body(raw: bytes, content_encoding: str) -> str:
        enc = (content_encoding or "").lower()
        if "gzip" in enc:
            raw = gzip.decompress(raw)
        elif "deflate" in enc:
            try:
                raw = zlib.decompress(raw)
            except zlib.error:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
        return raw.decode("utf-8", "replace")

    def _request_via_curl(
        self,
        method: str,
        path: str,
        data: Optional[Dict[str, Any]],
        timeout: int,
    ) -> str:
        assert self._curl_bin and self._cookie_file
        url = self.base_url + path
        marker = "\n__BIPO_HTTP_STATUS__:"
        cmd = [
            self._curl_bin,
            "-sS",
            "--http2",
            "--compressed",
            "-A",
            self.USER_AGENT,
            "-b",
            self._cookie_file,
            "-c",
            self._cookie_file,
            "--max-time",
            str(timeout),
            "-w",
            marker + "%{http_code}",
        ]
        stdin_body: Optional[str] = None
        if method == "POST":
            cmd += [
                "-X",
                "POST",
                "-H",
                "X-Requested-With: XMLHttpRequest",
                "-H",
                "Content-Type: application/x-www-form-urlencoded; charset=UTF-8",
                "--data-binary",
                "@-",
            ]
            # 通过标准输入传递表单，避免凭据出现在进程命令行中
            stdin_body = urllib.parse.urlencode(data or {})
        cmd.append(url)

        last_err: Optional[Exception] = None
        for attempt in range(1, 4):
            res = subprocess.run(cmd, input=stdin_body, text=True, capture_output=True)
            if res.returncode == 0:
                body, _, status_str = res.stdout.rpartition(marker)
                status_code = int(status_str.strip()) if status_str.strip().isdigit() else 0
                if status_code in self.RETRYABLE_HTTP_STATUSES and attempt < 3:
                    last_err = RuntimeError(f"HTTP {status_code} from {method} {path}")
                    time.sleep(float(attempt))
                    continue
                if status_code >= 400 or status_code == 0:
                    raise RuntimeError(f"HTTP {status_code} from {method} {path}: {body[:300]}")
                return body

            last_err = RuntimeError(
                f"curl {method} {path} failed (exit={res.returncode}): {res.stderr.strip()}"
            )
            if res.returncode not in self.RETRYABLE_CURL_CODES or attempt == 3:
                raise last_err
            time.sleep(float(attempt))
        raise last_err or RuntimeError(f"curl {method} {path} failed")

    def _request_via_urllib(
        self,
        method: str,
        path: str,
        data: Optional[Dict[str, Any]],
        timeout: int,
    ) -> str:
        url = self.base_url + path
        last_err: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                if method == "POST":
                    encoded = urllib.parse.urlencode(data or {}).encode("utf-8")
                    req: Any = urllib.request.Request(
                        url,
                        data=encoded,
                        headers={
                            "X-Requested-With": "XMLHttpRequest",
                            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                        },
                    )
                else:
                    req = url
                with self.opener.open(req, timeout=timeout) as r:
                    return self._decode_urllib_body(r.read(), r.headers.get("Content-Encoding", ""))
            except (
                http.client.IncompleteRead,
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
            ) as exc:
                last_err = exc
                if attempt == 3:
                    raise
                time.sleep(float(attempt))
        raise last_err or RuntimeError(f"urllib {method} {path} failed")

    def _request(
        self,
        method: str,
        path: str,
        data: Optional[Dict[str, Any]] = None,
        timeout: int = 30,
    ) -> str:
        if self._curl_bin:
            return self._request_via_curl(method, path, data, timeout)
        return self._request_via_urllib(method, path, data, timeout)

    def get(self, path: str, timeout: int = 30) -> str:
        return self._request("GET", path, None, timeout)

    def post(self, path: str, data: Optional[Dict[str, Any]] = None, timeout: int = 30) -> str:
        return self._request("POST", path, data or {}, timeout)

    def login(self, load_options: bool = True) -> None:
        self.get("/TTN/Login")
        resp = self.post(
            "/TTN/Login/SignIn",
            {
                "LangOpt": "en-US",
                "LoginID": self.settings["login_id"],
                "Password": self.settings["password"],
                "Language": "en-US",
                "IsAdmin": "0 ",
                "NextAction": "",
                "ActionWorkflowID": "",
                "IsHideSelectDB": "0 ",
                "SkipCheckLDAP": "false",
            },
        )
        obj = json.loads(resp)
        if not obj.get("ok"):
            raise RuntimeError(f"Login failed: {obj}")

        # 仅在缺少工号或需要下拉枚举/RequestID 时才拉取 Timesheet 主页，减少冗余大页面请求
        if not self.employee_code or load_options:
            ts_html = self.post("/TTN/EMP/SSAttendance/Timesheet", {})
            self._cached_ts_html = ts_html
            if not self.employee_code:
                emp_m = re.search(
                    r'<input[^>]*name="EmployeeCode"[^>]*value="([^"]+)"'
                    r'|<input[^>]*id="EmployeeCode_I"[^>]*value="([^"]+)"',
                    ts_html,
                )
                if emp_m:
                    self.employee_code = (emp_m.group(1) or emp_m.group(2) or "").strip()
            if not self.employee_code:
                raise RuntimeError("Could not auto-detect EmployeeCode after login; set BIPO_EMPLOYEE_CODE explicitly.")
            self._merge_live_dropdowns(ts_html)

    def _merge_live_dropdowns(self, ts_html: str) -> None:
        col_map = [
            (2, self.project_codes),
            (3, self.category_codes),
            (4, self.subcategory_codes),
            (11, self.billable_codes),
            (12, self.location_codes),
        ]
        for col, target in col_map:
            m = re.search(rf"gvTimesheetDetail_DXFREditorcol{col}_DDD_L.*?'itemsInfo':(\[.*?\])", ts_html, re.S)
            if not m:
                continue
            for item_m in re.finditer(r"\{'value':'([^']*)','text':'([^']*)'\}", m.group(1)):
                val = item_m.group(1).strip()
                txt = html_lib.unescape(item_m.group(2)).replace("\xa0", " ").strip()
                if val and txt:
                    target[txt] = val

    def list_records(self, period_start: str, period_end: str) -> Dict[str, Any]:
        html_str = self.post(
            "/TTN/EMP/SSAttendance/TimesheetRecordPartial",
            {
                "_employeeCode": self.employee_code,
                "_periodStart": period_start,
                "_periodEnd": period_end,
                "_currentRole": "SELF",
                "_hdnEmployeeCode": "",
                "_optionType": "",
                "_hdnLevel": "0",
            },
        )
        return self._parse_record_grid(html_str)

    @staticmethod
    def _parse_record_grid(html_str: str) -> Dict[str, Any]:
        cb_m = re.search(r"'callbackState':'([^']+)'", html_str)
        keys_m = re.search(r"'keys':\[([^\]]*)\]", html_str)
        keys = re.findall(r"'([0-9a-f-]{36})'", keys_m.group(1)) if keys_m else []

        rows = []
        for rm in re.finditer(r'<tr id="gvTimesheetRecord_DXDataRow(\d+)"[^>]*>(.*?)</tr>', html_str, re.S):
            idx = int(rm.group(1))
            row_html = rm.group(2)
            tds = re.findall(r"<td[^>]*>(.*?)</td>", row_html, re.S)
            texts = [html_lib.unescape(re.sub(r"<[^>]+>", "", td)).strip() for td in tds]
            status_m = re.search(r'title="([^"]+)"', row_html)
            rows.append(
                {
                    "index": idx,
                    "record_id": keys[idx] if idx < len(keys) else "",
                    "period": texts[1] if len(texts) > 1 else "",
                    "date_start": texts[2] if len(texts) > 2 else "",
                    "time_start": texts[3] if len(texts) > 3 else "",
                    "date_end": texts[4] if len(texts) > 4 else "",
                    "time_end": texts[5] if len(texts) > 5 else "",
                    "status": status_m.group(1) if status_m else "",
                }
            )
        return {
            "callback_state": cb_m.group(1) if cb_m else "",
            "keys": keys,
            "rows": rows,
        }

    @staticmethod
    def _parse_detail_grid(html_str: str) -> Dict[str, Any]:
        cb_m = re.search(r"gvTimesheetDetail.*?stateObject.*?callbackState':'([^']+)'", html_str, re.S)
        if not cb_m:
            cb_m = re.search(r"'callbackState':'([^']+)'", html_str)
        keys_m = re.search(r"gvTimesheetDetail.*?keys':\[([^\]]*)\]", html_str, re.S)
        if not keys_m:
            keys_m = re.search(r"'keys':\[([^\]]*)\]", html_str)
        keys = re.findall(r"'([0-9a-f-]{36})'", keys_m.group(1)) if keys_m else []

        norm = html_str.replace('\\"', '"').replace("\\'", "'").replace("\\r\\n", "\n").replace("\\n", "\n")
        row_starts = list(re.finditer(r'<tr id="gvTimesheetDetail_DXDataRow(\d+)"[^>]*>', norm))
        rows = []
        for i, rm in enumerate(row_starts):
            idx = int(rm.group(1))
            start = rm.end()
            end = row_starts[i + 1].start() if i + 1 < len(row_starts) else len(norm)
            chunk = norm[start:end]
            chunk = re.sub(r"<table.*?</table>", "", chunk, flags=re.S)
            chunk = chunk.split("</tr>", 1)[0]
            tds = re.findall(r"<td[^>]*>(.*?)</td>", chunk, re.S)
            texts = [html_lib.unescape(re.sub(r"<[^>]+>", "", td)).strip() for td in tds]
            rows.append(
                {
                    "index": idx,
                    "record_id": keys[i] if i < len(keys) else "",
                    "cells": texts,
                }
            )
        return {
            "callback_state": cb_m.group(1) if cb_m else "",
            "keys": keys,
            "rows": rows,
        }

    def _goto_detail_page(
        self,
        grid: Dict[str, Any],
        request_id: str,
        period: str,
        target_page: int,
        record_id: str = "",
    ) -> Dict[str, Any]:
        kv = json.dumps(grid["keys"], separators=(",", ":"))
        arg = dx_format_state([("KV", kv), ("GB", dx_ser_args(["GOTOPAGE", str(target_page)]))])
        payload: Dict[str, Any] = {
            "DXCallbackName": "gvTimesheetDetail",
            "__DXCallbackArgument": arg,
            "gvTimesheetDetail$CallbackState": grid["callback_state"],
            "_employeeCode": self.employee_code,
            "_currentRole": "SELF",
            "_requestID": request_id,
            "_period": period,
            "_errorMessage": "",
        }
        if record_id:
            payload["_recordID"] = record_id
        det_html = self.post("/TTN/EMP/SSAttendance/TimesheetDetail", payload)
        ok, info = dx_unwrap_result(det_html)
        if not ok:
            raise RuntimeError(f"GOTOPAGE {target_page} failed: {info}")
        return self._parse_detail_grid(det_html)

    def _find_row_for_date(
        self,
        grid: Dict[str, Any],
        request_id: str,
        period: str,
        date_str: str,
        record_id: str = "",
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        row = next((r for r in grid["rows"] if len(r["cells"]) > 1 and r["cells"][1] == date_str), None)
        if row:
            return grid, row

        # 先按每页 10 行的常规分布尝试直达页码，未命中时再顺序兜底扫描
        estimated_page = max(0, (int(date_str.split("/")[0]) - 1) // 10)
        tried_pages = set()
        seen_key_sigs = {tuple(grid["keys"])}

        grid = self._goto_detail_page(grid, request_id, period, estimated_page, record_id=record_id)
        tried_pages.add(estimated_page)
        row = next((r for r in grid["rows"] if len(r["cells"]) > 1 and r["cells"][1] == date_str), None)
        if row:
            return grid, row
        if grid["keys"]:
            seen_key_sigs.add(tuple(grid["keys"]))

        for page in range(0, 10):
            if page in tried_pages:
                continue
            next_grid = self._goto_detail_page(grid, request_id, period, page, record_id=record_id)
            if not next_grid["rows"]:
                break
            sig = tuple(next_grid["keys"])
            if sig and sig in seen_key_sigs:
                continue
            if sig:
                seen_key_sigs.add(sig)
            grid = next_grid
            row = next((r for r in grid["rows"] if len(r["cells"]) > 1 and r["cells"][1] == date_str), None)
            if row:
                return grid, row

        raise RuntimeError(f"Date {date_str} not found on detail grid (last_page_rows={len(grid['rows'])})")

    @staticmethod
    def _format_detail_row(row: Dict[str, Any]) -> Dict[str, Any]:
        cells = row.get("cells", [])
        def cell(i: int) -> str:
            return cells[i] if i < len(cells) else ""

        return {
            "index": row.get("index"),
            "record_id": row.get("record_id", ""),
            "date": cell(1),
            "project": cell(2),
            "category": cell(3),
            "subcategory": cell(4),
            "start_time": cell(5),
            "end_time": cell(7),
            "hours": cell(9),
            "description": cell(10),
            "billable": cell(11),
            "location": cell(12),
        }

    def get_record_detail(self, record_id: str) -> Dict[str, Any]:
        """Read-only fetch of all detail rows for a saved or approved timesheet record."""
        # 先拿到有效的 RequestID，再通过 TimesheetDetail 接口拉取指定 _recordID 的明细行
        ts_html = self._cached_ts_html or self.post(
            "/TTN/EMP/SSAttendance/Timesheet", {"_recordID": record_id, "_role": "SELF"}
        )
        self._cached_ts_html = None
        req_m = re.search(
            r'id="RequestID_I"[^>]*value="([^"]+)"|<input[^>]*name="RequestID"[^>]*value="([^"]+)"',
            ts_html,
        )
        request_id = (req_m.group(1) or req_m.group(2) or "").strip() if req_m else ""

        det_html = self.post(
            "/TTN/EMP/SSAttendance/TimesheetDetail",
            {
                "_employeeCode": self.employee_code,
                "_currentRole": "SELF",
                "_requestID": request_id,
                "_period": "",
                "_errorMessage": "",
                "_recordID": record_id,
            },
        )
        grid = self._parse_detail_grid(det_html)
        all_rows: List[Dict[str, Any]] = []
        seen_ids = set()
        seen_sigs = set()

        def collect(g: Dict[str, Any]) -> None:
            for r in g["rows"]:
                key = r["record_id"] or (r["cells"][1] if len(r["cells"]) > 1 else str(r["index"]))
                if key not in seen_ids:
                    seen_ids.add(key)
                    all_rows.append(self._format_detail_row(r))

        collect(grid)
        if grid["keys"]:
            seen_sigs.add(tuple(grid["keys"]))

        period = ""
        if all_rows and all_rows[0]["date"]:
            try:
                period = datetime.datetime.strptime(all_rows[0]["date"], "%d/%m/%Y").strftime("%Y-%m")
            except ValueError:
                period = ""

        if request_id and grid["rows"]:
            for page in range(1, 10):
                next_grid = self._goto_detail_page(grid, request_id, period, page, record_id=record_id)
                if not next_grid["rows"]:
                    break
                sig = tuple(next_grid["keys"])
                if sig and sig in seen_sigs:
                    break
                if sig:
                    seen_sigs.add(sig)
                collect(next_grid)
                grid = next_grid

        return {
            "record_id": record_id,
            "period": period,
            "rows": all_rows,
        }

    def create_and_save_draft(self, period: str, entries: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
        # 1. 优先复用 login() 缓存的 Timesheet 主页，避免重复拉取大页面
        if self._cached_ts_html:
            ts_html = self._cached_ts_html
            self._cached_ts_html = None
        else:
            ts_html = self.post("/TTN/EMP/SSAttendance/Timesheet", {})
        req_m = re.search(r'id="RequestID_I"[^>]*value="([^"]+)"', ts_html)
        if not req_m:
            raise RuntimeError("Could not find RequestID on Timesheet page")
        request_id = req_m.group(1)

        # 2. Load TimesheetForm for target period
        form_html = self.post(
            "/TTN/EMP/SSAttendance/TimesheetForm",
            {"_employeeCode": self.employee_code, "_requestID": request_id, "_period": period},
        )
        form_fields = {
            "RequestID": request_id,
            "RecordID": "00000000-0000-0000-0000-000000000000",
            "EmployeeCode": self.employee_code,
            "Period": period,
            "PreviousRecordID": "00000000-0000-0000-0000-000000000000",
            "Attachment": "",
            "WorkflowSessionKey": "",
            "Remarks": "",
        }
        for m in re.finditer(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', form_html):
            k, v = m.group(1), html_lib.unescape(m.group(2))
            if k in form_fields and k != "Period":
                form_fields[k] = v
        request_id = form_fields["RequestID"]

        # 3. CreateTimesheetRecords ("Process")
        create_res = json.loads(self.post("/TTN/EMP/SSAttendance/CreateTimesheetRecords", form_fields))
        if not create_res.get("ok"):
            raise RuntimeError(f"CreateTimesheetRecords failed: {create_res}")

        # 4. Load TimesheetDetail page 0
        det_html = self.post(
            "/TTN/EMP/SSAttendance/TimesheetDetail",
            {
                "_employeeCode": self.employee_code,
                "_currentRole": "SELF",
                "_requestID": request_id,
                "_period": period,
                "_errorMessage": "",
            },
        )
        grid = self._parse_detail_grid(det_html)

        # 5. Edit and save each target date row
        for date_str, entry in sorted(entries.items(), key=lambda kv: int(kv[0].split("/")[0])):
            grid, row = self._find_row_for_date(grid, request_id, period, date_str)

            row_id = row["record_id"]
            kv = json.dumps(grid["keys"], separators=(",", ":"))

            # 5a. STARTEDIT
            start_arg = dx_format_state([("KV", kv), ("GB", dx_ser_args(["STARTEDIT", row_id]))])
            edit_html = self.post(
                "/TTN/EMP/SSAttendance/TimesheetDetail",
                {
                    "DXCallbackName": "gvTimesheetDetail",
                    "__DXCallbackArgument": start_arg,
                    "gvTimesheetDetail$CallbackState": grid["callback_state"],
                    "_employeeCode": self.employee_code,
                    "_currentRole": "SELF",
                    "_requestID": request_id,
                    "_period": period,
                    "_errorMessage": "",
                },
            )
            ok, info = dx_unwrap_result(edit_html)
            if not ok:
                raise RuntimeError(f"STARTEDIT failed for {date_str}: {info}")
            edit_grid = self._parse_detail_grid(edit_html)

            proj_code = self.project_codes[entry["project"]]
            cat_code = self.category_codes[entry["category"]]
            sub_code = self.subcategory_codes[entry["subcategory"]]
            bill_code = self.billable_codes[entry["billable"]]
            loc_code = self.location_codes[entry["location"]]
            start_t = entry["start_time"]
            end_t = entry["end_time"]
            desc = entry["description"]
            hours = entry["hours"]

            ev_items = [
                (1, date_str),
                (2, proj_code),
                (3, cat_code),
                (4, sub_code),
                (5, start_t),
                (6, "U"),
                (7, end_t),
                (8, "U"),
                (9, hours),
                (10, desc),
                (11, bill_code),
                (12, loc_code),
                (13, self.employee_code),
            ]
            ev_str = f"{len(ev_items)};" + "".join(f"{idx},{len(val)},{val};" for idx, val in ev_items)

            update_kv = json.dumps(edit_grid["keys"], separators=(",", ":"))
            upd_arg = dx_format_state(
                [("EV", ev_str), ("KV", update_kv), ("GB", dx_ser_args(["UPDATEEDIT"]))]
            )

            dd, mm, yyyy = date_str.split("/")
            invariant_dt = f"{mm}/{dd}/{yyyy} 00:00:00"

            dx_mvc_editors_values = {
                "gvTimesheetDetail_DXEditor1": invariant_dt,
                "gvTimesheetDetail_DXEditor2": proj_code,
                "gvTimesheetDetail_DXEditor3": cat_code,
                "gvTimesheetDetail_DXEditor4": sub_code,
                "gvTimesheetDetail_DXEditor5": start_t,
                "gvTimesheetDetail_DXEditor6": False,
                "gvTimesheetDetail_DXEditor7": end_t,
                "gvTimesheetDetail_DXEditor8": False,
                "gvTimesheetDetail_DXEditor9": float(hours),
                "gvTimesheetDetail_DXEditor10": desc,
                "gvTimesheetDetail_DXEditor11": bill_code,
                "gvTimesheetDetail_DXEditor12": loc_code,
                "gvTimesheetDetail_DXEditor13": self.employee_code,
            }
            edit_fields = [
                "ClockDate",
                "TSR01",
                "TSR02",
                "TSR03",
                "TimeStartDisplay",
                "TimeStartFlag",
                "TimeEndDisplay",
                "TimeEndFlag",
                "TimeHours",
                "TSC01",
                "TSR04",
                "TSR05",
                "EmployeeCode",
                "RecordID",
            ]

            upd_payload = {
                "DXCallbackName": "gvTimesheetDetail",
                "__DXCallbackArgument": upd_arg,
                "gvTimesheetDetail$CallbackState": edit_grid["callback_state"],
                "gvTimesheetDetail$DXEditor1": date_str,
                "gvTimesheetDetail_DXEditor2_VI": proj_code,
                "gvTimesheetDetail$DXEditor2": entry["project"],
                "gvTimesheetDetail_DXEditor3_VI": cat_code,
                "gvTimesheetDetail$DXEditor3": entry["category"],
                "gvTimesheetDetail_DXEditor4_VI": sub_code,
                "gvTimesheetDetail$DXEditor4": entry["subcategory"],
                "gvTimesheetDetail$DXEditor5": start_t,
                "gvTimesheetDetail$DXEditor6": "U",
                "gvTimesheetDetail$DXEditor7": end_t,
                "gvTimesheetDetail$DXEditor8": "U",
                "gvTimesheetDetail$DXEditor9": hours,
                "gvTimesheetDetail$DXEditor10": desc,
                "gvTimesheetDetail_DXEditor11_VI": bill_code,
                "gvTimesheetDetail$DXEditor11": entry["billable"],
                "gvTimesheetDetail_DXEditor12_VI": loc_code,
                "gvTimesheetDetail$DXEditor12": entry["location"],
                "gvTimesheetDetail$DXEditor13": self.employee_code,
                "ClockDate": json.dumps(invariant_dt),
                "TSR01": json.dumps(proj_code),
                "TSR02": json.dumps(cat_code),
                "TSR03": json.dumps(sub_code),
                "TimeStartDisplay": json.dumps(start_t),
                "TimeStartFlag": json.dumps(False),
                "TimeEndDisplay": json.dumps(end_t),
                "TimeEndFlag": json.dumps(False),
                "TimeHours": json.dumps(float(hours)),
                "TSC01": json.dumps(desc),
                "TSR04": json.dumps(bill_code),
                "TSR05": json.dumps(loc_code),
                "EmployeeCode": json.dumps(self.employee_code),
                "RecordID": json.dumps(row_id),
                "DXMVCGridEditFields": json.dumps(edit_fields),
                "DXMVCEditorsValues": json.dumps(dx_mvc_editors_values, ensure_ascii=False),
                "_employeeCode": self.employee_code,
                "_currentRole": "SELF",
                "_requestID": request_id,
                "_period": period,
                "_errorMessage": "",
            }

            upd_html = self.post("/TTN/EMP/SSAttendance/TimesheetDetailUpdate", upd_payload)
            ok, info = dx_unwrap_result(upd_html)
            if not ok:
                raise RuntimeError(f"TimesheetDetailUpdate failed for {date_str}: {info}")
            if "'cpError':true" in upd_html or "'editState':1" in upd_html:
                err_m = re.search(r"'cpErrorMsg':'([^']*)'|dxgvEditError[^>]*>(.*?)<", upd_html, re.S)
                raise RuntimeError(
                    f"TimesheetDetailUpdate validation/edit error for {date_str}: {err_m.groups() if err_m else upd_html[:400]}"
                )
            grid = self._parse_detail_grid(upd_html)

        # 6. Save Draft ONLY (NEVER call Submit!)
        save_res = json.loads(self.post("/TTN/EMP/SSAttendance/TimesheetAddSave", form_fields))
        if not save_res.get("ok"):
            raise RuntimeError(f"TimesheetAddSave failed: {save_res}")

        new_record_id = save_res.get("newRecordID", "")

        # 7. Verify persisted record status & reopened rows
        records = self.list_records(period, period)
        saved_rec = next((r for r in records["rows"] if r["record_id"] == new_record_id), None)
        if not saved_rec or saved_rec["status"] != "Pending Submission":
            raise RuntimeError(f"Saved record verification failed: {saved_rec}")

        reopen_html = self.post("/TTN/EMP/SSAttendance/Timesheet", {"_recordID": new_record_id, "_role": "SELF"})
        reopen_req_m = re.search(
            r'id="RequestID_I"[^>]*value="([^"]+)"|<input[^>]*name="RequestID"[^>]*value="([^"]+)"',
            reopen_html,
        )
        reopen_request_id = (
            (reopen_req_m.group(1) or reopen_req_m.group(2) or "").strip() if reopen_req_m else request_id
        )
        reopen_grid = self._parse_detail_grid(reopen_html)
        if not reopen_grid["rows"]:
            reopen_det_html = self.post(
                "/TTN/EMP/SSAttendance/TimesheetDetail",
                {
                    "_employeeCode": self.employee_code,
                    "_currentRole": "SELF",
                    "_requestID": reopen_request_id,
                    "_period": period,
                    "_errorMessage": "",
                    "_recordID": new_record_id,
                },
            )
            reopen_grid = self._parse_detail_grid(reopen_det_html)

        verified_by_date: Dict[str, Dict[str, Any]] = {}
        for r in reopen_grid["rows"]:
            if len(r["cells"]) > 1 and r["cells"][1]:
                verified_by_date[r["cells"][1]] = r

        # 逐日跨页核对，修复第 11 号及之后日期不在第 0 页导致误报缺失的问题
        for date_str in sorted(entries.keys(), key=lambda d: int(d.split("/")[0])):
            if date_str in verified_by_date:
                continue
            reopen_grid, _ = self._find_row_for_date(
                reopen_grid, reopen_request_id, period, date_str, record_id=new_record_id
            )
            for r in reopen_grid["rows"]:
                if len(r["cells"]) > 1 and r["cells"][1]:
                    verified_by_date[r["cells"][1]] = r
            if date_str not in verified_by_date:
                raise RuntimeError(f"Reopened record {new_record_id} missing date {date_str}")

        verified_rows = [
            verified_by_date[d]
            for d in sorted(verified_by_date.keys(), key=lambda d: int(d.split("/")[0]))
        ]

        return {
            "period": period,
            "new_record_id": new_record_id,
            "status": saved_rec["status"],
            "save_result": save_res,
            "verified_rows": verified_rows,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="BIPO HRMS Timesheet API CLI (draft-only)")
    parser.add_argument("--init", action="store_true", help="Configure local BIPO credentials & defaults (0600)")
    parser.add_argument("--login-id", help="BIPO Login ID for --init")
    parser.add_argument("--password", help="BIPO Password for --init (prompts securely if omitted)")
    parser.add_argument("--employee-code", help="Optional EmployeeCode for --init (speeds up --list/--detail)")
    parser.add_argument("--project", help="Default Project/Client for --init")
    parser.add_argument("--billable", help="Default Billable/Non-Billable for --init")
    parser.add_argument("--location", help="Default Location for --init")
    parser.add_argument("--start-time", help="Default Time Start for --init (default 09:00)")
    parser.add_argument("--end-time", help="Default Time End for --init (default 18:00)")
    parser.add_argument("--hours", help="Default Hours for --init (default 9)")
    parser.add_argument("--config-path", help=f"Custom config file path (default {DEFAULT_CONFIG_PATH})")

    parser.add_argument("--options", action="store_true", help="Login and print live dropdown options & EmployeeCode")
    parser.add_argument("--list", metavar="YYYY-MM", help="List existing timesheet records for period")
    parser.add_argument("--detail", metavar="RECORD_ID", help="Read detail rows for a specific timesheet RecordID")
    parser.add_argument(
        "--save-draft",
        metavar="PATH_OR_DASH",
        help="Read JSON array of entries from file or '-' (stdin) and save as Pending Submission draft",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate JSON and enum mappings without network calls")
    args = parser.parse_args()

    if args.init:
        run_init(args)
        return

    if not any([args.options, args.list, args.detail, args.save_draft]):
        parser.print_help()
        sys.exit(2)

    t0 = time.monotonic()

    if args.save_draft:
        raw_text = sys.stdin.read() if args.save_draft == "-" else Path(args.save_draft).read_text(encoding="utf-8")
        raw_entries = json.loads(raw_text)
        if args.dry_run:
            settings = load_settings(require_credentials=False)
            grouped = normalize_and_group_entries(
                raw_entries,
                settings,
                PROJECT_CODES,
                CATEGORY_CODES,
                SUBCATEGORY_CODES,
                BILLABLE_CODES,
                LOCATION_CODES,
            )
            print(
                json.dumps(
                    {
                        "dry_run": True,
                        "periods": {
                            p: {
                                d: {
                                    "project": e["project"],
                                    "project_code": PROJECT_CODES[e["project"]],
                                    "category_code": CATEGORY_CODES[e["category"]],
                                    "subcategory_code": SUBCATEGORY_CODES[e["subcategory"]],
                                    "billable_code": BILLABLE_CODES[e["billable"]],
                                    "location_code": LOCATION_CODES[e["location"]],
                                    "start_time": e["start_time"],
                                    "end_time": e["end_time"],
                                    "hours": e["hours"],
                                }
                                for d, e in entries.items()
                            }
                            for p, entries in grouped.items()
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        settings = load_settings(require_credentials=True)
        client = BipoClient(settings)
        try:
            client.login(load_options=True)
            grouped = normalize_and_group_entries(
                raw_entries,
                settings,
                client.project_codes,
                client.category_codes,
                client.subcategory_codes,
                client.billable_codes,
                client.location_codes,
            )
            results = [client.create_and_save_draft(period, entries) for period, entries in sorted(grouped.items())]
            print(
                json.dumps(
                    {
                        "ok": True,
                        "employee_code": client.employee_code,
                        "elapsed_seconds": round(time.monotonic() - t0, 2),
                        "results": results,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        finally:
            client.close()
        return

    settings = load_settings(require_credentials=True)
    client = BipoClient(settings)
    try:
        client.login(load_options=bool(args.options))

        if args.options:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "employee_code": client.employee_code,
                        "elapsed_seconds": round(time.monotonic() - t0, 2),
                        "defaults": {
                            "project": settings["project"],
                            "billable": settings["billable"],
                            "location": settings["location"],
                            "start_time": settings["start_time"],
                            "end_time": settings["end_time"],
                            "hours": settings["hours"],
                        },
                        "options": {
                            "project": list(client.project_codes.keys()),
                            "category": list(client.category_codes.keys()),
                            "subcategory": list(client.subcategory_codes.keys()),
                            "billable": list(client.billable_codes.keys()),
                            "location": list(client.location_codes.keys()),
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        if args.list:
            res = client.list_records(args.list, args.list)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "employee_code": client.employee_code,
                        "period": args.list,
                        "elapsed_seconds": round(time.monotonic() - t0, 2),
                        "rows": res["rows"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

        if args.detail:
            res = client.get_record_detail(args.detail)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "employee_code": client.employee_code,
                        "record_id": res["record_id"],
                        "period": res["period"],
                        "elapsed_seconds": round(time.monotonic() - t0, 2),
                        "rows": res["rows"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
    finally:
        client.close()


if __name__ == "__main__":
    main()
