# -*- coding: utf-8 -*-
"""test_脏顶拒证半写.py · 拒证写到半盏灯 → 进程径自杀掉 → 灯必灭、半写不得放追。

覆盖题目验收点：
* 半写留下 ``态='半'`` 残证，残证 ``有效=False``，永远不能作为放行依据；
* 半写后追赶灯停在「半」，闸点追对拍拦下并失败闭、灯归灭；
* 清残删掉半证并收口；半写与清残交错多轮，灯始终灭、顶格再追仍红；
* 用真实子进程跑 ``--half-kill``，验证「径自杀掉进程」（退出码 7），
  父进程能读到提交后的半写残片并完成清残。
"""
from __future__ import annotations

import os
import pathlib
import subprocess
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


def test_半写残证无效且不得放追_点追失败闭(场):
    场.seed("程半", 上限=6, 脏页数=6)

    with pytest.raises(gate.DirtyCapHalfWriteError) as ei:
        gate.半写拒证("程半")  # 进程内模拟：落半证后抛错（等价于进程被杀）
    assert ei.value.错码 == gate.错码_半写残证
    assert ei.value.payload["拒证"]["态"] == "半"

    全部 = 场.读拒证(程号="程半")
    半证 = [c for c in 全部 if c["态"] == "半"]
    assert len(半证) == 1
    assert 半证[0]["有效"] is False
    assert 半证[0]["顶格证号"].startswith("顶格证-")
    assert 半证[0].get("校验") is None
    assert 半证[0].get("残片") and '"写到": "半盏灯"' in 半证[0]["残片"]

    # 半写瞬间灯停在半盏
    assert 读顶格位(程号="程半").追赶灯 == "半"

    # 半写不得再放追：点追被对拍判为 torn，失败闭，灯强制灭
    r = 场.点追("程半")
    assert r["ok"] is False and r["放行"] is False and r["色"] == "红"
    assert r["错码"] == "脏顶-顶格仍追"
    assert 读顶格位(程号="程半").追赶灯 == "灭"

    # 旧半证仍是残证；点追另开了一张完整正证
    assert 场.读拒证(证号=半证[0]["顶格证号"])["有效"] is False
    正证 = [c for c in 场.读拒证(程号="程半") if c["态"] == "正"]
    assert len(正证) == 1 and 正证[0]["有效"] is True

    # 清残：半证删除、灯保持灭
    清 = 场.清残("程半")
    assert 清["清掉半证"] == 1
    assert [c for c in 场.读拒证(程号="程半") if c["态"] == "半"] == []
    assert 读顶格位(程号="程半").追赶灯 == "灭"

    # 清残后顶格再追：仍红，且新证完整
    r2 = 场.点追("程半")
    assert r2["色"] == "红" and r2["拒证"]["有效"] is True
    assert 读顶格位(程号="程半").追赶灯 == "灭"


def test_半写与清残交错_灯仍灭(场):
    场.seed("程交错", 上限=5, 脏页数=5)
    for i in range(6):
        with pytest.raises(gate.DirtyCapHalfWriteError):
            gate.半写拒证("程交错")
        assert 读顶格位(程号="程交错").追赶灯 == "半"

        清 = gate.清残("程交错")
        assert 清["清掉半证"] >= 1
        assert 读顶格位(程号="程交错").追赶灯 == "灭"

        r = gate.点追("程交错")
        assert r["色"] == "红" and r["放行"] is False
        assert 读顶格位(程号="程交错").追赶灯 == "灭"

    # 最后一轮清残无残可清，也不报错、灯仍灭
    assert gate.清残("程交错")["清掉半证"] == 0
    assert 读顶格位(程号="程交错").追赶灯 == "灭"
    # 全程半写残片都被清掉，没有任何一次半写被当成放行依据
    残 = [c for c in gate.读拒证(程号="程交错") if c["态"] == "半"]
    assert 残 == []


def test_半写真杀进程_子进程退出7_父进程收残并清残(场, tmp_path):
    # 场 fixture 已把 数据目录 指到本测试的 tmp_path/data（monkeypatch 进 os.environ）
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["LANG"] = "C.UTF-8"
    env["PYTHONPATH"] = str(BACKEND) + os.pathsep + env.get("PYTHONPATH", "")

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.modules.脏页顶格拒追.dirty_cap_gate",
            "--half-kill",
            "CHALF01",
            "7",
            "7",
        ],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert proc.returncode == gate.EXIT_HALF_KILL, (
        f"子进程应径自杀掉(退出码 {gate.EXIT_HALF_KILL})，"
        f"实际 {proc.returncode}\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    )
    assert "半盏灯" in proc.stdout

    # 子进程在 os._exit 前已提交半写：父进程读得到残片与半灯
    半 = [c for c in gate.读拒证(程号="CHALF01") if c["态"] == "半"]
    assert len(半) == 1
    assert 半[0]["脏页数"] == 7 and 半[0]["上限"] == 7
    assert 半[0]["有效"] is False
    assert 读顶格位(程号="CHALF01").追赶灯 == "半"

    # 父进程清残收口，灯灭；顶格再追红
    清 = gate.清残("CHALF01")
    assert 清["清掉半证"] == 1
    assert 读顶格位(程号="CHALF01").追赶灯 == "灭"
    r = gate.点追("CHALF01")
    assert r["色"] == "红" and r["错码"] == "脏顶-顶格仍追"
    assert 读顶格位(程号="CHALF01").追赶灯 == "灭"


def test_半写后降脏再追见绿(场):
    场.seed("程半绿", 上限=8, 脏页数=8)
    with pytest.raises(gate.DirtyCapHalfWriteError):
        gate.半写拒证("程半绿")
    gate.清残("程半绿")
    assert 读顶格位(程号="程半绿").追赶灯 == "灭"

    gate.降脏("程半绿", 目标=2)
    r = gate.点追("程半绿")
    assert r["色"] == "绿" and r["态"] == gate.dirty_cap_ok
