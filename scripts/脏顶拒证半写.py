#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/脏顶拒证半写.py · 拒证半写 → 径自杀进程 → 清残交错灯灭 → 降脏绿 → 揭证红。

本脚本既是可独立运行的验收戏，也是题目指定的半写探针：

  第一幕（真杀）：以**子进程**重跑本脚本的 ``--child-halfkill`` 模式，
    子进程 seed 灌满现场后调用 ``半写拒证(真杀=True)``——半张残证落库、
    追赶灯停在「半盏灯」，随即 ``os._exit(7)`` 径自杀掉进程。
    父进程断言退出码 7、读到残证与半灯。
  第二幕（清残）：父进程 ``清残`` 删半证、收口，灯必须灭；顶格再追见红证。
  第三幕（交错）：另一程上把「进程内半写（抛错模拟被杀）」与「清残」
    交错 6 轮，每轮后灯仍灭、点追仍红。
  第四幕（降脏）：把脏页降到上限之下，再追见绿。
  第五幕（揭证）：重新灌满 → 追红留证 → 揭开拒证 → 环仍顶，再追仍红、
    新证带走脏页数；导出按 脏页数/顶格证号/程号 落 CSV。

退出码 0 = 全戏通过；非 0 = 失守。仅用标准库 + 本仓 backend 包。
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

CHILD_FLAG = "--child-halfkill"
_CHILD_MODE = CHILD_FLAG in sys.argv

# 父进程每次跑都开一个独立临时现场；子进程（--child-halfkill）必须复用父进程
# 经环境变量传来的同一个数据目录，否则父子读到的不是同一个库。
if _CHILD_MODE and os.environ.get("数据目录"):
    _DATA = pathlib.Path(os.environ["数据目录"])
else:
    _DATA = pathlib.Path(tempfile.mkdtemp(prefix="livemig-脏顶半写-"))
    os.environ["数据目录"] = str(_DATA)
os.environ["预置目录"] = str(ROOT / "fixtures")
os.environ.setdefault("PYTHONUTF8", "1")

from app.modules.脏页顶格拒追 import dirty_cap_gate as gate  # noqa: E402
from app.modules.脏页顶格拒追.cut_cap_slot import 读顶格位  # noqa: E402

EXIT_KILL = gate.EXIT_HALF_KILL  # 7


def 子进程模式(程号: str, 上限: int, 脏页数: int) -> int:
    """被父进程以子进程方式拉起：制造半写并真的杀掉自己。"""
    print(f"[child] pid={os.getpid()} seed {程号} 上限={上限} 脏页={脏页数}", flush=True)
    gate.seed(程号, 上限, 脏页数, 建迁程=False)
    gate.半写拒证(程号, 真杀=True)  # 内部 os._exit(7)，不会返回
    return 0  # pragma: no cover


class 报告:
    def __init__(self) -> None:
        self.失败: list[str] = []
        self.通过数 = 0

    def ok(self, msg: str) -> None:
        print(f"[PASS] {msg}", flush=True)
        self.通过数 += 1

    def bad(self, msg: str) -> None:
        print(f"[FAIL] {msg}", flush=True)
        self.失败.append(msg)

    def check(self, cond: bool, msg: str) -> None:
        self.ok(msg) if cond else self.bad(msg)

    def info(self, msg: str) -> None:
        print(f"[INFO] {msg}", flush=True)


