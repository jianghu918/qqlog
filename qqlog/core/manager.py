"""
管理模块 - 配置与索引管理
AI语义搜索配置、向量索引状态管理
"""
import sqlite3
import json
import threading
from pathlib import Path
from typing import Optional, Dict, Any, List, Callable
from dataclasses import dataclass, asdict, field
from datetime import datetime

# 导入向量存储
from .vector_store import get_vector_store, reset_vector_store, VectorStore, GLMEmbedding


@dataclass
class AIConfig:
    """AI配置"""
    # 连接配置
    glm_api_key: str = ""
    base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    
    # 模型配置
    embedding_model: str = "embedding-3"
    rerank_model: str = "rerank"
    chat_model: str = "glm-5.1"
    
    # 回答生成
    chat_max_tokens: int = 4096
    chat_temperature: float = 0.3
    glm5_thinking: bool = False
    
    # 检索参数
    recall_topk: int = 80
    return_topn: int = 20
    similarity_threshold: float = 0.55
    
    # 索引参数
    vector_dimension: int = 2048
    concurrent_threads: int = 4
    
    # 能力开关
    enable_semantic: bool = False
    enable_realtime_index: bool = False
    enable_topic_trend: bool = False
    enable_rerank: bool = True
    enable_conversation_qa: bool = True
    enable_contact_profile: bool = True
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'AIConfig':
        return cls(
            glm_api_key=data.get('glm_api_key', ''),
            base_url=data.get('base_url', 'https://open.bigmodel.cn/api/paas/v4'),
            embedding_model=data.get('embedding_model', 'embedding-3'),
            rerank_model=data.get('rerank_model', 'rerank'),
            chat_model=data.get('chat_model', 'glm-5.1'),
            chat_max_tokens=data.get('chat_max_tokens', 4096),
            chat_temperature=data.get('chat_temperature', 0.3),
            glm5_thinking=data.get('glm5_thinking', False),
            recall_topk=data.get('recall_topk', 80),
            return_topn=data.get('return_topn', 20),
            similarity_threshold=data.get('similarity_threshold', 0.55),
            vector_dimension=data.get('vector_dimension', 2048),
            concurrent_threads=data.get('concurrent_threads', 4),
            enable_semantic=data.get('enable_semantic', False),
            enable_realtime_index=data.get('enable_realtime_index', False),
            enable_topic_trend=data.get('enable_topic_trend', False),
            enable_rerank=data.get('enable_rerank', True),
            enable_conversation_qa=data.get('enable_conversation_qa', True),
            enable_contact_profile=data.get('enable_contact_profile', True),
        )


