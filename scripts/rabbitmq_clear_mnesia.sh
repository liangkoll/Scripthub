#!/bin/bash

# 兼容特殊环境下的 date 命令
if [ -x "/usr/bin/dre_hide/date" ]; then
    DATE_CMD="/usr/bin/dre_hide/date"
else
    DATE_CMD="date"
fi

NAMESPACE="middleware" # 建议将命名空间提取为变量，方便修改
POD_KEYWORD="rabbitmq"

# 获取当前节点名
get_current_node_name() {
    local NODE_CURRENT_NAME
    # 优先尝试通过 kubectl 获取
    NODE_CURRENT_NAME=$(kubectl get nodes --field-selector=metadata.name=$(hostname) -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)

    if [[ -z "$NODE_CURRENT_NAME" ]]; then
        NODE_CURRENT_NAME=$(grep -oP '(?<=--hostname-override=)[^ $]+' /etc/systemd/system/kubelet.service.d/10-kubeadm.conf 2>/dev/null)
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

# 获取目标 Pod 名称
get_pod_name() {
    local NODE_NAME=$1
    local POD_NAME
    POD_NAME=$(kubectl get pod -n="$NAMESPACE" -o=wide | grep "$POD_KEYWORD" | grep "${NODE_NAME}" | awk '{print $1}')
    echo "$POD_NAME"
}

# 【核心优化】不依赖 directpv，直接从 Pod 资源定义中获取绑定的 PVC 名称
get_pvc_names_from_pod() {
    local pod_name=$1
    # 提取 spec.volumes 中所有 persistentVolumeClaim.claimName 并去重
    kubectl get pod "$pod_name" -n "$NAMESPACE" -o jsonpath='{range .spec.volumes[*]}{.persistentVolumeClaim.claimName}{"\n"}{end}' 2>/dev/null | grep -v '^$' | sort -u
}

get_pv_name_from_pvc() {
    local pvc_name=$1
    kubectl get pvc "$pvc_name" -n "$NAMESPACE" -o jsonpath='{.spec.volumeName}' 2>/dev/null
}

# 删除 mnesia 挂载路径下的数据
delete_mnesia_path() {
    local pod_uid=$1
    local pvc_name=$2
    # 注意：这里的路径结构依赖于具体的 CSI 驱动实现，保持你原有的路径逻辑
    local MNESIA_PATH="/var/lib/kubelet/pods/${pod_uid}/volumes/kubernetes.io~csi/${pvc_name}/mount"
    
    if [ -d "$MNESIA_PATH" ]; then        
        rm -rf "$MNESIA_PATH/*"
        echo "[$(${DATE_CMD} +'%Y-%m-%d %H:%M:%S')] Successfully deleted mounting path: $MNESIA_PATH"
        return 0
    else
        echo "[$(${DATE_CMD} +'%Y-%m-%d %H:%M:%S')] Deleting path is Error: $MNESIA_PATH not found"
        return 1
    fi
}

# --- 主执行逻辑 ---

# 1. 获取基础信息
NODE_NAME=$(get_current_node_name)
POD_NAME=$(get_pod_name "$NODE_NAME")

if [ -z "$POD_NAME" ]; then
    echo "Error: ${POD_KEYWORD} pod is not exist on node ${NODE_NAME}"
    exit 1
fi
echo "Target Pod: $POD_NAME on Node: $NODE_NAME"

# 2. 提前获取 Pod UID (crictl 操作比较耗时，不需要在循环里重复执行)
POD_UID=$(crictl ps --name ^${POD_KEYWORD}$ -a -o yaml 2>/dev/null | grep io.kubernetes.pod.uid: | awk '{print $2}' | head -n 1)

if [ -z "$POD_UID" ]; then
    echo "Error: Failed to get Pod UID via crictl."
    exit 1
fi

# 3. 循环检查与清理
timeout=$((3 * 60))
start_time=$(${DATE_CMD} +%s)

while true; do
    # 获取该 Pod 关联的所有 PVC 名称
    PVC_NAMES=$(get_pvc_names_from_pod "$POD_NAME")
    
    if [ -n "$PVC_NAMES" ]; then
        echo "Found PVCs: $PVC_NAMES"
        ALL_VOLUMES_DEL=true
        
        for pvc_name in $PVC_NAMES; do
            pv_name=$(get_pv_name_from_pvc "$pvc_name")
            if [ -n "$pv_name" ]; then
               echo "Mapping PVC '$pvc_name' to PV (Volume): '$pv_name'"
               delete_mnesia_path "$POD_UID" "$pv_name"
               if [ $? -ne 0 ]; then
                  ALL_VOLUMES_DEL=false
               fi
            else
               echo "Warning: Failed to find PV name for PVC $pvc_name"
        fi
        done
    else
        echo "No PVC found attached to pod $POD_NAME, unable to delete volume data."
        ALL_VOLUMES_DEL=false
    fi
    
    # 如果数据已经成功删除则跳出循环
    if [ "$ALL_VOLUMES_DEL" = true ]; then
        echo "Mnesia data have been successfully deleted. Exiting the mission."
        break
    fi
    
    # 超时判断
    current_time=$(${DATE_CMD} +%s)
    if [ $((current_time - start_time)) -gt $timeout ]; then
        echo "Warning: PVC data deletion timeout after ${timeout}s, please check manually or restart the server."
        break
    fi
    
    # 间隔5s重试
    sleep 5
done