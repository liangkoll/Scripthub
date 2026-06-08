#!/bin/bash
SCRIPT_DIR=$(cd $(dirname $0) || exit 1; pwd)
red_color='\033[31m'
green_color='\033[32m'
reset_color='\033[0m'
yellow_color='\033[33m'

check_server_status(){
    local server_pod_name=$1
    local namespace=$2 
    
    # 获取pod状态，确保只匹配完整的pod名称
    local server_status=$(kubectl get pods  -owide -n "$namespace" 2>/dev/null | grep -w "$server_pod_name" | awk '{print $3}')
    
    # 检查kubectl命令执行是否成功
    if [[ $? -ne 0 ]]; then
        echo -e "${red_color}ERROR: 执行kubectl命令失败，请检查kubectl配置${reset_color}"
        return 0
    fi
    
    # 检查是否找到对应的pod
    if [[ -z "$server_status" ]]; then
        echo -e "${red_color}ERROR: 未找到名为 $server_pod_name 的pod${reset_color}"
        return 0
    fi
    
    # 判断服务状态
    if [[ "$server_status" == "Running" ]]; then
        echo "$server_pod_name 服务状态为 $server_status"
    else
        echo -e "${red_color}ERROR: $server_pod_name 服务状态异常，当前状态为 $server_status${reset_color}"
        return 0
    fi
}

check_server_log(){
    local server_pod_name=$1
    local namespace=$2
    local error_log_file="ops_error.log"

    # 获取pod名称（添加命名空间参数）
    local pod_name=$(kubectl get pods -owide -n "$namespace" 2>/dev/null | grep -w "$server_pod_name" | awk '{print $1}')
    
    # 检查是否找到pod
    if [[ -z "$pod_name" ]]; then
        echo -e "${red_color}ERROR: 在命名空间 $namespace 中未找到名为 $server_pod_name 的pod${reset_color}"
        return 0
    fi

    echo "正在检查pod $pod_name 的ERROR日志..."

    # 获取日志并过滤ERROR信息（移除-f参数，使用静态日志）
    local error_logs=$(kubectl logs "$pod_name" -n "$namespace" 2>/dev/null | grep -i "ERROR")
    
    # 检查kubectl命令执行状态
    if [[ $? -ne 0 ]]; then
        echo -e "${red_color}ERROR: 获取pod $pod_name 日志失败${reset_color}"
        return 0
    fi

    # 判断是否有ERROR日志
    if [[ -n "$error_logs" ]]; then
        # echo -e "${red_color}发现ERROR日志:${reset_color}"
        # echo "$error_logs"
        
        # 将ERROR日志保存到文件
        echo "=== Pod: $pod_name (命名空间: $namespace) ERROR日志 ===" >> "$error_log_file"
        echo "$error_logs" >> "$error_log_file"
        echo "==========================================" >> "$error_log_file"
        echo ""
        
        echo -e "${red_color}ERROR: $server_pod_name 日志中存在错误信息（已保存到 $error_log_file）${reset_color}"
        return 0
    else
        echo -e "${green_color}SUCCESS: $server_pod_name 日志正常，未发现ERROR信息${reset_color}"
        return 0
    fi
}

check_systemctl_status(){
    local server_name=$1

    
    # 检查服务是否存在
    if ! systemctl list-unit-files | grep -q "^$server_name.service"; then
        echo -e "${red_color}ERROR: 服务 $server_name 不存在${reset_color}"
        return 0
    fi
    
    # 检查服务状态
    if systemctl is-active --quiet "$server_name"; then
        echo -e "${green_color}SUCCESS: 服务 $server_name 正在运行${reset_color}"
        return 0
    else
        local status=$(systemctl is-active "$server_name")
        echo -e "${red_color}ERROR: 服务 $server_name 状态异常，当前状态: $status${reset_color}"
        return 0
    fi
}

