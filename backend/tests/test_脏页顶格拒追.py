# -*- coding: utf-8 -*-
"""test_脏页顶格拒追.py · 灌满脏页 → 点追应红 → 读拒证 → 两路对拍。

覆盖题目验收点：
* seed 写上限和当前脏页数；
* 脏页顶格后点追被拒，裁决红 / dirty_cap_torn / 错码前缀「脏顶」；
* 顶格拒证留下程号、脏页数、顶格证号，且可回读、校验有效；
* 无拒证时切轨窗追赶灯禁亮；筐沿已满时追赶灯必须灭；
* 环已顶、窗仍放追（计数与追态对不上）即 ``脏顶-顶格仍追``，失败闭。
"""
from __future__ import annotations

import os
import pathlib
import sys

import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
ROOT = BACKEND.parent
os.environ.setdefault("预置目录", str(ROOT / "fixtures"))

from app.seed import 初始化库  # noqa: E402
from app.modules.脏页顶格拒追 import dirty_cap_gate as gate  # noqa: E402
from app.modules.脏页顶格拒追.ring_count_row import 读计数  # noqa: E402
from app.modules.脏页顶格拒追.cut_cap_slot import 读顶格位  # noqa: E402


@pytest.fixture()
def 场(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path / "data"))
    monkeypatch.setenv("预置目录", str(ROOT / "fixtures"))
    初始化库()
    return gate


def test_seed写上限和当前脏页数_无拒证灯灭(场):
    s = 场.seed("程001", 上限=8, 脏页数=8)
    assert s["ok"] is True
    assert s["上限"] == 8 and s["脏页数"] == 8 and s["顶格"] is True

    环 = 读计数(程号="程001")
    assert 环 is not None
    assert 环.脏页数 == 8 and 环.上限 == 8
    assert 环.顶格 is True and 环.外溢 is False

    窗 = 读顶格位(程号="程001")
    assert 窗 is not None
    assert 窗.顶格 is True
    assert 窗.放追 is False
    assert 窗.追赶灯 == "灭"  # 无拒证时切轨窗追赶灯禁亮

    assert 场.读拒证(程号="程001") == []


def test_未满seed点追见绿(场):
    场.seed("程绿", 上限=16, 脏页数=2)
    r = 场.点追("程绿")
    assert r["ok"] is True
    assert r["放行"] is True and r["色"] == "绿"
    assert r["态"] == gate.dirty_cap_ok
    assert r["错码"] is None
    窗 = 读顶格位(程号="程绿")
    assert 窗.放追 is True and 窗.追赶灯 == "亮" and 窗.灯色 == "绿"


def test_灌满点追应红_拒证留程号脏页数证号(场):
    场.seed("程甲", 上限=6, 脏页数=0)
    灌 = 场.灌脏("程甲")
    assert 灌["脏页数"] == 6 and 灌["顶格"] is True

    r = 场.点追("程甲")
    assert r["ok"] is False
    assert r["放行"] is False and r["准追"] is False
    assert r["色"] == "红"
    assert r["态"] == gate.dirty_cap_torn
    assert r["错码"] == "脏顶-顶格仍追"
    assert r["错码"].startswith("脏顶")

    证 = r["拒证"]
    assert 证 is not None
    assert 证["程号"] == "程甲"
    assert 证["脏页数"] == 6
    assert 证["上限"] == 6
    assert isinstance(证["顶格证号"], str) and 证["顶格证号"].startswith("顶格证-")
    assert 证["态"] == "正" and 证["有效"] is True

    # 拒证落库可按证号回读，三要素一致
    回 = 场.读拒证(证号=证["顶格证号"])
    assert 回 is not None
    assert 回["顶格证号"] == 证["顶格证号"]
    assert (回["程号"], 回["脏页数"]) == ("程甲", 6)
    assert 回["有效"] is True

    # 筐沿已满时追赶灯必须灭，窗不得放追
    窗 = 读顶格位(程号="程甲")
    assert 窗.追赶灯 == "灭" and 窗.放追 is False

    # 两路读数对得上，闸态自洽
    拍 = 场.对拍("程甲")
    assert 拍["一致"] is True and 拍["环顶"] is True and 拍["窗顶"] is True


def test_环已顶窗仍放追_对不上即错并失败闭(场):
    场.seed("程裂", 上限=5, 脏页数=5)
    # 直接制造「计数贴顶、切轨窗却仍放追、灯亮」的对不上现场
    con = gate._open()
    try:
        con.execute("UPDATE 切顶格位 SET 放追=1, 追赶灯='亮', 灯色='绿' WHERE 程号='程裂'")
        con.execute("UPDATE 脏顶闸档 SET 放追=1, 追赶灯='亮', 灯色='绿' WHERE 程号='程裂'")
        con.execute(
            "UPDATE 切轨窗 SET 态='亮' WHERE 窗号=(SELECT 窗号 FROM 脏顶闸档 WHERE 程号='程裂')"
        )
        con.commit()
    finally:
        con.close()

    拍 = 场.对拍("程裂")
    assert 拍["一致"] is False
    assert any("窗仍放追" in x for x in 拍["不符"])

    r = 场.点追("程裂")
    assert r["ok"] is False
    assert r["放行"] is False and r["色"] == "红"
    assert r["错码"] == gate.错码_顶格仍追
    assert r["对拍"]["一致"] is False

    # 失败闭：灯灭、放追关、顶格位落 1
    窗 = 读顶格位(程号="程裂")
    assert 窗.追赶灯 == "灭" and 窗.放追 is False and 窗.顶格 is True
    档 = gate.导出脏页计数("程裂")[0]
    assert 档["放追"] == 0 and 档["追赶灯"] == "灭"

    # 对不上必须留错账
    账 = [a for a in 场.总览()["错账"] if a["程号"] == "程裂"]
    assert 账 and all(a["错码"] == "脏顶-顶格仍追" for a in 账)


def test_顶格无有效拒证而窗亮_点追整笔错并补证闭(场):
    场.seed("程无证", 上限=4, 脏页数=4)
    con = gate._open()
    try:
        con.execute("UPDATE 切顶格位 SET 放追=1, 追赶灯='亮' WHERE 程号='程无证'")
        con.commit()
    finally:
        con.close()

    assert 场.最新有效拒证("程无证") is None
    r = 场.点追("程无证")
    assert r["ok"] is False and r["错码"] == "脏顶-顶格仍追"
    # 这笔错被收成失败闭，并且补出完整拒证，绝不裸放
    assert r["拒证"] is not None and r["拒证"]["有效"] is True
    assert 读顶格位(程号="程无证").追赶灯 == "灭"


def test_连续顶格追_每次拒追都留新证且灯恒灭(场):
    场.seed("程连", 上限=3, 脏页数=3)
    证号们 = []
    for _ in range(3):
        r = 场.点追("程连")
        assert r["色"] == "红" and r["错码"] == "脏顶-顶格仍追"
        证号们.append(r["拒证"]["顶格证号"])
        assert 读顶格位(程号="程连").追赶灯 == "灭"
    assert len(set(证号们)) == 3
    台账 = 场.读拒证(程号="程连")
    assert len(台账) == 3 and all(c["态"] == "正" for c in 台账)
