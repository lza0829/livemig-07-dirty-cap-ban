#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/双路顶格同追.py · 顶格双路以真双线程同时追，对撞收成失败闭。

现场：
  1. seed 一个灌满脏页的程（脏页数 == 上限）；
  2. 起两个**真线程**，Barrier 对齐后同时点追——一路跟「脏页环计数行」
     （随路=环计数），一路跟「切轨窗顶格位」（随路=切轨窗）；
  3. 闸内临界区 + SQLite IMMEDIATE 把对撞串行化：顶格下两次追都必须红、
     都带 ``脏顶-顶格仍追`` 与拒证，最终灯灭、放追关、计数不动——
     对撞收成「失败闭」；
  4. 再制造「环已顶、窗仍放追灯亮」的两路撕裂现场，双线程同追，
     闸对拍判 torn 并失败闭收口。

退出码 0 = 全部断言通过；非 0 = 有失守。只用标准库 + 本仓 backend 包，
系统 python3 也可直接运行：``python3 scripts/双路顶格同追.py``。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# 独立临时数据目录，脚本不碰仓库里的任何库
_DATA = pathlib.Path(tempfile.mkdtemp(prefix="livemig-双路顶格-"))
os.environ["数据目录"] = str(_DATA)
os.environ["预置目录"] = str(ROOT / "fixtures")
os.environ.setdefault("PYTHONUTF8", "1")

from app.modules.脏页顶格拒追 import dirty_cap_gate as gate  # noqa: E402
from app.modules.脏页顶格拒追.cut_cap_slot import 读顶格位  # noqa: E402
from app.modules.脏页顶格拒追.ring_count_row import 读计数  # noqa: E402


class 报告:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.失败: list[str] = []
        self.通过数 = 0

    def ok(self, msg: str) -> None:
        line = f"[PASS] {msg}"
        print(line, flush=True)
        self.lines.append(line)
        self.通过数 += 1

    def bad(self, msg: str) -> None:
        line = f"[FAIL] {msg}"
        print(line, flush=True)
        self.lines.append(line)
        self.失败.append(msg)

    def info(self, msg: str) -> None:
        print(f"[INFO] {msg}", flush=True)
        self.lines.append(f"[INFO] {msg}")


def 双线程同追(程号: str, 路A: str, 路B: str, rep: 报告, tag: str) -> list[dict]:
    """真双线程 Barrier 对齐同时点追，回收两路裁决。"""
    results: list[dict] = []
    idents: list[int] = []
    barrier = threading.Barrier(2)
    异常: list[BaseException] = []

    def worker(随路: str) -> None:
        idents.append(threading.get_ident())
        try:
            barrier.wait(timeout=15)
        except threading.BrokenBarrierError:
            pass
        t0 = time.perf_counter()
        try:
            r = gate.点追(程号, 随路=随路)
            r["_耗时ms"] = round((time.perf_counter() - t0) * 1000, 2)
            results.append(r)
        except BaseException as e:  # 线程内异常也要回收，不能静默
            异常.append(e)

    t1 = threading.Thread(target=worker, args=(路A,), name=f"{tag}-{路A}")
    t2 = threading.Thread(target=worker, args=(路B,), name=f"{tag}-{路B}")
    t1.start()
    t2.start()
    t1.join(timeout=60)
    t2.join(timeout=60)
    if t1.is_alive() or t2.is_alive():
        rep.bad(f"{tag}：双线程有线程未结束（死锁？）")
    if 异常:
        rep.bad(f"{tag}：线程异常 {[type(e).__name__ + ':' + str(e) for e in 异常]}")
    if len(idents) == 2 and len(set(idents)) == 2:
        rep.ok(f"{tag}：确为两个不同 OS 线程同时追（tid={idents}）")
    else:
        rep.bad(f"{tag}：未观察到真双线程（idents={idents}）")
    return results