check_all_pods_in_namespace(){
    local namespace=$1

    
    echo "检查命名空间 $namespace 中的所有Pod状态..."
    
    # 获取所有pod的状态
    local pod_statuses=$(kubectl get pods -n "$namespace" -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.phase}{"\n"}{end}' 2>/dev/null)
    
    if [[ $? -ne 0 ]]; then
        echo -e "${red_color}ERROR: 获取命名空间 $namespace 的Pod信息失败${reset_color}"
        return 0
    fi
    
    if [[ -z "$pod_statuses" ]]; then
        echo -e "${red_color}ERROR: 命名空间 $namespace 中没有Pod${reset_color}"
        return 0
    fi
    
    # 使用 awk 处理 Pod 状态，完全避免使用 read 命令（防止工具误判为交互模式）
    local result
    result=$(echo "$pod_statuses" | awk -F'\t' '
    BEGIN { 
        all_running = 1 
    }
    {
        pod_name = $1
        status = $2
        if (status == "Running") {
            print "GREEN|SUCCESS: " pod_name " 状态正常 (Running)"
        } else {
            print "RED|ERROR: " pod_name " 状态异常: " status
            all_running = 0
        }
    }
    END { 
        if (all_running) {
            print "GREEN|SUCCESS: 命名空间 '"$namespace"' 中的所有Pod都在运行"
        } else {
            print "RED|ERROR: 命名空间 '"$namespace"' 中有Pod状态异常"
        }
    }
    ')
    
    # 输出带颜色的结果
    echo "$result" | awk -F'|' '{
        if ($1 == "GREEN") {
            printf "\033[32m%s\033[0m\n", $2
        } else {
            printf "\033[31m%s\033[0m\n", $2
        }
    }'
    
    # 检查是否有错误
    if echo "$result" | grep -q "^RED|"; then
        return 0
    else
        return 0
    fi
}

check_k8s_env(){
    local overall_success=true
    
    echo "=== 检查Kubernetes环境 ==="

    # 检查systemd服务
    if ! check_systemctl_status "kubelet"; then
        overall_success=false
    fi
    
    if ! check_systemctl_status "containerd"; then
        overall_success=false
    fi
    
    # 检查kube-system命名空间中的所有Pod
    if ! check_all_pods_in_namespace "kube-system"; then
        overall_success=false
    fi
    
    # 检查kube-flannel命名空间中的所有Pod
    if ! check_all_pods_in_namespace "kube-flannel"; then
        overall_success=false
    fi

    if $overall_success; then
        echo -e "\033[32m=== Kubernetes环境检查通过 ===\033[0m"
        return 0
    else
        echo -e "\033[31m=== Kubernetes环境检查失败 ===\033[0m"
        return 0
    fi
}

check_firewalld_status(){
    echo "=== 防护墙状态 ==="
    check_systemctl_status "firewalld"
}

