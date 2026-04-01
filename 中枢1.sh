#!/bin/bash

# ==============================================================================
#      AI Ecosystem Core v16.0+ 启动器 v2.3 (中央枢纽版)
# ==============================================================================
#
# v2.3 更新:
# - 不再为自己创建独立的数据库，而是检查并连接到统一的中央数据库 "ai_database_hub"。
# - 保留所有自动下载模型、自动修改代码、自动设置代理的功能。
#
# ==============================================================================

# --- 1. 用户配置区 ---
PYTHON_SCRIPT_NAME="81.py"
# 【【【 核心修改：所有程序都指向这一个中央数据库 】】】
CENTRAL_DB_CONTAINER_NAME="ai_database_hub"
PROXY_URL="http://127.0.0.1:2080" # 已更新为您确认有效的端口
MODEL_REPO_URL="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIR="all-MiniLM-L6-v2"


# --- 脚本主逻辑 ---
clear
echo "========================================================"
echo "    AI Ecosystem Core v16.0+ 启动器 v2.3 (中央枢纽版)"
echo "========================================================"
echo ""

# --- 步骤 1: 检查核心依赖 ---
echo "[1/5] 正在检查核心依赖..."
dependencies=("docker" "git" "git-lfs")
for cmd in "${dependencies[@]}"; do
    if ! command -v $cmd &> /dev/null; then
        echo "❌ 错误: 未找到命令 '$cmd'。请先安装它。"
        read -p "按任意键退出..."
        exit 1
    fi
done
echo "✅ 所有核心依赖已安装。"
echo ""

# --- 步骤 2: 检查并确保【中央数据库】正在运行 ---
echo "[2/5] 正在检查中央数据库 (${CENTRAL_DB_CONTAINER_NAME}) 状态..."
if [ -n "$(docker ps -q -f name=^/${CENTRAL_DB_CONTAINER_NAME}$)" ]; then
    echo "✅ [DB Hub] 中央数据库正在运行。"
elif [ -n "$(docker ps -aq -f name=^/${CENTRAL_DB_CONTAINER_NAME}$)" ]; then
    echo ">> [DB Hub] 检测到已停止的中央数据库，正在重启..."
    docker start ${CENTRAL_DB_CONTAINER_NAME}
    echo "✅ [DB Hub] 中央数据库已启动。"
else
    echo "❌ 严重错误: 未找到中央数据库 '${CENTRAL_DB_CONTAINER_NAME}'！"
    echo "   请重新运行创建数据库的 'docker run...' 命令。"
    read -p "按任意键退出..."
    exit 1
fi
echo ""

# --- 步骤 3: 检查并下载本地AI模型 ---
echo "[3/5] 正在检查本地AI模型..."
if [ -d "$MODEL_DIR" ]; then
    echo "✅ 模型文件夹 '${MODEL_DIR}' 已存在，跳过下载。"
else
    echo ">> 模型文件夹不存在。正在为您从Hugging Face下载..."
    git config --global http.proxy "${PROXY_URL}"
    git config --global https.proxy "${PROXY_URL}"
    git lfs install
    git clone ${MODEL_REPO_URL}
    if [ -d "$MODEL_DIR" ]; then
        echo "✅ 模型已成功下载！"
    else
        echo "❌ 严重错误: 模型下载失败！请检查代理和网络。"
        git config --global --unset http.proxy
        git config --global --unset https.proxy
        read -p "按任意键退出..."
        exit 1
    fi
    git config --global --unset http.proxy
    git config --global --unset https.proxy
fi
echo ""

# --- 步骤 4: 自动修改Python脚本 ---
echo "[4/5] 正在检查 Python 脚本配置..."
FIXED_LINE="SentenceTransformer('./all-MiniLM-L6-v2')"
if grep -q "${FIXED_LINE}" "${PYTHON_SCRIPT_NAME}"; then
    echo "✅ Python 脚本已配置为从本地加载模型。"
else
    echo ">> 正在自动修改 '${PYTHON_SCRIPT_NAME}'..."
    sed -i.bak "s|SentenceTransformer('all-MiniLM-L6-v2')|${FIXED_LINE} # 由启动器自动修改为本地路径|g" "${PYTHON_SCRIPT_NAME}"
    echo "✅ 脚本修改成功！"
fi
echo ""

# --- 步骤 5: 配置并启动主程序 ---
echo "[5/5] 正在配置代理并启动 Python 主程序..."
export HTTP_PROXY="${PROXY_URL}"
export HTTPS_PROXY="${PROXY_URL}"
export ALL_PROXY="${PROXY_URL}"
echo "✅ 代理已激活: ${PROXY_URL}"
echo "-------------------------- [ 程序日志开始 ] --------------------------"
echo ""
python3 "${PYTHON_SCRIPT_NAME}"

# --- 脚本结束 ---
# ... (结束提示部分保持不变)