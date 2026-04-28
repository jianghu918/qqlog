"""
向量存储模块 - Chroma + GLM Embedding
实现消息向量化、索引构建、语义搜索
"""
import httpx
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass
import json
import asyncio
from datetime import datetime

# ChromaDB
import chromadb
from chromadb.config import Settings


@dataclass
class SearchResult:
    """搜索结果"""
    message_id: str
    content: str
    sender_id: str
    sender_name: str
    timestamp: int
    time_str: str
    contact_id: str
    contact_name: str
    contact_type: str
    similarity: float


class GLMEmbedding:
    """GLM Embedding API 封装"""
    
    def __init__(self, api_key: str, base_url: str = "https://open.bigmodel.cn/api/paas/v4", model: str = "embedding-3"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
    
    def embed(self, texts: List[str]) -> List[List[float]]:
        """获取文本向量"""
        if not texts:
            return []
        
        with httpx.Client(timeout=60) as client:
            response = client.post(
                f"{self.base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "input": texts
                }
            )
            
            if response.status_code != 200:
                raise Exception(f"Embedding API 错误: {response.status_code} - {response.text}")
            
            data = response.json()
            # 按 index 排序返回
            embeddings = sorted(data.get("data", []), key=lambda x: x.get("index", 0))
            return [e["embedding"] for e in embeddings]
    
    def embed_single(self, text: str) -> List[float]:
        """获取单个文本向量"""
        embeddings = self.embed([text])
        return embeddings[0] if embeddings else []