check_net_status(){
    local all_up=true
    
    echo "=== 检查网络接口状态 ==="
    
    # 检查 bond0 状态
    echo "检查 bond0 状态..."
    local bond0_state=$(ip a show bond0 2>/dev/null | grep -oP "state \K\w+")
    if [[ "$bond0_state" == "UP" ]]; then
        echo -e "${green_color}SUCCESS: bond0 状态为 UP${reset_color}"
    else
        echo -e "${red_color}ERROR: bond0 状态异常 - 当前状态: ${bond0_state:-不存在}${reset_color}"
        all_up=false
    fi
    
    # 检查 bond1 状态
    echo "检查 bond1 状态..."
    local bond1_state=$(ip a show bond1 2>/dev/null | grep -oP "state \K\w+")
    if [[ "$bond1_state" == "UP" ]]; then
        echo -e "${green_color}SUCCESS: bond1 状态为 UP${reset_color}"
    else
        echo -e "${red_color}ERROR: bond1 状态异常 - 当前状态: ${bond1_state:-不存在}${reset_color}"
        all_up=false
    fi
    
    # 检查 bond0 绑定的网口状态
    echo "检查 bond0 绑定的网口状态..."
    local bond0_slaves=$(cat /sys/class/net/bond0/bonding/slaves 2>/dev/null)
    if [[ -n "$bond0_slaves" ]]; then
        for slave in $bond0_slaves; do
            local slave_state=$(ip a show "$slave" 2>/dev/null | grep -oP "state \K\w+")
            if [[ "$slave_state" == "UP" ]]; then
                echo -e "${green_color}SUCCESS: bond0 绑定的网口 $slave 状态为 UP${reset_color}"
            else
                echo -e "${red_color}ERROR: bond0 绑定的网口 $slave 状态异常 - 当前状态: ${slave_state:-不存在}${reset_color}"
                all_up=false
            fi
        done
    else
        echo -e "${red_color}ERROR: 未找到 bond0 绑定的网口${reset_color}"
        all_up=false
    fi
    
    # 检查 bond1 绑定的网口状态
    echo "检查 bond1 绑定的网口状态..."
    local bond1_slaves=$(cat /sys/class/net/bond1/bonding/slaves 2>/dev/null)
    if [[ -n "$bond1_slaves" ]]; then
        for slave in $bond1_slaves; do
            local slave_state=$(ip a show "$slave" 2>/dev/null | grep -oP "state \K\w+")
            if [[ "$slave_state" == "UP" ]]; then
                echo -e "${green_color}SUCCESS: bond1 绑定的网口 $slave 状态为 UP${reset_color}"
            else
                echo -e "${red_color}ERROR: bond1 绑定的网口 $slave 状态异常 - 当前状态: ${slave_state:-不存在}${reset_color}"
                all_up=false
            fi
        done
    else
        echo -e "${red_color}ERROR: 未找到 bond1 绑定的网口${reset_color}"
        all_up=false
    fi
    
    # 输出总体结果
    if $all_up; then
        echo -e "${green_color}=== 网络接口状态检查通过 ===${reset_color}"
        return 0
    else
        echo -e "${red_color}=== 网络接口状态检查失败 ===${reset_color}"
        return 0
    fi
}


check_middleware_status(){
    local middleware_overall_success=true
    # 检查middleware命名空间中的所有Pod
    if ! check_all_pods_in_namespace "middleware"; then
        middleware_overall_success=false
    fi

    if $middleware_overall_success; then
        echo -e "\033[32m=== 中间件服务检查通过 ===\033[0m"
        echo " "
        return 0
    else
        echo -e "\033[31m=== 中间件服务检查失败 ===\033[0m"
        return 0
    fi
}

check_pg_connection_status(){
    local namespace="middleware"
    local overall_success=true
    
    echo "=== 检查 PostgreSQL 数据库连接状态 ==="
    
    # 检测存在的 PostgreSQL 集群
    local pg_clusters=$(kubectl get pods -n "$namespace" --no-headers 2>/dev/null | grep -oP "postgres-\d+" | sort -u)
    
    if [[ -z "$pg_clusters" ]]; then
        echo -e "${yellow_color}WARNING: 未发现 PostgreSQL 集群${reset_color}"
        return 0
    fi
    
    echo "发现 PostgreSQL 集群: $(echo $pg_clusters | tr '\n' ' ')"
    
    # 检查每个集群
    for cluster in $pg_clusters; do
        echo "--- 检查集群 $cluster ---"
        local cluster_success=true
        
        # 从对应集群的 secret 获取密码（尝试多个可能的 secret 名称）
        local pg_password=""
        local secret_names=("$cluster-init-user")
        
        for secret_name in "${secret_names[@]}"; do
            pg_password=$(kubectl get secret -n "$namespace" "$secret_name" -o jsonpath='{.data.password}' 2>/dev/null | base64 -d)
            if [[ -n "$pg_password" ]]; then
                echo "使用 secret: $secret_name"
                break
            fi
        done
        
        if [[ -z "$pg_password" ]]; then
            echo -e "${red_color}ERROR: 无法为集群 $cluster 获取数据库密码${reset_color}"
            overall_success=false
            cluster_success=false
            continue
        fi
        
        # 获取该集群的所有 proxy pods
        local proxy_pods=$(kubectl get pods -n "$namespace" --no-headers 2>/dev/null | grep "$cluster-stolon-proxy-" | awk '{print $1}')
        
        if [[ -z "$proxy_pods" ]]; then
            echo -e "${yellow_color}WARNING: 集群 $cluster 未找到 proxy pods${reset_color}"
            continue
        fi
        
        # 检查该集群的每个 proxy pod
        local cluster_proxy_success=true
        for pod in $proxy_pods; do
            echo "检查 pod: $pod"
            
            # 使用 PGPASSWORD 环境变量进行连接测试
            local connection_test=$(kubectl exec -n "$namespace" "$pod" -- env PGPASSWORD="$pg_password" psql -h localhost -U postgres -d postgres -c "SELECT 1;" 2>/dev/null)
            
            if [[ $? -eq 0 ]] && echo "$connection_test" | grep -q "1"; then
                echo -e "${green_color}SUCCESS: Pod $pod 数据库连接正常${reset_color}"
                
                # 可选：获取更多数据库信息
                local db_info=$(kubectl exec -n "$namespace" "$pod" -- env PGPASSWORD="$pg_password" psql -h localhost -U postgres -d postgres -c "SELECT version();" 2>/dev/null | head -n 3 | tail -n 1)
                echo "数据库版本: $db_info"
            else
                echo -e "${red_color}ERROR: Pod $pod 数据库连接失败${reset_color}"
                overall_success=false
                cluster_success=false
                cluster_proxy_success=false
                
                # 诊断信息
                echo "诊断信息:"
                kubectl exec -n "$namespace" "$pod" -- ps --aux 2>/dev/null | grep postgres || echo "无法获取进程信息"
            fi
            echo ""
        done
        
        # 汇总集群状态
        if $cluster_proxy_success; then
            echo -e "${green_color}✓ 集群 $cluster 所有 proxy 连接正常${reset_color}"
        else
            echo -e "${red_color}✗ 集群 $cluster 有 proxy 连接失败${reset_color}"
        fi
        
        echo "----------------------------------------"
    done
    
    # 输出总体结果
    if $overall_success; then
        echo -e "${green_color}=== 所有 PostgreSQL 集群连接检查通过 ===${reset_color}"
        return 0
    else
        echo -e "${red_color}=== PostgreSQL 集群连接检查失败 ===${reset_color}"
        return 0
    fi
}

