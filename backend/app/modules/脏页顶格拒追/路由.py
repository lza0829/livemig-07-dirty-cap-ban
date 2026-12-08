# -*- coding: utf-8 -*-
"""脏页顶格拒追 · HTTP 路由（/api/脏顶/...）。

脚本与 pytest 直接调用 gate 函数；前端现场面板走这里。
注意：HTTP 的「半写」用进程内模拟（真杀只在 scripts/ 与 pytest 的
子进程探针里发生），绝不能在 uvicorn worker 里 os._exit。
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from . import dirty_cap_gate as gate

api = APIRouter(prefix="/api/脏顶", tags=["脏页顶格拒追"])


class Seed体(BaseModel):
    程号: str = "程001"
    上限: int = 16
    脏页数: int = 0
    当前脏页数: int | None = None


class 程号体(BaseModel):
    程号: str = "程001"


class 置脏体(BaseModel):
    程号: str = "程001"
    脏页数: int


class 降脏体(BaseModel):
    程号: str = "程001"
    减数: int | None = None
    目标: int | None = None
    脏页数: int | None = None


class 揭证体(BaseModel):
    证号: str | None = None
    程号: str | None = None


@api.get("/状态")
def 状态(程号: str = "程001"):
    """五处对照（脏页环/切轨窗/页差帘/迁程眉/迁成核）。"""
    return gate.五处对照(程号)


@api.get("/总览")
def 总览():
    return gate.总览()


@api.post("/seed")
def seed(body: Seed体):
    脏 = body.当前脏页数 if body.当前脏页数 is not None else body.脏页数
    return gate.seed(body.程号, body.上限, 脏)


@api.post("/灌脏")
def 灌脏(body: 程号体 = 程号体()):
    return gate.灌脏(body.程号)


@api.post("/置脏")
def 置脏(body: 置脏体):
    return gate.置脏页数(body.程号, body.脏页数)


@api.post("/降脏")
def 降脏(body: 降脏体):
    return gate.降脏(body.程号, body.减数, body.目标, 脏页数=body.脏页数)


@api.post("/点追")
def 点追(body: 程号体 = 程号体()):
    return gate.点追(body.程号)


@api.post("/半写")
def 半写(body: 程号体 = 程号体()):
    """进程内制造半写残证（不杀 web 进程），回传残证与错码。"""
    try:
        gate.半写拒证(body.程号, 真杀=False)
        return {"ok": True, "msg": "半写已落下（未触发杀进程）"}
    except gate.DirtyCapHalfWriteError as e:
        return {
            "ok": False,
            "错码": e.错码,
            "err": str(e),
            "残证": e.payload.get("拒证"),
            "msg": "拒证写到半盏灯：残证已留，追赶灯停半；请调 /清残 收口",
        }


@api.post("/清残")
def 清残(body: 程号体 = 程号体()):
    return gate.清残(body.程号)


@api.post("/揭证")
def 揭证(body: 揭证体):
    return gate.揭证(证号=body.证号, 程号=body.程号)


@api.get("/拒证")
def 拒证(程号: str | None = None, 证号: str | None = None):
    return gate.读拒证(证号=证号, 程号=程号)


@api.get("/导出")
def 导出(程号: str | None = None):
    return {"rows": gate.导出(程号), "csv": gate.导出CSV文本(程号)}


@api.get("/计数")
def 计数(程号: str | None = None):
    return gate.导出脏页计数(程号)
