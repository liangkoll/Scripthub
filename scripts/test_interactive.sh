#!/bin/bash
# 交互模式测试脚本

echo "========================================="
echo "交互模式测试脚本"
echo "========================================="
echo ""

echo "第一步：脚本开始执行..."
sleep 1

echo ""
echo "第二步：现在需要用户输入确认"
read -p "请输入 yes 继续执行 (yes/no): " user_input

echo ""
echo "你输入的是: $user_input"

if [ "$user_input" = "yes" ]; then
    echo "✓ 输入正确，继续执行后续步骤..."
    sleep 1
    
    echo ""
    echo "第三步：执行系统命令测试"
    echo "当前主机名: $(hostname)"
    echo "当前用户: $(whoami)"
    echo "当前时间: $(date)"
    
    echo ""
    echo "第四步：再次请求用户输入"
    read -p "是否显示磁盘使用情况? (yes/no): " show_disk
    
    if [ "$show_disk" = "yes" ]; then
        echo ""
        echo "磁盘使用情况:"
        df -h | head -5
    else
        echo "跳过磁盘检查"
    fi
    
    echo ""
    echo "========================================="
    echo "✓ 测试脚本执行完成！"
    echo "========================================="
else
    echo "✗ 输入不是 yes，脚本退出"
    exit 1
fi