#检查所有 IP
check_bond_ip_in_hosts() {
    local ip_found=false
    local bond_type=""
    local missing_ips=()
    
    echo "=== 严格检查 bond IP 在 /etc/hosts 中的配置 ==="
    
    local bonds=("bond0" "bond1")
    
    for bond in "${bonds[@]}"; do
        echo "--- 检查 $bond ---"
        local bond_ips=$(ip addr show "$bond" 2>/dev/null | grep -oP 'inet \K[\d.]+')
        
        if [[ -z "$bond_ips" ]]; then
            echo -e "${yellow_color}WARNING: 未找到 $bond 的 IP 地址${reset_color}"
            continue
        fi
        
        echo "$bond 的 IP 地址: $bond_ips"
        
        for ip in $bond_ips; do
            if grep -q "$ip" /etc/hosts; then
                echo -e "${green_color}SUCCESS: $bond IP $ip 在 /etc/hosts 中存在${reset_color}"
                ip_found=true
                bond_type="$bond"
                
                local hostname=$(grep "$ip" /etc/hosts | awk '{print $2}' | head -1)
                [[ -n "$hostname" ]] && echo "对应主机名: $hostname"
            else
                missing_ips+=("$bond:$ip")
                echo -e "${red_color}ERROR: $bond IP $ip 在 /etc/hosts 中不存在${reset_color}"
            fi
        done
        
        # 如果当前 bond 有 IP 在 hosts 中，就认为这个 bond 有效
        if $ip_found; then
            break
        fi
    done
    
    # 结果汇总
    if $ip_found; then
        echo -e "${green_color}=== bond IP hosts 检查通过（${bond_type} IP 在 hosts 中）===${reset_color}"
        [[ ${#missing_ips[@]} -gt 0 ]] && echo -e "${yellow_color}注意：有 ${#missing_ips[@]} 个 IP 未在 hosts 中配置${reset_color}"
        return 0
    else
        echo -e "${red_color}=== bond IP hosts 检查失败（所有 bond IP 都不在 hosts 中）===${reset_color}"
        return 0
    fi
}



check_node_network_connectivity(){
    local overall_success=true
    
    echo "=== 检查当前节点到Kubernetes其他节点的网络连通性 ==="
    
    # 获取当前节点名称
    local current_node=$(hostname)
    echo "当前节点: $current_node"
    
    # 获取所有节点名称
    local node_names=$(kubectl get node -o jsonpath='{.items[*].metadata.name}' 2>/dev/null)
    
    if [[ $? -ne 0 ]] || [[ -z "$node_names" ]]; then
        echo -e "${red_color}ERROR: 获取 Kubernetes 节点失败${reset_color}"
        return 0
    fi
    
    echo "Kubernetes集群节点: $node_names"
    echo ""
    
    # 检查节点间的连通性
    local node_array=($node_names)
    local total_nodes=${#node_array[@]}
    
    if [[ $total_nodes -eq 0 ]]; then
        echo -e "${red_color}ERROR: 未找到任何节点${reset_color}"
        return 0
    fi
    
    echo "开始从当前节点 $current_node 到其他节点的 ping 测试..."
    echo "----------------------------------------"
    
    local node_success=true
    local tested_count=0
    
    # 对每个目标节点进行 ping 测试
    for ((j=0; j<total_nodes; j++)); do
        local target_node="${node_array[j]}"
        
        # 跳过当前节点（如果当前节点在Kubernetes节点列表中）
        if [[ "$target_node" == "$current_node" ]]; then
            echo "跳过当前节点: $target_node"
            continue
        fi
        
        tested_count=$((tested_count + 1))
        echo -n "-> $target_node: "
        
        # 使用 ping 命令测试连通性（发送 3 个包，超时 2 秒）
        if ping -c 3 -W 2 "$target_node" >/dev/null 2>&1; then
            echo -e "${green_color}连通正常${reset_color}"
        else
            echo -e "${red_color}连通失败${reset_color}"
            node_success=false
            overall_success=false
        fi
    done
    
    # 如果当前节点不在Kubernetes节点列表中，测试所有节点
    if [[ $tested_count -eq 0 ]]; then
        echo "当前节点 $current_node 不在Kubernetes节点列表中，测试所有节点:"
        echo "----------------------------------------"
        
        for ((j=0; j<total_nodes; j++)); do
            local target_node="${node_array[j]}"
            echo -n "-> $target_node: "
            
            if ping -c 3 -W 2 "$target_node" >/dev/null 2>&1; then
                echo -e "${green_color}连通正常${reset_color}"
            else
                echo -e "${red_color}连通失败${reset_color}"
                node_success=false
                overall_success=false
            fi
        done
    fi
    
    echo ""
    
    # 输出结果
    if $node_success; then
        echo -e "${green_color}✓ 当前节点 $current_node 到所有目标节点连通正常${reset_color}"
    else
        echo -e "${red_color}✗ 当前节点 $current_node 到部分节点连通失败${reset_color}"
    fi
    
    # 输出总体结果
    if $overall_success; then
        echo -e "${green_color}=== 网络连通性检查通过 ===${reset_color}"
        return 0
    else
        echo -e "${red_color}=== 网络连通性检查失败 ===${reset_color}"
        return 0
    fi
}

check_usm_server(){
    # 获取 HTTP 状态码
    local http_code=$(curl -skL -o /dev/null -w "%{http_code}" https://hserver.cluster:12827 2>/dev/null)
    
    # 检查 HTTP 状态码是否为成功状态（200-299）
    if [[ "$http_code" =~ ^2[0-9][0-9]$ ]]; then
        echo -e "${green_color}=== 服务巡检端口检查通过 (HTTP $http_code) ===${reset_color}"
        return 0
    else
        echo -e "${red_color}HTTP Status Code: $http_code${reset_color}"
        echo -e "${red_color}=== 服务巡检端口检查失败 ===${reset_color}"
        return 0
    fi
}

main(){
    check_firewalld_status
    check_net_status
    check_bond_ip_in_hosts
    check_node_network_connectivity
    check_usm_server
	check_k8s_env
    check_server_status  "unify-ops"  "default"
    check_server_log  "unify-ops"  "default"
    
    check_middleware_status
    check_pg_connection_status
}
main "$@"