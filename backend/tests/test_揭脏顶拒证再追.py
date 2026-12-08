# -*- coding: utf-8 -*-
"""test_揭脏顶拒证再追.py · 揭开拒证 → 再追应红；脏页数带走；五处对照。

覆盖题目验收点：
* 顶格红证可读、可「揭」（勾销）；揭开拒证不等于放开——环仍顶时再追
  照样红，并新开一张顶格证，脏页数随证带走；
* 导出按（脏页数、顶格证号、程号）排序，每行含 脏页数 / 顶格证号 / 程号；
* 脏页环、切轨窗、页差帘、迁程眉、迁成核五处对照一致；
* 筐外溢（脏页数 > 上限）时页差帘字节估不随筐外袜子涨，迁程眉顶格徽亮红；
* 揭净 + 降脏后再追见绿，五处对照归一致、徽灭。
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
from app.modules.脏页顶格拒追.cut_cap_slot import 读顶格位  # noqa: E402


@pytest.fixture()
def 场(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path / "data"))
    monkeypatch.setenv("预置目录", str(ROOT / "fixtures"))
    初始化库()
    return gate


def test_揭开拒证再追应红_脏页数带走(场):
    场.seed("程揭", 上限=5, 脏页数=5)

    r1 = 场.点追("程揭")
    assert r1["色"] == "红"
    c1 = r1["拒证"]["顶格证号"]
    assert 场.读拒证(证号=c1)["态"] == "正"

    # 揭开第一张拒证
    揭 = 场.揭证(证号=c1)
    assert c1 in 揭["揭证号"]
    assert 场.读拒证(证号=c1)["态"] == "揭"
    assert 场.最新有效拒证("程揭") is None  # c1 已揭，不再是有效证

    # 环仍贴顶：揭证不放行，再追应红，另开新证，脏页数如实带走
    r2 = 场.点追("程揭")
    assert r2["ok"] is False and r2["放行"] is False and r2["色"] == "红"
    assert r2["错码"] == "脏顶-顶格仍追"
    c2 = r2["拒证"]["顶格证号"]
    assert c2 != c1
    assert r2["拒证"]["程号"] == "程揭"
    assert r2["拒证"]["脏页数"] == 5
    assert r2["拒证"]["上限"] == 5
    assert r2["拒证"]["态"] == "正" and r2["拒证"]["有效"] is True

    # 导出：字段三要素齐全，排序键为 脏页数 → 顶格证号 → 程号
    ex = 场.导出("程揭")
    assert len(ex) == 2
    assert [r["顶格证号"] for r in ex] == sorted(
        [c1, c2], key=lambda x: (5, x, "程揭")
    )
    for row in ex:
        assert {"脏页数", "顶格证号", "程号"} <= set(row.keys())
        assert row["程号"] == "程揭"
        assert row["脏页数"] == 5

    csv_text = gate.导出CSV文本("程揭")
    assert csv_text.splitlines()[0] == "脏页数,顶格证号,程号,上限,证态,错码,创建时间,揭时"
    assert c1 in csv_text and c2 in csv_text

    # 脏页数可导出为计数表
    counts = 场.导出脏页计数("程揭")
    assert len(counts) == 1
    assert counts[0]["程号"] == "程揭"
    assert counts[0]["脏页数"] == 5 and counts[0]["上限"] == 5


def test_揭净本程拒证_降脏再追绿_五处对照一致(场):
    场.seed("程五", 上限=4, 脏页数=4)
    r = 场.点追("程五")
    assert r["色"] == "红"

    揭 = 场.揭证(程号="程五")  # 揭净：本程所有正证一次性勾销
    assert len(揭["揭证号"]) == 1
    assert 场.最新有效拒证("程五") is None

    场.降脏("程五", 目标=1)
    rg = 场.点追("程五")
    assert rg["色"] == "绿" and rg["态"] == gate.dirty_cap_ok

    照 = 场.五处对照("程五")
    assert 照["一致"] is True, "五处应对齐：\n" + "\n".join(照["不符"])

    # 1) 脏页环
    assert 照["脏页环"]["程号"] == "程五"
    assert 照["脏页环"]["脏页数"] == 1 and 照["脏页环"]["顶格"] is False
    # 2) 切轨窗：绿放行、灯亮绿、顶格位落 0
    assert 照["切轨窗"]["顶格"] is False
    assert 照["切轨窗"]["放追"] is True
    assert 照["切轨窗"]["追赶灯"] == "亮"
    # 3) 页差帘字节估与筐内页数一致
    assert 照["页差帘"]["差页数"] == 1
    assert 照["页差帘"]["字节估"] == 4096
    assert 照["页差帘"]["未随筐外上涨"] is True
    # 4) 迁程眉顶格徽灭（不能一直亮着误报，也不能顶格时装没看见）
    assert 照["迁程眉"]["程号"] == "程五"
    assert 照["迁程眉"]["顶格徽"] == "灭"
    # 5) 迁成核在位且返回核对结构
    核 = 照["迁成核"]
    assert isinstance(核, dict) and "通过" in 核


def test_筐外袜子_页差帘字节不涨_顶格徽亮_灯灭_证带走溢出数(场):
    场.seed("程溢", 上限=4, 脏页数=4)
    场.置脏页数("程溢", 9)  # 脏页 9 > 上限 4：袜子堆到筐沿外

    照 = 场.五处对照("程溢")
    assert 照["脏页环"]["外溢"] is True
    assert 照["脏页环"]["脏页数"] == 9
    # 页差帘只按筐内 4 页估字节，不跟着筐外 5 页涨
    assert 照["页差帘"]["筐外页数"] == 5
    assert 照["页差帘"]["差页数"] == 4
    assert 照["页差帘"]["字节估"] == 4 * 4096
    assert 照["页差帘"]["筐内字节估"] == 4 * 4096
    assert 照["页差帘"]["未随筐外上涨"] is True
    # 迁程眉顶格徽必须亮红
    assert 照["迁程眉"]["顶格徽"] == "亮红"
    # 切轨窗在顶格现场必须灭灯不放追
    assert 照["切轨窗"]["追赶灯"] == "灭" and 照["切轨窗"]["放追"] is False

    r = 场.点追("程溢")
    assert r["色"] == "红" and r["错码"] == "脏顶-顶格仍追"
    # 拒证如实带走当前脏页数（9），导出可查
    assert r["拒证"]["脏页数"] == 9
    ex = 场.导出("程溢")
    assert ex[-1]["脏页数"] == 9 and ex[-1]["顶格证号"] == r["拒证"]["顶格证号"]
    assert 读顶格位(程号="程溢").追赶灯 == "灭"


def test_揭证操作按证号隔离_不揭邻程(场):
    场.seed("程A", 上限=3, 脏页数=3)
    场.seed("程B", 上限=3, 脏页数=3)
    ca = 场.点追("程A")["拒证"]["顶格证号"]
    cb = 场.点追("程B")["拒证"]["顶格证号"]

    场.揭证(证号=ca)
    assert 场.读拒证(证号=ca)["态"] == "揭"
    assert 场.读拒证(证号=cb)["态"] == "正"  # 邻程证不受影响

    # A 再追红并出新证；B 仍可被自己的降脏放开
    assert 场.点追("程A")["色"] == "红"
    场.降脏("程B", 目标=0)
    assert 场.点追("程B")["色"] == "绿"
