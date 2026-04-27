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
python -m qqlog --port 5042

# 4. 访问
# http://127.0.0.1:5042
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
  port: 5042

database:
  db_path: "/mnt/e/Documents/Tencent Files/148453034/nt_qq/nt_db"
  db_key: "你的16位密钥"

ui:
  primary_color: "#12B7F5"
```
