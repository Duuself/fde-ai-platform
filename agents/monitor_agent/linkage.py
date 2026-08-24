"""R4↔R5 · 监控链路联动审查
============================

把"监控发现指标超标"和"审查模块"接起来：当某个监控指标触发告警（triggered）时，
自动对「该指标关联的单据」跑一遍智能审查，并把审查结果（评分 / 等级 / 通过不通过数）
落到 monitor_review_links 表，前端可在告警旁边直接看到"已联动审查：评分 X / 等级 Y"。

为什么这样设计：
- 复用既有扩展点：MonitorScheduler 已有 on_evaluate / add_listener 监听机制（异常被吞），
  ReviewLinker.handle 直接注册成监听者即可，**不改动调度主循环**。
- 关联配置独立成 monitor_review_map 表（metric_id ↔ doc_path），**不碰 metrics 表结构**，
  也绝不重建 business.db（迁移脚本只做 CREATE TABLE IF NOT EXISTS + 可选种子）。
- 默认离线可用：联动审查走 review_agent.graph.run_review，无 LLM Key 时自动降级，
  只在指标超标且配置了关联单据时才触发，开销可控。监听者内所有异常都被吞，拖不垮监控。
- 查找关联告警：联动时尽量挂靠当前 active 告警（alert_id），方便前端"告警↔审查"互查。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Callable, Dict, List, Optional

from core import config
from .compare import CompareResult


# ───────────────────────── 表结构（增量、幂等） ─────────────────────────
def _connect(db_path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    _ensure(conn)
    return conn


def _ensure(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS monitor_review_map (
        metric_id   INTEGER PRIMARY KEY,
        doc_path    TEXT NOT NULL,
        enabled     INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS monitor_review_links (
        link_id     INTEGER PRIMARY KEY AUTOINCREMENT,
        alert_id    INTEGER,
        metric_id   INTEGER,
        doc_path    TEXT,
        score       INTEGER,
        grade       TEXT,
        rule_total  INTEGER,
        passed      INTEGER,
        failed      INTEGER,
        manual      INTEGER,
        reviewed_at TEXT,
        report_html TEXT
    );
    CREATE TABLE IF NOT EXISTS alert_log (
        alert_id      INTEGER PRIMARY KEY,
        metric_id     INTEGER,
        actual_value  REAL,
        triggered_at  TEXT,
        status        TEXT,
        message       TEXT,
        FOREIGN KEY (metric_id) REFERENCES metrics(metric_id)
    );
    """)
    conn.commit()


# ───────────────────────── 关联配置（map） ─────────────────────────
def set_map(metric_id: int, doc_path: str, enabled: int = 1, db_path: str | None = None) -> None:
    """配置某指标超标时联动审查哪份单据（幂等 upsert）。"""
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO monitor_review_map (metric_id, doc_path, enabled) VALUES (?,?,?) "
            "ON CONFLICT(metric_id) DO UPDATE SET doc_path=excluded.doc_path, enabled=excluded.enabled",
            (metric_id, doc_path, int(enabled)),
        )
        conn.commit()
    finally:
        conn.close()


def get_map(metric_id: int, db_path: str | None = None) -> Optional[Dict]:
    conn = _connect(db_path)
    try:
        r = conn.execute(
            "SELECT metric_id, doc_path, enabled FROM monitor_review_map WHERE metric_id=?",
            (metric_id,),
        ).fetchone()
        if not r:
            return None
        return {"metric_id": r[0], "doc_path": r[1], "enabled": r[2]}
    finally:
        conn.close()


def list_maps(db_path: str | None = None) -> List[Dict]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT metric_id, doc_path, enabled FROM monitor_review_map ORDER BY metric_id"
        ).fetchall()
        return [{"metric_id": r[0], "doc_path": r[1], "enabled": r[2]} for r in rows]
    finally:
        conn.close()


def delete_map(metric_id: int, db_path: str | None = None) -> None:
    conn = _connect(db_path)
    try:
        conn.execute("DELETE FROM monitor_review_map WHERE metric_id=?", (metric_id,))
        conn.commit()
    finally:
        conn.close()


