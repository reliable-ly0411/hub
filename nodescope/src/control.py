"""Independent persistent cache and desktop event bridge."""
import csv
import json
from pathlib import Path
from queue import Empty
import sqlite3
from contextlib import closing
import time

from checks import plan, Run, SITES, result
from isolation import Guard, find_install, ProtectionError
from profiles import read_profiles
from link import Link, tun_notice

KEYS = ("state", "ms", "code", "phase", "detail", "evidence", "at")
TABLE = """CREATE TABLE IF NOT EXISTS checks_v2(
   fingerprint TEXT NOT NULL, site TEXT NOT NULL, state TEXT NOT NULL,
   ms INTEGER, code INTEGER, phase TEXT, detail TEXT, evidence TEXT, at TEXT,
   region TEXT, endpoints TEXT,
   PRIMARY KEY(fingerprint, site)) WITHOUT ROWID"""


class Cache:
    def __init__(self, path):
        self.path = Path(path)

    def read(self, profiles):
        profiles = {p.fingerprint: p.id for p in profiles}
        results = {}
        if not self.path.is_file():
            return results
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=.7)) as db:
            db.execute("pragma query_only=on")
            db.execute("pragma trusted_schema=off")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checks_v2'").fetchone():
                return results
            for row in db.execute("SELECT fingerprint,site,state,ms,code,phase,detail,evidence,at,region,endpoints FROM checks_v2"):
                fingerprint, site, *values, region, endpoints = row
                if fingerprint in profiles and site in SITES and values[0] not in ("cancelled", "running"):
                    checks = json.loads(endpoints or "[]")
                    if isinstance(checks, list) and all(isinstance(c, dict) for c in checks):
                        results.setdefault(profiles[fingerprint], {})[site] = {
                            **dict(zip(KEYS, values)), "region": region, "checks": checks}
        return results

    def save(self, rows):
        if not rows:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            db.execute("pragma trusted_schema=off")
            db.execute(TABLE)
            with db:
                db.executemany("INSERT OR REPLACE INTO checks_v2 VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                    (key, site, *(r.get(k) for k in KEYS), r.get("region", ""),
                     json.dumps(r.get("checks") or [], ensure_ascii=False, separators=(",", ":")))
                    for key, site, r in rows if r["state"] not in ("cancelled", "running")))
                db.execute("DELETE FROM checks_v2 WHERE at < datetime('now','localtime','-90 days')")


