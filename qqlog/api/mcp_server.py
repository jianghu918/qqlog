"""
QQLog MCP Server
供 Hermes 调用的 MCP 接口
"""
from fastmcp import FastMCP
from typing import Optional, List
from pathlib import Path

from ..core import Config, QQMessageReader, ChatType

# 创建 MCP 服务
mcp = FastMCP("QQLog")

# 全局配置和读取器
_config: Optional[Config] = None
_reader: Optional[QQMessageReader] = None


def init_mcp(config_path: Optional[str] = None):
    """初始化 MCP 服务"""
    global _config, _reader
    
    if config_path:
        _config = Config.from_yaml(config_path)
    else:
        _config = Config.from_yaml(Config.get_default_path())
    
    if _config.db_path and _config.db_key:
        _reader = QQMessageReader(_config.db_path, _config.db_key)
    
    return mcp


def _get_reader() -> QQMessageReader:
    """获取消息读取器"""
    if not _reader:
        raise RuntimeError("数据库未配置，请先在设置页面配置数据库路径和密钥")
    return _reader


# ==================== MCP 工具 ====================

@mcp.tool()
def get_contacts(type: Optional[str] = None) -> List[dict]:
    """
    获取联系人列表（私聊和群聊）
    
    Args:
        type: 可选，"private" 或 "group"，不传则返回全部
    
    Returns:
        联系人列表，每项包含 id, name, type, last_time
    """
    reader = _get_reader()
    contacts = reader.get_contacts(refresh=True)
    
    if type:
        chat_type = ChatType.PRIVATE if type == "private" else ChatType.GROUP
        contacts = [c for c in contacts if c.type == chat_type]
    
    return [
        {
            "id": c.id,
            "name": c.name,
            "type": c.type.value,
            "last_time": c.last_time_str
        }
        for c in contacts
    ]


@mcp.tool()
def get_messages(
    peer_id: str,
    type: str = "private",
    page: int = 1,
    page_size: int = 50,
    start_time: Optional[int] = None,
    end_time: Optional[int] = None
) -> dict:
    """
    获取聊天记录
    
    Args:
        peer_id: QQ号或群号
        type: "private" 或 "group"
        page: 页码，从1开始
        page_size: 每页条数，默认50
        start_time: 开始时间戳（毫秒），可选
        end_time: 结束时间戳（毫秒），可选
    
    Returns:
        联系人信息和消息列表
    """
    reader = _get_reader()
    chat_type = ChatType.PRIVATE if type == "private" else ChatType.GROUP
    
    history = reader.get_messages(
        peer_id=peer_id,
        chat_type=chat_type,
        page=page,
        page_size=page_size,
        start_time=start_time,
        end_time=end_time
    )
    
    return {
        "contact": {
            "id": history.contact.id,
            "name": history.contact.name,
            "type": history.contact.type.value
        },
        "messages": [
            {
                "sender": m.sender_name or ("我" if m.is_self else m.sender_id),
                "content": m.content,
                "time": m.full_time_str,
                "is_self": m.is_self
            }
            for m in history.messages
        ],
        "total": history.total,
        "page": page,
        "total_pages": (history.total + page_size - 1) // page_size
    }


@mcp.tool()
def search_messages(
    keyword: str,
    type: Optional[str] = None,
    peer_id: Optional[str] = None,
    limit: int = 20
) -> List[dict]:
    """
    搜索消息
    
    Args:
        keyword: 搜索关键词
        type: 可选，"private" 或 "group"
        peer_id: 可选，指定联系人ID
        limit: 返回条数，默认20
    
    Returns:
        搜索结果列表
    """
    reader = _get_reader()
    
    chat_type = None
    if type == "private":
        chat_type = ChatType.PRIVATE
    elif type == "group":
        chat_type = ChatType.GROUP
    
    results = reader.search_messages(
        keyword=keyword,
        chat_type=chat_type,
        peer_id=peer_id,
        page_size=limit
    )
    
    return [
        {
            "peer_id": r.message.peer_id,
            "peer_type": r.message.type.value,
            "sender": r.message.sender_name or r.message.sender_id,
            "content": r.message.content,
            "time": r.message.full_time_str,
            "highlight": r.highlight
        }
        for r in results
    ]


@mcp.tool()
def get_group_members(group_id: str) -> List[dict]:
    """
    获取群成员列表
    
    Args:
        group_id: 群号
    
    Returns:
        群成员列表
    """
    reader = _get_reader()
    members = reader.get_group_members(group_id)
    
    return [
        {
            "user_id": m.user_id,
            "nickname": m.nickname,
            "card": m.card,
            "display_name": m.display_name,
            "role": m.role  # owner/admin/member
        }
        for m in members
    ]


@mcp.tool()
def get_recent_chats(hours: int = 24) -> List[dict]:
    """
    获取最近活跃的聊天（按时间排序）
    
    Args:
        hours: 时间范围（小时），默认24小时
    
    Returns:
        最近聊天列表
    """
    reader = _get_reader()
    contacts = reader.get_contacts(refresh=True)
    
    import time
    cutoff = int(time.time() * 1000) - hours * 3600 * 1000
    
    recent = [c for c in contacts if c.last_time and c.last_time >= cutoff]
    recent.sort(key=lambda x: x.last_time or 0, reverse=True)
    
    return [
        {
            "id": c.id,
            "name": c.name,
            "type": c.type.value,
            "last_time": c.last_time_str
        }
        for c in recent
    ]
