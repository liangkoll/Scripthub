#!/bin/bash

# 注意：此脚本需要交互模式执行，因为后续命令会提示输入密码
# 工具会通过检测下面的 read 命令自动进入交互模式
# 使用 echo + read 代替 read -p，确保提示文本立即显示
echo "脚本将执行密码重置操作，按回车键继续..."
read CONFIRM
# 配置文件路径
CONFIG_FILE="/etc/dre/dre.desc.yaml"

# 检查文件是否存在
if [ ! -f "$CONFIG_FILE" ]; then
    echo "错误: 找不到配置文件 $CONFIG_FILE"
    exit 1
fi

# 提取版本号 (获取 version: 后面的内容，并去除首尾空格)
VERSION=$(grep "^version:" "$CONFIG_FILE" | awk '{print $2}' | tr -d '[:space:]')

if [ -z "$VERSION" ]; then
    echo "错误: 无法从配置文件中提取版本号"
    exit 1
fi

echo "当前检测到的 DRE 版本为: $VERSION"

# 使用 sort -V (Version sort) 进行版本号大小比较
# 原理：将两个版本号传给 sort -V 排序，如果第一个输出的是目标版本(1.7.0)，说明当前版本更大或相等
IS_GE_170=$(printf "%s\n%s" "$VERSION" "1.7.0" | sort -V | head -n1)

if [ "$IS_GE_170" = "1.7.0" ]; then
    # 分支一：版本号 >= 1.7.0
    echo "版本大于等于 1.7.0，执行新版本的密码重置流程..."
    echo "请根据提示输入新密码（需要输入两次）..."
    echo ""
    
    # 执行重置命令，usm 工具会自动提示输入两次密码
    # 工具会检测到密码提示并等待用户输入
    usm dre user resetpwd -u sysadmin
    # read -p "脚本将执行密码重置操作，按回车键继续..." CONFIRM
    # 检查上一条命令是否执行成功
    if [ $? -eq 0 ]; then
        echo ""
        echo "已重置完密码，密码为用户自定义输入。"
        echo ""
        echo "========================================="
        echo "✓ 密码重置脚本执行完成！"
        echo "SCRIPT_EXECUTION_COMPLETED"
        echo "========================================="
        echo ""
    else
        echo "错误: 密码重置命令执行失败！"
        exit 1
    fi

else
    # 分支二：版本号 < 1.7.0
    echo "版本小于 1.7.0，执行旧版本的数据库直接更新流程..."
    
    # 定义需要执行的 SQL 语句
    SQL_CMD="update unify_user set password='544122138744EF2BDB08CCC7DA2BB1FA7751551B99416550881FF76AE6AD0977',login_times=0 where username='sysadmin';"
    
    # 执行 kubectl exec 进入容器执行 psql 命令
    # 注意：使用 -it 参数保持交互式终端，以便输入数据库密码
    # 工具会检测到 "Password for user hikdba:" 提示并等待用户输入
    kubectl exec -it postgres-0-stolon-keeper1-0 -c stolon-keeper -n middleware -- \
        psql -h postgres-0-stolon-proxy -U hikdba -d ops -c "$SQL_CMD"
    
    # 检查 kubectl 命令是否执行成功
    if [ $? -eq 0 ]; then
        echo ""
        echo "初始密码已重置为 Hik@1234"
        echo ""
        echo "========================================="
        echo "✓ 密码重置脚本执行完成！"
        echo "SCRIPT_EXECUTION_COMPLETED"
        echo "========================================="
        echo ""
    else
        echo ""
        echo "错误: 数据库密码更新操作失败！请检查 Pod 状态或数据库连接。"
        exit 1
    fi
fi