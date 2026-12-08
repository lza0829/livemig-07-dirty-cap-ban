"""ring_count_row.py · 脏页环计数行读取（07-dirty-cap-ban）。

只负责「读计数」：把 ``脏页环`` 里本程最新一行计数，与 ``脏顶闸档`` 中
seed 写下的顶格上限拼成统一的计数行视图。本模块不做放行决策——闸在
``dirty_cap_gate.py``。

兼容三种导入位置：
* 包内：``app.modules.脏页顶格拒追.ring_count_row``
* backend 顶层 shim：``ring_count_row``
* 把本目录加入 sys.path 后直接 ``import ring_count_row``
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, asdict
from typing import Any

from app.db import connect, rows

__all__ = ["RingCountRow", "读计数", "读环计数", "read_ring_count"]


@dataclass
class RingCountRow:
    """脏页环计数行（读数视图）。

    ``脏页数`` 是环上当前计数；``上限`` 来自 seed 写入的顶格上限；
    ``顶格`` 即 脏页数 >= 上限（筐沿已满）；``外溢`` 即 脏页数 > 上限
    （袜子堆到筐沿外），页差帘字节估不得随外溢上涨。
    """

    程号: str
    脏页数: int
    上限: int | None
    顶格: bool
    外溢: bool
    环号: str | None = None
    迭代: int | None = None
    收敛: str | None = None
    来源: str = "脏页环计数行"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _读上限(con: sqlite3.Connection, 程号: str) -> int | None:
    try:
        r = con.execute(
            "SELECT 上限 FROM 脏顶闸档 WHERE 程号=?", (程号,)
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    return int(r["上限"]) if r is not None else None


def 读计数(con: sqlite3.Connection | None = None, 程号: str | None = None) -> RingCountRow | None:
    """读脏页环计数行。

    优先取 ``脏页环`` 表中本程最新快照（按 rowid，即最后写入的一行）；
    若环表尚无行（只 seed 了闸档），回退读 ``脏顶闸档.脏页数``。
    未播种任何顶格档时返回 ``None``。
    """
    own = con is None
    if own:
        con = connect()
    try:
        if 程号 is None:
            latest = rows(con, "SELECT 程号 FROM 脏页环 ORDER BY rowid DESC LIMIT 1")
            if latest:
                程号 = latest[0]["程号"]
            else:
                档 = rows(con, "SELECT 程号 FROM 脏顶闸档 ORDER BY 更新时间 DESC LIMIT 1")
                if not 档:
                    return None
                程号 = 档[0]["程号"]

        环 = rows(
            con,
            "SELECT 环号, 迭代, 脏页数, 收敛 FROM 脏页环 "
            "WHERE 程号=? ORDER BY rowid DESC LIMIT 1",
            (程号,),
        )
        上限 = _读上限(con, 程号)

        if 环:
            行 = 环[0]
            脏 = int(行["脏页数"])
            环号 = 行["环号"]
            迭代 = int(行["迭代"]) if 行["迭代"] is not None else None
            收敛 = 行["收敛"]
        else:
            档 = rows(con, "SELECT 脏页数, 环号, 迭代 FROM 脏顶闸档 WHERE 程号=?", (程号,))
            if not 档:
                return None
            脏 = int(档[0]["脏页数"])
            环号 = 档[0]["环号"]
            迭代 = int(档[0]["迭代"]) if 档[0]["迭代"] is not None else None
            收敛 = None

        顶格 = 上限 is not None and 脏 >= 上限
        外溢 = 上限 is not None and 脏 > 上限
        return RingCountRow(
            程号=程号,
            脏页数=脏,
            上限=上限,
            顶格=顶格,
            外溢=外溢,
            环号=环号,
            迭代=迭代,
            收敛=收敛,
        )
    finally:
        if own:
            con.close()


# 别名：英文标识符与中文函数名同指
读环计数 = 读计数
read_ring_count = 读计数
