#!/usr/bin/env python3
"""
QQLog - QQ NT 聊天记录查看工具

用法:
    python -m qqlog          # 启动 Web 服务
    python -m qqlog --mcp    # 启动 MCP 服务
    python -m qqlog --help   # 显示帮助
"""
import argparse
import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    parser = argparse.ArgumentParser(
        description='QQLog - QQ NT 聊天记录查看工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  qqlog                 启动 Web 服务 (默认 http://127.0.0.1:5040)
  qqlog --mcp           启动 MCP 服务 (供 Hermes 调用)
  qqlog --port 8080     指定端口启动
  qqlog --config PATH   指定配置文件
        """
    )
    
    parser.add_argument('--mcp', action='store_true', help='启动 MCP 服务模式')
    parser.add_argument('--web', action='store_true', help='启动 Web 服务')
    parser.add_argument('--host', default=None, help='监听地址')
    parser.add_argument('--port', '-p', type=int, default=None, help='监听端口')
    parser.add_argument('--config', '-c', default=None, help='配置文件路径')
    parser.add_argument('--version', '-v', action='version', version='QQLog 0.1.0')
    
    args = parser.parse_args()
    
    # 加载配置
    from qqlog.core import Config
    config = Config.from_yaml(args.config) if args.config else Config.from_yaml(Config.get_default_path())
    
    # 命令行参数覆盖配置
    host = args.host or config.host
    port = args.port or config.port
    
    # 默认同时启动 Web + MCP（无参数时）
    run_web = args.web or (not args.mcp)
    run_mcp = args.mcp or (not args.web)
    
    if run_mcp and not run_web:
        # 仅 MCP 模式（stdio）
        print(f"启动 QQLog MCP 服务 (stdio)...")
        from qqlog.api.mcp_server import init_mcp
        mcp = init_mcp(args.config)
        mcp.run()
    elif run_web and run_mcp:
        # Web + MCP 模式（HTTP）
        print(f"启动 QQLog 服务...")
        print(f"  Web: http://{host}:{port}")
        print(f"  MCP: http://{host}:{port}/mcp")
        print(f"按 Ctrl+C 停止")
        
        import uvicorn
        from qqlog.api.app import init_app
        
        app = init_app(args.config)
        
        # 挂载 MCP 到 /mcp 路径
        from qqlog.api.mcp_server import init_mcp
        mcp = init_mcp(args.config)
        app.mount("/mcp", mcp.http_app())
        
        uvicorn.run(app, host=host, port=port, log_level="info")
    else:
        # 仅 Web 模式
        print(f"启动 QQLog Web 服务...")
        print(f"地址: http://{host}:{port}")
        print(f"按 Ctrl+C 停止")
        
        import uvicorn
        from qqlog.api.app import init_app
        
        app = init_app(args.config)
        uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == '__main__':
    main()
