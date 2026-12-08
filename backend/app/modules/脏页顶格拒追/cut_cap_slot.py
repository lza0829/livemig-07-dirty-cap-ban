"""cut_cap_slot.py · 切轨窗顶格位读取（07-dirty-cap-ban）。

只负责「读顶格位」：读 ``切顶格位``（闸维护的切轨窗顶格槽），并对照
核心表 ``切轨窗`` 最新一行，拼成统一的顶格位视图。闸 ``dirty_cap_gate``
拿它与 ``ring_count_row`` 的计数行对拍。

同 ring_count_row，兼容包内 / backend 顶层 shim / 目录直导入三种位置。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, asdict
from typing import Any

from app.db import connect, rows

__all__ = ["CutCapSlot", "读顶格位", "读顶位", "read_cap_slot"]


@dataclass
class CutCapSlot:
    """切轨窗顶格位读数视图。

    ``顶格位`` 为槽内 0/1 旗标（1 = 切轨窗侧认定已顶格）；
    ``放追`` 为切轨窗是否仍在放行追赶；``追赶灯`` 为 '亮'/'灭'。
    """

    程号: str
    顶格位: int
    顶格: bool
    放追: bool
    追赶灯: str
    灯色: str
    窗号: str | None = None
    窗态: str | None = None
    同步脏页数: int | None = None
    来源: str = "切轨窗顶格位"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _最新切轨窗(con: sqlite3.Connection, 程号: str) -> dict | None:
    窗 = rows(
        con,
        "SELECT 窗号, 态 FROM 切轨窗 WHERE 程号=? ORDER BY rowid DESC LIMIT 1",
        (程号,),
    )
    return 窗[0] if 窗 else None


def 读顶格位(con: sqlite3.Connection | None = None, 程号: str | None = None) -> CutCapSlot | None:
    """读切轨窗顶格位。

    优先读闸表 ``切顶格位``；该表/该行不存在时回退 ``脏顶闸档`` 的
    顶格位/放追/灯列（seed 后即有）。都没有则返回 ``None``。
    """
    own = con is None
    if own:
        con = connect()
    try:
        if 程号 is None:
            槽 = rows(con, "SELECT 程号 FROM 切顶格位 ORDER BY rowid DESC LIMIT 1")
            if not 槽:
                档 = rows(con, "SELECT 程号 FROM 脏顶闸档 ORDER BY 更新时间 DESC LIMIT 1")
                if not 档:
                    return None
                程号 = 档[0]["程号"]
            else:
                程号 = 槽[0]["程号"]

        槽行 = None
        try:
            槽 = rows(con, "SELECT * FROM 切顶格位 WHERE 程号=?", (程号,))
            if 槽:
                槽行 = 槽[0]
        except sqlite3.OperationalError:
            槽行 = None

        窗 = _最新切轨窗(con, 程号)

        if 槽行 is not None:
            顶格位 = int(槽行["顶格位"])
            放追 = bool(int(槽行["放追"]))
            灯 = str(槽行["追赶灯"])
            灯色 = str(槽行["灯色"] or "无")
            窗号 = 槽行["窗号"] or (窗["窗号"] if 窗 else None)
            同步脏 = 槽行["同步脏页数"]
        else:
            档 = rows(con, "SELECT * FROM 脏顶闸档 WHERE 程号=?", (程号,))
            if not 档:
                return None
            档行 = 档[0]
            顶格位 = int(档行["顶格位"])
            放追 = bool(int(档行["放追"]))
            灯 = str(档行["追赶灯"])
            灯色 = str(档行["灯色"] or "无")
            窗号 = 档行["窗号"] or (窗["窗号"] if 窗 else None)
            同步脏 = 档行["脏页数"]

        return CutCapSlot(
            程号=程号,
            顶格位=顶格位,
            顶格=顶格位 == 1,
            放追=放追,
            追赶灯=灯,
            灯色=灯色,
            窗号=窗号,
            窗态=窗["态"] if 窗 else None,
            同步脏页数=int(同步脏) if 同步脏 is not None else None,
        )
    finally:
        if own:
            con.close()


# 别名
读顶位 = 读顶格位
read_cap_slot = 读顶格位
