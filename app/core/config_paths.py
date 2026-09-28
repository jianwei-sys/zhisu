"""定位项目根目录下的 .env（用于 pydantic-settings 加载）。

app.core.config 在任意工作目录被导入时，都能稳定找到项目根的 .env，
不依赖启动时在哪个目录。
"""
from pathlib import Path

# app/core/ -> 上两级是项目根
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = str(PROJECT_ROOT / ".env")
