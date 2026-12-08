# -*- coding: utf-8 -*-
"""test_降脏后可再追.py · 降脏 → 再追应绿；邻程降脏放不开本程拒证。

覆盖题目验收点：
* 顶格红证之后，把本环脏页数降到上限之下，再点追见绿（dirty_cap_ok）；
* 恰好等于上限仍算顶格（边界）；
* 邻程降自己的脏页 / 追绿，不能释放本环未揭净的拒证（程号隔离）。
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


def test_降脏后再追应绿(场):
    场.seed("程降", 上限=10, 脏页数=10)

    r1 = 场.点追("程降")
    assert r1["色"] == "红" and r1["态"] == gate.dirty_cap_torn
    assert r1["拒证"] and r1["拒证"]["脏页数"] == 10

    降 = 场.降脏("程降", 减数=3)  # 10 -> 7
    assert 降["脏页数"] == 7 and 降["顶格"] is False and 降["降了"] == 3

    环 = 读计数(程号="程降")
    assert 环.脏页数 == 7 and 环.顶格 is False

    r2 = 场.点追("程降")
    assert r2["ok"] is True
    assert r2["放行"] is True and r2["色"] == "绿"
    assert r2["态"] == gate.dirty_cap_ok and r2["错码"] is None
    assert r2["脏页数"] == 7

    窗 = 读顶格位(程号="程降")
    assert 窗.放追 is True and 窗.追赶灯 == "亮" and 窗.灯色 == "绿"
    assert 窗.顶格 is False


def test_降脏到等于上限仍红_降到上限之下才绿(场):
    场.seed("程边", 上限=8, 脏页数=8)
    assert 场.点追("程边")["色"] == "红"

    场.降脏("程边", 目标=8)  # 名义降脏但仍贴顶
    r_edge = 场.点追("程边")
    assert r_edge["色"] == "红" and r_edge["态"] == gate.dirty_cap_torn
    assert 读顶格位(程号="程边").追赶灯 == "灭"

    场.降脏("程边", 脏页数=7)  # 关键字别名：直接置到上限之下
    r_ok = 场.点追("程边")
    assert r_ok["色"] == "绿" and r_ok["放行"] is True


def test_降脏到零也可追(场):
    场.seed("程零", 上限=4, 脏页数=4)
    场.点追("程零")
    场.降脏("程零", 目标=0)
    r = 场.点追("程零")
    assert r["色"] == "绿" and r["脏页数"] == 0


def test_邻程降自己的脏页_放不开本环未揭净的拒证(场):
    场.seed("程A", 上限=6, 脏页数=6)
    场.seed("程B", 上限=6, 脏页数=6)

    a = 场.点追("程A")
    b = 场.点追("程B")
    ca, cb = a["拒证"]["顶格证号"], b["拒证"]["顶格证号"]

    # 邻程 B 把自己的脏页降净并追绿
    场.降脏("程B", 目标=0)
    rb = 场.点追("程B")
    assert rb["色"] == "绿" and rb["程号"] == "程B"

    # A 的拒证仍是「正」（未揭净），不被 B 的降脏触碰
    证a = 场.读拒证(证号=ca)
    assert 证a["程号"] == "程A"
    assert 证a["态"] == "正" and 证a["有效"] is True
    assert 场.最新有效拒证("程A")["顶格证号"] == ca

    # A 环仍顶，再追依旧红、依旧带 A 自己的脏页数
    ra = 场.点追("程A")
    assert ra["色"] == "红"
    assert ra["错码"] == "脏顶-顶格仍追"
    assert ra["拒证"]["程号"] == "程A" and ra["拒证"]["脏页数"] == 6

    # B 的旧证也没有被 A 的动作串改
    证b = 场.读拒证(证号=cb)
    assert 证b["程号"] == "程B" and 证b["脏页数"] == 6


def test_降脏只改本程计数_导出按程隔离(场):
    场.seed("程甲", 上限=5, 脏页数=5)
    场.seed("程乙", 上限=5, 脏页数=5)
    场.点追("程甲")
    场.降脏("程甲", 目标=1)

    计数 = {r["程号"]: r["脏页数"] for r in 场.导出脏页计数()}
    assert 计数["程甲"] == 1
    assert 计数["程乙"] == 5  # 邻程计数原封不动