def main_parent(rep: 报告) -> int:
    rep.info(f"数据目录（临时）：{_DATA}")

    # ---- 第一幕：真实子进程半写 + 径自杀掉 -----------------------------
    程杀 = "程半写真杀"
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["LANG"] = "C.UTF-8"
    env["PYTHONPATH"] = str(BACKEND) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, str(pathlib.Path(__file__).resolve()), CHILD_FLAG, 程杀, "8", "8"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    rep.check(
        proc.returncode == EXIT_KILL,
        f"第一幕：子进程半写后径自杀掉，退出码={proc.returncode}（期望 {EXIT_KILL}）"
        + ("" if proc.returncode == EXIT_KILL else f"\n  stdout={proc.stdout[-500:]}\n  stderr={proc.stderr[-800:]}"),
    )
    rep.check("半盏灯" in proc.stdout, "第一幕：子进程输出含「写到半盏灯」杀进程日志")

    半 = [c for c in gate.读拒证(程号=程杀) if c["态"] == "半"]
    rep.check(len(半) == 1, f"第一幕：父进程读到 1 张半写残证（实际 {len(半)}）")
    if 半:
        rep.check(半[0]["有效"] is False, "第一幕：半写残证校验无效，不得作为拒证")
        rep.check(半[0]["脏页数"] == 8 and 半[0]["上限"] == 8, "第一幕：残证带走程号/脏页数/上限")
    窗 = 读顶格位(程号=程杀)
    rep.check(窗 is not None and 窗.追赶灯 == "半", f"第一幕：半写后追赶灯停在半盏（实际 {窗.追赶灯 if 窗 else None}）")

    # ---- 第二幕：清残收口，灯灭，顶格再追红 -----------------------------
    清 = gate.清残(程杀)
    rep.check(清["清掉半证"] == 1, f"第二幕：清残删掉 1 张半证（实际 {清['清掉半证']}）")
    窗2 = 读顶格位(程号=程杀)
    rep.check(窗2.追赶灯 == "灭" and 窗2.放追 is False, "第二幕：清残后追赶灯必须灭、不放追")

    r = gate.点追(程杀)
    rep.check(r["色"] == "红" and r["放行"] is False and r["错码"] == "脏顶-顶格仍追",
              "第二幕：清残后顶格再追应红且错码为 脏顶-顶格仍追")
    rep.check(bool(r["拒证"] and r["拒证"]["有效"]), "第二幕：再追留下完整有效拒证")
    rep.check(读顶格位(程号=程杀).追赶灯 == "灭", "第二幕：红拒之后灯仍灭")

    # ---- 第三幕：半写与清残交错 6 轮，灯始终灭 --------------------------
    程交错 = "程半写交错"
    gate.seed(程交错, 上限=5, 脏页数=5)
    全灯灭 = True
    全红 = True
    for i in range(6):
        try:
            gate.半写拒证(程交错)  # 进程内模拟被杀：抛 DirtyCapHalfWriteError
        except gate.DirtyCapHalfWriteError:
            pass
        else:
            rep.bad(f"第三幕 第{i+1}轮：半写应抛 DirtyCapHalfWriteError")
        if 读顶格位(程号=程交错).追赶灯 != "半":
            全灯灭 = False
        gate.清残(程交错)
        if 读顶格位(程号=程交错).追赶灯 != "灭":
            全灯灭 = False
        rr = gate.点追(程交错)
        if not (rr["色"] == "红" and 读顶格位(程号=程交错).追赶灯 == "灭"):
            全红 = False
    rep.check(全灯灭, "第三幕：半写→清残→点追 交错 6 轮，灯在清残/收口后始终灭")
    rep.check(全红, "第三幕：交错中每次顶格点追都被红拒，无一次放追")
    rep.check(gate.清残(程交错)["清掉半证"] == 0, "第三幕：末次清残无半证残留")

    # ---- 第四幕：降脏后再追见绿 ----------------------------------------
    gate.降脏(程杀, 目标=2)
    rg = gate.点追(程杀)
    rep.check(rg["色"] == "绿" and rg["态"] == gate.dirty_cap_ok and rg["放行"] is True,
              f"第四幕：降脏到 2/8 后再追见绿（实际 {rg.get('色')}/{rg.get('态')}）")
    rep.check(读顶格位(程号=程杀).放追 is True, "第四幕：未满时切轨窗放行")

    # ---- 第五幕：重新灌满 → 揭证 → 再追红；导出 -------------------------
    程揭 = "程半写揭证"
    gate.seed(程揭, 上限=4, 脏页数=4)
    r1 = gate.点追(程揭)
    c1 = r1["拒证"]["顶格证号"]
    rep.check(r1["色"] == "红", "第五幕：灌满点追应红")
    gate.揭证(证号=c1)
    rep.check(gate.读拒证(证号=c1)["态"] == "揭", "第五幕：拒证已揭开（态=揭）")
    r2 = gate.点追(程揭)
    c2 = r2["拒证"]["顶格证号"]
    rep.check(r2["色"] == "红" and c2 != c1 and r2["拒证"]["脏页数"] == 4,
              "第五幕：揭证后环仍顶，再追应红并新开证、脏页数带走")

    导出路径 = gate.导出CSV(_DATA / "脏顶拒证导出.csv")
    文本 = 导出路径.read_text(encoding="utf-8-sig")
    表头 = 文本.splitlines()[0]
    rep.check(表头 == "脏页数,顶格证号,程号,上限,证态,错码,创建时间,揭时",
              f"第五幕：CSV 导出按 脏页数/顶格证号/程号 等列（表头：{表头}）")
    ex = gate.导出()
    键序 = [(r["脏页数"], r["顶格证号"], r["程号"]) for r in ex]
    rep.check(键序 == sorted(键序), "第五幕：导出台账按（脏页数, 顶格证号, 程号）升序")
    rep.info(f"导出 CSV：{导出路径}（{len(ex)} 行台账）")

    照 = gate.五处对照(程揭)
    rep.check(照["迁程眉"]["顶格徽"] == "亮红" and 照["页差帘"]["字节估"] == 4 * 4096,
              "第五幕：五处对照——顶格徽亮红、页差帘字节估钳在筐内")

    汇总 = {
        "脚本": "scripts/脏顶拒证半写.py",
        "真杀子进程退出码": proc.returncode,
        "清残交错轮数": 6,
        "通过项": rep.通过数,
        "失败项": len(rep.失败),
        "失败明细": rep.失败,
        "收成": "全部守住" if not rep.失败 else "存在失守",
        "数据目录": str(_DATA),
        "导出CSV": str(导出路径),
    }
    print("\n===== 脏顶拒证半写 · 汇总 =====")
    print(json.dumps(汇总, ensure_ascii=False, indent=2))
    return 1 if rep.失败 else 0


def main() -> int:
    # 子进程模式：argv = 脚本 --child-halfkill 程号 上限 脏页数
    if len(sys.argv) >= 2 and sys.argv[1] == CHILD_FLAG:
        程号 = sys.argv[2] if len(sys.argv) > 2 else "程半写真杀"
        上限 = int(sys.argv[3]) if len(sys.argv) > 3 else 8
        脏 = int(sys.argv[4]) if len(sys.argv) > 4 else 8
        return 子进程模式(程号, 上限, 脏)
    rep = 报告()
    try:
        return main_parent(rep)
    except Exception:
        traceback.print_exc()
        rep.bad("脚本抛异常（见上 traceback）")
        return 2


if __name__ == "__main__":
    sys.exit(main())
