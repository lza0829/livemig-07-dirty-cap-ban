# -*- coding: utf-8 -*-
"""test_脏顶接口.py · 脏顶闸 HTTP 面（/api/脏顶/...）端到端冒烟。

题目点名的四个行为测试在同目录四个中文测试文件里；本文件只验证
FastAPI 路由已挂载、五处对照与导出可经 HTTP 走通，且不影响主链。
"""
from __future__ import annotations

import os
import pathlib
import sys

import pytest
from fastapi.testclient import TestClient

BACKEND = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
ROOT = BACKEND.parent
os.environ.setdefault("预置目录", str(ROOT / "fixtures"))

from app.main import app  # noqa: E402
from app.seed import 初始化库  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path / "data"))
    monkeypatch.setenv("预置目录", str(ROOT / "fixtures"))
    初始化库()
    return TestClient(app)


def test_脏顶http现场全链路(client):
    r = client.post("/api/脏顶/seed", json={"程号": "程HTTP", "上限": 4, "脏页数": 4})
    assert r.status_code == 200 and r.json()["顶格"] is True

    st = client.get("/api/脏顶/状态?程号=程HTTP").json()
    assert st["一致"] is True
    assert st["迁程眉"]["顶格徽"] == "亮红"
    assert st["切轨窗"]["追赶灯"] == "灭"

    red = client.post("/api/脏顶/点追", json={"程号": "程HTTP"}).json()
    assert red["色"] == "红" and red["错码"] == "脏顶-顶格仍追"
    assert red["拒证"]["程号"] == "程HTTP" and red["拒证"]["脏页数"] == 4

    half = client.post("/api/脏顶/半写", json={"程号": "程HTTP"}).json()
    assert half["ok"] is False and half["残证"]["态"] == "半"
    assert client.post("/api/脏顶/清残", json={"程号": "程HTTP"}).json()["清掉半证"] == 1

    client.post("/api/脏顶/降脏", json={"程号": "程HTTP", "目标": 0})
    green = client.post("/api/脏顶/点追", json={"程号": "程HTTP"}).json()
    assert green["色"] == "绿" and green["态"] == "dirty_cap_ok"

    exported = client.get("/api/脏顶/导出?程号=程HTTP").json()
    assert all({"脏页数", "顶格证号", "程号"} <= set(row) for row in exported["rows"])
    assert exported["csv"].splitlines()[0].startswith("脏页数,顶格证号,程号")


def test_脏顶路由不影响主链(client):
    r = client.post("/api/零一主链")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert r.json()["迁成核"]["通过"] is True
    assert client.get("/api/健康").json()["ok"] is True
