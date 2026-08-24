"""R4 MON-3 · 定时调度 —— 按 freq 周期性触发「计算+比对」（MON-2 + MON-4）。

设计要点（对应 Step 3「轻量后台线程，不引 APScheduler」）：
- 单线程事件循环，每个启用指标按自己的 freq 间隔独立排程（realtime/hourly/daily），
  互不阻塞；线程用 daemon=True，Streamlit 进程退出即随退，不拖尾巴。
- 对外可启停（start/stop）、可查状态（is_running）、可手动刷新（run_all_now）。
- 一次指标求值的编排（计算→告警→落历史→联动审查）已显式画成 LangGraph，见
  pipeline_graph.py：线程循环只负责「什么时候跑」，图负责「跑的时候做什么」，职责分离。
- MON-5 告警走 on_evaluate 回调；MON-8 历史记录是内置节点（强制性副作用，确保趋势
  不断点）；R5 监控↔审查联动是有条件节点（仅超标且配置了关联单据时跑）。三者异常都被吞。
- add_listener / set_review_linker 可再挂扩展监听者 / 联动器，互不干扰。
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Callable, Dict, Optional

from .metric_store import list_metrics
from .compare import evaluate_metric, CompareResult
from .history_store import HistoryRecorder
from .pipeline_graph import build_pipeline_graph

# 各频率的默认轮询间隔（秒）
DEFAULT_INTERVALS = {
    "realtime": 30,
    "hourly": 3600,
    "daily": 86400,
}


class MonitorScheduler:
    def __init__(
        self,
        db_path: Optional[str] = None,
        source=None,
        tick: float = 5.0,
        freq_intervals: Optional[Dict[str, int]] = None,
    ):
        self.db_path = db_path
        self.source = source
        self.tick = tick
        self.intervals = freq_intervals or DEFAULT_INTERVALS

        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.latest: Dict[int, CompareResult] = {}
        self.last_run: Dict[int, str] = {}          # metric_id -> 人类可读时间
        self._next_run: Dict[int, float] = {}        # metric_id -> 下次应跑的 epoch
        self.lock = threading.Lock()
        self.on_evaluate: Optional[Callable[[int, CompareResult], None]] = None

        # 内置监听者：每次求值强制落历史（MON-8）
        self._history = HistoryRecorder(db_path=self.db_path)
        # 监控↔审查联动（R5 收尾新增）：默认不挂，由前端 set_review_linker 注入
        self._linker: Optional[ReviewLinker] = None
        # 用户扩展监听者（外部通知 / 血缘等），与告警/历史/联动互不干扰
        self._listeners: list = []
        # 「一次求值」编排显式画成 LangGraph（R5 收尾迁移：计算→告警→历史→联动）
        self._graph = build_pipeline_graph()

    # ── 内部 ──
    def _interval(self, freq: str) -> int:
        return self.intervals.get(freq, self.intervals["daily"])

    def _run_once(self, metric: dict) -> CompareResult:
        """跑一次指标求值：委托给 LangGraph 流水线（计算→告警→历史→联动→扩展）。"""
        out = self._graph.invoke(
            {
                "metric_id": metric["metric_id"],
                "db_path": self.db_path,
                "source": self.source,
                "on_evaluate": self.on_evaluate,
                "history_recorder": self._history,
                "review_linker": self._linker,
                "extra_listeners": self._listeners,
            }
        )
        res = out.get("result")
        if res is not None:
            with self.lock:
                self.latest[metric["metric_id"]] = res
                self.last_run[metric["metric_id"]] = datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
        return res

    def _loop(self) -> None:
        # 启动即对所有启用指标立即跑一轮（next_run=0）
        for m in list_metrics(self.db_path):
            if m["enabled"]:
                self._next_run[m["metric_id"]] = 0.0
        while not self._stop.is_set():
            now = time.time()
            for m in list_metrics(self.db_path):
                if not m["enabled"]:
                    continue
                if now >= self._next_run.get(m["metric_id"], 0.0):
                    try:
                        self._run_once(m)
                    except Exception:
                        pass
                    self._next_run[m["metric_id"]] = now + self._interval(m["freq"])
            self._stop.wait(self.tick)

    # ── 对外 ──
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self._thread = None

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def run_all_now(self) -> list:
        """立即对所有「启用」指标跑一次（前端手动刷新 / 测试用，不依赖线程）。"""
        results = []
        for m in list_metrics(self.db_path):
            if m["enabled"]:
                results.append(self._run_once(m))
        return results

    def set_review_linker(self, linker: "ReviewLinker") -> None:
        """挂接「监控↔审查联动器」（R5 收尾新增）。超标时自动审查关联单据。"""
        self._linker = linker

    def add_listener(self, cb: Callable[[int, CompareResult], None]) -> None:
        """注册额外监听者（每次求值后调用，异常被吞）。

        内置历史记录（MON-8）已在 __init__ 自动挂上；此方法用于扩展，
        如日后接外部通知 / 指标血缘等，均不影响 MON-5 的 on_evaluate。
        """
        self._listeners.append(cb)

    def snapshot(self) -> Dict[int, CompareResult]:
        """当前各指标最新结果的安全副本（供 MON-6 仪表盘读取）。"""
        with self.lock:
            return dict(self.latest)
