# QQLog 部署指南

## 环境要求

- Python 3.9+
- Windows 系统（QQ 数据库读取）

## 安装步骤

```bash
# 1. 安装依赖
pip install fastapi uvicorn jinja2 pyyaml fastmcp pysqlcipher3

# 2. 创建配置文件
# 复制配置模板到项目根目录：
cp config.yaml.example config.yaml

# 编辑 config.yaml，填入：
#   - db_path: QQ 数据库目录路径
#   - db_key: 16位数据库密钥

# 3. 启动服务
python -m qqlog --port 5040

# 默认同时启动 Web + MCP 服务：
#   Web 界面: http://127.0.0.1:5040
#   MCP 接口: http://127.0.0.1:5040/mcp

# 也可以单独启动：
python -m qqlog --web --port 5040     # 仅 Web
python -m qqlog --mcp                  # 仅 MCP (stdio 模式)

# 4. 访问
# http://127.0.0.1:5040
```

## 获取数据库密钥

在 Windows 上以管理员权限运行 PowerShell 脚本获取密钥（见 `scripts/windows_ntqq_get_key.ps1`）。

## 数据库路径

QQ NT 数据库默认位置：
```
E:\Documents\Tencent Files\{QQ号}\nt_qq\nt_db\
```

## 配置示例

```yaml
server:
  host: "127.0.0.1"
  port: 5040

database:
  db_path: "/mnt/e/Documents/Tencent Files/148453034/nt_qq/nt_db"
  db_key: "你的16位密钥"

ui:
  primary_color: "#12B7F5"
```

## MCP 配置（Hermes 集成）

### 1. 启动 QQLog（默认包含 MCP）

```bash
python -m qqlog --port 5040
# MCP 接口自动在 http://127.0.0.1:5040/mcp
```

### 2. 在 Hermes 中配置

编辑 `~/.hermes/config.yaml`：

```yaml
mcp_servers:
  qqlog:
    url: "http://127.0.0.1:5040/mcp"
    timeout: 60
```

### 3. 重启 Hermes

```bash
hermes
```

### 4. 可用工具

MCP 服务启动后，Hermes 可调用以下工具：

| 工具 | 说明 |
|------|------|
| `mcp_qqlog_get_contacts` | 获取联系人列表 |
| `mcp_qqlog_get_messages` | 获取聊天记录 |
| `mcp_qqlog_search_messages` | 搜索消息 |
| `mcp_qqlog_get_group_members` | 获取群成员列表 |
| `mcp_qqlog_get_recent_chats` | 获取最近活跃聊天 |

### 示例用法

在 Hermes 中：

```
查看我最近的QQ聊天记录
搜索包含"项目"的消息
获取群聊123456的成员列表
```
