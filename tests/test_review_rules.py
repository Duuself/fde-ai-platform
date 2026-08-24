"""R5 REVIEW-1 · 规则模板 CRUD 测试。

约定：每个测试用临时 sqlite 库，schema 只含 audit_rules，绝不碰业务库。
"""
import os
import sqlite3
import tempfile

import pytest

import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.review_agent import rule_store as rs


@pytest.fixture
def tmpdb(tmp_path):
    db = os.path.join(str(tmp_path), "review_test.db")
    conn = sqlite3.connect(db)
    conn.execute(
        """CREATE TABLE audit_rules (
            rule_id    INTEGER PRIMARY KEY,
            name       TEXT,
            category   TEXT,
            check_type TEXT,
            expression TEXT,
            severity   TEXT
        )"""
    )
    conn.commit()
    conn.close()
    return db


def test_add_and_list(tmpdb):
    rid = rs.add_rule("测试规则", "合规", "presence", "clause:履约期限", "high", db_path=tmpdb)
    assert isinstance(rid, int) and rid >= 1
    rules = rs.list_rules(db_path=tmpdb)
    assert len(rules) == 1
    assert rules[0]["name"] == "测试规则"
    assert rules[0]["rule_id"] == rid


def test_get_rule(tmpdb):
    rid = rs.add_rule("测试规则", "格式", "regex", "title_font=二号小标宋", "medium", db_path=tmpdb)
    r = rs.get_rule(rid, db_path=tmpdb)
    assert r is not None and r["rule_id"] == rid
    assert rs.get_rule(999, db_path=tmpdb) is None


def test_update_rule(tmpdb):
    rid = rs.add_rule("旧名", "合规", "presence", "x", "medium", db_path=tmpdb)
    assert rs.update_rule(rid, db_path=tmpdb, name="新名", severity="high") is True
    r = rs.get_rule(rid, db_path=tmpdb)
    assert r["name"] == "新名" and r["severity"] == "high"


def test_update_rejects_bad_field(tmpdb):
    rid = rs.add_rule("旧名", "合规", "presence", "x", "medium", db_path=tmpdb)
    with pytest.raises(ValueError):
        rs.update_rule(rid, db_path=tmpdb, foo="bar")


def test_update_rejects_bad_enum(tmpdb):
    rid = rs.add_rule("旧名", "合规", "presence", "x", "medium", db_path=tmpdb)
    with pytest.raises(ValueError):
        rs.update_rule(rid, db_path=tmpdb, category="非法分类")
    with pytest.raises(ValueError):
        rs.update_rule(rid, db_path=tmpdb, check_type="非法类型")
    with pytest.raises(ValueError):
        rs.update_rule(rid, db_path=tmpdb, severity="致命")


def test_add_rejects_bad_enum(tmpdb):
    with pytest.raises(ValueError):
        rs.add_rule("x", "非法分类", "presence", "x", "high", db_path=tmpdb)
    with pytest.raises(ValueError):
        rs.add_rule("x", "合规", "非法类型", "x", "high", db_path=tmpdb)
    with pytest.raises(ValueError):
        rs.add_rule("x", "合规", "presence", "x", "致命", db_path=tmpdb)


def test_set_severity(tmpdb):
    rid = rs.add_rule("x", "合规", "presence", "x", "medium", db_path=tmpdb)
    assert rs.set_severity(rid, "low", db_path=tmpdb) is True
    assert rs.get_rule(rid, db_path=tmpdb)["severity"] == "low"


def test_delete_rule(tmpdb):
    rid = rs.add_rule("x", "合规", "presence", "x", "medium", db_path=tmpdb)
    assert rs.delete_rule(rid, db_path=tmpdb) is True
    assert rs.get_rule(rid, db_path=tmpdb) is None
    assert rs.delete_rule(999, db_path=tmpdb) is False