class VectorStore:
    """向量存储 - 基于 Chroma"""
    
    COLLECTION_NAME = "qq_messages"
    
    def __init__(self, persist_dir: str, embedding: GLMEmbedding):
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.embedding = embedding
        
        # 初始化 Chroma
        self.client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=Settings(
                anonymized_telemetry=False,
                allow_reset=True
            )
        )
        
        # 获取或创建集合
        self.collection = self.client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"}
        )
    
    def count(self) -> int:
        """获取索引消息数量"""
        return self.collection.count()
    
    def add_messages(self, messages: List[Dict[str, Any]], batch_size: int = 50) -> int:
        """
        批量添加消息到索引
        
        messages: 消息列表，每个消息包含:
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
        if not messages:
            return 0
        
        added = 0
        total = len(messages)
        
        for i in range(0, total, batch_size):
            batch = messages[i:i + batch_size]
            
            # 过滤空内容
            valid_batch = [m for m in batch if m.get("content") and m["content"].strip()]
            if not valid_batch:
                continue
            
            # 获取文本
            texts = [m["content"] for m in valid_batch]
            
            try:
                # 获取向量
                embeddings = self.embedding.embed(texts)
                
                if len(embeddings) != len(valid_batch):
                    continue
                
                # 构建数据
                ids = [str(m["id"]) for m in valid_batch]
                metadatas = [
                    {
                        "sender_id": m.get("sender_id", ""),
                        "sender_name": m.get("sender_name", ""),
                        "timestamp": m.get("timestamp", 0),
                        "time_str": m.get("time_str", ""),
                        "contact_id": m.get("contact_id", ""),
                        "contact_name": m.get("contact_name", ""),
                        "contact_type": m.get("contact_type", "private"),
                        "content": m["content"][:500]  # 截断，避免 metadata 过大
                    }
                    for m in valid_batch
                ]
                documents = texts
                
                # 添加到 Chroma
                self.collection.add(
                    ids=ids,
                    embeddings=embeddings,
                    metadatas=metadatas,
                    documents=documents
                )
                
                added += len(valid_batch)
                
            except Exception as e:
                print(f"添加批次失败: {e}")
                continue
        
        return added
    
    def search(self, query: str, top_k: int = 20, threshold: float = 0.55) -> List[SearchResult]:
        """
        语义搜索
        
        query: 查询文本
        top_k: 返回数量
        threshold: 相似度阈值 (0-1)
        """
        if not query.strip():
            return []
        
        # 获取查询向量
        query_embedding = self.embedding.embed_single(query)
        
        # 搜索
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"]
        )
        
        # 解析结果
        search_results = []
        
        if not results["ids"] or not results["ids"][0]:
            return []
        
        for i, msg_id in enumerate(results["ids"][0]):
            distance = results["distances"][0][i]
            
            # Chroma 使用 cosine 距离，转换为相似度
            similarity = 1 - distance
            
            if similarity < threshold:
                continue
            
            metadata = results["metadatas"][0][i]
            document = results["documents"][0][i]
            
            search_results.append(SearchResult(
                message_id=msg_id,
                content=document,
                sender_id=metadata.get("sender_id", ""),
                sender_name=metadata.get("sender_name", ""),
                timestamp=metadata.get("timestamp", 0),
                time_str=metadata.get("time_str", ""),
                contact_id=metadata.get("contact_id", ""),
                contact_name=metadata.get("contact_name", ""),
                contact_type=metadata.get("contact_type", "private"),
                similarity=similarity
            ))
        
        return search_results
    
    def search_by_contact(
        self, 
        query: str, 
        contact_ids: List[str],
        top_k: int = 20,
        threshold: float = 0.55
    ) -> List[SearchResult]:
        """
        在指定联系人/群中搜索
        """
        if not query.strip() or not contact_ids:
            return []
        
        # 获取查询向量
        query_embedding = self.embedding.embed_single(query)
        
        # 构建 where 条件
        where = {
            "$or": [{"contact_id": cid} for cid in contact_ids]
        } if len(contact_ids) > 1 else {"contact_id": contact_ids[0]}
        
        # 搜索
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"]
        )
        
        # 解析结果
        search_results = []
        
        if not results["ids"] or not results["ids"][0]:
            return []
        
        for i, msg_id in enumerate(results["ids"][0]):
            distance = results["distances"][0][i]
            similarity = 1 - distance
            
            if similarity < threshold:
                continue
            
            metadata = results["metadatas"][0][i]
            document = results["documents"][0][i]
            
            search_results.append(SearchResult(
                message_id=msg_id,
                content=document,
                sender_id=metadata.get("sender_id", ""),
                sender_name=metadata.get("sender_name", ""),
                timestamp=metadata.get("timestamp", 0),
                time_str=metadata.get("time_str", ""),
                contact_id=metadata.get("contact_id", ""),
                contact_name=metadata.get("contact_name", ""),
                contact_type=metadata.get("contact_type", "private"),
                similarity=similarity
            ))
        
        return search_results
    
    def delete_all(self) -> bool:
        """删除所有索引"""
        try:
            # 删除集合
            self.client.delete_collection(self.COLLECTION_NAME)
            # 重新创建
            self.collection = self.client.get_or_create_collection(
                name=self.COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"}
            )
            return True
        except Exception as e:
            print(f"删除索引失败: {e}")
            return False
    
    def get_stats(self) -> Dict[str, Any]:
        """获取索引统计"""
        count = self.collection.count()
        
        # 获取唯一联系人数量
        try:
            # 取样获取联系人信息
            sample = self.collection.get(
                limit=1000,
                include=["metadatas"]
            )
            
            contacts = set()
            for m in sample.get("metadatas", []):
                if m.get("contact_id"):
                    contacts.add(m["contact_id"])
            
            return {
                "total_messages": count,
                "unique_contacts": len(contacts)
            }
        except:
            return {
                "total_messages": count,
                "unique_contacts": 0
            }


# 全局实例
_vector_store: Optional[VectorStore] = None


def get_vector_store(
    persist_dir: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: str = "https://open.bigmodel.cn/api/paas/v4",
    model: str = "embedding-3"
) -> Optional[VectorStore]:
    """获取向量存储实例"""
    global _vector_store
    
    if not persist_dir or not api_key:
        return None
    
    if _vector_store is None:
        embedding = GLMEmbedding(
            api_key=api_key,
            base_url=base_url,
            model=model
        )
        _vector_store = VectorStore(
            persist_dir=persist_dir,
            embedding=embedding
        )
    
    return _vector_store


def reset_vector_store():
    """重置向量存储实例"""
    global _vector_store
    _vector_store = None
