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
    
    def get_all_messages_for_index(self, offset: int = 0, limit: int = 50) -> List[Dict[str, Any]]:
        """
        获取所有消息用于向量索引（分页）
        
        返回格式适合 VectorStore.add_messages():
            - id: 消息ID
            - content: 消息内容
            - sender_id: 发送者ID
            - sender_name: 发送者名称
            - timestamp: 时间戳
            - time_str: 时间字符串
            - contact_id: 联系人/群ID
            - contact_name: 联系人/群名称
            - contact_type: private/group
        """
        messages = []
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        
        # 获取群消息
        try:
            cursor.execute(f"""
                SELECT 
                    [{self.GROUP_MSG_COLUMNS['msg_id']}] as msg_id,
                    [{self.GROUP_MSG_COLUMNS['group_code']}] as group_code,
                    [{self.GROUP_MSG_COLUMNS['sender_uin']}] as sender_uin,
                    [{self.GROUP_MSG_COLUMNS['msg_time']}] as msg_time,
                    [{self.GROUP_MSG_COLUMNS['sender_card']}] as sender_card,
                    [{self.GROUP_MSG_COLUMNS['sender_nick']}] as sender_nick,
                    [{self.GROUP_MSG_COLUMNS['content']}] as content
                FROM group_msg_table
                ORDER BY [{self.GROUP_MSG_COLUMNS['msg_time']}] DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))
            
            for row in cursor.fetchall():
                msg_id, group_code, sender_uin, timestamp, card, nick, proto = row
                
                content = self._extract_text(proto) if proto else ""
                if not content.strip():
                    continue
                
                sender_name = card if card else nick or str(sender_uin) if sender_uin else "未知"
                group_name = self.get_group_name(str(group_code)) if group_code else f"群{group_code}"
                time_str = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S") if timestamp else ""
                
                messages.append({
                    "id": str(msg_id),
                    "content": content,
                    "sender_id": str(sender_uin) if sender_uin else "",
                    "sender_name": sender_name,
                    "timestamp": timestamp or 0,
                    "time_str": time_str,
                    "contact_id": str(group_code),
                    "contact_name": group_name,
                    "contact_type": "group"
                })
        except Exception as e:
            print(f"获取群消息失败: {e}")
        
        # 如果群消息不足 limit，补充私聊消息
        if len(messages) < limit:
            remaining = limit - len(messages)
            c2c_offset = max(0, offset - self._get_group_msg_count())
            
            try:
                cursor.execute(f"""
                    SELECT 
                        [{self.C2C_MSG_COLUMNS['msg_id']}] as msg_id,
                        [{self.C2C_MSG_COLUMNS['peer_uin']}] as peer_uin,
                        [{self.C2C_MSG_COLUMNS['sender_uin']}] as sender_uin,
                        [{self.C2C_MSG_COLUMNS['msg_time']}] as msg_time,
                        [{self.C2C_MSG_COLUMNS['sender_nick']}] as sender_nick,
                        [{self.C2C_MSG_COLUMNS['content']}] as content
                    FROM c2c_msg_table
                    ORDER BY [{self.C2C_MSG_COLUMNS['msg_time']}] DESC
                    LIMIT ? OFFSET ?
                """, (remaining, c2c_offset))
                
                for row in cursor.fetchall():
                    msg_id, peer_uin, sender_uin, timestamp, nick, proto = row
                    
                    content = self._extract_text(proto) if proto else ""
                    if not content.strip():
                        continue
                    
                    sender_name = nick if nick else str(sender_uin) if sender_uin else "未知"
                    peer_name = self.get_user_name(str(peer_uin)) if peer_uin else str(peer_uin)
                    time_str = datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S") if timestamp else ""
                    
                    messages.append({
                        "id": str(msg_id),
                        "content": content,
                        "sender_id": str(sender_uin) if sender_uin else "",
                        "sender_name": sender_name,
                        "timestamp": timestamp or 0,
                        "time_str": time_str,
                        "contact_id": str(peer_uin),
                        "contact_name": peer_name,
                        "contact_type": "private"
                    })
            except Exception as e:
                print(f"获取私聊消息失败: {e}")
        
        return messages
    
    def _get_group_msg_count(self) -> int:
        """获取群消息总数"""
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM group_msg_table")
            return cursor.fetchone()[0]
        except:
            return 0
    
    def get_total_msg_count(self) -> int:
        """获取消息总数"""
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        total = 0
        
        try:
            cursor.execute("SELECT COUNT(*) FROM group_msg_table")
            total += cursor.fetchone()[0]
        except:
            pass
        
        try:
            cursor.execute("SELECT COUNT(*) FROM c2c_msg_table")
            total += cursor.fetchone()[0]
        except:
            pass
        
        return total
    
    def get_messages_for_ai(
        self, 
        peer_ids: List[str], 
        time_window_days: int = 7,
        limit: int = 100
    ) -> List[dict]:
        """
        获取指定会话列表和时间窗口的消息，用于AI检索
        
        Args:
            peer_ids: 会话ID列表（群号或QQ号）
            time_window_days: 时间窗口（天）
            limit: 每个会话最大消息数
        
        Returns:
            消息列表，每个消息包含: peer_id, peer_name, sender_name, content, timestamp, time_str
        """
        from datetime import datetime, timedelta
        
        messages = []
        conn = self._get_msg_conn()
        cursor = conn.cursor()
        
        # 计算时间阈值
        if time_window_days > 0:
            time_threshold = int((datetime.now() - timedelta(days=time_window_days)).timestamp())
        else:
            time_threshold = 0
        
        # 获取群聊名称映射
        group_names = {}
        try:
            group_conn = self._get_group_conn()
            if group_conn:
                g_cursor = group_conn.cursor()
                g_cursor.execute("SELECT [60001], [60007] FROM group_detail_info_ver1")
                for row in g_cursor.fetchall():
                    group_names[str(row[0])] = row[1] or f"群{row[0]}"
        except:
            pass
        
        # 获取联系人名称映射
        contact_names = {}
        try:
            profile_conn = self._get_profile_conn()
            if profile_conn:
                p_cursor = profile_conn.cursor()
                p_cursor.execute("SELECT [1002], [20002], [20009] FROM profile_info_v6")
                for row in p_cursor.fetchall():
                    uin, nick, remark = row
                    contact_names[str(uin)] = remark or nick or str(uin)
        except:
            pass
        
        # 转换为int列表用于查询
        peer_ids_int = []
        for pid in peer_ids:
            try:
                peer_ids_int.append(int(pid))
            except:
                pass
        
        if not peer_ids_int:
            return messages
        
        # 查询群消息
        try:
            placeholders = ','.join('?' * len(peer_ids_int))
            cursor.execute(f"""
                SELECT 
                    [{self.GROUP_MSG_COLUMNS['group_code']}] as group_code,
                    [{self.GROUP_MSG_COLUMNS['sender_uin']}] as sender_uin,
                    [{self.GROUP_MSG_COLUMNS['msg_time']}] as msg_time,
                    [{self.GROUP_MSG_COLUMNS['sender_card']}] as sender_card,
                    [{self.GROUP_MSG_COLUMNS['sender_nick']}] as sender_nick,
                    [{self.GROUP_MSG_COLUMNS['content']}] as content
                FROM group_msg_table
                WHERE [{self.GROUP_MSG_COLUMNS['group_code']}] IN ({placeholders})
                  AND [{self.GROUP_MSG_COLUMNS['msg_time']}] >= ?
                ORDER BY [{self.GROUP_MSG_COLUMNS['msg_time']}] DESC
                LIMIT ?
            """, peer_ids_int + [time_threshold, limit * len(peer_ids_int)])
            
            for row in cursor.fetchall():
                group_code, sender_uin, timestamp, card, nick, proto = row
                content = self._extract_text(proto) if proto else ""
                
                if content.strip():  # 只保留有内容的消息
                    messages.append({
                        "peer_id": str(group_code),
                        "peer_name": group_names.get(str(group_code), f"群{group_code}"),
                        "peer_type": "group",
                        "sender_name": card or nick or str(sender_uin) or "未知",
                        "content": content,
                        "timestamp": timestamp,
                        "time_str": datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M") if timestamp else ""
                    })
        except Exception as e:
            print(f"获取群消息失败: {e}")
        
        # 查询私聊消息
        try:
            cursor.execute(f"""
                SELECT 
                    [{self.C2C_MSG_COLUMNS['peer_uin']}] as peer_uin,
                    [{self.C2C_MSG_COLUMNS['sender_uin']}] as sender_uin,
                    [{self.C2C_MSG_COLUMNS['msg_time']}] as msg_time,
                    [{self.C2C_MSG_COLUMNS['sender_nick']}] as sender_nick,
                    [{self.C2C_MSG_COLUMNS['content']}] as content
                FROM c2c_msg_table
                WHERE [{self.C2C_MSG_COLUMNS['peer_uin']}] IN ({placeholders})
                  AND [{self.C2C_MSG_COLUMNS['msg_time']}] >= ?
                ORDER BY [{self.C2C_MSG_COLUMNS['msg_time']}] DESC
                LIMIT ?
            """, peer_ids_int + [time_threshold, limit * len(peer_ids_int)])
            
            for row in cursor.fetchall():
                peer_uin, sender_uin, timestamp, nick, proto = row
                content = self._extract_text(proto) if proto else ""
                
                if content.strip():
                    messages.append({
                        "peer_id": str(peer_uin),
                        "peer_name": contact_names.get(str(peer_uin), str(peer_uin)),
                        "peer_type": "private",
                        "sender_name": nick or str(sender_uin) or "未知",
                        "content": content,
                        "timestamp": timestamp,
                        "time_str": datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M") if timestamp else ""
                    })
        except Exception as e:
            print(f"获取私聊消息失败: {e}")
        
        # 按时间排序
        messages.sort(key=lambda x: x["timestamp"], reverse=True)
        
        return messages[:limit * len(peer_ids_int)]
