#!/bin/bash

# =================================================================
#      AI 招聘助理 - 启动器 (v2.0 中央枢纽版)
# =================================================================
# v2.0 更新:
# - 不再创建独立的 'ai_recruitment_qdrant' 容器。
# - 【核心】改为检查并连接到统一的中央数据库 'ai_database_hub'。
# - 保留所有其他功能。
# =================================================================

# --- 配置区 ---
PYTHON_SCRIPT_NAME="90.py" # 这是您的招聘助理Python程序
# 【【【 核心修改：所有程序都指向这一个中央数据库 】】】
CENTRAL_DB_CONTAINER_NAME="ai_database_hub"


# --- 核心修正: 自动切换到脚本所在目录 ---
cd "$(dirname "$0")"


echo "========================================================"
echo "         AI 招聘助理 - 正在连接中央数据库启动..."
echo "========================================================"
echo ""

# --- 步骤 1: 检查并确保【中央数据库】正在运行 ---
echo "[1/3] 正在检查中央数据库 (${CENTRAL_DB_CONTAINER_NAME}) 状态..."
if [ -n "$(docker ps -q -f name=^/${CENTRAL_DB_CONTAINER_NAME}$)" ]; then
    echo "      > 状态: ✅ 中央数据库正在运行。"
elif [ -n "$(docker ps -aq -f name=^/${CENTRAL_DB_CONTAINER_NAME}$)" ]; then
    echo "      > 状态: 检测到已停止的中央数据库，正在重启..."
    docker start ${CENTRAL_DB_CONTAINER_NAME}
    echo "      > 状态: ✅ 中央数据库已启动。"
else
    echo "      > 状态: ❌ 严重错误: 未找到中央数据库 '${CENTRAL_DB_CONTAINER_NAME}'！"
    echo "      >      请先运行创建数据库的 'docker run...' 命令，或启动另一个AI程序来创建它。"
    read -p "按任意键退出..."
    exit 1
fi
echo ""


# --- 步骤 2: 设置网络代理 ---
echo "[2/3] 正在设置网络代理..."
export HTTP_PROXY="http://127.0.0.1:2080"
export HTTPS_PROXY="http://127.0.0.1:2080"
unset all_proxy
unset ALL_PROXY
echo "      > 网络代理已设置为: http://127.0.0.1:2080"
echo ""

# --- 步骤 3: 启动 Python 主程序 ---
echo "[3/3] 正在启动 Python 主程序 (${PYTHON_SCRIPT_NAME})..."
echo "-------------------------- [ 程序日志开始 ] --------------------------"
echo ""

python3 "${PYTHON_SCRIPT_NAME}"

# --- 脚本结束后的提示 ---
echo ""
echo "-------------------------- [ 程序日志结束 ] --------------------------"
echo ""
echo "========================================================"
echo "               主程序已关闭"
echo "========================================================"
echo "[提示] 中央数据库 (${CENTRAL_DB_CONTAINER_NAME}) 仍在后台运行。"
echo ""

read -p "所有任务已完成，按任意键退出此启动器窗口..."