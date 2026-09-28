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

    # MySQL 连接组件（拼成 DSN，口令无需手工 URL 编码）
    MYSQL_HOST: str = "127.0.0.1"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "zhisu"
    MYSQL_PASSWORD: str = ""
    MYSQL_DB: str = "zhisu"
    # 可选：如直接给完整 DSN 则优先用这个值；留空则按上面的组件拼
    MYSQL_DSN: str | None = None

    # Redis（Docker 容器，口令见 docker/docker-compose.yml）
    REDIS_DSN: str = "redis://:123456@127.0.0.1:6379/0"

    # 认证 —— 双 Token 有效期
    JWT_SECRET: str = "change-me-before-running"
    JWT_ALG: str = "HS256"
    JWT_ACCESS_TTL: int = 900  # 15 分钟
    JWT_REFRESH_TTL: int = 604800  # 7 天

    # 登录失败锁定
    LOGIN_MAX_FAIL: int = 5
    LOGIN_LOCK_TTL: int = 900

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
        return self


settings = Settings()
