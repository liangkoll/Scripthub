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