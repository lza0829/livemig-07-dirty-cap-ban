"""顶层兼容 shim：``import cut_cap_slot`` → 功能包实现。"""
from app.modules.脏页顶格拒追.cut_cap_slot import *  # noqa: F401,F403
from app.modules.脏页顶格拒追.cut_cap_slot import (  # noqa: F401
    CutCapSlot,
    read_cap_slot,
    读顶格位,
    读顶位,
)
