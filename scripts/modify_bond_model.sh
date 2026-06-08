#!/bin/bash
# 备份目录
BACKUP_DIR="/tmp/network_backup_$(date +%Y%m%d%H%M%S)"

get_current_node_name() {
    # local NODE_NAME
    NODE_CURRENT_NAME=$(hostname)
    # Try via kubectl first
    if [[ ! $NODE_CURRENT_NAME =~ ^hserver[0-9]+$ ]]; then
        NODE_CURRENT_NAME=$(kubectl get nodes --field-selector=metadata.name=$(hostname) -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
    fi
    if [[ -z "$NODE_CURRENT_NAME" ]]; then
        NODE_CURRENT_NAME=$(grep -oP '(?<=--hostname-override=)[^ $]+' /etc/systemd/system/kubelet.service.d/10-kubeadm.conf)
        if [ -z "$NODE_CURRENT_NAME" ]; then
            NODE_CURRENT_NAME=$(systemctl status kubelet 2>&1 | grep -o -- '--hostname-override=[^ ]*' | cut -d= -f2)
        fi
    fi

    if [[ -z "$NODE_CURRENT_NAME" ]]; then
        echo "Error: Failed to determine current node name." >&2
        exit 1
    else
        echo "$NODE_CURRENT_NAME"
    fi
}

restart_flannel_proxy(){
    local red_color='\033[31m'
    local green_color='\033[32m'
    local reset_color='\033[0m'
    local delete_success=true
    
    # 获取当前节点名称
    local node_name
    node_name=$(get_current_node_name)
    if [[ $? -ne 0 ]]; then
        echo -e "${red_color}ERROR: 无法获取当前节点名称${reset_color}"
        return 1
    fi

    echo "当前节点名称: $node_name"
    
    # 重启flannel pod
    echo "=== 重启flannel pod ==="
    local flannel_pod
    flannel_pod=$(kubectl get pods -n kube-flannel --field-selector="spec.nodeName=$node_name" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
    
    # 如果field-selector方式失败，使用grep方式
    if [[ -z "$flannel_pod" ]]; then
        flannel_pod=$(kubectl get pods -n kube-flannel -o wide 2>/dev/null | grep -w "$node_name" | awk '{print $1}')
    fi

    # 检查是否找到flannel pod
    if [[ -z "$flannel_pod" ]]; then
        echo -e "${red_color}ERROR: 在节点 $node_name 上未找到pod${reset_color}"
        delete_success=false
    else
        echo "找到flannel pod: $flannel_pod"
        
        # 删除flannel pod（会自动重建）
        if kubectl delete pod "$flannel_pod" -n kube-flannel >/dev/null 2>&1; then
            echo -e "${green_color}成功删除pod: $flannel_pod${reset_color}"
        else
            echo -e "${red_color}ERROR: 删除pod失败${reset_color}"
            delete_success=false
        fi
    fi

    echo -e "\n=== 重启stolon-proxy pods ==="
    # 获取所有stolon-proxy pod名称（可能多个）
    local proxy_pods=()
    
    # 使用kubectl的JSON输出方式更可靠地获取pod列表
    while IFS= read -r pod; do
        if [[ -n "$pod" ]]; then
            proxy_pods+=("$pod")
        fi
    done < <(kubectl get pods -n middleware -o json 2>/dev/null | \
             jq -r --arg node "$node_name" '.items[] | select(.spec.nodeName == $node and .metadata.name | contains("stolon-proxy")) | .metadata.name' 2>/dev/null)
    
    # 如果jq方式失败，使用grep方式作为备选
    if [[ ${#proxy_pods[@]} -eq 0 ]]; then
        while IFS= read -r pod; do
            if [[ -n "$pod" ]]; then
                proxy_pods+=("$pod")
            fi
        done < <(kubectl get pods -n middleware -o wide 2>/dev/null | grep "stolon-proxy" | grep -w "$node_name" | awk '{print $1}')
    fi

    # 检查是否找到proxy pods
    if [[ ${#proxy_pods[@]} -eq 0 ]]; then
        echo -e "${red_color}ERROR: 在节点 $node_name 上未找到pods${reset_color}"
        delete_success=false
    else
        echo "找到 ${#proxy_pods[@]} 个pod: ${proxy_pods[*]}"
        
        # 批量删除proxy pods
        local delete_count=0
        for pod in "${proxy_pods[@]}"; do
            if kubectl delete pod "$pod" -n middleware >/dev/null 2>&1; then
                echo -e "${green_color}成功删除pod: $pod${reset_color}"
                ((delete_count++))
            else
                echo -e "${red_color}ERROR: 删除pod $pod 失败${reset_color}"
                delete_success=false
            fi
        done
        echo "总共删除了 $delete_count 个pod"
    fi

    # 返回最终状态
    if [[ "$delete_success" == true ]]; then
        echo -e "\n${green_color}所有pod重启操作完成${reset_color}"
        return 0
    else
        echo -e "\n${red_color}部分pod重启操作失败${reset_color}"
        return 1
    fi
}

confirm_configuration(){
    # 获取所有物理网口，排除已有的bond接口，并只选择状态为up的接口
    PHYSICAL_INTERFACES=($(ip -o link show | grep lower_up -i | awk '$0 ~ / (eth[0-9]+|en[a-zA-Z0-9]+):/ {print substr($2, 1, length($2)-1)}'))
    NET_NUME=${#PHYSICAL_INTERFACES[@]}

    # 配置信息输出到临时文件
    ( echo "物理网口列表:"
    echo "${PHYSICAL_INTERFACES[@]}"
    ) | tee /tmp/net_interface.cfg

    # 用户确认配置是否正确
    read -p "确认网口配置的结果是否正确？(yes/no): " yn
    
    case $yn in
        [Yy][Ee]* ) echo "配置确认通过";;
        [Nn][Oo]* ) echo "配置被拒绝，退出脚本"; exit 1;;
        * ) echo "无效输入，默认继续";;
    esac
}
backup_firewalld(){
    mkdir -p /etc/firewalld_backup/zones
    cp -r /etc/firewalld/zones /etc/firewalld_backup/zones
}
restore_firewalld(){
    if [ ! -d /etc/firewalld_backup/zones ]; then
        cp -r /etc/firewalld_backup/zones /etc/firewalld/
    fi
    firewall-cmd --reload
}
# 备份函数
backup_network_config() {
    mkdir -p "$BACKUP_DIR"
    
    echo "正在备份网络配置到 $BACKUP_DIR..."
    nmcli -g NAME connection show | while read -r CONN; do
        echo -e "[connection]\n$(nmcli -s connection show "$CONN")" > "$BACKUP_DIR/${CONN}.nmconnection"
    done

    echo "备份完成，备份文件路径：$BACKUP_DIR"
    echo ""
}
# 函数：删除未正确绑定的slave接口
delete_incorrect_slave_interfaces() {
    local BOND_NAME_SLAVE=$1
    local EXPECTED_SLAVES=($2)

    # 参数检查
    if [ -z "$BOND_NAME_SLAVE" ]; then
        echo "Error: BOND_NAME_SLAVE is empty or invalid."
        return 1
    fi

    # echo "Deleting incorrect slave interfaces for bond: $BOND_NAME_SLAVE"

    # 获取当前 bond 接口的所有 slave 接口
    # echo "DEBUG: Checking bond interface $BOND_NAME_SLAVE"
    # ip a show master $BOND_NAME_SLAVE

    # echo "DEBUG: Extracting slave interfaces with grep and awk"
    # ip a show master $BOND_NAME_SLAVE | grep -o '^[0-9]\+: [^:@]\+'
    CURRENT_SLAVES_List=($(ip a show master $BOND_NAME_SLAVE | grep -o '^[0-9]\+: [^:@]\+' | awk '{print $2}'))

    # echo "DEBUG: Final list of slave interfaces"
    # echo "Current slaves: ${CURRENT_SLAVES_List[@]}"

    # 删除不在预期列表中的 slave 接口
    for SLAVE_IF in "${CURRENT_SLAVES_List[@]}"; do
        if [[ ! " ${EXPECTED_SLAVES[*]} " =~ ${SLAVE_IF} ]]; then
            echo "Deleting incorrect slave interface: $SLAVE_IF"
            nmcli connection delete bond-slave-$SLAVE_IF
        fi
    done
}
# 函数：创建或修改bond接口
setup_bond_interface() {
    BOND_NAME=$1
    MODE=$2
    # 修改现有的bond接口模式
    nmcli connection modify $BOND_NAME mode $MODE
    nmcli connection up $BOND_NAME
}
firewall_add_rules(){
    BOND_NAME=$1
    # 检查 BOND_NAME 是否有效
    if [ -z "$BOND_NAME" ]; then
        echo "Error: BOND_NAME is not set."
        exit 1
    fi
    CURRENT_SLAVES_List=($(ip a show master $BOND_NAME | grep -o '^[0-9]\+: [^:@]\+' | awk '{print $2}'))
    # 检查 CURRENT_SLAVES_List 是否为空
    if [ ${#CURRENT_SLAVES_List[@]} -eq 0 ]; then
        echo "Warning: No slave interfaces found for bond $BOND_NAME."
    fi
    if [ "$BOND_NAME" == "bond0" ]; then
        for IF in "${CURRENT_SLAVES_List[@]}"; do
            if firewall-cmd --permanent --zone=trusted --change-interface="$IF"; then
                echo "Interface $IF added to trusted zone."
            else
                echo "Failed to add interface $IF to trusted zone."
            fi
        done
        # 将 bond0 本身绑定到 trusted zone
        if firewall-cmd --permanent --zone=trusted --change-interface="$BOND_NAME"; then
            echo "Bond interface $BOND_NAME added to trusted zone."
        else
            echo "Failed to add bond interface $BOND_NAME to trusted zone."
        fi
    elif [ "$BOND_NAME" == "bond1" ]; then
        for IF in "${CURRENT_SLAVES_List[@]}"; do
            if firewall-cmd --permanent --zone=public --change-interface="$IF"; then
                echo "Interface $IF added to public zone."
            else
                echo "Failed to add interface $IF to public zone."
            fi
        done
        # 将 bond1 本身绑定到 public zone
        if firewall-cmd --permanent --zone=public --change-interface="$BOND_NAME"; then
            echo "Bond interface $BOND_NAME added to public zone."
        else
            echo "Failed to add bond interface $BOND_NAME to public zone."
        fi
    else
        echo "Error: Invalid bond name '$BOND_NAME'."
        exit 1
    fi
}
# 函数：设置Bonding接口的从属接口
setup_bonding_slaves() {
    MODE=$1
    BOND_NAME=$2
    INTERFACE_1=$3
    INTERFACE_2=$4
    if ! nmcli connection show | grep -q "$BOND_NAME"; then
        # 创建新的bond接口
        nmcli connection add con-name $BOND_NAME type bond ifname $BOND_NAME mode $MODE
        nmcli connection up $BOND_NAME
    fi
    # 定义期望的slave接口列表
    EXPECTED_SLAVES=($INTERFACE_1)
    if [ ! -z "$INTERFACE_2" ]; then
        # echo $INTERFACE_1
        EXPECTED_SLAVES+=($INTERFACE_2)
    fi
    # echo $BOND_NAME
    # 删除未正确绑定的slave接口
    delete_incorrect_slave_interfaces $BOND_NAME "${EXPECTED_SLAVES[@]}"
    # 添加新的从属接口
    for INTERFACE in "${EXPECTED_SLAVES[@]}"; do
        if ! nmcli connection show --active | grep -q "bond-slave-$INTERFACE"; then
            nmcli connection add type bond-slave ifname $INTERFACE master $BOND_NAME
            nmcli connection up bond-slave-$INTERFACE
        fi
    done
    firewall_add_rules ${BOND_NAME}
}
# 检查并询问用户选择模式
choose_mode() {
    BOND_MODE=$(cat /proc/net/bonding/bond0 | grep "Bonding Mode:")
    echo "当前bond模式:"
    echo $BOND_MODE
    echo ""
    echo "请选择bonding模式:"
    echo "1. Active-Backup（主备模式）"
    echo "2. Balance-TLB（自适应传输负载均衡模式）"
    echo "3. Balance-ALB（自适应负载均衡模式，接收端的负载均衡）"
    echo "4. 802.3ad（LACP动态链路聚合模式）"
    echo "5. Balance-RR（轮询模式）"
    echo "6. Balance-XOR（平衡异或模式）"
    echo "7. Broadcast（广播模式）"
    
    # 设置默认值为1（Active-Backup）
    read -p "输入选项编号 [默认 1]: " CHOICE

    # 如果用户直接回车，则将CHOICE设置为默认值1
    CHOICE=${CHOICE:-1}

    case $CHOICE in
        1) MODE="active-backup" ;;
        2) MODE="balance-tlb" ;;
        3) MODE="balance-alb" ;;
        4) MODE="802.3ad" ;;
        5) MODE="balance-rr" ;;
        6) MODE="balance-xor" ;;
        7) MODE="broadcast" ;;
        *) echo "无效的选择"; exit 1 ;;
    esac

    echo "您选择了模式: $MODE"
}
backup_firewalld
confirm_configuration
backup_network_config

