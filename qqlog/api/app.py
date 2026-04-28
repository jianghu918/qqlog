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
from ..core.manager import get_manager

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
async def api_contacts(q: Optional[str] = None, format: str = Query("list", pattern="^(list|grouped)$")):
    """获取联系人列表
    
    format参数:
    - list: 返回扁平数组格式（首页使用）
    - grouped: 返回分组格式（AI对话页面使用）
    """
    rd = get_reader()
    contacts = rd.get_contacts()
    
    # 搜索过滤
    if q:
        q_lower = q.lower()
        contacts = [c for c in contacts if q_lower in c.name.lower() or q_lower in c.id]
    
    if format == "grouped":
        # 分组格式（AI对话页面）
        groups = []
        private = []
        
        for c in contacts:
            item = {
                "peer_id": c.id,
                "name": c.name,
                "last_time": c.last_time,
                "last_time_str": c.last_time_str
            }
            if c.type.value == "group":
                groups.append(item)
            else:
                private.append(item)
        
        return {
            "success": True,
            "groups": groups,
            "private": private
        }
    else:
        # 扁平数组格式（首页）
        data = [
            {
                "id": c.id,
                "name": c.name,
                "type": c.type.value,
                "last_time": c.last_time,
                "last_time_str": c.last_time_str
            }
            for c in contacts
        ]
        return {"success": True, "data": data}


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


# ============ AI配置管理 API ============

@api_router.get("/manager/config")
async def api_get_ai_config():
    """获取AI配置"""
    mgr = get_manager()
    ai_config = mgr.get_ai_config()
    return {"success": True, "data": ai_config.to_dict()}


@api_router.put("/manager/config")
async def api_update_ai_config(request: Request):
    """更新AI配置"""
    data = await request.json()
    mgr = get_manager()
    success = mgr.update_ai_config(**data)
    return {"success": success}


@api_router.get("/manager/index-status")
async def api_get_index_status():
    """获取索引状态"""
    mgr = get_manager()
    status = mgr.get_index_status()
    return {"success": True, "data": status.to_dict()}


@api_router.post("/manager/test-connectivity")
async def api_test_connectivity():
    """测试API连通性"""
    mgr = get_manager()
    result = mgr.test_connectivity()
    return result


@api_router.post("/manager/delete-index")
async def api_delete_index():
    """删除向量索引"""
    mgr = get_manager()
    result = mgr.delete_vector_index()
    return result


@api_router.post("/manager/rebuild-index")
async def api_rebuild_index(request: Request):
    """重建向量索引"""
    data = await request.json()
    from_start = data.get("from_start", False)
    
    mgr = get_manager()
    
    # 创建消息提供者函数
    def message_provider(offset: int, limit: int):
        """从 QQ 数据库获取消息"""
        try:
            rd = get_reader()
            # 获取所有消息（分页）
            # 这里需要扩展 QQMessageReader 来支持批量获取所有消息
            # 暂时返回空列表
            all_messages = rd.get_all_messages_for_index(offset, limit)
            return all_messages
        except Exception as e:
            print(f"获取消息失败: {e}")
            return []
    
    result = mgr.rebuild_vector_index(from_start, message_provider)
    return result


@api_router.get("/semantic-search")
async def api_semantic_search(
    q: str = Query(..., min_length=1),
    contact_ids: Optional[str] = Query(None),
    top_k: int = Query(20, ge=1, le=100),
    threshold: float = Query(0.55, ge=0, le=1)
):
    """语义搜索"""
    mgr = get_manager()
    
    # 解析 contact_ids
    cid_list = None
    if contact_ids:
        cid_list = [c.strip() for c in contact_ids.split(",") if c.strip()]
    
    results = mgr.semantic_search(
        query=q,
        contact_ids=cid_list,
        top_k=top_k,
        threshold=threshold
    )
    
    return {
        "success": True,
        "data": results,
        "total": len(results)
    }


# ============ AI对话 API ============

