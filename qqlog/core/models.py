"""
数据模型定义
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List
from enum import Enum


class ChatType(Enum):
    PRIVATE = "private"  # 私聊
    GROUP = "group"      # 群聊


@dataclass
class Contact:
    """联系人/群"""
    id: str                              # QQ号/群号
    name: str                            # 昵称/群名
    type: ChatType                       # 类型
    avatar: Optional[str] = None         # 头像路径
    remark: Optional[str] = None         # 备注
    last_message: Optional[str] = None   # 最后一条消息
    last_time: Optional[int] = None      # 最后消息时间戳
    
    @property
    def last_time_str(self) -> str:
        if not self.last_time:
            return ""
        # 判断是秒级还是毫秒级
        ts = self.last_time if self.last_time > 1e9 else self.last_time * 1000
        ts_sec = ts / 1000
        dt = datetime.fromtimestamp(ts_sec)
        now = datetime.now()
        if dt.date() == now.date():
            return dt.strftime("%H:%M")
        elif (now - dt).days < 7:
            return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][dt.weekday()]
        else:
            return dt.strftime("%m-%d")


@dataclass
class Message:
    """消息"""
    id: int                                        # 消息ID
    sender_id: str                                 # 发送者QQ号
    seq: int = 0                                   # 序号
    sender_name: Optional[str] = None              # 发送者昵称
    content: Optional[str] = None                  # 消息内容
    timestamp: int = 0                             # 时间戳(秒)
    is_self: bool = False                          # 是否自己发送
    msg_type: int = 0                              # 消息类型
    sub_msg_type: int = 0                          # 子消息类型
    
    @property
    def time_str(self) -> str:
        if not self.timestamp:
            return ""
        # 判断是秒级还是毫秒级
        ts_sec = self.timestamp if self.timestamp < 1e10 else self.timestamp / 1000
        dt = datetime.fromtimestamp(ts_sec)
        return dt.strftime("%H:%M")
    
    @property
    def full_time_str(self) -> str:
        if not self.timestamp:
            return ""
        ts_sec = self.timestamp if self.timestamp < 1e10 else self.timestamp / 1000
        dt = datetime.fromtimestamp(ts_sec)
        return dt.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class GroupMember:
    """群成员"""
    uid: str                              # nt_uid
    uin: str                              # QQ号
    name: str                             # 昵称/群名片
    card: str = ""                        # 群名片
    role: str = "member"                  # 角色: owner/admin/member
    
    @property
    def display_name(self) -> str:
        return self.card or self.name


@dataclass
class SearchResult:
    """搜索结果"""
    message: Message
    contact_id: str = ""                  # 联系人ID
    contact_type: ChatType = ChatType.GROUP  # 联系人类型
    highlight: str = ""                   # 高亮内容


@dataclass  
class ChatHistory:
    """聊天记录"""
    contact: Contact
    messages: List[Message] = field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 50
