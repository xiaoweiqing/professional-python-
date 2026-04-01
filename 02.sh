#!/bin/bash
# ==============================================================================
# Ultimate Analysis Engine v21.5 - Phoenix Launcher v1.2 (最终正确版)
# ==============================================================================
# v1.2 更新: 恢复为Python程序设置全局代理。
# Python脚本内部将通过“外科手术式”操作来处理本地连接，这是最正确的架构。
# ==============================================================================

# --- 1. 用户配置区 ---
PYTHON_SCRIPT_NAME="02.py"
CENTRAL_DB_CONTAINER_NAME="ai_database_hub"
PROXY_URL="http://127.0.0.1:2080"
MODEL_REPO_URL="https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_DIR="paraphrase-multilingual-MiniLM-L12-v2"

# --- 脚本主逻辑 ---
clear
echo "================================================================="
echo "    Ultimate Analysis Engine v21.5 - Phoenix Launcher v1.2"
echo "================================================================="
echo ""

# --- 步骤 1: 检查核心依赖 ---
echo "[1/4] 正在检查核心依赖 (docker, git, git-lfs)..."
dependencies=("docker" "git" "git-lfs")
for cmd in "${dependencies[@]}"; do
    if ! command -v "$cmd" &> /dev/null; then
        echo "❌ 严重错误: 未找到命令 '$cmd'。请先安装它。"
        read -p "按任意键退出..."
        exit 1
    fi
done
echo "✅ 所有核心依赖已安装。"
echo ""

# --- 步骤 2: 检查并确保【中央数据库】正在运行 ---
echo "[2/4] 正在检查中央数据库 (${CENTRAL_DB_CONTAINER_NAME}) 状态..."
if [ -n "$(docker ps -q -f name=^/${CENTRAL_DB_CONTAINER_NAME}$)" ]; then
    echo "✅ [DB Hub] 中央数据库正在运行。"
elif [ -n "$(docker ps -aq -f name=^/${CENTRAL_DB_CONTAINER_NAME}$)" ]; then
    echo ">> [DB Hub] 检测到已停止的中央数据库，正在重启..."
    docker start "${CENTRAL_DB_CONTAINER_NAME}"
    echo "✅ [DB Hub] 中央数据库已启动。"
else
    echo "❌ 严重错误: 未找到中央数据库 '${CENTRAL_DB_CONTAINER_NAME}'！"
    echo "   请先运行 'docker run...' 命令创建并启动它。"
    read -p "按任意键退出..."
    exit 1
fi
echo ""

# --- 步骤 3: 检查并下载本地AI模型 ---
echo "[3/4] 正在检查本地AI模型 (${MODEL_DIR})..."
if [ -d "${MODEL_DIR}" ]; then
    echo "✅ 模型文件夹已存在，跳过下载。"
else
    echo ">> 模型文件夹不存在。正在从 Hugging Face 下载..."
    export http_proxy="${PROXY_URL}"
    export https_proxy="${PROXY_URL}"
    git lfs install
    git clone "${MODEL_REPO_URL}"
    unset http_proxy
    unset https_proxy
    if [ -d "${MODEL_DIR}" ]; then
        echo "✅ 模型已成功下载！"
    else
        echo "❌ 严重错误: 模型下载失败！请检查代理和网络。"
        read -p "按任意键退出..."
        exit 1
    fi
fi
echo ""

# --- 步骤 4: 配置代理并启动主程序 ---
echo "[4/4] 正在配置代理并启动 Python 主程序..."
# 【【【 核心修正：恢复设置代理 】】】
export HTTP_PROXY="${PROXY_URL}"
export HTTPS_PROXY="${PROXY_URL}"
export ALL_PROXY="${PROXY_URL}"

echo "✅ 代理已为Python程序激活: ${PROXY_URL}"
echo "------------------------------ [ 程序日志开始 ] -----------------------------"
echo ""
python3 "${PYTHON_SCRIPT_NAME}"

# --- 脚本结束 ---
echo ""
echo "------------------------------- [ 程序日志结束 ] ------------------------------"
echo ""
echo "================================================================="
echo " 引擎已关闭。按任意键退出此启动器窗口。"
echo "================================================================="
read -n 1 -s