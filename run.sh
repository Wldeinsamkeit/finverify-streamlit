#!/bin/bash

echo "🚀 启动数验 FinVerify 平台..."
echo ""

if [ -f .env ]; then
    echo "🔐 加载 .env 环境变量..."
    set -a
    source .env
    set +a
fi

# 检查 Streamlit 是否安装
if ! command -v streamlit &> /dev/null; then
    echo "📦 安装 Streamlit..."
    pip3 install streamlit
    
    if [ $? -ne 0 ]; then
        echo "❌ 安装失败，请手动运行: pip3 install streamlit"
        exit 1
    fi
fi

echo "✅ Streamlit 已就绪"
echo "🌐 启动应用服务器..."
echo ""

# 启动 Streamlit 应用
PORT=${PORT:-8505}
echo "📍 访问地址: http://localhost:${PORT}"
streamlit run app.py --server.port "$PORT"