@dataclass
class IndexStatus:
    """向量索引状态"""
    # 连接状态
    connectivity_verified: bool = False
    connectivity_message: str = "连通性未验证"
    
    # 能力状态
    capability_enabled: bool = False
    build_task_status: str = "空闲"  # 空闲、构建中、暂停、完成
    storage_available: bool = True
    
    # 索引统计
    indexed_messages: int = 0
    total_sessions: int = 0
    indexed_sessions: int = 0
    uncovered_sessions: int = 0
    last_indexed_message_time: str = "-"
    
    # 任务进度
    task_completed: int = 0
    task_total: int = 0
    task_success: int = 0
    task_failed: int = 0
    task_pending: int = 0
    task_progress: float = 0.0
    
    # 任务详情
    task_mode: str = "-"
    task_update_time: str = "-"
    
    # 增量更新
    incremental_update: str = "-"
    new_indexed: int = 0
    
    # 重排序
    rerank_status: str = "-"
    rerank_applied: bool = False
    
    # 当前处理
    current_processing: str = "-"
    
    # 索引库路径
    vector_index_path: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ManagerDB:
    """管理数据库"""
    
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            db_path = str(Path(__file__).parent.parent.parent / "qqlog_manager.db")
        self.db_path = db_path
        self._init_db()
    
    def _get_conn(self) -> sqlite3.Connection:
        """获取数据库连接"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _init_db(self):
        """初始化数据库表"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # AI配置表（单行配置）
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                config_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """)
        
        # 插入默认配置（如果不存在）
        cursor.execute("SELECT COUNT(*) FROM ai_config")
        if cursor.fetchone()[0] == 0:
            default_config = AIConfig()
            cursor.execute("""
                INSERT INTO ai_config (id, config_json, updated_at)
                VALUES (1, ?, ?)
            """, (json.dumps(default_config.to_dict()), datetime.now().isoformat()))
        
        # 索引状态表（单行状态）
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS index_status (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                status_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """)
        
        # 插入默认状态（如果不存在）
        cursor.execute("SELECT COUNT(*) FROM index_status")
        if cursor.fetchone()[0] == 0:
            default_status = IndexStatus()
            cursor.execute("""
                INSERT INTO index_status (id, status_json, updated_at)
                VALUES (1, ?, ?)
            """, (json.dumps(default_status.to_dict()), datetime.now().isoformat()))
        
        # AI对话历史表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ai_conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                messages_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """)
        
        conn.commit()
        conn.close()
    
    # ============ AI配置管理 ============
    
    def get_ai_config(self) -> AIConfig:
        """获取AI配置"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT config_json FROM ai_config WHERE id = 1")
        row = cursor.fetchone()
        conn.close()
        
        if row:
            try:
                data = json.loads(row['config_json'])
                return AIConfig.from_dict(data)
            except:
                pass
        
        return AIConfig()
    
    def save_ai_config(self, config: AIConfig) -> bool:
        """保存AI配置"""
        now = datetime.now().isoformat()
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            UPDATE ai_config SET config_json = ?, updated_at = ? WHERE id = 1
        """, (json.dumps(config.to_dict()), now))
        
        conn.commit()
        conn.close()
        return True
    
    def update_ai_config(self, **kwargs) -> bool:
        """更新AI配置部分字段"""
        config = self.get_ai_config()
        
        # 更新字段
        for key, value in kwargs.items():
            if hasattr(config, key):
                setattr(config, key, value)
        
        return self.save_ai_config(config)
    
    # ============ 索引状态管理 ============
    
    def get_index_status(self) -> IndexStatus:
        """获取索引状态"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT status_json FROM index_status WHERE id = 1")
        row = cursor.fetchone()
        conn.close()
        
        if row:
            try:
                data = json.loads(row['status_json'])
                return IndexStatus(
                    connectivity_verified=data.get('connectivity_verified', False),
                    connectivity_message=data.get('connectivity_message', '连通性未验证'),
                    capability_enabled=data.get('capability_enabled', False),
                    build_task_status=data.get('build_task_status', '空闲'),
                    storage_available=data.get('storage_available', True),
                    indexed_messages=data.get('indexed_messages', 0),
                    total_sessions=data.get('total_sessions', 0),
                    indexed_sessions=data.get('indexed_sessions', 0),
                    uncovered_sessions=data.get('uncovered_sessions', 0),
                    last_indexed_message_time=data.get('last_indexed_message_time', '-'),
                    task_completed=data.get('task_completed', 0),
                    task_total=data.get('task_total', 0),
                    task_success=data.get('task_success', 0),
                    task_failed=data.get('task_failed', 0),
                    task_pending=data.get('task_pending', 0),
                    task_progress=data.get('task_progress', 0.0),
                    task_mode=data.get('task_mode', '-'),
                    task_update_time=data.get('task_update_time', '-'),
                    incremental_update=data.get('incremental_update', '-'),
                    new_indexed=data.get('new_indexed', 0),
                    rerank_status=data.get('rerank_status', '-'),
                    rerank_applied=data.get('rerank_applied', False),
                    current_processing=data.get('current_processing', '-'),
                    vector_index_path=data.get('vector_index_path', ''),
                )
            except:
                pass
        
        return IndexStatus()
    
    def save_index_status(self, status: IndexStatus) -> bool:
        """保存索引状态"""
        now = datetime.now().isoformat()
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            UPDATE index_status SET status_json = ?, updated_at = ? WHERE id = 1
        """, (json.dumps(status.to_dict()), now))
        
        conn.commit()
        conn.close()
        return True
    
    def update_index_status(self, **kwargs) -> bool:
        """更新索引状态部分字段"""
        status = self.get_index_status()
        
        # 更新字段
        for key, value in kwargs.items():
            if hasattr(status, key):
                setattr(status, key, value)
        
        return self.save_index_status(status)
    
    # ============ 连通性测试 ============
    
    def test_connectivity(self) -> Dict[str, Any]:
        """测试API连通性"""
        config = self.get_ai_config()
        
        if not config.glm_api_key:
            return {
                "success": False,
                "message": "未配置 API Key",
                "details": "请先填写 GLM API Key"
            }
        
        # 实际调用 Embedding API 测试
        try:
            embedding = GLMEmbedding(
                api_key=config.glm_api_key,
                base_url=config.base_url,
                model=config.embedding_model
            )
            # 测试一个简单的查询
            result = embedding.embed_single("test")
            
            if result and len(result) > 0:
                self.update_index_status(
                    connectivity_verified=True,
                    connectivity_message="连接正常"
                )
                return {
                    "success": True,
                    "message": "连接成功",
                    "details": f"Base URL: {config.base_url}, 向量维度: {len(result)}"
                }
            else:
                return {
                    "success": False,
                    "message": "Embedding 返回为空",
                    "details": "请检查 API Key 是否有效"
                }
        except Exception as e:
            return {
                "success": False,
                "message": f"连接失败: {str(e)}",
                "details": "请检查 API Key 和 Base URL 是否正确"
            }
    
    # ============ 向量存储路径 ============
    
    def get_vector_store_path(self) -> str:
        """获取向量存储路径"""
        return str(Path(self.db_path).parent / "chroma_db")
    
    def get_vector_store(self) -> Optional[VectorStore]:
        """获取向量存储实例"""
        config = self.get_ai_config()
        
        if not config.glm_api_key:
            return None
        
        return get_vector_store(
            persist_dir=self.get_vector_store_path(),
            api_key=config.glm_api_key,
            base_url=config.base_url,
            model=config.embedding_model
        )
    
    # ============ 索引操作 ============
    
    def delete_vector_index(self) -> Dict[str, Any]:
        """删除向量索引"""
        try:
            # 重置向量存储实例
            reset_vector_store()
            
            # 删除 Chroma 数据
            import shutil
            chroma_path = Path(self.get_vector_store_path())
            if chroma_path.exists():
                shutil.rmtree(chroma_path)
            
            # 重置索引状态
            self.save_index_status(IndexStatus())
            
            return {
                "success": True,
                "message": "索引已删除"
            }
        except Exception as e:
            return {
                "success": False,
                "message": f"删除失败: {str(e)}"
            }
    
    def rebuild_vector_index(
        self, 
        from_start: bool = False,
        message_provider: Optional[Callable] = None
    ) -> Dict[str, Any]:
        """
        重建向量索引
        
        message_provider: 消息提供者函数，返回消息列表
            格式: (offset, limit) -> List[Dict]
            每条消息包含: id, content, sender_id, sender_name, timestamp, time_str,
                         contact_id, contact_name, contact_type
        """
        status = self.get_index_status()
        config = self.get_ai_config()
        
        if not config.glm_api_key:
            return {
                "success": False,
                "message": "请先配置 GLM API Key"
            }
        
        if not message_provider:
            return {
                "success": False,
                "message": "消息提供者未配置"
            }
        
        if from_start:
            # 从头开始，清空现有索引
            reset_vector_store()
            import shutil
            chroma_path = Path(self.get_vector_store_path())
            if chroma_path.exists():
                shutil.rmtree(chroma_path)
            
            status = IndexStatus(
                build_task_status="构建中",
                task_mode="全量重建"
            )
        else:
            status.build_task_status = "构建中"
            status.task_mode = "增量更新"
        
        self.save_index_status(status)
        
        # 启动后台构建任务
        self._start_build_task(message_provider, from_start)
        
        return {
            "success": True,
            "message": "索引构建任务已启动"
        }
    
    def _start_build_task(self, message_provider: Callable, from_start: bool):
        """启动后台构建任务"""
        def build_task():
            try:
                config = self.get_ai_config()
                store = self.get_vector_store()
                
                if not store:
                    self.update_index_status(
                        build_task_status="失败",
                        current_processing="向量存储初始化失败"
                    )
                    return
                
                # 更新状态
                self.update_index_status(
                    build_task_status="构建中",
                    task_update_time=datetime.now().isoformat()
                )
                
                # 分批获取消息并索引
                batch_size = 50
                offset = 0
                total_indexed = 0
                total_success = 0
                total_failed = 0
                
                while True:
                    # 获取一批消息
                    messages = message_provider(offset, batch_size)
                    
                    if not messages:
                        break
                    
                    # 添加到索引
                    try:
                        added = store.add_messages(messages, batch_size=config.concurrent_threads)
                        total_success += added
                        total_indexed += len(messages)
                    except Exception as e:
                        total_failed += len(messages)
                        print(f"索引批次失败: {e}")
                    
                    # 更新进度
                    offset += batch_size
                    
                    # 更新状态
                    stats = store.get_stats()
                    self.update_index_status(
                        indexed_messages=stats["total_messages"],
                        task_completed=total_indexed,
                        task_success=total_success,
                        task_failed=total_failed,
                        task_progress=(total_success / max(total_indexed, 1)) * 100,
                        current_processing=f"已处理 {total_indexed} 条消息",
                        task_update_time=datetime.now().isoformat()
                    )
                
                # 完成
                stats = store.get_stats()
                self.update_index_status(
                    build_task_status="完成",
                    capability_enabled=True,
                    indexed_messages=stats["total_messages"],
                    total_sessions=stats["unique_contacts"],
                    indexed_sessions=stats["unique_contacts"],
                    task_mode="已完成",
                    task_update_time=datetime.now().isoformat(),
                    current_processing="-",
                    vector_index_path=self.get_vector_store_path()
                )
                
            except Exception as e:
                self.update_index_status(
                    build_task_status="失败",
                    current_processing=f"构建失败: {str(e)}"
                )
                print(f"索引构建失败: {e}")
        
        # 启动后台线程
        thread = threading.Thread(target=build_task, daemon=True)
        thread.start()
    
    def semantic_search(
        self,
        query: str,
        contact_ids: Optional[List[str]] = None,
        top_k: int = 20,
        threshold: float = 0.55
    ) -> List[Dict[str, Any]]:
        """
        语义搜索
        
        query: 查询文本
        contact_ids: 限定联系人/群ID列表，None 表示全局搜索
        top_k: 返回数量
        threshold: 相似度阈值
        """
        store = self.get_vector_store()
        
        if not store:
            return []
        
        if store.count() == 0:
            return []
        
        try:
            if contact_ids:
                results = store.search_by_contact(
                    query=query,
                    contact_ids=contact_ids,
                    top_k=top_k,
                    threshold=threshold
                )
            else:
                results = store.search(
                    query=query,
                    top_k=top_k,
                    threshold=threshold
                )
            
            return [
                {
                    "message_id": r.message_id,
                    "content": r.content,
                    "sender_id": r.sender_id,
                    "sender_name": r.sender_name,
                    "timestamp": r.timestamp,
                    "time_str": r.time_str,
                    "contact_id": r.contact_id,
                    "contact_name": r.contact_name,
                    "contact_type": r.contact_type,
                    "similarity": r.similarity
                }
                for r in results
            ]
        except Exception as e:
            print(f"语义搜索失败: {e}")
            return []
    
    def refresh_status(self) -> IndexStatus:
        """刷新状态"""
        store = self.get_vector_store()
        
        if store:
            stats = store.get_stats()
            self.update_index_status(
                indexed_messages=stats["total_messages"],
                total_sessions=stats["unique_contacts"],
                indexed_sessions=stats["unique_contacts"]
            )
        
        return self.get_index_status()
    
    # ============ AI对话历史管理 ============
    
    def list_conversations(self, limit: int = 50) -> List[Dict]:
        """获取对话列表"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT id, title, created_at, updated_at,
                   json_array_length(messages_json) as msg_count
            FROM ai_conversations
            ORDER BY updated_at DESC
            LIMIT ?
        """, (limit,))
        
        rows = cursor.fetchall()
        conn.close()
        
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "msg_count": row["msg_count"] if row["msg_count"] else 0
            }
            for row in rows
        ]
    
    def get_conversation(self, conv_id: str) -> Optional[Dict]:
        """获取单个对话"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT id, title, messages_json, created_at, updated_at
            FROM ai_conversations
            WHERE id = ?
        """, (conv_id,))
        
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                "id": row["id"],
                "title": row["title"],
                "messages": json.loads(row["messages_json"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]
            }
        return None
    
    def save_conversation(self, conv_id: str, title: str, messages: List[Dict]) -> bool:
        """保存对话"""
        now = datetime.now().isoformat()
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # 检查是否存在
        cursor.execute("SELECT id FROM ai_conversations WHERE id = ?", (conv_id,))
        exists = cursor.fetchone() is not None
        
        if exists:
            cursor.execute("""
                UPDATE ai_conversations 
                SET title = ?, messages_json = ?, updated_at = ?
                WHERE id = ?
            """, (title, json.dumps(messages), now, conv_id))
        else:
            cursor.execute("""
                INSERT INTO ai_conversations (id, title, messages_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
            """, (conv_id, title, json.dumps(messages), now, now))
        
        conn.commit()
        conn.close()
        return True
    
    def delete_conversation(self, conv_id: str) -> bool:
        """删除对话"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("DELETE FROM ai_conversations WHERE id = ?", (conv_id,))
        
        conn.commit()
        conn.close()
        return True


# 全局实例
_manager_db: Optional[ManagerDB] = None


def get_manager() -> ManagerDB:
    """获取管理器实例"""
    global _manager_db
    if _manager_db is None:
        _manager_db = ManagerDB()
    return _manager_db