@api_router.post("/ai/chat")
async def api_ai_chat(request: Request):
    """AI对话接口"""
    from fastapi.responses import StreamingResponse
    import json
    import asyncio
    
    data = await request.json()
    message = data.get("message", "")
    model = data.get("model", "glm-5.1")
    search_config = data.get("config", {})
    
    # 提取检索配置
    time_window = search_config.get("time_window", 7)
    top_n = search_config.get("top_n", 20)
    selected_chat_ids = search_config.get("selected_chat_ids", [])
    threshold = search_config.get("threshold", 0.55)
    
    mgr = get_manager()
    ai_config = mgr.get_ai_config()
    
    if not ai_config.glm_api_key:
        return {"success": False, "error": "请先配置 GLM API Key"}
    
    async def generate_response():
        """生成流式响应"""
        try:
            import httpx
            from datetime import datetime, timedelta
            
            # 获取聊天记录作为上下文
            rd = get_reader()
            context_messages = []
            
            if selected_chat_ids:
                # 获取指定会话的消息
                raw_messages = rd.get_messages_for_ai(
                    peer_ids=selected_chat_ids,
                    time_window_days=time_window,
                    limit=top_n
                )
                
                # 格式化为上下文
                for msg in raw_messages[:top_n]:
                    peer_type = "群聊" if msg["peer_type"] == "group" else "私聊"
                    context_messages.append(
                        f"[{msg['time_str']}] {peer_type}\"{msg['peer_name']}\" - {msg['sender_name']}: {msg['content']}"
                    )
            
            # 构建系统提示
            if context_messages:
                chat_context = "\n".join(context_messages)
                system_prompt = f"""你是QQLog的AI助手，基于用户的QQ聊天记录提供智能问答服务。

当前检索配置:
- 时间窗口: {time_window}天
- 检索数量: {top_n}条
- 相似度阈值: {threshold}

以下是与用户问题相关的聊天记录:

{chat_context}

请基于以上聊天记录回答用户的问题。如果聊天记录中没有相关信息，请明确说明。
回答要简洁明了，使用中文。"""
            else:
                system_prompt = """你是QQLog的AI助手，基于用户的QQ聊天记录提供智能问答服务。
请用中文回答问题，回答要简洁明了。

当前没有检索到相关聊天记录，请根据你的知识回答用户问题，或提示用户配置检索范围。"""

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message}
            ]
            
            async with httpx.AsyncClient(timeout=60) as client:
                async with client.stream(
                    "POST",
                    f"{ai_config.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {ai_config.glm_api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": model,
                        "messages": messages,
                        "max_tokens": ai_config.chat_max_tokens,
                        "temperature": ai_config.chat_temperature,
                        "stream": True
                    }
                ) as response:
                    async for line in response.aiter_lines():
                        if line.startswith("data: "):
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                yield f"data: {json.dumps({'done': True})}\n\n"
                                break
                            try:
                                chunk = json.loads(data_str)
                                if chunk.get("choices") and chunk["choices"][0].get("delta", {}).get("content"):
                                    content = chunk["choices"][0]["delta"]["content"]
                                    yield f"data: {json.dumps({'content': content})}\n\n"
                            except:
                                pass
                            
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
    
    return StreamingResponse(generate_response(), media_type="text/event-stream")


# ============ AI对话历史 API ============

@api_router.get("/ai/conversations")
async def api_list_conversations(limit: int = 50):
    """获取对话列表"""
    mgr = get_manager()
    conversations = mgr.list_conversations(limit=limit)
    return {"success": True, "data": conversations}


@api_router.get("/ai/conversations/{conv_id}")
async def api_get_conversation(conv_id: str):
    """获取单个对话"""
    mgr = get_manager()
    conv = mgr.get_conversation(conv_id)
    if conv:
        return {"success": True, "data": conv}
    return {"success": False, "error": "对话不存在"}


@api_router.post("/ai/conversations")
async def api_save_conversation(request: Request):
    """保存对话"""
    data = await request.json()
    conv_id = data.get("id")
    title = data.get("title", "")
    messages = data.get("messages", [])
    
    if not conv_id:
        return {"success": False, "error": "缺少对话ID"}
    
    mgr = get_manager()
    mgr.save_conversation(conv_id, title, messages)
    return {"success": True}


@api_router.delete("/ai/conversations/{conv_id}")
async def api_delete_conversation(conv_id: str):
    """删除对话"""
    mgr = get_manager()
    mgr.delete_conversation(conv_id)
    return {"success": True}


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


@app.get("/manager", response_class=HTMLResponse)
async def page_manager(request: Request):
    """配置与索引管理页面"""
    return get_templates().TemplateResponse(request, "manager.html")


@app.get("/ai", response_class=HTMLResponse)
async def page_ai_chat(request: Request):
    """AI对话页面"""
    return get_templates().TemplateResponse(request, "ai-chat.html")


# 注册API路由（必须在所有路由定义之后）
app.include_router(api_router)
