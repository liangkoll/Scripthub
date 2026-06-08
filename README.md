# 通用服务器脚本执行工具

一个基于Windows操作系统的图形用户界面应用程序，用于简化运维人员对远程Linux服务器的批量操作。

## 功能特性

- 脚本管理：自动扫描并加载脚本目录中的所有Shell脚本
- 服务器管理：支持单台或批量添加、删除、导入、导出服务器配置
- 批量执行：支持在多台服务器上并发执行脚本
- 实时日志：实时显示每台服务器的执行结果
- 连接测试：支持测试服务器连接状态
- 异常处理：完善的错误处理和提示机制

## 技术栈

- Python 3.x
- PyQt5 - GUI框架
- Paramiko - SSH连接库

## 项目结构

```
通用脚本执行工具/
├── main.py                 # 主程序入口
├── requirements.txt        # 依赖包列表
├── modules/               # 核心模块
│   ├── __init__.py
│   ├── server_manager.py  # 服务器配置管理
│   ├── script_manager.py  # 脚本管理
│   └── ssh_executor.py    # SSH执行器
├── scripts/               # 脚本目录
│   ├── check_disk.sh      # 磁盘检查脚本
│   ├── system_info.sh     # 系统信息脚本
│   └── restart_service.sh # 服务重启脚本
└── config/                # 配置目录
    └── servers_example.txt # 服务器配置示例
```

## 安装步骤

### 1. 环境要求

- Python 3.7 或更高版本
- Windows 操作系统

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 运行程序

```bash
python main.py
```

## 使用说明

### 1. 脚本管理

- 脚本文件应放置在 `scripts/` 目录下
- 支持的脚本格式：`.sh`, `.py`, `.bash`, `.pl`, `.rb`
- 点击"刷新脚本"按钮可重新加载脚本列表

### 2. 服务器管理

#### 添加单台服务器
1. 点击"添加服务器"按钮
2. 输入服务器的IP地址、SSH端口、用户名和密码
3. 点击确定保存

#### 批量导入服务器
1. 准备一个文本文件，每行格式为：`IP:Port:User:Password`
2. 点击"导入列表"按钮
3. 选择准备好的文件
4. 系统会自动导入所有服务器

示例文件格式：
```
192.168.1.100:22:root:password123
192.168.1.101:22:admin:admin123
192.168.1.102:22:root:root123
```

#### 导出服务器列表
1. 点击"导出列表"按钮
2. 选择保存位置和文件名
3. 服务器配置将保存为文本文件

### 3. 执行脚本

1. 在顶部下拉框中选择要执行的脚本
2. 在服务器列表中勾选目标服务器（可多选）
3. 点击"执行脚本"按钮
4. 执行结果将实时显示在右侧日志区域
5. 执行完成后会显示统计信息

### 4. 测试连接

1. 在服务器列表中勾选要测试的服务器
2. 点击"测试连接"按钮
3. 系统会测试每台服务器的连接状态
4. 状态列会显示测试结果（连接成功/连接失败）

### 5. 停止执行

如果需要中断正在执行的脚本，点击"停止执行"按钮即可。

## 示例脚本

### check_disk.sh
检查磁盘、内存、CPU使用情况

```bash
#!/bin/bash
echo "=== 磁盘使用情况检查 ==="
df -h
echo ""
echo "=== 内存使用情况 ==="
free -h
echo ""
echo "=== CPU使用情况 ==="
top -bn1 | head -20
echo ""
echo "=== 系统负载 ==="
uptime
```

### system_info.sh
显示系统基本信息

```bash
#!/bin/bash
echo "=== 系统信息 ==="
echo "主机名: $(hostname)"
echo "操作系统: $(cat /etc/os-release | grep PRETTY_NAME | cut -d'"' -f2)"
echo "内核版本: $(uname -r)"
echo "架构: $(uname -m)"
echo ""
echo "=== 网络信息 ==="
ip addr show | grep -E "inet|ether" | head -10
echo ""
echo "=== 运行时间 ==="
uptime -s
```

### restart_service.sh
重启指定服务

```bash
#!/bin/bash
SERVICE_NAME=$1

if [ -z "$SERVICE_NAME" ]; then
    echo "错误: 请提供服务名称"
    echo "用法: restart_service.sh <service_name>"
    exit 1
fi

echo "正在重启服务: $SERVICE_NAME"
systemctl restart $SERVICE_NAME

if [ $? -eq 0 ]; then
    echo "服务 $SERVICE_NAME 重启成功"
    systemctl status $SERVICE_NAME --no-pager
else
    echo "服务 $SERVICE_NAME 重启失败"
    systemctl status $SERVICE_NAME --no-pager
    exit 1
fi
```

## 注意事项

1. **安全性**：服务器密码以明文形式保存在配置文件中，请妥善保管配置文件
2. **网络**：确保本地计算机能够访问目标服务器的SSH端口
3. **权限**：确保使用的账号在远程服务器上有足够的权限执行脚本
4. **并发**：批量执行时会同时连接多台服务器，请确保网络带宽充足
5. **脚本**：脚本应确保在远程Linux环境下可正常执行

## 常见问题

### Q: 连接超时怎么办？
A: 检查网络连接，确保目标服务器的SSH端口可访问，防火墙规则允许连接。

### Q: 认证失败怎么办？
A: 检查用户名和密码是否正确，确保SSH服务已启用。

### Q: 脚本执行失败怎么办？
A: 查看日志中的错误信息，检查脚本语法和权限，确保脚本在目标服务器上可执行。

### Q: 如何添加自定义脚本？
A: 将脚本文件复制到 `scripts/` 目录下，然后点击"刷新脚本"按钮。

## 开发说明

### 核心模块

#### ServerManager
管理服务器配置的增删改查，支持JSON格式持久化存储。

#### ScriptManager
管理脚本文件的加载、读取和刷新。

#### SSHExecutor
负责SSH连接建立和脚本执行，支持实时输出回调。

#### MainWindow
主界面类，协调各模块完成用户交互。

### 扩展开发

如需添加新功能，可以：
1. 在 `modules/` 目录下创建新的模块
2. 在 `main.py` 中集成新功能
3. 更新GUI界面以支持新功能

## 许可证

本项目仅供学习和内部使用。

## 联系方式

如有问题或建议，请联系开发团队。