# 根据你的具体情况调整
if [ "$NET_NUME" -eq 2 ]; then
    choose_mode
    setup_bonding_slaves $MODE bond0 ${PHYSICAL_INTERFACES[0]}
    setup_bonding_slaves $MODE bond1 ${PHYSICAL_INTERFACES[1]} ""
    setup_bond_interface bond0 $MODE
    setup_bond_interface bond1 $MODE
elif [ "$NET_NUME" -eq 3 ]; then
    choose_mode
    setup_bonding_slaves $MODE bond0 ${PHYSICAL_INTERFACES[0]} ${PHYSICAL_INTERFACES[2]}
    setup_bonding_slaves $MODE bond1 ${PHYSICAL_INTERFACES[1]} ""
    setup_bond_interface bond0 $MODE
    setup_bond_interface bond1 $MODE
elif [ "$NET_NUME" -ge 4 ]; then
    choose_mode
    setup_bonding_slaves $MODE bond0 ${PHYSICAL_INTERFACES[0]} ${PHYSICAL_INTERFACES[2]}
    setup_bonding_slaves $MODE bond1 ${PHYSICAL_INTERFACES[1]} ${PHYSICAL_INTERFACES[3]}
    setup_bond_interface bond0 $MODE
    setup_bond_interface bond1 $MODE
else
    echo "不支持的网口数量: $NET_NUME"
    exit 1
fi
echo "重置防火墙规则"
# 重新加载防火墙配置
if firewall-cmd --reload; then
    echo "Firewall configuration reloaded successfully."
else
    echo "Failed to reload firewall configuration."
fi
# restore_firewalld
echo "配置完成，请检查网络连接。"
BOND_MODE_NEW=$(cat /proc/net/bonding/bond0 | grep "Bonding Mode:")
echo "修改完后，当前bond模式:"
echo $BOND_MODE_NEW
NODE_CURRENT_NAME=$(kubectl get nodes --field-selector=metadata.name=$(hostname) -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
restart_flannel_proxy

