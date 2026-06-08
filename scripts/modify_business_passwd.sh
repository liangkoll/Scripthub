#!/bin/bash

# 此脚本用于修改 unify-basic 的 admin 用户数据库密码
# 工具会通过检测 read 命令自动进入交互模式

echo "脚本将执行 unify-basic 密码重置操作，按回车键继续..."
read CONFIRM

# 提示输入数据库密码
echo ""
echo "请输入数据库 hikdba 密码:"
read DB_PASSWORD

# 第一步：查询 unify-basic 版本
echo ""
echo "正在查询 unify-basic 版本..."
echo ""

VERSION_OUTPUT=$(kubectl exec postgres-0-stolon-keeper1-0 -c stolon-keeper -n middleware -- \
    bash -c "export PGPASSWORD='$DB_PASSWORD' && psql -h postgres-0-stolon-proxy -U hikdba -d ops -t -A -c \"select version from ops_component where component_code='unify-basic';\"" 2>&1)

if [ $? -ne 0 ]; then
    echo "错误: 查询 unify-basic 版本失败！请检查 Pod 状态或数据库连接。"
    echo "$VERSION_OUTPUT"
    exit 1
fi

# 提取版本号（去除首尾空格）
VERSION=$(echo "$VERSION_OUTPUT" | tr -d '[:space:]')

if [ -z "$VERSION" ]; then
    echo "错误: 无法解析 unify-basic 版本号"
    echo "查询结果: $VERSION_OUTPUT"
    exit 1
fi

echo "当前 unify-basic 版本为: $VERSION"
echo ""

# 第二步：根据版本号执行不同的 SQL 更新
# 比较版本号是否 >= 2.3.0
IS_GE_230=$(printf "%s\n%s" "$VERSION" "2.3.0" | sort -V | head -n1)

if [ "$IS_GE_230" = "2.3.0" ]; then
    # 版本 >= 2.3.0，需要清空 salt 字段
    echo "版本大于等于 2.3.0，执行新版本的密码重置流程..."
    SQL_CMD="update unify_user set password='544122138744EF2BDB08CCC7DA2BB1FA7751551B99416550881FF76AE6AD0977',salt='',login_times=0 where username='admin';"
else
    # 版本 < 2.3.0，不需要清空 salt 字段
    echo "版本小于 2.3.0，执行旧版本的密码重置流程..."
    SQL_CMD="update unify_user set password='544122138744EF2BDB08CCC7DA2BB1FA7751551B99416550881FF76AE6AD0977',login_times=0 where username='admin';"
fi

# 执行 SQL 更新
echo "正在执行密码重置..."
echo ""

UPDATE_OUTPUT=$(kubectl exec postgres-0-stolon-keeper1-0 -c stolon-keeper -n middleware -- \
    bash -c "export PGPASSWORD='$DB_PASSWORD' && psql -h postgres-0-stolon-proxy -U hikdba -d basic -c \"$SQL_CMD\"" 2>&1)

if [ $? -ne 0 ]; then
    echo "错误: 密码重置操作失败！请检查数据库连接。"
    echo "$UPDATE_OUTPUT"
    exit 1
fi

echo "$UPDATE_OUTPUT"
echo ""
echo "========================================="
echo "✓ 密码重置成功！"
echo "初始密码为: Hik@1234"
echo "========================================="
echo ""
echo "SCRIPT_EXECUTION_COMPLETED"
