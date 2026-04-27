"""
QQLog Web 应用
"""
from fastapi import FastAPI, Request, Query, HTTPException, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path
from typing import Optional
import json

from ..core import Config, QQMessageReader, ChatType

# 创建应用
app = FastAPI(title="QQLog", description="QQ NT 聊天记录查看工具")

# 全局配置和读取器
config: Optional[Config] = None
reader: Optional[QQMessageReader] = None

# 模板目录
TEMPLATES_DIR = Path(__file__).parent.parent / "web" / "templates"


def get_templates() -> Jinja2Templates:
    """获取模板实例（懒加载）"""
    return Jinja2Templates(directory=str(TEMPLATES_DIR))


def get_reader() -> QQMessageReader:
    """获取消息读取器"""
    global reader
    if not reader:
        raise HTTPException(status_code=500, detail="数据库未配置")
    return reader


def init_app(config_path: Optional[str] = None):
    """初始化应用"""
    global config, reader
    
    # 加载配置
    if config_path:
        config = Config.from_yaml(config_path)
    else:
        config = Config.from_yaml(Config.get_default_path())
    
    # 初始化读取器
    if config.db_path and config.db_key:
        reader = QQMessageReader(config.db_path, config.db_key)
    
    # 静态文件
    static_dir = Path(__file__).parent.parent / "web" / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    
    return app


# API 路由
from fastapi import APIRouter

api_router = APIRouter(prefix="/api")


@api_router.get("/contacts")
async def api_contacts(q: Optional[str] = None):
    """获取联系人列表"""
    rd = get_reader()
    contacts = rd.get_contacts()
    
    # 搜索过滤
    if q:
        q_lower = q.lower()
        contacts = [c for c in contacts if q_lower in c.name.lower() or q_lower in c.id]
    
    return {
        "success": True,
        "data": [
            {
                "id": c.id,
                "name": c.name,
                "type": c.type.value,
                "last_time": c.last_time,
                "last_time_str": c.last_time_str
            }
            for c in contacts
        ]
    }


@api_router.get("/messages/{peer_id}")
async def api_messages(
    peer_id: str,
    type: str = Query("private", pattern="^(private|group)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200)
):
    """获取聊天记录"""
    rd = get_reader()
    chat_type = ChatType.PRIVATE if type == "private" else ChatType.GROUP
    
    history = rd.get_messages(
        peer_id=peer_id,
        chat_type=chat_type,
        page=page,
        page_size=page_size
    )
    
    return {
        "success": True,
        "data": {
            "contact": {
                "id": history.contact.id,
                "name": history.contact.name,
                "type": history.contact.type.value
            },
            "messages": [
                {
                    "id": m.id,
                    "seq": m.seq,
                    "sender_id": m.sender_id,
                    "sender_name": m.sender_name,
                    "content": m.content,
                    "timestamp": m.timestamp,
                    "time_str": m.time_str,
                    "full_time_str": m.full_time_str,
                    "is_self": m.is_self
                }
                for m in history.messages
            ],
            "total": history.total,
            "page": history.page,
            "page_size": history.page_size,
            "total_pages": (history.total + history.page_size - 1) // history.page_size
        }
    }


@api_router.get("/search")
async def api_search(
    q: str = Query(..., min_length=1),
    type: Optional[str] = Query(None, pattern="^(private|group)$"),
    peer_id: Optional[str] = None
):
    """搜索消息"""
    rd = get_reader()
    
    chat_type = None
    if type == "private":
        chat_type = ChatType.PRIVATE
    elif type == "group":
        chat_type = ChatType.GROUP
    
    results = rd.search_messages(
        keyword=q,
        chat_type=chat_type,
        peer_id=peer_id
    )
    
    return {
        "success": True,
        "data": [
            {
                "message": {
                    "id": r.message.id,
                    "sender_id": r.message.sender_id,
                    "sender_name": r.message.sender_name,
                    "content": r.message.content,
                    "timestamp": r.message.timestamp,
                    "full_time_str": r.message.full_time_str,
                    "is_self": r.message.is_self
                },
                "contact_id": r.contact_id,
                "contact_type": r.contact_type.value,
                "highlight": r.highlight
            }
            for r in results
        ]
    }


@api_router.get("/groups/{group_id}/members")
async def api_group_members(group_id: str):
    """获取群成员列表"""
    rd = get_reader()
    members = rd.get_group_members(group_id)
    
    return {
        "success": True,
        "data": [
            {
                "uid": m.uid,
                "uin": m.uin,
                "name": m.name,
                "card": m.card
            }
            for m in members
        ]
    }


@api_router.get("/config")
async def api_get_config():
    """获取配置信息（不含密钥）"""
    global config
    if not config:
        return {"success": False, "error": "配置未加载"}
    
    return {
        "success": True,
        "data": {
            "db_path": config.db_path,
            "has_key": bool(config.db_key),
            "monitor_enabled": config.monitor_enabled,
            "theme": config.theme,
            "primary_color": config.primary_color
        }
    }


@api_router.post("/config")
async def api_update_config(request: Request):
    """更新配置"""
    global config, reader
    
    data = await request.json()
    
    if not config:
        config = Config()
    
    # 更新数据库路径
    if "db_path" in data:
        config.db_path = data["db_path"]
    
    # 更新密钥
    if "db_key" in data:
        config.db_key = data["db_key"]
    
    # 保存配置
    config.to_yaml(Config.get_default_path())
    
    # 重新初始化读取器
    if config.db_path and config.db_key:
        reader = QQMessageReader(config.db_path, config.db_key)
    
    return {"success": True}


app.include_router(api_router)


# 页面路由
@app.get("/", response_class=HTMLResponse)
async def page_index(request: Request):
    """首页"""
    return get_templates().TemplateResponse(request, "index.html")


@app.get("/chat/{peer_id}", response_class=HTMLResponse)
async def page_chat(request: Request, peer_id: str, type: str = "private"):
    """聊天页面"""
    return get_templates().TemplateResponse(request, "chat.html", {
        "peer_id": peer_id,
        "chat_type": type
    })


@app.get("/settings", response_class=HTMLResponse)
async def page_settings(request: Request):
    """设置页面"""
    return get_templates().TemplateResponse(request, "settings.html")