def 断言失败闭(rep: 报告, tag: str, 程号: str, results: list[dict], 期望证数: int | None = None) -> None:
    if len(results) != 2:
        rep.bad(f"{tag}：只回收 {len(results)} 路结果，期望 2")
        return
    for r in results:
        路 = r.get("随路")
        if r.get("放行") is False and r.get("色") == "红":
            rep.ok(f"{tag}·{路}：顶格同追被拒，红 / {r.get('态')} / {r.get('错码')}")
        else:
            rep.bad(f"{tag}·{路}：期望红拒，实际 {json.dumps({k: r.get(k) for k in ('ok','放行','色','态','错码')}, ensure_ascii=False)}")
        if r.get("错码") != "脏顶-顶格仍追":
            rep.bad(f"{tag}·{路}：错码应为 脏顶-顶格仍追，实际 {r.get('错码')}")
        证 = r.get("拒证")
        if 证 and 证.get("有效") and 证.get("程号") == 程号 and 证.get("脏页数") is not None:
            rep.ok(f"{tag}·{路}：留拒证 {证['顶格证号']}（程={证['程号']}，脏页={证['脏页数']}）")
        else:
            rep.bad(f"{tag}·{路}：拒证缺失或无效：{证}")

    窗 = 读顶格位(程号=程号)
    if 窗 is not None and 窗.追赶灯 == "灭" and 窗.放追 is False:
        rep.ok(f"{tag}：对撞收口后切轨窗追赶灯灭、不放追（失败闭）")
    else:
        rep.bad(f"{tag}：收口后灯/放追异常：{窗.to_dict() if 窗 else None}")

    环 = 读计数(程号=程号)
    if 环 is not None and 环.脏页数 == 12:
        rep.ok(f"{tag}：对撞未改动脏页数，仍为 {环.脏页数}（计数守住顶格）")
    else:
        rep.bad(f"{tag}：脏页数被对撞改动：{环}")

    台账 = gate.读拒证(程号=程号)
    正证 = [c for c in 台账 if c["态"] == "正" and c["有效"]]
    rep.info(f"{tag}：本程有效拒证累计 {len(正证)} 张：{[c['顶格证号'] for c in 正证]}")
    if 期望证数 is not None and len(正证) != 期望证数:
        rep.bad(f"{tag}：期望 {期望证数} 张有效证，实际 {len(正证)}")


def main() -> int:
    rep = 报告()
    rep.info(f"数据目录（临时）：{_DATA}")

    # ---- 场景 A：干净顶格，环计数路 vs 窗顶格位路，真双线程同追 ----------
    程A = "程双路A"
    gate.seed(程A, 上限=12, 脏页数=12)
    rep.info(f"场景A seed：{程A} 上限=12 当前脏页=12（灌满）")

    t0 = time.perf_counter()
    resA = 双线程同追(程A, "环计数", "切轨窗", rep, "A-干净顶格")
    rep.info(f"场景A 双线程对撞总耗时 {round((time.perf_counter()-t0)*1000,1)} ms")
    断言失败闭(rep, "A", 程A, resA, 期望证数=2)

    拍A = gate.对拍(程A)
    if 拍A["一致"] and 拍A["环顶"]:
        rep.ok("A：事后两路对拍一致且认定顶格")
    else:
        rep.bad(f"A：事后对拍异常：{拍A['不符']}")

    # ---- 场景 B：环顶、窗却放追灯亮（撕裂），双路同追 → 失败闭 ----------
    程B = "程双路B"
    gate.seed(程B, 上限=8, 脏页数=8)
    con = gate._open()
    try:
        con.execute("UPDATE 切顶格位 SET 放追=1, 追赶灯='亮', 灯色='绿' WHERE 程号=?", (程B,))
        con.execute("UPDATE 脏顶闸档 SET 放追=1, 追赶灯='亮', 灯色='绿' WHERE 程号=?", (程B,))
        con.execute(
            "UPDATE 切轨窗 SET 态='亮' WHERE 窗号=(SELECT 窗号 FROM 脏顶闸档 WHERE 程号=?)",
            (程B,),
        )
        con.commit()
    finally:
        con.close()
    拍B0 = gate.对拍(程B)
    if not 拍B0["一致"] and any("窗仍放追" in x for x in 拍B0["不符"]):
        rep.ok("B：已布置「环已顶、窗仍放追」撕裂现场，对拍如预期报不一致")
    else:
        rep.bad(f"B：撕裂现场布置失败：{拍B0['不符']}")

    resB = 双线程同追(程B, "环计数", "切轨窗", rep, "B-两路撕裂")
    # B 中至少第一撞必须命中对拍不符错码；两路最终都红闭
    for r in resB:
        if r.get("色") == "红" and r.get("错码") == "脏顶-顶格仍追" and r.get("放行") is False:
            rep.ok(f"B·{r.get('随路')}：撕裂对撞收成失败闭")
        else:
            rep.bad(f"B·{r.get('随路')}：未收成失败闭：{r}")
    窗B = 读顶格位(程号=程B)
    if 窗B.追赶灯 == "灭" and 窗B.放追 is False:
        rep.ok("B：撕裂收口后追赶灯灭、放追关")
    else:
        rep.bad(f"B：撕裂收口异常：{窗B.to_dict()}")
    if gate.对拍(程B)["一致"]:
        rep.ok("B：收口后两路重新对齐")
    else:
        rep.bad(f"B：收口后仍不一致：{gate.对拍(程B)['不符']}")

    # ---- 汇总 -----------------------------------------------------------
    汇总 = {
        "场景": "双路顶格同追",
        "线程模型": "真实 threading.Thread × 2 + Barrier",
        "收成": "失败闭" if not rep.失败 else "存在失守",
        "通过项": rep.通过数,
        "失败项": len(rep.失败),
        "失败明细": rep.失败,
        "数据目录": str(_DATA),
    }
    print("\n===== 双路顶格同追 · 汇总 =====")
    print(json.dumps(汇总, ensure_ascii=False, indent=2))
    return 1 if rep.失败 else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
