#!/bin/bash

# ==============================================================================
#      AI Ecosystem Core v16.0+ 启动器 v2.4 (中央枢纽版 - 路径修正)
# ==============================================================================
#
# v2.4 更新 (由AI助手修改):
# - 脚本现在会自动获取其所在目录，解决了在任何路径下执行时找不到文件的问题。
#   所有内部文件（Python脚本、模型目录）都将使用绝对路径，脚本变得更健壮。
#
# v2.3 更新:
# - 不再为自己创建独立的数据库，而是检查并连接到统一的中央数据库 "ai_database_hub"。
# - 保留所有自动下载模型、自动修改代码、自动设置代理的功能。
#
# ==============================================================================

# --- 【【【 核心修正：自动获取脚本所在目录 】】】 ---
# 这段代码能确保无论您在哪个文件夹下运行此脚本，它都能找到正确的文件。
SCRIPT_DIR=$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )


# --- 1. 用户配置区 (路径已改为动态获取) ---
PYTHON_SCRIPT_NAME="81.py"
# 【【【 核心修改：所有程序都指向这一个中央数据库 】】】
CENTRAL_DB_CONTAINER_NAME="ai_database_hub"
PROXY_URL="http://127.0.0.1:2080"
MODEL_REPO_URL="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIR_NAME="all-MiniLM-L6-v2" # 只保留文件夹名

# --- 【【【 核心修正：将文件名和目录名拼接成绝对路径 】】】 ---
PYTHON_SCRIPT_PATH="${SCRIPT_DIR}/${PYTHON_SCRIPT_NAME}"
MODEL_DIR_PATH="${SCRIPT_DIR}/${MODEL_DIR_NAME}"


# --- 脚本主逻辑 ---
clear
echo "========================================================"
echo "    AI Ecosystem Core v16.0+ 启动器 v2.4 (中央枢纽版)"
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
# 【【【 核心修正：使用绝对路径检查模型文件夹 】】】
if [ -d "$MODEL_DIR_PATH" ]; then
    echo "✅ 模型文件夹 '${MODEL_DIR_NAME}' 已存在，跳过下载。"
else
    echo ">> 模型文件夹不存在。正在为您从Hugging Face下载..."
    # 下载时，先切换到脚本所在目录，确保模型下载到正确位置
    cd "${SCRIPT_DIR}"
    
    git config --global http.proxy "${PROXY_URL}"
    git config --global https.proxy "${PROXY_URL}"
    git lfs install
    git clone ${MODEL_REPO_URL}

    # 【【【 核心修正：使用绝对路径检查下载结果 】】】
    if [ -d "$MODEL_DIR_PATH" ]; then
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
# 【【【 核心修正：使用绝对路径来检查和修改Python脚本 】】】
FIXED_LINE="SentenceTransformer('./all-MiniLM-L6-v2')"
if [ ! -f "$PYTHON_SCRIPT_PATH" ]; then
    echo "❌ 严重错误: Python 脚本 '${PYTHON_SCRIPT_NAME}' 在以下路径未找到:"
    echo "   ${PYTHON_SCRIPT_PATH}"
    read -p "按任意键退出..."
    exit 1
fi

if grep -q "${FIXED_LINE}" "${PYTHON_SCRIPT_PATH}"; then
    echo "✅ Python 脚本已配置为从本地加载模型。"
else
    echo ">> 正在自动修改 '${PYTHON_SCRIPT_NAME}'..."
    sed -i.bak "s|SentenceTransformer('all-MiniLM-L6-v2')|${FIXED_LINE} # 由启动器自动修改为本地路径|g" "${PYTHON_SCRIPT_PATH}"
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
# 【【【 核心修正：使用绝对路径来执行Python脚本 】】】
python3 "${PYTHON_SCRIPT_PATH}"

# --- 脚本结束 ---