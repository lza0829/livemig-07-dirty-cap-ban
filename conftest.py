"""仓库根 conftest：无论从哪个目录启动 pytest，都把 backend/ 放上 sys.path。

这样 ``backend/tests`` 下的测试可以直接 ``import app...``，
也可以直接 ``import dirty_cap_gate``（backend 顶层兼容 shim）。
"""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
