"""DATA · 监控↔审查联动 · 增量迁移
================================

**只做增量，绝不重建 business.db。**

- 仅对 monitor_review_map / monitor_review_links 两张新表执行
  CREATE TABLE IF NOT EXISTS（幂等，重复跑安全）。
- 当 monitor_review_map 为空且样例单据存在时，种入一条演示关联：
  指标 #3（退款率，日常易超标）超标时联动审查 data/sample_review_doc.txt。
  这条种子可被 delete_map(3) 随时移除，不影响其他数据。
- 保留 business.db 里已有的 metrics / alert_log / metric_history / audit_rules 等，
  不触碰、不重置。

运行：
    cd E:\\DCcopy\\fde-ai-platform
    C:/Users/27605/.workbuddy/binaries/python/envs/default/Scripts/python.exe data/migrate_linkage.py
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "data" / "business.db"
SAMPLE_DOC = PROJECT_ROOT / "data" / "sample_review_doc.txt"

# 让脚本无论从哪个目录调用都能 import agents.*
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"未找到 business.db：{DB_PATH}\n请先运行 data/init_db.py 生成模拟库。")

    # 复用 linkage 的建表逻辑（幂等）
    from agents.monitor_agent.linkage import _connect, list_maps, set_map

    conn = _connect(str(DB_PATH))
    conn.close()  # _connect 已执行 _ensure 建表

    # 演示关联：退款率(指标#3) 超标 → 审查样例单据
    if not list_maps(str(DB_PATH)):
        if SAMPLE_DOC.exists():
            set_map(3, str(SAMPLE_DOC), enabled=1, db_path=str(DB_PATH))
            print(f"✅ 已种入演示联动：指标 #3 超标时审查 {SAMPLE_DOC.name}")
        else:
            print(f"⚠️ 样例单据缺失（{SAMPLE_DOC}），跳过演示种子。")
    else:
        print("ℹ️ monitor_review_map 已有配置，跳过种子（不覆盖你的设置）。")

    print(f"✅ 联动表已就绪（business.db 未重建，原有数据完好）：{DB_PATH}")


if __name__ == "__main__":
    main()
