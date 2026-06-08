#!/bin/bash

# # 启用错误处理
set -e

# # 捕获错误并输出自定义错误信息
trap 'echo "脚本执行失败，退出状态: $?"; exit 1' ERR




# 收集日志部分
echo "---------------------------------------------"
echo "开始收集日志..."

# 循环遍历每个节点

echo "*****************************************"
# echo "正在收集节点: $node 的日志..."
log_file="/mvd/logs/uknh/uknh.log"
# 检查最新的100条日志中是否有ERROR信息
latest_logs=$(tail -n 100 "$log_file")
if echo "$latest_logs" | grep -qi "error"; then
    error_lines=$(echo "$latest_logs" | grep -i "error")
    echo -e "\033[31m 当前节点的最新100条日志中有以下ERROR信息:\033[0m"
    echo "$error_lines"
else
    echo "当前节点的最新100条日志中没有找到ERROR信息，以下是最新20行日志："
    echo "$latest_logs" | tail -n 20
fi

echo "---------------------------------------------"
echo "日志收集完毕"