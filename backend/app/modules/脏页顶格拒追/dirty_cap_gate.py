"""dirty_cap_gate.py · 脏页顶格闸（livemig 07 · dirty-cap-ban）。

隐喻落账（洗衣篮 = 脏页环）：

* 脏页环计数贴着上限（筐沿满）→ ``dirty_cap_torn`` 条件成立，顶格后禁止再追；
  闸点追一律拒追、亮红，并写下「顶格拒证」（程号 / 脏页数 / 顶格证号）。
* 脏页数未满（``dirty_cap_ok``）→ 放行追赶，见绿。
* 闸同时跟两路读数对拍：``ring_count_row.读计数``（脏页环计数行）与
  ``cut_cap_slot.读顶格位``（切轨窗顶格位）。环已顶而窗仍放追 / 灯亮，
  计数与追态对不上 → 错码 ``脏顶-顶格仍追``，失败闭（强制灯灭、放追关）。
* 拒证两阶段落库：完整行 ``态='正'``；写到一半留下 ``态='半'`` 残片并把
  追赶灯停在 ``'半'``，随后「径自杀掉进程」（子进程 ``os._exit(7)``）。
  半写残证永远不是有效拒证、永远不得放追；恢复先 ``清残``，灯必灭。
* 拒证按程号隔离：邻程降自己的脏页，碰不到本环未揭净的拒证。

所有公开入口都走进程内 ``_LOCK`` + SQLite ``BEGIN IMMEDIATE`` 临界区，
真双线程同时点追会被串行化，对撞收成失败闭。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.db import connect, data_dir, rows

try:  # 兼容「把本目录直接加入 sys.path 后 import dirty_cap_gate」
    from .ring_count_row import RingCountRow, 读计数
    from .cut_cap_slot import CutCapSlot, 读顶格位
except ImportError:  # pragma: no cover - 直导入兜底
    from ring_count_row import RingCountRow, 读计数  # type: ignore
    from cut_cap_slot import CutCapSlot, 读顶格位  # type: ignore

__all__ = [
    "dirty_cap_ok",
    "dirty_cap_torn",
    "错码_顶格仍追",
    "错码_半写残证",
    "错码_无证仍追",
    "EXIT_HALF_KILL",
    "DirtyCapError",
    "DirtyCapTornError",
    "DirtyCapHalfWriteError",
    "DirtyCapGate",
    "脏顶闸",
    "DDL",
    "seed",
    "seed_脏顶",
    "置脏页数",
    "灌脏",
    "降脏",
    "点追",
    "闸判",
    "对拍",
    "写拒证",
    "半写拒证",
    "留半写并杀进程",
    "清残",
    "读拒证",
    "最新有效拒证",
    "揭证",
    "揭净",
    "导出",
    "导出CSV文本",
    "导出CSV",
    "导出脏页计数",
    "五处对照",
    "总览",
]

# ---- 题目指定的两个状态常量 -------------------------------------------------
dirty_cap_ok = "dirty_cap_ok"        # 脏页数未满：可追，见绿
dirty_cap_torn = "dirty_cap_torn"    # 满了仍追 / 两路对不上：整笔错，失败闭

# ---- 错码：前缀一律「脏顶」-------------------------------------------------
错码_顶格仍追 = "脏顶-顶格仍追"
错码_半写残证 = "脏顶-半写残证"
错码_无证仍追 = "脏顶-无证仍追"
错码_未播种 = "脏顶-未播种"

EXIT_HALF_KILL = 7

_LOCK = threading.Lock()


class DirtyCapError(RuntimeError):
    """脏顶闸业务错误基类。"""

    错码 = "脏顶-错"

    def __init__(self, message: str = "", *, 错码: str | None = None, payload: dict | None = None):
        super().__init__(message or self.错码)
        self.错码 = 错码 or getattr(type(self), "错码", "脏顶-错")
        self.payload = payload or {}


class DirtyCapTornError(DirtyCapError):
    """满了仍追 / 计数与追态对不上。"""

    错码 = 错码_顶格仍追


class DirtyCapHalfWriteError(DirtyCapError):
    """拒证半写残态（进程在写到半盏灯时被杀的进程内模拟）。"""

    错码 = 错码_半写残证


DDL = """
CREATE TABLE IF NOT EXISTS 脏顶闸档(
  程号 TEXT PRIMARY KEY,
  上限 INTEGER NOT NULL,
  脏页数 INTEGER NOT NULL,
  迭代 INTEGER NOT NULL DEFAULT 0,
  环号 TEXT,
  窗号 TEXT,
  帘号 TEXT,
  顶格位 INTEGER NOT NULL DEFAULT 0,
  放追 INTEGER NOT NULL DEFAULT 0,
  追赶灯 TEXT NOT NULL DEFAULT '灭',
  灯色 TEXT NOT NULL DEFAULT '无',
  最近证号 TEXT,
  更新时间 TEXT
);
CREATE TABLE IF NOT EXISTS 脏顶拒证(
  证号 TEXT PRIMARY KEY,
  程号 TEXT NOT NULL,
  环号 TEXT,
  脏页数 INTEGER NOT NULL,
  上限 INTEGER NOT NULL,
  错码 TEXT,
  态 TEXT NOT NULL,
  残片 TEXT,
  校验 TEXT,
  灯态 TEXT,
  写入序 INTEGER,
  创建时间 TEXT,
  揭时 TEXT
);
CREATE TABLE IF NOT EXISTS 切顶格位(
  程号 TEXT PRIMARY KEY,
  窗号 TEXT,
  顶格位 INTEGER NOT NULL,
  放追 INTEGER NOT NULL,
  追赶灯 TEXT NOT NULL,
  灯色 TEXT,
  同步脏页数 INTEGER,
  更新时间 TEXT
);
CREATE TABLE IF NOT EXISTS 脏顶错账(
  账号 TEXT PRIMARY KEY,
  程号 TEXT,
  错码 TEXT,
  态值 TEXT,
  详情 TEXT,
  时间 TEXT
);
CREATE TABLE IF NOT EXISTS 脏顶序列(名 TEXT PRIMARY KEY, 值 INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idx_脏顶拒证_程 ON 脏顶拒证(程号, 写入序);
"""


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _open() -> sqlite3.Connection:
    """打开连接并确保核心表 + 闸表都在（幂等）。"""
    from app.seed import 初始化库

    初始化库()  # 核心七表 + 空桩名录，全部 IF NOT EXISTS / OR IGNORE
    con = connect()
    con.execute("PRAGMA busy_timeout=10000")
    con.executescript(DDL)
    return con


def _seq(con: sqlite3.Connection, 名: str) -> int:
    con.execute(
        "INSERT INTO 脏顶序列(名, 值) VALUES (?, 1) "
        "ON CONFLICT(名) DO UPDATE SET 值 = 值 + 1",
        (名,),
    )
    return int(con.execute("SELECT 值 FROM 脏顶序列 WHERE 名=?", (名,)).fetchone()[0])


def _证号(n: int) -> str:
    return f"顶格证-{n:04d}"


def _环号(n: int) -> str:
    return f"环顶-{n:04d}"


def _窗号(n: int) -> str:
    return f"窗顶-{n:04d}"


def _帘号(n: int) -> str:
    return f"帘顶-{n:04d}"


def _账号(n: int) -> str:
    return f"脏顶账-{n:04d}"


def _checksum(证号: str, 程号: str, 脏页数: int, 上限: int) -> str:
    raw = f"{证号}|{程号}|{脏页数}|{上限}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _cert_dict(r: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(r) if not isinstance(r, dict) else r
    有效 = d.get("态") == "正"
    if 有效 and d.get("校验"):
        有效 = _checksum(d["证号"], d["程号"], int(d["脏页数"]), int(d["上限"])) == d["校验"]
    return {
        "顶格证号": d["证号"],
        "证号": d["证号"],
        "程号": d["程号"],
        "环号": d.get("环号"),
        "脏页数": int(d["脏页数"]),
        "上限": int(d["上限"]),
        "错码": d.get("错码"),
        "态": d["态"],
        "有效": bool(有效),
        "校验": d.get("校验"),
        "残片": d.get("残片"),
        "灯态": d.get("灯态"),
        "创建时间": d.get("创建时间"),
        "揭时": d.get("揭时"),
    }


def _记一笔账(con: sqlite3.Connection, 程号: str, 错码: str, 态值: str, 详情: str) -> str:
    n = _seq(con, "错账")
    账号 = _账号(n)
    con.execute(
        "INSERT INTO 脏顶错账(账号, 程号, 错码, 态值, 详情, 时间) VALUES (?,?,?,?,?,?)",
        (账号, 程号, 错码, 态值, 详情, _now()),
    )
    return 账号


# --------------------------------------------------------------------------- #
# seed：写上限和当前脏页数
# --------------------------------------------------------------------------- #
def seed(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """播种一个脏顶现场：写「上限」与「当前脏页数」，并把五处初始状态摆正。

    兼容多种调用姿势::

        seed(上限=16, 脏页数=8)
        seed("程001", 16, 8)          # 程号, 上限, 当前脏页数
        seed(16, 8)                   # 上限, 当前脏页数（默认程001）
        seed(程号="程甲", 上限=10, 当前脏页数=10)

    初始即顶格时，切轨窗追赶灯必须是灭的（无拒证也禁亮），顶格徽由对照面
    按计数点亮。
    """
    程号 = kwargs.get("程号") or kwargs.get("程") or "程001"
    上限 = kwargs.get("上限", kwargs.get("限", 16))
    脏页数 = kwargs.get("脏页数", kwargs.get("当前脏页数", kwargs.get("脏", 0)))

    if args:
        if isinstance(args[0], str):
            程号 = args[0]
            if len(args) >= 2:
                上限 = args[1]
            if len(args) >= 3:
                脏页数 = args[2]
        else:
            上限 = args[0]
            if len(args) >= 2:
                脏页数 = args[1]

    上限 = int(上限)
    脏页数 = int(脏页数)
    if 上限 < 1:
        raise ValueError("脏顶上限必须 >= 1")
    if 脏页数 < 0:
        raise ValueError("当前脏页数不能为负")

    建迁程 = bool(kwargs.get("建迁程", True))
    机号 = kwargs.get("机号", "机甲")
    源宿 = kwargs.get("源宿", "宿甲")
    对端宿 = kwargs.get("对端宿", "宿乙")

    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            旧 = con.execute("SELECT 迭代, 环号, 窗号, 帘号 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
            迭代 = int(旧["迭代"]) + 1 if 旧 else 1
            环号 = 旧["环号"] if 旧 and 旧["环号"] else _环号(_seq(con, "环顶"))
            窗号 = 旧["窗号"] if 旧 and 旧["窗号"] else _窗号(_seq(con, "窗顶"))
            帘号 = 旧["帘号"] if 旧 and 旧["帘号"] else _帘号(_seq(con, "帘顶"))

            顶格 = 脏页数 >= 上限
            con.execute(
                "INSERT INTO 脏顶闸档(程号,上限,脏页数,迭代,环号,窗号,帘号,顶格位,放追,追赶灯,灯色,最近证号,更新时间) "
                "VALUES (?,?,?,?,?,?,?,?,0,'灭','无',NULL,?) "
                "ON CONFLICT(程号) DO UPDATE SET 上限=excluded.上限, 脏页数=excluded.脏页数, 迭代=excluded.迭代, "
                "环号=excluded.环号, 窗号=excluded.窗号, 帘号=excluded.帘号, "
                "顶格位=excluded.顶格位, 放追=0, 追赶灯='灭', 灯色='无', 更新时间=excluded.更新时间",
                (程号, 上限, 脏页数, 迭代, 环号, 窗号, 帘号, 1 if 顶格 else 0, _now()),
            )

            # 核心脏页环计数行：seed 写下的「当前脏页数」就是最新一行计数
            收敛 = "是" if 脏页数 < max(1, 上限 // 64) else "否"
            con.execute(
                "INSERT INTO 脏页环(环号,程号,迭代,脏页数,收敛) VALUES (?,?,?,?,?)",
                (环号, 程号, 迭代, 脏页数, 收敛),
            )

            # 核心切轨窗行 + 闸顶格槽：seed 时灯必灭、不放追
            con.execute(
                "INSERT INTO 切轨窗(窗号,程号,停机毫秒,态) VALUES (?,?,?,?) "
                "ON CONFLICT(窗号) DO UPDATE SET 程号=excluded.程号, 态=excluded.态",
                (窗号, 程号, 0, "灭"),
            )
            con.execute(
                "INSERT INTO 切顶格位(程号,窗号,顶格位,放追,追赶灯,灯色,同步脏页数,更新时间) "
                "VALUES (?,?,?,0,'灭','无',?,?) "
                "ON CONFLICT(程号) DO UPDATE SET 窗号=excluded.窗号, 顶格位=excluded.顶格位, "
                "放追=0, 追赶灯='灭', 灯色='无', 同步脏页数=excluded.同步脏页数, 更新时间=excluded.更新时间",
                (程号, 窗号, 1 if 顶格 else 0, 脏页数, _now()),
            )

            # 页差帘：字节估只认筐内（钳到上限）的页数，不跟筐外袜子涨
            帘差 = min(脏页数, 上限)
            con.execute(
                "INSERT INTO 页差帘(帘号,程号,源页账,对端页账,差数) VALUES (?,?,?,?,?) "
                "ON CONFLICT(帘号) DO UPDATE SET 程号=excluded.程号, 源页账=excluded.源页账, "
                "对端页账=excluded.对端页账, 差数=excluded.差数",
                (帘号, 程号, 帘差, 0, 帘差),
            )

            if 建迁程:
                con.execute(
                    "INSERT OR IGNORE INTO 迁程条(程号,机号,源宿,对端宿,世代,态) VALUES (?,?,?,?,1,'追赶')",
                    (程号, 机号, 源宿, 对端宿),
                )
                con.execute("UPDATE 迁程条 SET 态='追赶' WHERE 程号=? AND 态 NOT IN ('成','废')", (程号,))

            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    return {
        "ok": True,
        "程号": 程号,
        "上限": 上限,
        "脏页数": 脏页数,
        "顶格": 脏页数 >= 上限,
        "环号": 环号,
        "窗号": 窗号,
        "帘号": 帘号,
        "追赶灯": "灭",
    }


seed_脏顶 = seed


# --------------------------------------------------------------------------- #
# 脏页数操纵：灌满 / 置数 / 降脏（邻程隔离由程号天然保证）
# --------------------------------------------------------------------------- #
def _改写计数(con: sqlite3.Connection, 程号: str, 新脏: int, *, 动作: str) -> dict[str, Any]:
    档 = con.execute("SELECT * FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
    if 档 is None:
        raise DirtyCapError(f"程 {程号} 未 seed，无法{动作}", 错码=错码_未播种)
    上限 = int(档["上限"])
    新脏 = max(0, int(新脏))
    迭代 = int(档["迭代"]) + 1
    环号 = _环号(_seq(con, "环顶"))
    顶格 = 新脏 >= 上限
    con.execute(
        "UPDATE 脏顶闸档 SET 脏页数=?, 迭代=?, 环号=?, 顶格位=?, 更新时间=? WHERE 程号=?",
        (新脏, 迭代, 环号, 1 if 顶格 else 0, _now(), 程号),
    )
    con.execute(
        "INSERT INTO 脏页环(环号,程号,迭代,脏页数,收敛) VALUES (?,?,?,?,?)",
        (环号, 程号, 迭代, 新脏, "是" if 新脏 < max(1, 上限 // 64) else "否"),
    )
    # 计数一变，顶格位先跟计数对齐；灯保持灭，等点追裁决再亮绿或闭红
    con.execute(
        "UPDATE 切顶格位 SET 顶格位=?, 同步脏页数=?, 更新时间=? WHERE 程号=?",
        (1 if 顶格 else 0, 新脏, _now(), 程号),
    )
    帘差 = min(新脏, 上限)
    con.execute(
        "UPDATE 页差帘 SET 源页账=?, 对端页账=0, 差数=? WHERE 帘号=?",
        (帘差, 帘差, 档["帘号"]),
    )
    return {"程号": 程号, "脏页数": 新脏, "上限": 上限, "顶格": 顶格, "环号": 环号}


def 置脏页数(程号: str, 脏页数: int) -> dict[str, Any]:
    """把本环当前脏页数直接置为 ``脏页数``（可置到上限之上制造筐外溢）。"""
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            out = _改写计数(con, 程号, 脏页数, 动作="置脏")
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    out["ok"] = True
    return out


def 灌脏(程号: str = "程001") -> dict[str, Any]:
    """灌满脏页：当前脏页数 = 上限（筐沿贴顶，不多不少）。"""
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            档 = con.execute("SELECT 上限 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
            if 档 is None:
                raise DirtyCapError(f"程 {程号} 未 seed，无法灌满", 错码=错码_未播种)
            out = _改写计数(con, 程号, int(档["上限"]), 动作="灌满")
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    out["ok"] = True
    return out


def 降脏(程号: str = "程001", 减数: int | None = None, 目标: int | None = None, *, 脏页数: int | None = None) -> dict[str, Any]:
    """降低本程脏页数。

    * ``降脏(程号, 3)``：在当前值上减 3（不低于 0）；
    * ``降脏(程号, 目标=2)`` / ``降脏(程号, 脏页数=2)``：直接降到指定值。

    只动 ``程号`` 自己的环；邻程调用互不影响。
    """
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            档 = con.execute("SELECT 脏页数 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
            if 档 is None:
                raise DirtyCapError(f"程 {程号} 未 seed，无法降脏", 错码=错码_未播种)
            当前 = int(档["脏页数"])
            if 目标 is not None:
                新 = int(目标)
            elif 脏页数 is not None:
                新 = int(脏页数)
            elif 减数 is not None:
                新 = 当前 - int(减数)
            else:
                新 = max(0, 当前 - 1)
            out = _改写计数(con, 程号, 新, 动作="降脏")
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    out["ok"] = True
    out["降了"] = max(0, 当前 - out["脏页数"])
    return out


# --------------------------------------------------------------------------- #
# 对拍与失败闭
# --------------------------------------------------------------------------- #
def _半证残片(con: sqlite3.Connection, 程号: str) -> int:
    try:
        r = con.execute(
            "SELECT COUNT(*) AS c FROM 脏顶拒证 WHERE 程号=? AND 态='半'", (程号,)
        ).fetchone()
        return int(r["c"])
    except sqlite3.OperationalError:
        return 0


def 对拍(程号: str = "程001", con: sqlite3.Connection | None = None) -> dict[str, Any]:
    """只读对拍两路读数，返回不一致清单（不做收口）。"""
    own = con is None
    if own:
        con = _open()
    try:
        环 = 读计数(con, 程号)
        窗 = 读顶格位(con, 程号)
        残半 = _半证残片(con, 程号)
        不符: list[str] = []
        if 环 is None:
            不符.append("脏页环计数行缺失（未 seed）")
        if 窗 is None:
            不符.append("切轨窗顶格位缺失（未 seed）")
        环顶 = bool(环 and 环.顶格)
        窗顶 = bool(窗 and 窗.顶格)
        if 环 is not None and 窗 is not None:
            if 环顶 and not 窗顶:
                不符.append("脏页环计数已顶格，切轨窗顶格位未落")
            if 环顶 and 窗.放追:
                不符.append("环已顶、窗仍放追，计数与追态对不上")
            if 环顶 and 窗.追赶灯 == "亮":
                不符.append("筐沿已满，切轨窗追赶灯仍亮")
            if 环顶 and 窗.追赶灯 == "半":
                不符.append("追赶灯停在半盏灯（半写残态）")
            if (not 环顶) and 窗顶:
                不符.append("脏页环未满，切轨窗顶格位仍顶")
            if 窗.追赶灯 == "半" and not 环顶:
                不符.append("追赶灯停在半盏灯（半写残态）")
        if 残半:
            不符.append(f"存在 {残半} 张半写拒证残片未清")
        return {
            "程号": 程号,
            "一致": not 不符,
            "不符": 不符,
            "环顶": 环顶,
            "窗顶": 窗顶,
            "半证数": 残半,
            "态值": dirty_cap_torn if 不符 or 环顶 else dirty_cap_ok,
            "环": 环.to_dict() if 环 else None,
            "窗": 窗.to_dict() if 窗 else None,
        }
    finally:
        if own:
            con.close()


def 闸判(程号: str = "程001", 随路: str = "闸") -> dict[str, Any]:
    """对外的纯判定入口：只对拍、给裁决，不落拒证、不改灯。

    供想先看闸怎么判的调用方/探针使用；真正的「点追」走 :func:`点追`。
    """
    with _LOCK:
        con = _open()
        try:
            拍 = 对拍(程号, con)
        finally:
            con.close()
    环顶 = 拍["环顶"]
    硬伤 = not 拍["一致"]
    if 硬伤:
        return {
            "程号": 程号, "随路": 随路, "放行": False, "色": "红",
            "态": dirty_cap_torn, "错码": 错码_顶格仍追, "对拍": 拍,
        }
    if 环顶:
        return {
            "程号": 程号, "随路": 随路, "放行": False, "色": "红",
            "态": dirty_cap_torn, "错码": 错码_顶格仍追, "对拍": 拍,
        }
    return {
        "程号": 程号, "随路": 随路, "放行": True, "色": "绿",
        "态": dirty_cap_ok, "错码": None, "对拍": 拍,
    }


def _闭闸(con: sqlite3.Connection, 程号: str, 拍: dict[str, Any], 原因: str) -> None:
    """失败闭：按安全侧收口——任一路认定顶格/灯异常，就关灯、关放追、落顶格位。"""
    环 = 拍.get("环") or {}
    窗 = 拍.get("窗") or {}
    闭顶 = bool(拍.get("环顶") or 拍.get("窗顶") or 窗.get("追赶灯") in ("亮", "半"))
    档 = con.execute("SELECT 窗号 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
    窗号 = 档["窗号"] if 档 else 窗.get("窗号")
    con.execute(
        "UPDATE 脏顶闸档 SET 顶格位=?, 放追=0, 追赶灯='灭', 灯色='无', 更新时间=? WHERE 程号=?",
        (1 if 闭顶 else 0, _now(), 程号),
    )
    con.execute(
        "INSERT INTO 切顶格位(程号,窗号,顶格位,放追,追赶灯,灯色,同步脏页数,更新时间) "
        "VALUES (?,?,?,0,'灭','无',?,?) "
        "ON CONFLICT(程号) DO UPDATE SET 窗号=excluded.窗号, 顶格位=excluded.顶格位, "
        "放追=0, 追赶灯='灭', 灯色='无', 同步脏页数=excluded.同步脏页数, 更新时间=excluded.更新时间",
        (程号, 窗号, 1 if 闭顶 else 0, 环.get("脏页数"), _now()),
    )
    if 窗号:
        con.execute("UPDATE 切轨窗 SET 态='灭' WHERE 窗号=?", (窗号,))
    # 页差帘字节估同步钳顶，绝不跟筐外袜子涨
    上限 = 环.get("上限")
    脏 = int(环.get("脏页数") or 0)
    if 上限:
        帘差 = min(脏, int(上限))
        帘档 = con.execute("SELECT 帘号 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
        if 帘档 and 帘档["帘号"]:
            con.execute("UPDATE 页差帘 SET 源页账=?, 对端页账=0, 差数=? WHERE 帘号=?",
                        (帘差, 帘差, 帘档["帘号"]))


def _放绿(con: sqlite3.Connection, 程号: str, 拍: dict[str, Any]) -> None:
    """未满放行：窗放追、追赶灯亮绿。"""
    环 = 拍.get("环") or {}
    档 = con.execute("SELECT 窗号 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
    窗号 = 档["窗号"] if 档 else None
    con.execute(
        "UPDATE 脏顶闸档 SET 顶格位=0, 放追=1, 追赶灯='亮', 灯色='绿', 更新时间=? WHERE 程号=?",
        (_now(), 程号),
    )
    con.execute(
        "INSERT INTO 切顶格位(程号,窗号,顶格位,放追,追赶灯,灯色,同步脏页数,更新时间) "
        "VALUES (?,? ,0,1,'亮','绿',?,?) "
        "ON CONFLICT(程号) DO UPDATE SET 窗号=excluded.窗号, 顶格位=0, 放追=1, "
        "追赶灯='亮', 灯色='绿', 同步脏页数=excluded.同步脏页数, 更新时间=excluded.更新时间",
        (程号, 窗号, 环.get("脏页数"), _now()),
    )
    if 窗号:
        con.execute("UPDATE 切轨窗 SET 态='亮' WHERE 窗号=?", (窗号,))


# --------------------------------------------------------------------------- #
# 拒证
# --------------------------------------------------------------------------- #
def _写拒证行(
    con: sqlite3.Connection,
    程号: str,
    脏页数: int,
    上限: int,
    *,
    错码: str = 错码_顶格仍追,
    态: str = "正",
    残片: str | None = None,
    灯态: str = "灭",
) -> dict[str, Any]:
    n = _seq(con, "拒证")
    证号 = _证号(n)
    校验 = _checksum(证号, 程号, 脏页数, 上限) if 态 == "正" else None
    档 = con.execute("SELECT 环号 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
    环号 = 档["环号"] if 档 else None
    con.execute(
        "INSERT INTO 脏顶拒证(证号,程号,环号,脏页数,上限,错码,态,残片,校验,灯态,写入序,创建时间,揭时) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL)",
        (证号, 程号, 环号, int(脏页数), int(上限), 错码, 态, 残片, 校验, 灯态, n, _now()),
    )
    return _cert_dict(con.execute("SELECT * FROM 脏顶拒证 WHERE 证号=?", (证号,)).fetchone())


def 写拒证(程号: str = "程001", *, 脏页数: int | None = None) -> dict[str, Any]:
    """为当前顶格状态补写一张完整有效拒证（一般由 :func:`点追` 自动完成）。"""
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            档 = con.execute("SELECT * FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
            if 档 is None:
                raise DirtyCapError(f"程 {程号} 未 seed，无法写拒证", 错码=错码_未播种)
            脏 = int(档["脏页数"] if 脏页数 is None else 脏页数)
            证 = _写拒证行(con, 程号, 脏, int(档["上限"]))
            con.execute("UPDATE 脏顶闸档 SET 最近证号=?, 更新时间=? WHERE 程号=?", (证["顶格证号"], _now(), 程号))
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    return {"ok": True, "拒证": 证}


def 半写拒证(程号: str = "程001", *, 真杀: bool = False) -> dict[str, Any]:
    """制造「拒证写到半盏灯、进程径自杀掉」的现场。

    * ``真杀=False``（pytest 进程内）：落半张残证、灯停 ``'半'``，随后抛
      :class:`DirtyCapHalfWriteError`（模拟进程被杀，测试可断言残态）。
    * ``真杀=True``（子进程脚本）：落库并 flush 后 ``os._exit(EXIT_HALF_KILL)``，
      父进程按退出码 7 确认进程已被径自杀掉，再读残证、清残、收口。
    """
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            档 = con.execute("SELECT * FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
            if 档 is None:
                raise DirtyCapError(f"程 {程号} 未 seed，无法制造半写", 错码=错码_未播种)
            脏 = int(档["脏页数"])
            上限 = int(档["上限"])
            残片 = json.dumps(
                {"程号": 程号, "脏页数": 脏, "上限": 上限, "写到": "半盏灯", "缺": ["校验", "完整证面"]},
                ensure_ascii=False,
            )
            证 = _写拒证行(
                con, 程号, 脏, 上限, 错码=错码_半写残证, 态="半", 残片=残片, 灯态="半"
            )
            # 半写把追赶灯带到「半盏灯」状态（未落灭），随即进程被杀
            con.execute(
                "UPDATE 脏顶闸档 SET 顶格位=1, 放追=0, 追赶灯='半', 灯色='半', 更新时间=? WHERE 程号=?",
                (_now(), 程号),
            )
            con.execute(
                "INSERT INTO 切顶格位(程号,窗号,顶格位,放追,追赶灯,灯色,同步脏页数,更新时间) "
                "VALUES (?,? ,1,0,'半','半',?,?) "
                "ON CONFLICT(程号) DO UPDATE SET 顶格位=1, 放追=0, 追赶灯='半', 灯色='半', "
                "同步脏页数=excluded.同步脏页数, 更新时间=excluded.更新时间",
                (程号, 档["窗号"], 脏, _now()),
            )
            if 档["窗号"]:
                con.execute("UPDATE 切轨窗 SET 态='半' WHERE 窗号=?", (档["窗号"],))
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    if 真杀:
        print(f"[dirty_cap_gate] 拒证 {证['顶格证号']} 半写至半盏灯，进程径自杀掉 exit={EXIT_HALF_KILL}", flush=True)
        os._exit(EXIT_HALF_KILL)
    raise DirtyCapHalfWriteError(
        f"拒证 {证['顶格证号']} 半写：写到半盏灯，进程已径自杀掉（进程内模拟）",
        错码=错码_半写残证,
        payload={"拒证": 证},
    )


# 更直白的别名
留半写并杀进程 = 半写拒证


def 清残(程号: str | None = None) -> dict[str, Any]:
    """清掉半写残证，并把停在「半」的灯/槽按计数安全收口（灯必灭）。

    与半写交错调用也安全：每清一次，所有受影响程的追赶灯都回到 ``灭``。
    """
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            if 程号:
                残 = con.execute("SELECT 证号 FROM 脏顶拒证 WHERE 程号=? AND 态='半'", (程号,)).fetchall()
                cur = con.execute("DELETE FROM 脏顶拒证 WHERE 程号=? AND 态='半'", (程号,))
                程列表 = [程号]
            else:
                残 = con.execute("SELECT DISTINCT 程号 FROM 脏顶拒证 WHERE 态='半'").fetchall()
                cur = con.execute("DELETE FROM 脏顶拒证 WHERE 态='半'")
                程列表 = [r["程号"] for r in 残]
            清掉 = int(cur.rowcount or len(残))
            收口 = []
            for c in 程列表:
                拍 = 对拍(c, con)
                _闭闸(con, c, 拍, 原因="清残收口：半写残片已清，灯强制灭")
                收口.append(c)
            # 即便没有残证，也把任何 '半' 灯状态扶正
            半灯 = con.execute("SELECT 程号 FROM 切顶格位 WHERE 追赶灯='半'").fetchall()
            for r in 半灯:
                c = r["程号"]
                if c not in 收口:
                    拍 = 对拍(c, con)
                    _闭闸(con, c, 拍, 原因="清残收口：半盏灯扶正为灭")
                    收口.append(c)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    return {"ok": True, "清掉半证": 清掉, "收口程": sorted(set(收口))}


def 读拒证(证号: str | None = None, 程号: str | None = None, *, 有效: bool = False) -> Any:
    """读拒证。给证号返回单张（带 ``有效`` 校验）；给程号返回列表。"""
    con = _open()
    try:
        if 证号 is not None:
            r = con.execute("SELECT * FROM 脏顶拒证 WHERE 证号=?", (证号,)).fetchone()
            return _cert_dict(r) if r else None
        sql = "SELECT * FROM 脏顶拒证 WHERE 1=1"
        args: list[Any] = []
        if 程号 is not None:
            sql += " AND 程号=?"
            args.append(程号)
        if 有效:
            sql += " AND 态='正'"
        sql += " ORDER BY 写入序 ASC"
        return [_cert_dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def 最新有效拒证(程号: str = "程001") -> dict[str, Any] | None:
    """本程最新一张完整有效（态='正' 且校验通过）的拒证。"""
    for 证 in reversed(读拒证(程号=程号, 有效=True)):
        if 证["有效"]:
            return 证
    return None


def 揭证(证号: str | None = None, 程号: str | None = None) -> dict[str, Any]:
    """揭开/勾销拒证（显式 clearance）。

    给 ``证号`` 只揭那一张；给 ``程号`` 把本程所有「正」证揭净。
    揭证不改变脏页数——环仍顶时再追照样红，并新开一张证。
    """
    if 证号 is None and 程号 is None:
        raise ValueError("揭证需要 证号 或 程号")
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            揭: list[str] = []
            if 证号 is not None:
                r = con.execute("SELECT 证号, 态 FROM 脏顶拒证 WHERE 证号=?", (证号,)).fetchone()
                if r is None:
                    raise DirtyCapError(f"拒证 {证号} 不存在", 错码="脏顶-无证")
                if r["态"] == "正":
                    con.execute("UPDATE 脏顶拒证 SET 态='揭', 揭时=? WHERE 证号=?", (_now(), 证号))
                    揭.append(证号)
            else:
                rows_ = con.execute(
                    "SELECT 证号 FROM 脏顶拒证 WHERE 程号=? AND 态='正' ORDER BY 写入序", (程号,)
                ).fetchall()
                揭 = [r["证号"] for r in rows_]
                con.execute(
                    "UPDATE 脏顶拒证 SET 态='揭', 揭时=? WHERE 程号=? AND 态='正'", (_now(), 程号)
                )
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    return {"ok": True, "揭证号": 揭, "程号": 程号}


揭净 = 揭证


# --------------------------------------------------------------------------- #
# 点追：闸的唯一放行入口（临界区）
# --------------------------------------------------------------------------- #
def 点追(程号: str = "程001", 随路: str = "闸") -> dict[str, Any]:
    """点一次「追赶」，过脏页顶格闸。

    返回裁决 dict：

    * 未满 → ``ok=True, 放行=True, 色='绿', 态=dirty_cap_ok``，窗放追、灯亮绿；
    * 顶格 → ``ok=False, 放行=False, 色='红', 态=dirty_cap_torn, 错码='脏顶-顶格仍追'``，
      写完整拒证（程号/脏页数/顶格证号），失败闭、灯灭；
    * 两路对拍不符（环顶窗放 / 灯亮 / 半写残态）→ 同样 ``脏顶-顶格仍追``，
      失败闭收口；环确已顶时一并留证。
    """
    with _LOCK:
        con = _open()
        try:
            con.execute("BEGIN IMMEDIATE")
            档 = con.execute("SELECT 程号 FROM 脏顶闸档 WHERE 程号=?", (程号,)).fetchone()
            if 档 is None:
                con.rollback()
                return {
                    "ok": False, "放行": False, "准追": False, "色": "红",
                    "态": dirty_cap_torn, "错码": 错码_未播种,
                    "err": f"程 {程号} 未 seed：先 dirty_cap_gate.seed(...) 写上限和当前脏页数",
                    "程号": 程号, "随路": 随路, "拒证": None, "对拍": None,
                }

            拍 = 对拍(程号, con)
            环 = 拍["环"] or {}
            窗 = 拍["窗"] or {}

            # 1) 两路对不上：满了仍追 / 残态 —— 整笔错，失败闭
            if not 拍["一致"]:
                详情 = "；".join(拍["不符"])
                账号 = _记一笔账(con, 程号, 错码_顶格仍追, dirty_cap_torn, 详情)
                _闭闸(con, 程号, 拍, 原因=详情)
                证 = None
                if 拍["环顶"]:
                    证 = _写拒证行(
                        con, 程号, int(环.get("脏页数") or 0), int(环.get("上限") or 0),
                        错码=错码_顶格仍追,
                    )
                    con.execute("UPDATE 脏顶闸档 SET 最近证号=?, 更新时间=? WHERE 程号=?",
                                (证["顶格证号"], _now(), 程号))
                con.commit()
                return {
                    "ok": False, "放行": False, "准追": False, "色": "红",
                    "态": dirty_cap_torn, "错码": 错码_顶格仍追, "账号": 账号,
                    "err": "顶格闸对拍失败：" + 详情,
                    "程号": 程号, "随路": 随路,
                    "脏页数": 环.get("脏页数"), "上限": 环.get("上限"), "顶格": 拍["环顶"],
                    "拒证": 证, "对拍": 拍, "追赶灯": "灭",
                }

            # 2) 两路一致且已顶格：拒追 + 留证 + 闭闸（正常拒证路径）
            if 拍["环顶"]:
                脏 = int(环["脏页数"])
                上限 = int(环["上限"])
                证 = _写拒证行(con, 程号, 脏, 上限, 错码=错码_顶格仍追)
                _闭闸(con, 程号, 拍, 原因="脏页环计数贴顶，顶格后禁止再追")
                con.execute("UPDATE 脏顶闸档 SET 最近证号=?, 更新时间=? WHERE 程号=?",
                            (证["顶格证号"], _now(), 程号))
                _记一笔账(con, 程号, 错码_顶格仍追, dirty_cap_torn,
                          f"顶格拒追留证 {证['顶格证号']}，脏页数={脏}，上限={上限}")
                con.commit()
                return {
                    "ok": False, "放行": False, "准追": False, "色": "红",
                    "态": dirty_cap_torn, "错码": 错码_顶格仍追,
                    "err": f"脏页顶格（{脏}/{上限}），禁止再追；拒证 {证['顶格证号']}",
                    "程号": 程号, "随路": 随路,
                    "脏页数": 脏, "上限": 上限, "顶格": True,
                    "拒证": 证, "对拍": 拍, "追赶灯": "灭",
                }

            # 3) 未满：dirty_cap_ok，放行见绿
            _放绿(con, 程号, 拍)
            con.commit()
            return {
                "ok": True, "放行": True, "准追": True, "色": "绿",
                "态": dirty_cap_ok, "错码": None,
                "err": None,
                "程号": 程号, "随路": 随路,
                "脏页数": int(环["脏页数"]), "上限": int(环["上限"]), "顶格": False,
                "拒证": None, "对拍": 拍, "追赶灯": "亮", "灯色": "绿",
            }
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()


# --------------------------------------------------------------------------- #
# 导出：按脏页数、顶格证号、程号
# --------------------------------------------------------------------------- #
def 导出(程号: str | None = None, *, 仅有效: bool = False) -> list[dict[str, Any]]:
    """导出拒证台账，排序键严格为（脏页数, 顶格证号, 程号）。"""
    con = _open()
    try:
        sql = "SELECT 证号,程号,脏页数,上限,态,错码,创建时间,揭时 FROM 脏顶拒证 WHERE 1=1"
        args: list[Any] = []
        if 程号 is not None:
            sql += " AND 程号=?"
            args.append(程号)
        if 仅有效:
            sql += " AND 态='正'"
        sql += " ORDER BY 脏页数 ASC, 证号 ASC, 程号 ASC"
        out = []
        for r in con.execute(sql, args).fetchall():
            d = dict(r)
            out.append({
                "脏页数": int(d["脏页数"]),
                "顶格证号": d["证号"],
                "程号": d["程号"],
                "上限": int(d["上限"]),
                "证态": d["态"],
                "错码": d["错码"],
                "创建时间": d["创建时间"],
                "揭时": d["揭时"],
            })
        return out
    finally:
        con.close()


def 导出CSV文本(程号: str | None = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["脏页数", "顶格证号", "程号", "上限", "证态", "错码", "创建时间", "揭时"])
    for row in 导出(程号):
        w.writerow([row["脏页数"], row["顶格证号"], row["程号"], row["上限"],
                    row["证态"], row["错码"] or "", row["创建时间"] or "", row["揭时"] or ""])
    return buf.getvalue()


def 导出CSV(路径: str | Path | None = None, 程号: str | None = None) -> Path:
    if 路径 is None:
        路径 = data_dir() / "脏顶拒证导出.csv"
    路径 = Path(路径)
    路径.parent.mkdir(parents=True, exist_ok=True)
    路径.write_text(导出CSV文本(程号), encoding="utf-8-sig")
    return 路径


def 导出脏页计数(程号: str | None = None) -> list[dict[str, Any]]:
    """脏页数可导出：每程一行当前计数 + 上限 + 顶格旗。"""
    con = _open()
    try:
        sql = "SELECT 程号,上限,脏页数,顶格位,放追,追赶灯,灯色,最近证号 FROM 脏顶闸档"
        args: list[Any] = []
        if 程号 is not None:
            sql += " WHERE 程号=?"
            args.append(程号)
        sql += " ORDER BY 程号 ASC"
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# 五处对照：脏页环 / 切轨窗 / 页差帘 / 迁程眉 / 迁成核
# --------------------------------------------------------------------------- #
def 五处对照(程号: str = "程001") -> dict[str, Any]:
    """把五个场面拉到一张单子上互相对账，返回每处读数与总一致性。"""
    con = _open()
    try:
        拍 = 对拍(程号, con)
        环 = 拍["环"]
        窗 = 拍["窗"]

        帘 = rows(con, "SELECT 帘号,源页账,对端页账,差数 FROM 页差帘 WHERE 程号=? ORDER BY rowid DESC LIMIT 1", (程号,))
        帘行 = 帘[0] if 帘 else None
        环脏 = int(环["脏页数"]) if 环 else 0
        上限 = int(环["上限"]) if 环 and 环["上限"] is not None else None
        帘差 = int(帘行["差数"]) if 帘行 else min(环脏, 上限 or 环脏)
        筐外 = max(0, 环脏 - 上限) if 上限 is not None else 0
        帘字节估 = 帘差 * 4096
        筐内字节 = min(环脏, 上限) * 4096 if 上限 is not None else 环脏 * 4096
        帘未随外溢 = (帘字节估 == 筐内字节) and (帘差 <= (上限 or 帘差))

        眉 = rows(con, "SELECT 程号,机号,态,世代 FROM 迁程条 WHERE 程号=?", (程号,))
        眉行 = 眉[0] if 眉 else None
        徽亮 = bool(环 and 环["顶格"])  # 顶格徽：顶格必须亮红，不许一直灭着装没看见

        # 迁成核复用主链核对（只读；cap 现场通常四位未齐，如实呈现）
        核: dict[str, Any] | None = None
        try:
            from app.service import 迁成核 as _迁成核

            核 = _迁成核(con)
        except Exception as e:  # 核对面自身异常不应拖垮闸对照
            核 = {"通过": False, "原因": f"迁成核对拍异常：{e}"}

        不符: list[str] = list(拍["不符"])
        if 帘行 is None:
            不符.append("页差帘缺行")
        elif not 帘未随外溢:
            不符.append("页差帘字节估跟着筐外脏页一起涨")
        if 眉行 is None:
            不符.append("迁程眉缺迁程条")
        elif 徽亮 is not bool(环 and 环["顶格"]):
            不符.append("迁程眉顶格徽与环顶格不一致")

        return {
            "程号": 程号,
            "一致": not 不符,
            "不符": 不符,
            "总态": dirty_cap_torn if 不符 or (环 and 环["顶格"]) else dirty_cap_ok,
            "脏页环": 环,
            "切轨窗": 窗,
            "页差帘": {
                "帘号": 帘行["帘号"] if 帘行 else None,
                "差页数": 帘差,
                "字节估": 帘字节估,
                "筐内字节估": 筐内字节,
                "筐外页数": 筐外,
                "未随筐外上涨": 帘未随外溢,
            },
            "迁程眉": {
                "程号": 程号,
                "机号": 眉行["机号"] if 眉行 else None,
                "迁程态": 眉行["态"] if 眉行 else None,
                "顶格徽": "亮红" if 徽亮 else "灭",
            },
            "迁成核": 核,
            "拒证台账": 导出(程号),
        }
    finally:
        con.close()


def 总览() -> dict[str, Any]:
    """给 /api/总览 或前端面板用的脏顶片段。"""
    con = _open()
    try:
        闸档 = rows(con, "SELECT * FROM 脏顶闸档 ORDER BY 更新时间 DESC")
        拒证 = rows(con, "SELECT 证号,程号,脏页数,上限,错码,态,创建时间 FROM 脏顶拒证 ORDER BY 写入序 DESC LIMIT 50")
        错账 = rows(con, "SELECT * FROM 脏顶错账 ORDER BY rowid DESC LIMIT 50")
        return {"闸档": 闸档, "拒证": 拒证, "错账": 错账, "导出": 导出()}
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# 面向对象门面（可选）
# --------------------------------------------------------------------------- #
class DirtyCapGate:
    """脏顶闸门面：绑定一个程号，方法即模块级函数。"""

    def __init__(self, 程号: str = "程001"):
        self.程号 = 程号

    def seed(self, 上限: int = 16, 脏页数: int = 0, **kw: Any) -> dict[str, Any]:
        return seed(self.程号, 上限, 脏页数, **kw)

    def 点追(self, 随路: str = "闸") -> dict[str, Any]:
        return 点追(self.程号, 随路)

    def 闸判(self, 随路: str = "闸") -> dict[str, Any]:
        return 闸判(self.程号, 随路)

    def 灌脏(self) -> dict[str, Any]:
        return 灌脏(self.程号)

    def 置脏(self, 脏页数: int) -> dict[str, Any]:
        return 置脏页数(self.程号, 脏页数)

    def 降脏(self, 减数: int | None = None, **kw: Any) -> dict[str, Any]:
        return 降脏(self.程号, 减数, **kw)

    def 半写(self, 真杀: bool = False) -> dict[str, Any]:
        return 半写拒证(self.程号, 真杀=真杀)

    def 清残(self) -> dict[str, Any]:
        return 清残(self.程号)

    def 读拒证(self, 证号: str | None = None) -> Any:
        return 读拒证(证号=证号, 程号=self.程号 if 证号 is None else None)

    def 揭证(self, 证号: str | None = None) -> dict[str, Any]:
        return 揭证(证号=证号, 程号=self.程号 if 证号 is None else None)

    def 导出(self) -> list[dict[str, Any]]:
        return 导出(self.程号)

    def 对照(self) -> dict[str, Any]:
        return 五处对照(self.程号)


脏顶闸 = DirtyCapGate


# --------------------------------------------------------------------------- #
# 子进程入口：python -m app.modules.脏页顶格拒追.dirty_cap_gate --half-kill ...
# --------------------------------------------------------------------------- #
def _半写子进程入口(程号: str, 上限: int, 脏页数: int) -> None:
    seed(程号, 上限, 脏页数, 建迁程=False)
    半写拒证(程号, 真杀=True)


if __name__ == "__main__":  # pragma: no cover
    import argparse

    p = argparse.ArgumentParser(description="脏页顶格闸 · 半写杀进程子进程驱动")
    p.add_argument("--half-kill", nargs=3, metavar=("程号", "上限", "脏页数"), required=True)
    a = p.parse_args()
    _程, _上, _脏 = a.half_kill
    _半写子进程入口(_程, int(_上), int(_脏))
