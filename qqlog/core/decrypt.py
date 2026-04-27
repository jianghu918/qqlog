"""
数据库解密模块
"""
import os
import shutil
from pathlib import Path
from typing import Optional


class QQDecryptor:
    """QQ NT 数据库解密器"""
    
    # SQLCipher 配置参数（非默认值）
    PRAGMA_CONFIG = """
        PRAGMA cipher_page_size = 4096;
        PRAGMA kdf_iter = 4000;
        PRAGMA cipher_hmac_algorithm = HMAC_SHA1;
        PRAGMA cipher_default_kdf_algorithm = PBKDF2_HMAC_SHA512;
        PRAGMA cipher = 'aes-256-cbc';
    """
    
    def __init__(self, db_path: str, key: str):
        """
        初始化解密器
        
        Args:
            db_path: 原始加密数据库路径
            key: 解密密钥
        """
        self.db_path = Path(db_path)
        self.key = key
        self._conn = None
        
    def is_encrypted(self) -> bool:
        """检查数据库是否加密"""
        if not self.db_path.exists():
            return False
        
        # 读取文件头，检查是否是 SQLite 文件
        with open(self.db_path, 'rb') as f:
            header = f.read(16)
        
        # SQLite 文件头是 "SQLite format 3\x00"
        return not header.startswith(b'SQLite format 3')
    
    def remove_header(self, output_path: Optional[str] = None) -> Path:
        """
        删除数据库文件的 1024 字节文件头
        
        Args:
            output_path: 输出路径，默认为原文件名加 .clean
        
        Returns:
            输出文件路径
        """
        if output_path:
            output_path = Path(output_path)
        else:
            output_path = self.db_path.with_suffix('.clean.db')
        
        with open(self.db_path, 'rb') as f:
            # 跳过前 1024 字节
            f.seek(1024)
            data = f.read()
        
        with open(output_path, 'wb') as f:
            f.write(data)
        
        return output_path
    
    def get_connection(self, clean_db_path: Optional[str] = None):
        """
        获取解密后的数据库连接
        
        Args:
            clean_db_path: 已删除文件头的数据库路径
        
        Returns:
            数据库连接
        """
        from sqlcipher3 import dbapi2 as sqlite
        
        if self._conn:
            return self._conn
        
        # 如果数据库是加密的，需要先删除文件头
        if self.is_encrypted():
            if clean_db_path:
                clean_path = Path(clean_db_path)
            else:
                # 创建临时文件
                clean_path = self.db_path.with_suffix('.temp.clean.db')
                self.remove_header(str(clean_path))
        else:
            clean_path = self.db_path
        
        conn = sqlite.connect(str(clean_path))
        cursor = conn.cursor()
        
        # 设置密钥和解密参数
        cursor.execute(f"PRAGMA key = '{self.key}'")
        for line in self.PRAGMA_CONFIG.strip().split('\n'):
            cursor.execute(line.strip())
        
        # 验证密钥是否正确
        try:
            cursor.execute("SELECT count(*) FROM sqlite_master")
            cursor.fetchone()
        except Exception as e:
            conn.close()
            raise ValueError(f"密钥验证失败: {e}")
        
        self._conn = conn
        self._clean_path = clean_path
        return conn
    
    def close(self):
        """关闭连接"""
        if self._conn:
            self._conn.close()
            self._conn = None
        
        # 清理临时文件
        if hasattr(self, '_clean_path') and self._clean_path:
            temp_path = Path(self._clean_path)
            if temp_path.exists() and temp_path.suffix == '.db' and 'temp' in temp_path.name:
                temp_path.unlink()
    
    def decrypt_to(self, output_path: str) -> bool:
        """
        解密数据库并导出为未加密的 SQLite 文件
        
        Args:
            output_path: 输出文件路径
        
        Returns:
            是否成功
        """
        conn = self.get_connection()
        
        try:
            conn.execute(f"ATTACH DATABASE '{output_path}' AS plaintext KEY ''")
            conn.execute("SELECT sqlcipher_export('plaintext')")
            conn.execute("DETACH DATABASE plaintext")
            return True
        except Exception as e:
            print(f"导出失败: {e}")
            return False
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
