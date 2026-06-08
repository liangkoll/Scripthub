#!/bin/bash

# 测试颜色输出
red_color='\033[31m'
green_color='\033[32m'
reset_color='\033[0m'
yellow_color='\033[33m'

echo -e "${red_color}这是红色文本${reset_color}"
echo -e "${green_color}这是绿色文本${reset_color}"
echo -e "${yellow_color}这是黄色文本${reset_color}"
echo "这是默认颜色文本"

# 测试背景颜色
echo -e "\033[41m红色背景\033[0m"
echo -e "\033[42m绿色背景\033[0m"
echo -e "\033[43m黄色背景\033[0m"