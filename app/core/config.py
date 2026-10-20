"""应用配置。

从 .env 读取，字段对照 docs/智宿-开发文档.md 6.4 节。
依赖 pydantic-settings，装第二批依赖之前本模块无法导入。

关键设计：MySQL DSN 用组件拼出来，而不是直接写整串 URL。
这样口令里带 @ / # / / 等特殊字符时，sqlalchemy.URL.create 会自动做
URL 编码，避免 "Zhisu@Db2026" 里的 @ 被误当成 URL 分隔符的坑
（错误表现：报错 Can't connect to MySQL server on 'Db2026@127.0.0.1'）。
"""
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from urllib.parse import quote_plus

from app.core.config_paths import ENV_FILE  # 项目根目录下的 .env


class Settings(BaseSettings):
    APP_ENV: str = "dev"
    CORS_ORIGINS: str = "*"

    # MySQL 连接组件（拼成 DSN，口令无需手工 URL 编码）
    MYSQL_HOST: str = "127.0.0.1"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "zhisu"
    MYSQL_PASSWORD: str = ""
    MYSQL_DB: str = "zhisu"
    # 可选：如直接给完整 DSN 则优先用这个值；留空则按上面的组件拼
    MYSQL_DSN: str | None = None

    # Redis（Docker 容器，口令见 docker/docker-compose.yml）
    REDIS_DSN: str = "redis://:Zhisu%40Redis2026@127.0.0.1:6379/0"

    # 认证 —— 双 Token 有效期
    JWT_SECRET: str = "change-me-before-running"
    JWT_ALG: str = "HS256"
    JWT_ACCESS_TTL: int = 900  # 15 分钟
    JWT_REFRESH_TTL: int = 604800  # 7 天

    # 刷新令牌 Cookie（设计 7.1：refresh 走 HttpOnly Cookie，不放响应体）
    COOKIE_SECURE: bool = False  # dev 关闭；prod 由 APP_ENV 自动打开
    REFRESH_COOKIE_NAME: str = "refresh_token"
    REFRESH_COOKIE_PATH: str = "/api/v1/auth/refresh"

    # 登录失败锁定
    LOGIN_MAX_FAIL: int = 5
    LOGIN_LOCK_TTL: int = 900

    # 管理员种子脚本
    SEED_ADMIN_PASSWORD: str | None = None
    SEED_ADMIN_REACTIVATE: bool = False

    # AI 问答库（Phase 10）：向量库 / 本地模型 / 云端兜底
    QDRANT_URL: str = "http://127.0.0.1:6333"
    QDRANT_API_KEY: str | None = None
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen2.5:7b"
    EMBED_MODEL: str = "nomic-embed-text"
    LLM_PROVIDER: str = "ollama"  # ollama | cloud
    LLM_MODEL: str | None = None  # cloud 模式使用的模型名
    LLM_API_KEY: str | None = None  # 云端兜底 key，仅从 .env 读取，绝不硬编码
    LLM_BASE_URL: str | None = None  # 云端 OpenAI 兼容 base_url

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _build_mysql_dsn(self) -> "Settings":
        if not self.MYSQL_DSN:
            # 手动拼，避免 str(URL.create(...)) 把口令 mask 成 ***
            user = quote_plus(self.MYSQL_USER)
            pwd = quote_plus(self.MYSQL_PASSWORD)
            self.MYSQL_DSN = (
                f"mysql+aiomysql://{user}:{pwd}"
                f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}"
                f"?charset=utf8mb4"
            )
        if self.APP_ENV.lower() in {"prod", "production"}:
            self.COOKIE_SECURE = True
            if self.JWT_SECRET == "change-me-before-running" or len(self.JWT_SECRET) < 32:
                raise ValueError("生产环境 JWT_SECRET 必须是至少 32 位的随机字符串")
            if self.CORS_ORIGINS.strip() == "*":
                raise ValueError("生产环境必须显式配置 CORS_ORIGINS")
        return self

    @property
    def cors_origins(self) -> list[str]:
        """把逗号分隔的跨域来源转换为中间件配置。"""
        value = self.CORS_ORIGINS.strip()
        if value == "*":
            return ["*"]
        return [origin.strip() for origin in value.split(",") if origin.strip()]


settings = Settings()
