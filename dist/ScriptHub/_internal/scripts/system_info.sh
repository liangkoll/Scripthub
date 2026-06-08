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