# ───────────────────────── 联动结果（links） ─────────────────────────
def write_link(
    alert_id: Optional[int],
    metric_id: int,
    doc_path: str,
    score_obj,
    run_obj,
    db_path: str | None = None,
    report_html: str = "",
) -> int:
    """记录一次联动审查结果，返回 link_id。"""
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO monitor_review_links "
            "(alert_id, metric_id, doc_path, score, grade, rule_total, passed, failed, manual, reviewed_at, report_html) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                alert_id, metric_id, doc_path,
                score_obj.score, score_obj.grade,
                score_obj.total_rules, score_obj.passed,
                score_obj.failed, score_obj.manual_rules,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                report_html,
            ),
        )
        aid = cur.lastrowid
        conn.commit()
        return aid
    finally:
        conn.close()


def list_links(metric_id: Optional[int] = None, db_path: str | None = None) -> List[Dict]:
    conn = _connect(db_path)
    try:
        cols = ["link_id", "alert_id", "metric_id", "doc_path", "score",
                "grade", "rule_total", "passed", "failed", "manual", "reviewed_at"]
        if metric_id is None:
            rows = conn.execute(
                f"SELECT {', '.join(cols)} FROM monitor_review_links ORDER BY link_id DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {', '.join(cols)} FROM monitor_review_links WHERE metric_id=? ORDER BY link_id DESC",
                (metric_id,),
            ).fetchall()
        return [dict(zip(cols, r)) for r in rows]
    finally:
        conn.close()


def get_link(link_id: int, db_path: str | None = None) -> Optional[Dict]:
    conn = _connect(db_path)
    try:
        cols = ["link_id", "alert_id", "metric_id", "doc_path", "score",
                "grade", "rule_total", "passed", "failed", "manual", "reviewed_at", "report_html"]
        r = conn.execute(
            f"SELECT {', '.join(cols)} FROM monitor_review_links WHERE link_id=?", (link_id,)
        ).fetchone()
        return dict(zip(cols, r)) if r else None
    finally:
        conn.close()


# ───────────────────────── 监听者（接调度器） ─────────────────────────
class ReviewLinker:
    """挂到 MonitorScheduler 的监听者：指标超标 → 联动审查关联单据 → 落库。"""

    def __init__(
        self,
        db_path: str | None = None,
        use_llm: bool = False,
        model: str = "r1",
        llm_fn: Optional[Callable[[str], str]] = None,
        notify=None,
    ):
        self.db_path = db_path
        self.use_llm = use_llm
        self.model = model
        self.llm_fn = llm_fn
        self.notify = notify  # 可选：站内通知中心（append 联动信息）

    def _active_alert_id(self, metric_id: int) -> Optional[int]:
        conn = _connect(self.db_path)
        try:
            r = conn.execute(
                "SELECT alert_id FROM alert_log WHERE metric_id=? AND status='active' "
                "ORDER BY alert_id DESC LIMIT 1",
                (metric_id,),
            ).fetchone()
            return r[0] if r else None
        finally:
            conn.close()

    def handle(self, metric_id: int, result: CompareResult) -> Optional[int]:
        """监听者入口，签名兼容 on_evaluate / add_listener：(metric_id, CompareResult)。"""
        # 只在「超标」时联动；未达标 / 无数据不触发
        if not getattr(result, "triggered", False):
            return None
        m = get_map(metric_id, self.db_path)
        if not m or not m["enabled"]:
            return None

        doc_path = m["doc_path"]
        try:
            with open(doc_path, "rb") as f:
                fb = f.read()
        except Exception:
            return None  # 关联单据缺失则跳过，绝不让监控崩

        filename = doc_path.replace("\\", "/").rsplit("/", 1)[-1]
        from agents.review_agent.graph import run_review

        st = run_review(
            fb, filename,
            db_path=self.db_path,
            use_llm=self.use_llm,
            model=self.model,
            llm_fn=self.llm_fn,
        )
        if st.get("error") or st.get("run") is None or st.get("score") is None:
            return None

        alert_id = self._active_alert_id(metric_id)
        link_id = write_link(
            alert_id, metric_id, doc_path,
            st["score"], st["run"],
            db_path=self.db_path,
            report_html=st.get("report_html", ""),
        )
        if self.notify is not None:
            try:
                self.notify.items.append({
                    "metric_id": metric_id,
                    "alert_id": alert_id,
                    "link_id": link_id,
                    "message": f"指标 #{metric_id} 超标，已联动审查单据：评分 {st['score'].score}（{st['score'].grade}）",
                    "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "level": "info",
                })
            except Exception:
                pass
        return link_id
