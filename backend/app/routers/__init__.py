"""业务路由汇总：通用资源路由和空档补台专项路由。"""
from __future__ import annotations

from app.routers import cover, resource

# 专项路由模块先注册，避免 /api/cover-workflow/... 被通用 /api/{module} 语义混淆。
ROUTERS = [cover, resource]
