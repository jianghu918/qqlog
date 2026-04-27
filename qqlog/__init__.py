"""
QQLog - QQ NT 聊天记录查看工具
"""
from .core import Config, QQMessageReader, QQDecryptor
from .api.app import app, init_app
from .api.mcp_server import mcp, init_mcp

__version__ = "0.1.0"

__all__ = [
    'Config', 'QQMessageReader', 'QQDecryptor',
    'app', 'init_app',
    'mcp', 'init_mcp'
]
