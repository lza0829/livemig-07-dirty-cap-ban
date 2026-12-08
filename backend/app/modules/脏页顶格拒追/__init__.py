"""脏页顶格拒追 · livemig 07-dirty-cap-ban。

空桩已落地为脏页顶格闸：

* :mod:`dirty_cap_gate` —— 闸本体（seed / 点追 / 拒证 / 半写 / 清残 / 揭证 / 导出 / 五处对照）
* :mod:`ring_count_row` —— 脏页环计数行读取
* :mod:`cut_cap_slot` —— 切轨窗顶格位读取

铁律：脏页顶格后禁止再追；顶格拒证留程号、脏页数、顶格证号；
环与窗两路对拍，一边顶满一边放行即 ``脏顶-顶格仍追``，失败闭。
"""
from __future__ import annotations

from . import cut_cap_slot, dirty_cap_gate, ring_count_row
from .dirty_cap_gate import (
    EXIT_HALF_KILL,
    DDL,
    DirtyCapError,
    DirtyCapGate,
    DirtyCapHalfWriteError,
    DirtyCapTornError,
    dirty_cap_ok,
    dirty_cap_torn,
    五处对照,
    对拍,
    导出,
    导出CSV,
    导出CSV文本,
    导出脏页计数,
    半写拒证,
    揭证,
    揭净,
    灌脏,
    点追,
    清残,
    置脏页数,
    降脏,
    读拒证,
    最新有效拒证,
    总览,
    写拒证,
    闸判,
    脏顶闸,
    seed,
    seed_脏顶,
    错码_半写残证,
    错码_顶格仍追,
    错码_无证仍追,
)
from .cut_cap_slot import CutCapSlot, 读顶格位, 读顶位
from .ring_count_row import RingCountRow, 读计数, 读环计数

__all__ = [
    "dirty_cap_gate",
    "ring_count_row",
    "cut_cap_slot",
    "dirty_cap_ok",
    "dirty_cap_torn",
    "错码_顶格仍追",
    "错码_半写残证",
    "错码_无证仍追",
    "EXIT_HALF_KILL",
    "DDL",
    "DirtyCapError",
    "DirtyCapTornError",
    "DirtyCapHalfWriteError",
    "DirtyCapGate",
    "脏顶闸",
    "RingCountRow",
    "CutCapSlot",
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
    "读计数",
    "读环计数",
    "读顶格位",
    "读顶位",
]
