"""R4 MON-2 · 计算引擎 —— 按 metrics.sql_logic 跑取数得实际值。

设计要点（对应 Step 3「R1 计算层被 R4 复用」）：
- 复用 R1 的只读 datasource（default_source），sql_logic 必须是单值 SELECT。
- 形态约束（不合法就抛 ComputeError，绝不默默给个错误数值）：
  * 必须恰好 1 行 1 列；多行/多列 → 非法
  * 值为 NULL / 0 行（如「当天无订单」）→ 抛 ComputeError，调用方据此判「本次无取值」
  * 结果非数值 → 非法
  * SQL 语法/权限错误（datasource 只读拦截）→ 包成 ComputeError
- compute_metric() 把一切异常与「无数据」收口成 ComputeResult（不向外抛），
  方便 MON-3 调度循环、MON-5 告警、前端统一渲染。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from core.datasource import default_source
from .metric_store import get_metric


class ComputeError(Exception):
    """取数计算失败（SQL 错误 / 结果形态不合法 / 无数据）。"""


@dataclass
class ComputeResult:
    metric_id: int
    name: str
    value: Optional[float]   # 成功取到标量时有效；None = 本次无取值 / 失败
    ok: bool                 # 是否成功取到标量
    error: Optional[str] = None


def compute_sql_value(sql_logic: str, source=None) -> float:
    """纯函数：执行一条 SELECT，返回单值标量（float）。

    形参：
        sql_logic: 单值 SELECT（如 SELECT SUM(x) FROM t）
        source:    数据源实例；默认用全局只读 default_source。
                    单测时可传入指向临时库的 DataSource 做隔离。
    """
    src = source or default_source
    try:
        rows = src.query(sql_logic)
    except Exception as e:  # 含 datasource 的 PermissionError（只读拦截非 SELECT）
        raise ComputeError(f"SQL 执行失败：{e}") from e

    if not rows:
        raise ComputeError("查询返回 0 行（sql_logic 未产出结果）")
    if len(rows) > 1:
        raise ComputeError(f"查询返回多行（{len(rows)} 行），sql_logic 必须只产出单值")
    row = rows[0]
    if len(row) != 1:
        raise ComputeError(f"查询返回多列（{len(row)} 列），sql_logic 必须只产出单值")

    val = next(iter(row.values()))
    if val is None:
        raise ComputeError("查询返回 NULL（无数据可取，如当天无订单）")
    try:
        return float(val)
    except (TypeError, ValueError) as e:
        raise ComputeError(f"结果无法转为数值：{val!r}") from e


def compute_metric(
    metric_id: int,
    db_path: Optional[str] = None,
    source=None,
) -> ComputeResult:
    """按 metric_id 取配置并执行其 sql_logic，返回结构化结果（不抛异常）。

    把配置缺失 / SQL 失败 / 无数据 统一收口成 ComputeResult，
    MON-3 调度循环可无脑消费，MON-5 据 ok 决定是否告警。
    """
    m = get_metric(metric_id, db_path=db_path)
    if m is None:
        return ComputeResult(metric_id, "", None, False, error=f"指标 {metric_id} 不存在")

    try:
        value = compute_sql_value(m["sql_logic"], source=source)
        return ComputeResult(metric_id, m["name"], value, True)
    except ComputeError as e:
        return ComputeResult(metric_id, m["name"], None, False, error=str(e))
