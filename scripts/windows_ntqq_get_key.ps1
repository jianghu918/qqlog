# QQ NT 数据库密钥获取脚本
# 需要以管理员权限运行

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

public class Memory {
    [DllImport("kernel32.dll")]
    public static extern IntPtr OpenProcess(int dwDesiredAccess, bool bInheritHandle, int dwProcessId);
    
    [DllImport("kernel32.dll")]
    public static extern bool ReadProcessMemory(IntPtr hProcess, IntPtr lpBaseAddress, byte[] lpBuffer, int dwSize, out int lpNumberOfBytesRead);
    
    [DllImport("kernel32.dll")]
    public static extern bool CloseHandle(IntPtr hObject);
}
"@

# 查找 QQ 进程
$qqProcess = Get-Process -Name "QQ" -ErrorAction SilentlyContinue | Select-Object -First 1

if (-not $qqProcess) {
    Write-Host "未找到 QQ 进程，请先启动 QQ" -ForegroundColor Red
    exit 1
}

Write-Host "找到 QQ 进程: PID=$($qqProcess.Id)" -ForegroundColor Green

# 获取进程句柄
$PROCESS_VM_READ = 0x0010
$handle = [Memory]::OpenProcess($PROCESS_VM_READ, $false, $qqProcess.Id)

if ($handle -eq [IntPtr]::Zero) {
    Write-Host "无法打开进程，请以管理员权限运行" -ForegroundColor Red
    exit 1
}

# 搜索密钥特征
# QQ NT 密钥为 16 字节，通常位于特定内存区域
$keyPattern = [System.Text.Encoding]::ASCII.GetBytes("kernel32.dll")

# 此处需要根据 QQ 版本调整偏移量
# 实际实现需要更复杂的内存搜索逻辑

Write-Host "正在搜索数据库密钥..." -ForegroundColor Yellow

# 输出提示
Write-Host @"

===========================================
请使用以下方法获取密钥：
1. 使用进程内存查看工具（如 Cheat Engine）
2. 搜索字符串 "nt_db" 或相关特征
3. 密钥为 16 字节，通常在相关结构体附近
===========================================

"@ -ForegroundColor Cyan

[Memory]::CloseHandle($handle)
