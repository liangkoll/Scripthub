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