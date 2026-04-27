"""
消息查询模块

根据 QQDecrypt 文档更新列映射：
https://qqbackup.github.io/QQDecrypt/view/db_file_analysis/nt_msg.db.html
"""
from typing import List, Optional, Dict, Any
from datetime import datetime
from pathlib import Path

from .models import Message, Contact, ChatType, GroupMember, ChatHistory, SearchResult
from .decrypt import QQDecryptor


class QQMessageReader:
    """QQ NT 消息读取器"""
    
    # 列名映射 - 根据 QQDecrypt 文档
    # group_msg_table 列映射
    GROUP_MSG_COLUMNS = {
        'msg_id': 40001,        # 消息ID，唯一
        'msg_random': 40002,    # 消息随机值，用于去重
        'msg_seq': 40003,       # 群聊消息序号，递增
        'chat_type': 40010,     # 聊天类型：1私聊, 2群聊, 4频道
        'msg_type': 40011,      # 消息类型
        'sub_msg_type': 40012,  # pb消息类型
        'send_type': 40013,     # 0=别人发, 1=本机发, 2=其他客户端
        'sender_uid': 40020,    # 发送者 nt_uid
        'peer_uid': 40021,      # 会话ID
        'group_code': 40027,    # 群号 (int)
        'group_code2': 40030,   # 群号 (int, 备用)
        'sender_uin': 40033,    # 发送者QQ号
        'send_status': 40041,   # 发送状态
        'msg_time': 40050,      # 时间戳（秒）
        'sender_card': 40090,   # 发送者群名片
        'sender_nick': 40093,   # 发送者昵称
        'content': 40800,       # protobuf 消息内容
        'ext_content': 40900,   # 扩展内容（转发/引用）
    }
    
    # c2c_msg_table 列映射
    C2C_MSG_COLUMNS = {
        'msg_id': 40001,
        'msg_random': 40002,
        'msg_seq': 40003,
        'chat_type': 40010,
        'msg_type': 40011,
        'sub_msg_type': 40012,
        'send_type': 40013,
        'sender_uid': 40020,
        'peer_uid': 40021,
        'peer_uin': 40030,      # 对方QQ号
        'sender_uin': 40033,    # 发送者QQ号
        'msg_time': 40050,      # 时间戳（秒）
        'sender_nick': 40093,   # 发送者昵称或备注
        'content': 40800,       # protobuf 消息内容
    }
    
    # recent_contact_v3_table 列映射
    RECENT_CONTACT_COLUMNS = {
        'chat_type': 40010,
        'peer_uid': 40021,      # 群号或 nt_uid
        'peer_uin': 40030,      # 私聊对象QQ号
        'last_time': 40050,     # 最后消息时间戳（秒）
        'source': 40094,        # 群名/来源
        'sender_nick': 40093,   # 昵称
        'sender_card': 40090,   # 群名片
    }
    
    def __init__(self, db_path: str, db_key: str):
        self.db_path = db_path
        self.db_key = db_key
        self._decryptor = None
        self._msg_conn = None
        self._profile_conn = None
        self._group_conn = None
    
    def _get_msg_conn(self):
        """获取消息数据库连接"""
        if self._msg_conn is None:
            msg_db = Path(self.db_path) / "nt_msg.db"
            self._decryptor = QQDecryptor(str(msg_db), self.db_key)
            self._msg_conn = self._decryptor.get_connection()
        return self._msg_conn
    
    def _get_profile_conn(self):
        """获取用户信息数据库连接"""
        if self._profile_conn is None:
            profile_db = Path(self.db_path) / "profile_info.db"
            if profile_db.exists():
                decryptor = QQDecryptor(str(profile_db), self.db_key)
                self._profile_conn = decryptor.get_connection()
        return self._profile_conn
    
    def _get_group_conn(self):
        """获取群信息数据库连接"""
        if self._group_conn is None:
            group_db = Path(self.db_path) / "group_info.db"
            if group_db.exists():
                decryptor = QQDecryptor(str(group_db), self.db_key)
                self._group_conn = decryptor.get_connection()
        return self._group_conn
    
    def close(self):
        """关闭数据库连接"""
        if self._decryptor:
            self._decryptor.close()
    
    def _decode_varint(self, data: bytes, pos: int) -> tuple:
        """解码 protobuf varint"""
        result = 0
        shift = 0
        while pos < len(data):
            b = data[pos]
            result |= (b & 0x7f) << shift
            pos += 1
            if not (b & 0x80):
                break
            shift += 7
        return result, pos
    
    def _parse_protobuf(self, data: bytes, max_depth: int = 3, depth: int = 0) -> list:
        """递归解析 protobuf，提取文本"""
        results = []
        pos = 0
        while pos < len(data) - 1:
            try:
                tag, pos = self._decode_varint(data, pos)
                field_num = tag >> 3
                wire_type = tag & 0x7
                
                if wire_type == 0:  # varint
                    val, pos = self._decode_varint(data, pos)
                elif wire_type == 2:  # length-delimited
                    length, pos = self._decode_varint(data, pos)
                    value = data[pos:pos+length]
                    pos += length
                    try:
                        text = value.decode('utf-8')
                        if len(text) > 1 and all(c.isprintable() or c in '\n\t ' for c in text):
                            results.append(text)
                        elif depth < max_depth:
                            nested = self._parse_protobuf(value, max_depth, depth + 1)
                            results.extend(nested)
                    except:
                        if depth < max_depth:
                            nested = self._parse_protobuf(value, max_depth, depth + 1)
                            results.extend(nested)
                elif wire_type == 1:
                    pos += 8
                elif wire_type == 5:
                    pos += 4
                else:
                    break
            except:
                break
        return results
    
    def _extract_text(self, proto_data: bytes) -> str:
        """从 protobuf 中提取文本"""
        if not proto_data:
            return ""
        texts = self._parse_protobuf(proto_data)
        return ' '.join(texts) if texts else ""
    
    def get_contacts(self) -> List[Contact]:
        """获取所有联系人（群聊和私聊）"""
        contacts = []
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        
        try:
            # 从 recent_contact_v3_table 获取最近联系人
            # 40010: 类型 (chatType)
            # 40021: ID (群号字符串 或 nt_uid)
            # 40050: 最后消息时间戳（秒）
            # 40094: 群名/来源
            cursor.execute(f"""
                SELECT 
                    [{self.RECENT_CONTACT_COLUMNS['chat_type']}] as chat_type,
                    [{self.RECENT_CONTACT_COLUMNS['peer_uid']}] as peer_uid,
                    [{self.RECENT_CONTACT_COLUMNS['last_time']}] as last_time,
                    [{self.RECENT_CONTACT_COLUMNS['source']}] as source
                FROM recent_contact_v3_table
                WHERE [{self.RECENT_CONTACT_COLUMNS['chat_type']}] IN (1, 2)
                ORDER BY [{self.RECENT_CONTACT_COLUMNS['last_time']}] DESC
            """)
            
            for row in cursor.fetchall():
                chat_type_val, peer_uid, last_time, source = row
                
                # 判断类型
                if chat_type_val == 2:  # 群聊
                    contact_type = ChatType.GROUP
                    # peer_uid 是群号（字符串）
                    contact_id = str(peer_uid) if peer_uid else ""
                    name = source or f"群{contact_id}"
                elif chat_type_val == 1:  # 私聊
                    contact_type = ChatType.PRIVATE
                    contact_id = str(peer_uid) if peer_uid else ""
                    name = source or contact_id
                else:
                    continue
                
                if contact_id:
                    contacts.append(Contact(
                        id=contact_id,
                        name=name,
                        type=contact_type,
                        last_time=last_time
                    ))
        
        except Exception as e:
            print(f"获取联系人失败: {e}")
        
        return contacts
    
    def get_messages(self, peer_id: str, chat_type: ChatType, 
                     page: int = 1, page_size: int = 50) -> ChatHistory:
        """获取聊天记录"""
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        
        if chat_type == ChatType.GROUP:
            return self._get_group_messages(cursor, peer_id, page, page_size)
        else:
            return self._get_c2c_messages(cursor, peer_id, page, page_size)
    
    def _get_group_messages(self, cursor, group_id: str, page: int, page_size: int) -> ChatHistory:
        """获取群聊消息"""
        offset = (page - 1) * page_size
        messages = []
        
        try:
            # 使用 40027 (group_code) 作为群号
            # 获取总数
            cursor.execute(f"""
                SELECT COUNT(*) FROM group_msg_table
                WHERE [{self.GROUP_MSG_COLUMNS['group_code']}] = ?
            """, (int(group_id),))
            total = cursor.fetchone()[0]
            
            # 获取消息
            # 40001: msgId, 40003: msgSeq, 40027: groupCode, 40033: senderUin
            # 40050: msgTime, 40090: senderCard, 40093: senderNick, 40800: content
            cursor.execute(f"""
                SELECT 
                    [{self.GROUP_MSG_COLUMNS['msg_id']}] as msg_id,
                    [{self.GROUP_MSG_COLUMNS['msg_seq']}] as msg_seq,
                    [{self.GROUP_MSG_COLUMNS['group_code']}] as group_code,
                    [{self.GROUP_MSG_COLUMNS['sender_uin']}] as sender_uin,
                    [{self.GROUP_MSG_COLUMNS['msg_time']}] as msg_time,
                    [{self.GROUP_MSG_COLUMNS['sender_card']}] as sender_card,
                    [{self.GROUP_MSG_COLUMNS['sender_nick']}] as sender_nick,
                    [{self.GROUP_MSG_COLUMNS['content']}] as content
                FROM group_msg_table
                WHERE [{self.GROUP_MSG_COLUMNS['group_code']}] = ?
                ORDER BY [{self.GROUP_MSG_COLUMNS['msg_time']}] DESC
                LIMIT ? OFFSET ?
            """, (int(group_id), page_size, offset))
            
            for row in cursor.fetchall():
                msg_id, seq, group_code, sender_uin, timestamp, card, nick, proto = row
                
                # 优先使用群名片，其次昵称
                sender_name = card if card else nick or str(sender_uin) if sender_uin else "未知"
                
                # 从 protobuf 提取文本
                content = self._extract_text(proto) if proto else ""
                
                messages.append(Message(
                    id=msg_id,
                    seq=seq,
                    sender_id=str(sender_uin) if sender_uin else "",
                    sender_name=sender_name,
                    content=content,
                    timestamp=timestamp,
                    is_self=False  # TODO: 需要本机 QQ 号判断
                ))
        
        except Exception as e:
            print(f"获取群消息失败: {e}")
            total = 0
        
        contact = Contact(id=group_id, name=f"群{group_id}", type=ChatType.GROUP)
        return ChatHistory(contact=contact, messages=messages, total=total, 
                          page=page, page_size=page_size)
    
    def _get_c2c_messages(self, cursor, peer_id: str, page: int, page_size: int) -> ChatHistory:
        """获取私聊消息"""
        offset = (page - 1) * page_size
        messages = []
        
        try:
            # 获取总数
            cursor.execute(f"""
                SELECT COUNT(*) FROM c2c_msg_table
                WHERE [{self.C2C_MSG_COLUMNS['peer_uin']}] = ?
            """, (int(peer_id),))
            total = cursor.fetchone()[0]
            
            # 获取消息
            cursor.execute(f"""
                SELECT 
                    [{self.C2C_MSG_COLUMNS['msg_id']}] as msg_id,
                    [{self.C2C_MSG_COLUMNS['msg_seq']}] as msg_seq,
                    [{self.C2C_MSG_COLUMNS['peer_uin']}] as peer_uin,
                    [{self.C2C_MSG_COLUMNS['sender_uin']}] as sender_uin,
                    [{self.C2C_MSG_COLUMNS['msg_time']}] as msg_time,
                    [{self.C2C_MSG_COLUMNS['sender_nick']}] as sender_nick,
                    [{self.C2C_MSG_COLUMNS['content']}] as content
                FROM c2c_msg_table
                WHERE [{self.C2C_MSG_COLUMNS['peer_uin']}] = ?
                ORDER BY [{self.C2C_MSG_COLUMNS['msg_time']}] DESC
                LIMIT ? OFFSET ?
            """, (int(peer_id), page_size, offset))
            
            for row in cursor.fetchall():
                msg_id, seq, peer_uin, sender_uin, timestamp, nick, proto = row
                
                sender_name = nick if nick else str(sender_uin) if sender_uin else "未知"
                content = self._extract_text(proto) if proto else ""
                
                messages.append(Message(
                    id=msg_id,
                    seq=seq,
                    sender_id=str(sender_uin) if sender_uin else "",
                    sender_name=sender_name,
                    content=content,
                    timestamp=timestamp,
                    is_self=False
                ))
        
        except Exception as e:
            print(f"获取私聊消息失败: {e}")
            total = 0
        
        contact = Contact(id=peer_id, name=f"用户{peer_id}", type=ChatType.PRIVATE)
        return ChatHistory(contact=contact, messages=messages, total=total,
                          page=page, page_size=page_size)
    
    def search_messages(self, keyword: str, peer_id: Optional[str] = None,
                        chat_type: Optional[ChatType] = None) -> List[SearchResult]:
        """搜索消息"""
        results = []
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        
        # 搜索群消息
        try:
            cursor.execute(f"""
                SELECT 
                    [{self.GROUP_MSG_COLUMNS['msg_id']}] as msg_id,
                    [{self.GROUP_MSG_COLUMNS['group_code']}] as group_code,
                    [{self.GROUP_MSG_COLUMNS['sender_uin']}] as sender_uin,
                    [{self.GROUP_MSG_COLUMNS['msg_time']}] as msg_time,
                    [{self.GROUP_MSG_COLUMNS['sender_card']}] as sender_card,
                    [{self.GROUP_MSG_COLUMNS['content']}] as content
                FROM group_msg_table
                ORDER BY [{self.GROUP_MSG_COLUMNS['msg_time']}] DESC
                LIMIT 1000
            """)
            
            for row in cursor.fetchall():
                msg_id, group_code, sender_uin, timestamp, card, proto = row
                content = self._extract_text(proto) if proto else ""
                
                if keyword.lower() in content.lower():
                    results.append(SearchResult(
                        message=Message(
                            id=msg_id,
                            sender_id=str(sender_uin) if sender_uin else "",
                            sender_name=card or str(sender_uin) or "未知",
                            content=content,
                            timestamp=timestamp
                        ),
                        contact_id=str(group_code),
                        contact_type=ChatType.GROUP,
                        highlight=content
                    ))
        
        except Exception as e:
            print(f"搜索群消息失败: {e}")
        
        return results
    
    def get_group_members(self, group_id: str) -> List[GroupMember]:
        """获取群成员列表"""
        members = []
        conn = self._get_group_conn()
        if not conn:
            return members
        
        cursor = conn.cursor()
        
        try:
            # group_member3 表：60001=群号, 1000=nt_uid, 1002=QQ号, 20002=昵称, 64003=群名片
            cursor.execute("""
                SELECT 
                    [1000] as nt_uid,
                    [1002] as uin,
                    [20002] as nick,
                    [64003] as card
                FROM group_member3
                WHERE [60001] = ?
                ORDER BY [64003], [20002]
            """, (int(group_id),))
            
            for row in cursor.fetchall():
                nt_uid, uin, nick, card = row
                members.append(GroupMember(
                    uid=nt_uid or "",
                    uin=str(uin) if uin else "",
                    name=card or nick or str(uin) or "未知",
                    card=card or ""
                ))
        
        except Exception as e:
            print(f"获取群成员失败: {e}")
        
        return members
    
    def get_group_name(self, group_id: str) -> str:
        """获取群名称"""
        conn = self._get_group_conn()
        if not conn:
            return f"群{group_id}"
        
        cursor = conn.cursor()
        
        try:
            # group_detail_info_ver1 表：60001=群号, 60007=群名
            cursor.execute("""
                SELECT [60007] FROM group_detail_info_ver1
                WHERE [60001] = ?
            """, (int(group_id),))
            row = cursor.fetchone()
            if row and row[0]:
                return row[0]
        except:
            pass
        
        return f"群{group_id}"
    
    def get_user_name(self, uin: str) -> str:
        """获取用户昵称"""
        conn = self._get_profile_conn()
        if not conn:
            return uin
        
        cursor = conn.cursor()
        
        try:
            # profile_info_v6 表：1002=QQ号, 20002=昵称, 20009=备注
            cursor.execute("""
                SELECT [20002], [20009] FROM profile_info_v6
                WHERE [1002] = ?
            """, (int(uin),))
            row = cursor.fetchone()
            if row:
                return row[1] or row[0] or uin  # 优先备注
        except:
            pass
        
        return uin