def safe_csv(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        return value
    value = " ".join(value.replace("\0", "").splitlines())
    if value.lstrip(" \t\r\n\ufeff").startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + value
    return value


def export_csv(path, profiles, results, labels):
    header = ["节点名称", "分组", "订阅更新", "协议", "原延迟 (ms)", "三站通过数"]
    for site in SITES:
        header += [site + " " + item for item in ("结果", "耗时 (ms)", "HTTP", "检测阶段", "原因", "判断依据", "检测时间", "地区线索", "分项结果")]
    with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
        writer.writerow(header)
        for profile in profiles:
            data = results.get(profile.id, {})
            passed = sum(r["state"] == "ok" for r in data.values()) if data else None
            row = [profile.name, profile.group, "启用" if profile.group_enabled else "停更",
                   profile.protocol, profile.delay, passed]
            for site in SITES:
                r = data.get(site, {})
                row.extend([labels.get(r.get("state", ""), "待确认"), r.get("ms"), r.get("code"),
                            r.get("phase"), r.get("detail", profile.error), r.get("evidence"), r.get("at"),
                            r.get("region"), " / ".join(
                                f"{c.get('label','')} {labels.get(c.get('state'), '未知')} {c.get('code') or ''} {c.get('detail','')}"
                                for c in r.get("checks") or [])])
            writer.writerow([safe_csv(x) for x in row])


class Controller:
    def __init__(self, data_dir, install=None, *, autoload=True, native_dir=None):
        self.cache = Cache(Path(data_dir) / "results.sqlite3")
        self.link = Link(data_dir, native_dir)
        self.render_gemini = False
        self.active_id, self._undo, self._pending = "", None, None
        self._next_active = 0
        self.path, self.profiles, self.results, self._by_id = "", [], {}, {}
        self.version = self.done = self.total = 0
        self._run = None
        self.status = ""
        self._dirty = []
        self._before = {}
        self._saved = time.monotonic()
        self._cache_fail = False
        if autoload:
            self.load_initial(install)

    def load_initial(self, install=None):
        try:
            source = Path(install) if install else find_install()
            self.path = str(source)
            self.status = self.reload(str(source)) or self.status
        except (OSError, ValueError):
            self.status = "未识别到 v2rayN，请手动选择程序目录。"

    @property
    def busy(self):
        return self._run is not None

    @property
    def linked(self):
        return self.link.linked

    @property
    def switching(self):
        return self.link.switching

    @property
    def link_status(self):
        return self.link.status

    @property
    def can_undo(self):
        return bool(self.linked and self._undo and self._undo[0] == self.active_id
                    and self._undo[1] in self._by_id)

    @staticmethod
    def _active(root):
        config = json.loads((root / "guiConfigs/guiNConfig.json").read_text(encoding="utf-8-sig"))
        return str(config.get("IndexId") or "")

    def connect_notice(self):
        return tun_notice(self.path)

    def connect(self):
        if self.busy or self.switching:
            return "请等待检测或联动操作结束。"
        if not self.profiles:
            return "请先重新读取 v2rayN 节点。"
        return self.link.connect(Path(self.path))

    def activate(self, key):
        return self._change("activate", [key])

    def balance(self, ids, strategy):
        if strategy not in ("RoundRobin", "LeastPing", "Random"):
            return "请选择可用的均衡策略。"
        if not 2 <= len(ids) <= 1000:
            return "请选择 2–1000 个节点。"
        return self._change("balance", list(ids), strategy)

    def undo(self):
        if not self.can_undo:
            return "当前活动项已变化或没有可撤销的操作。"
        return self._change("activate", [self._undo[1]], undo=True)

    def _change(self, op, ids, mode="", undo=False):
        if self.busy or self.switching:
            return "请等待检测或联动操作结束。"
        if not self.linked:
            return "请先点击“启动联动版”。只读检测可以与原版同时使用。"
        if len(set(ids)) != len(ids) or self.active_id not in self._by_id:
            return "活动项或所选节点无效，请重新读取。"
        try:
            root = Path(self.path)
            fresh = {p.id: p for p in read_profiles(root)}
            if self._active(root) != self.active_id:
                return "活动项刚刚发生变化，请重新读取后再操作。"
            for key in [*ids, self.active_id]:
                if key not in fresh or key not in self._by_id or fresh[key].fingerprint != self._by_id[key].fingerprint:
                    return "已选择的节点或活动项发生变化，请重新读取。"
            if undo and self._undo[2] != fresh[ids[0]].fingerprint:
                return "原节点配置已变化，无法直接撤销。"
            for key in ids:
                node = fresh[key]
                if node.error and not (op == "activate" and node.protocol == "策略组"):
                    return "选择包含不支持的节点，未作更改。" + node.error
        except (sqlite3.Error, OSError, ValueError, KeyError, AttributeError, TypeError):
            return "无法核实节点列表，已取消操作。"
        error = self.link.send(root, op, self.active_id, ids, mode)
        if not error:
            self._pending = (self.active_id, fresh[self.active_id].fingerprint, undo)
            self.status = "正在等待 v2rayN 重载核心…"
            self.version += 1
        return error

    def _poll_link(self):
        if not self.path:
            return
        root = Path(self.path)
        reply = self.link.poll(root)
        if reply is not None:
            pending, self._pending = self._pending, None
            feedback = reply["message"]
            if reply["ok"]:
                error = self.reload(self.path)
                if error or self.active_id != reply["active"]:
                    self._undo = None
                    feedback = error or "活动项与回执不一致，请重新读取并核对 v2rayN。"
                elif pending and pending[0] == reply["previous"]:
                    self._undo = None if pending[2] else (reply["active"], pending[0], pending[1])
            self.status = feedback
            self.version += 1
        if self.switching or time.monotonic() < self._next_active:
            return
        self._next_active = time.monotonic() + 2
        try:
            active = self._active(root)
        except (OSError, ValueError, AttributeError):
            return
        if self.active_id != active:
            self.active_id, self._undo = active, None
            self.version += 1

    def reload(self, path):
        if self.busy or self.switching:
            return "请先等待当前检测或联动操作结束。"
        if not path:
            return "请选择 v2rayN 的安装目录。"
        if self._dirty:
            self._flush()
            if self._dirty:
                return "上次结果尚未成功保存，请先导出 CSV 后再关闭程序。"
        try:
            root = Path(path).resolve()
            if root.drive.startswith("\\") or not (root / "guiConfigs/guiNDB.db").is_file():
                return "请指定本机含 guiConfigs 的 v2rayN 数据目录。"
            active = self._active(root)
            records = read_profiles(root)
            if len({p.id for p in records}) != len(records):
                return "节点记录存在重复编号，请检查分组数据。"
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
            return "无法只读打开节点数据，请检查目录、版本与数据库状态。"
        if self.path != str(root) or active != self.active_id:
            self._undo = None
        self.active_id = active
        self.path = str(root)
        self.profiles = records
        self._by_id = {p.id: p for p in records}
        self.done = self.total = 0
        self.version += 1
        self._cache_fail = False
        try:
            self.results = self.cache.read(records)
        except (OSError, ValueError, sqlite3.Error):
            self._cache_fail = True
            self.results = {}
        for p in records:
            if p.error:
                for site in SITES:
                    self.results.setdefault(p.id, {}).setdefault(site, {
                        **result("skipped", p.error), "phase": "节点配置", "at": ""})
        times = [r["at"] for part in self.results.values() for r in part.values() if r.get("at")]
        self.status = ("结果缓存不可用，可在检测后导出 CSV。" if self._cache_fail else
                       f"已载入本机结果  ·  最近检测 {max(times)}  ·  双击查看原因和时间" if times else
                       "已只读载入节点，检测时使用独立端口，不切换当前代理。")
        return ""

    def start(self, ids, sites, concurrency, timeout, retry, failed_only):
        if self.busy or self.switching:
            return "已有检测或联动操作正在运行。"
        if not 1 <= concurrency <= 5 or not 4 <= timeout <= 20:
            return "请设置 1–5 个并发节点，单项超时 4–20 秒。"
        jobs = plan(self.profiles, ids, sites, self.results, failed_only)
        if not jobs:
            return "所选范围没有需要重测的失败项。" if failed_only else "请选择节点和检测站点。"
        try:
            guard = Guard(self.path)
            latest = {p.id: p.fingerprint for p in read_profiles(guard.root)}
            if set(latest) != set(self._by_id) or any(latest[p.id] != p.fingerprint for p, _ in jobs):
                return "节点列表或配置已变化，请点击“重新读取”后再测。"
        except ProtectionError as exc:
            return str(exc)
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError):
            return "无法核实代理状态及节点配置，本次未启动。"
        self._run = Run(guard, jobs, concurrency, timeout, retry, render_gemini=self.render_gemini)
        self.total, self.done = self._run.total, 0
        self._before.clear()
        self._counts = {"ok": 0, "skipped": 0}
        self._start = time.monotonic()
        self.status = f"检测中  ·  {len(jobs)} 个节点  ·  并发 {self._run.concurrency}  ·  持续核对主代理和 TUN"
        self.version += 1
        self._run.thread.start()
        return ""

    def stop(self):
        if self._run:
            self._run.cancel.set()
            self.status = "正在取消，从未完成项恢复上次结果…"
            self.version += 1
        return ""

    def _finish(self, error):
        cancelled = self._run.cancel.is_set()
        self._run = None
        for (key, site), old in self._before.items():
            if old is not None:
                self.results[key][site] = old
            else:
                self.results[key].pop(site, None)
        self._before.clear()
        seconds = round(time.monotonic() - self._start)
        status = "已取消，保留已完成结果" if cancelled else f"检测完成  ·  用时 {seconds} 秒"
        self.status = error or (status + f"  ·  通过 {self._counts['ok']} 项  ·  跳过 {self._counts['skipped']} 项")
        self.version += 1

    def _flush(self):
        if not self._dirty:
            return
        try:
            self.cache.save(self._dirty)
            self._dirty.clear()
            self._cache_fail = False
        except (OSError, sqlite3.Error):
            self._cache_fail = True
        self._saved = time.monotonic()
        if self._cache_fail and not self.busy:
            self.status += "  ·  保存失败，请导出 CSV"

    def poll(self):
        self._poll_link()
        if not self._run:
            return
        for _ in range(128):
            try:
                key, site, r = self._run.events.get_nowait()
            except Empty:
                break
            if key is None:
                self._finish(r)
                break
            previous = self.results.setdefault(key, {})
            if r["state"] == "running":
                self._before.setdefault((key, site), previous.get(site))
            else:
                self._before.pop((key, site), None)
                self.done += 1
                if r["state"] in self._counts:
                    self._counts[r["state"]] += 1
                if r["state"] == "skipped":
                    r.setdefault("phase", "节点配置")
                self._dirty.append((self._by_id[key].fingerprint, site, r))
            previous[site] = r
            self.version += 1
        if not self.busy or time.monotonic() - self._saved > (5 if self._cache_fail else .9):
            self._flush()

    def export(self, filename, ids):
        from desktop import LABELS
        try:
            path = Path(filename).resolve()
            if path.suffix.lower() != ".csv":
                return "只能导出为 CSV 文件。"
            if self.path and path.is_relative_to(Path(self.path)):
                return "请选择 v2rayN 安装目录以外的导出位置。"
            export_csv(path, [self._by_id[i] for i in ids if i in self._by_id], self.results, LABELS)
            self.status = f"已导出 {len(ids)} 个节点的联合预检和分项结果。"
            self.version += 1
            return ""
        except (OSError, ValueError):
            return "无法写入 CSV，请检查保存位置或关闭占用文件的程序。"
