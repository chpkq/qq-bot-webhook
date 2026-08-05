# QQ Webhook Service

这是一个通过 QQ 官方机器人向指定 QQ 号发送纯文本私聊消息的服务。服务同时运行 FastAPI HTTP 接口和 QQ Bot Gateway 客户端，默认监听 9002 端口。

## QQ 机器人准备

1. 在 QQ 开放平台创建机器人，获取 AppID 和 AppSecret。
2. 为机器人启用 C2C 消息事件，并确认机器人可以接收用户私聊。
3. 将凭证写入本地 .env 文件，不要提交到 Git。

## Docker 启动

    cp .env.example .env
    docker compose up --build -d

服务地址：

    http://127.0.0.1:9002

## 注册 QQ 号

在 QQ 中向机器人发送以下任一指令：

    /register 123456
    /注册 123456

服务从 QQ 事件中读取 user_openid，并将它与指令中的普通 QQ 号保存。重复注册是幂等操作；已被其他 OpenID 占用的 QQ 号会被拒绝。

## 发送消息

    curl -X POST http://127.0.0.1:9002/webhook \
      -H 'Content-Type: application/json' \
      -d '{"qq_number":"123456","title":"问候","content":"你好"}'

服务会将 `title` 和 `content` 按“标题换行内容”的格式合并后发送。成功响应包含 QQ 平台返回的
`message_id`。未注册的 QQ 号返回 404，QQ 平台发送失败返回 502。

## 请求日志与错误排查

每个接口请求都会记录方法、路径、客户端地址、状态码、耗时和 `request_id`。响应会通过
`X-Request-ID` 返回同一个请求 ID；422 参数错误还会在响应的 `detail` 中返回具体字段、错误类型和校验原因。

Docker 环境查看日志：

    docker compose logs -f qq-bot-webhook

## 本地开发

安装 [uv](https://docs.astral.sh/uv/)，然后在项目根目录执行：

    uv sync --locked
    uv run --locked pytest
    uv run --locked ruff check .
    uv run --locked ruff format --check .
    uv run --locked uvicorn app.main:app --host 0.0.0.0 --port 9002

`uv sync` 会根据 `uv.lock` 创建或同步 `.venv`，开发依赖会自动安装。依赖升级后使用
`uv lock --upgrade`，并提交更新后的 `uv.lock`。

## 健康检查

- GET /healthz：进程存活检查。
- GET /readyz：数据库和 QQ Gateway 就绪检查。

HTTP 接口暂不提供鉴权。部署到公网前，应在反向代理或网络层限制访问来源。
