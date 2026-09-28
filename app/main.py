from fastapi import FastAPI, Depends
from redis.asyncio import Redis

app = FastAPI(title="知素项目")

# 生成redis连接依赖
async def get_redis():
    redis = Redis(
        host="127.0.0.1",
        port=6379,
        password="123456",
        db=0,
        decode_responses=True
    )
    try:
        yield redis
    finally:
        await redis.aclose()


@app.get("/")
async def index():
    return {"msg": "FastAPI启动成功！redis已准备好"}

# 写入redis
@app.get("/set/{key}/{value}")
async def set_redis(key: str, value: str, redis: Redis = Depends(get_redis)):
    await redis.set(key, value)
    return {"result": "ok", key: key, "value": value}

# 读取redis
@app.get("/get/{key}")
async def get_redis_val(key: str, redis: Redis = Depends(get_redis)):
    val = await redis.get(key)
    return {"key": key, "value": val}
