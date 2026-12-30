# V5.5 文档与已有测试环境

所有路径以用户指定文件为准。以下命令中 $skill 指向安装目录。只有文档时先生成设计，不请求文档里的服务，不把设计数量算作用例通过数量。

~~~powershell
$skill = "$HOME/.codex/skills/star-automation-testing"
python -I "$skill/scripts/intake.py" --spec ./openapi.json --requirements ./需求.md
~~~

支持 Swagger 2.0、OpenAPI 3.0/3.1 常用结构和本地 $ref。JSON 使用标准库。YAML 需要在运行入口的解释器内安装 PyYAML，可在独立虚拟环境执行 python -m pip install "PyYAML>=6,<7"。使用该虚拟环境的 Python 调用入口。只给规范或只给需求也可分析。--requirements 可重复，接受 UTF-8 Markdown、TXT 和 DOCX 段落。工作目录 design/index.html 展示结果，requirements.json 保存原文节选与位置，仅本地使用，不直接上传。自动提取是启发式的，检查原始需求与测试环境差异，不把候选当成需求事实。

## 设计与筛选

- operations.json 含参数、第一层 JSON 字段、响应顶层类型和必填键、认证方案名称及需求来源。未实现外部引用、所有组合模式、完整 JSON Schema 校验和复杂序列化。目标根路径由用户授权的环境确定，需包含 API 前缀。
- 设计方法包括必填/缺失、枚举内外、整数与长度边界、前四个必填条件的判定表。true 表示提供。P0/P1/P2 是初始建议。补充实际业务约束、持久化校验、状态迁移和重复执行场景。写操作只走已审阅的隔离项目适配器。
- 仓库模式自动读取标准名 openapi 或 swagger 的 JSON/YAML 以及常见需求说明。检查 design/notes.json 中未解析文档。文档可能含隐私，不共享未审阅的报告。
- 从 review-draft.json 复制到本地 review.json，删除目标以外的操作，只保留确认无副作用的 GET。GET 也可能触发写入。按可信需求补全参数及字段等值 fields 或 UTF-8 文本 contains。草稿不自动执行。示例文件如下。

~~~json
{"cases":[{"id":"catalog-status","operation":"GET /items/{id}","status":200,"path":{"id":7},"query":{},"fields":{"active":true}}]}
~~~

## 复用已有服务

~~~powershell
python -I "$skill/scripts/intake.py" --target https://qa.example.invalid/api --review ./review.json --spec ./openapi.json --auth bearer
~~~

--spec 可省略，此时只按已审阅的 review.json 断言。目标必须明确且已授权，HTTPS 或本机回环 HTTP，禁用跟随重定向。每个用例独立会话。不要把密钥或个人信息放入命令行、查询参数或文档。仅在当前进程安全注入环境变量 STAR_AUTH_VALUE，默认 none 无需凭据。bearer 使用已有令牌，basic 使用 user:password，cookie 和 api-key 另加 --name 指定 Cookie 名或请求头名。不自动刷新、登录或绕过验证。凭据只用于可信环境，完成后清除当前会话中临时设置的变量。

直接运行会建立独立测试环境与报告，不启动或停止目标服务。检查目标是否正确、HTML、JUnit、业务断言和执行退出码。接口清单、代码覆盖和用例通过率分开报告。已注册的临时服务套件也可在 github.py 命令追加 --spec 和 --review，由适配器首条 contracts 提供回环服务环境变量名。仅支持有该配置的套件。
