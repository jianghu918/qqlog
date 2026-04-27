"""
配置管理模块
"""
import os
import yaml
from pathlib import Path
from typing import Optional
from dataclasses import dataclass


@dataclass
class Config:
    """配置"""
    # Server
    host: str = "127.0.0.1"
    port: int = 5040
    mcp_port: int = 5041
    
    # Database
    db_path: str = ""
    db_key: str = ""
    
    # Monitor
    monitor_enabled: bool = False
    monitor_interval: int = 2
    
    # UI
    theme: str = "light"
    primary_color: str = "#12B7F5"
    page_size: int = 50
    
    @classmethod
    def from_yaml(cls, path: str) -> "Config":
        """从 YAML 文件加载配置"""
        path = Path(path)
        
        if not path.exists():
            return cls()
        
        with open(path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f) or {}
        
        config = cls()
        
        # Server
        if 'server' in data:
            config.host = data['server'].get('host', config.host)
            config.port = data['server'].get('port', config.port)
            config.mcp_port = data['server'].get('mcp_port', config.mcp_port)
        
        # Database
        if 'database' in data:
            config.db_path = data['database'].get('path', config.db_path)
            config.db_key = data['database'].get('key', config.db_key)
        
        # Monitor
        if 'monitor' in data:
            config.monitor_enabled = data['monitor'].get('enabled', config.monitor_enabled)
            config.monitor_interval = data['monitor'].get('interval', config.monitor_interval)
        
        # UI
        if 'ui' in data:
            config.theme = data['ui'].get('theme', config.theme)
            config.primary_color = data['ui'].get('primary_color', config.primary_color)
            config.page_size = data['ui'].get('page_size', config.page_size)
        
        return config
    
    def to_yaml(self, path: str):
        """保存配置到 YAML 文件"""
        data = {
            'server': {
                'host': self.host,
                'port': self.port,
                'mcp_port': self.mcp_port
            },
            'database': {
                'path': self.db_path,
                'key': self.db_key
            },
            'monitor': {
                'enabled': self.monitor_enabled,
                'interval': self.monitor_interval
            },
            'ui': {
                'theme': self.theme,
                'primary_color': self.primary_color,
                'page_size': self.page_size
            }
        }
        
        with open(path, 'w', encoding='utf-8') as f:
            yaml.dump(data, f, default_flow_style=False, allow_unicode=True)
    
    @staticmethod
    def get_default_path() -> str:
        """获取默认配置文件路径"""
        return str(Path(__file__).parent.parent.parent / "config.yaml")
