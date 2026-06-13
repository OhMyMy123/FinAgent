# FinAgent Java Tools (V3.1)

Spring Boot Mock 业务 Tool 服务：提供信用卡账单 / 交易查询 HTTP API，供 Python Agent 层调用。

## 环境

- JDK **17+**
- Maven **3.8+**

## 启动

```powershell
cd java-tools
mvn spring-boot:run
```

服务地址：http://127.0.0.1:8080

## API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/health` | 健康检查 |
| GET | `/api/bills/{month}/summary` | 账单概览 |
| GET | `/api/bills/{month}/transactions` | 交易明细 |

查询参数（transactions）：

- `minAmount`（默认 0）
- `limit`（默认 20）
- `merchantKeyword`（默认空）

## 与 Python 后端联调

1. 启动本服务（8080）
2. 在 `backend/.env` 配置：

```
JAVA_TOOL_BASE_URL=http://127.0.0.1:8080
```

3. 重启 Python 后端（8000）
4. `GET http://127.0.0.1:8000/api/health` 应显示 `"java_tool_backend":"http"`

## 示例

```powershell
curl http://127.0.0.1:8080/api/health
curl http://127.0.0.1:8080/api/bills/2026-05/summary
curl "http://127.0.0.1:8080/api/bills/2026-05/transactions?minAmount=1000"
```
