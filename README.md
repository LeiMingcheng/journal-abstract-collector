# Journal Abstract Collector

学术期刊论文元数据和摘要采集工具。通过 Crossref、OpenAlex、Semantic Scholar 等 API 自动获取指定期刊的论文信息。

## 特性

- **多数据源支持**：从 Crossref 获取元数据，从 OpenAlex/Semantic Scholar 获取摘要
- **灵活的期刊配置**：通过 YAML 配置文件定义期刊，支持 Crossref Member ID 或 ISSN 过滤
- **高效并行处理**：多线程采集，速度提升 5-10 倍
- **断点续传**：支持中断后恢复采集
- **多种导出格式**：SQLite 数据库 + JSON 导出

## 快速开始

示例教程请查看 [快速开始](docs/QUICK_START.md)

```bash
# 创建并激活 conda 环境
conda create -n kb python=3.10 -y
conda activate kb

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env，设置 CONTACT_EMAIL

# 查看可用期刊
python -m src.cli list-journals

# 采集 AIAA 论文（推荐命令）
python -m src.cli collect --journal aiaa --batch-mode --parallel --workers 15

# 导出为 JSON
python -m src.cli export-json --journal aiaa
```

## 框架运行原理

### 数据流

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Crossref   │────▶│  OpenAlex   │────▶│   SQLite    │
│  (元数据)    │     │  (摘要)      │     │  (存储)     │
└─────────────┘     └─────────────┘     └─────────────┘
       │                   │
       │            ┌──────┴──────┐
       │            │             │
       ▼            ▼             ▼
   期刊过滤     摘要获取      备用来源
   (member_id)  (优先级1)   Semantic Scholar
                            (优先级2)
```

### 采集流程

1. **Crossref API** 获取论文元数据（DOI、标题、作者、期刊等）
2. 对每篇论文，按优先级尝试获取摘要：
   - **OpenAlex**（覆盖率约 75%）
   - **Semantic Scholar**（备用源）
3. 数据标准化后存入 **SQLite 数据库**

### 并行处理和保护机制

| 机制 | 说明 |
|------|------|
| ThreadPoolExecutor | 多线程并行采集（默认 10 workers） |
| 线程安全速率限制 | 避免超出 API 限制 |
| 数据库写入队列 | 单线程写入避免 SQLite 锁冲突 |
| 断点续传 | Checkpoint 保存进度，支持恢复 |
| DOI 缓存 | 内存缓存已采集 DOI，快速去重 |

## Crossref Member ID

### 什么是 Member ID？

Crossref 为每个出版商分配唯一的 Member ID。使用 Member ID 可以精确筛选该出版商的所有期刊论文。

### 常用 Member ID

| 出版商 | Member ID |
|--------|-----------|
| AIAA | 1387 |
| Nature | 339 |
| IEEE | 263 |
| Elsevier | 78 |
| Springer | 297 |
| Wiley | 311 |
| ACS | 316 |

### 如何查找 Member ID？

访问 Crossref API：

```
https://api.crossref.org/members?query=出版商名称
```

例如查找 Springer：
```
https://api.crossref.org/members?query=Springer
```

返回 JSON 中的 `id` 字段即为 Member ID。

## ISSN 过滤

### 什么是 ISSN？

ISSN（国际标准期刊编号）是每个期刊的唯一标识。与 Member ID 不同，ISSN 精确对应**单个期刊**而非整个出版商。

### Member ID vs ISSN

| 过滤方式 | 范围 | 适用场景 |
|----------|------|----------|
| `member_id` | 出版商所有期刊 | 采集 AIAA、IEEE 等机构的全部期刊 |
| `issn` | 单个特定期刊 | 只采集 JFM、POF 等特定期刊 |

### 如何查找 ISSN？

- 期刊官网 "About" 页面
- Google 搜索 `"期刊名" ISSN`
- Crossref API：`https://api.crossref.org/journals?query=期刊名`

### 常用期刊 ISSN

| 期刊 | Print ISSN | Online ISSN |
|------|------------|-------------|
| Journal of Fluid Mechanics | 0022-1120 | 1469-7645 |
| Physics of Fluids | 1070-6631 | 1089-7666 |
| Physical Review Fluids | - | 2469-990X |

## Papers 表结构

数据存储在 SQLite 数据库的 `papers` 表中：

| 字段 | 类型 | 说明 |
|------|------|------|
| `doi` | VARCHAR(255) | DOI（主键） |
| `title` | TEXT | 论文标题 |
| `abstract` | TEXT | 摘要文本 |
| `abstract_source` | VARCHAR(50) | 摘要来源（openalex/semanticscholar） |
| `journal_title` | VARCHAR(500) | 期刊名称 |
| `issn` | VARCHAR(20) | ISSN |
| `year` | INTEGER | 发表年份 |
| `volume` | VARCHAR(50) | 卷号 |
| `issue` | VARCHAR(50) | 期号 |
| `pages` | VARCHAR(50) | 页码 |
| `authors` | TEXT | 作者列表（JSON 格式） |
| `publisher` | VARCHAR(200) | 出版商 |
| `url_landing` | VARCHAR(500) | 论文链接 |
| `is_open_access` | BOOLEAN | 是否开放获取 |
| `created_at` | DATETIME | 创建时间 |
| `updated_at` | DATETIME | 更新时间 |

## 配置文件

### 期刊配置 (config/journals.yaml)

```yaml
journals:
  # 方式一：使用 Member ID（采集出版商所有期刊）
  aiaa:
    name: "American Institute of Aeronautics and Astronautics"
    short_name: "AIAA"
    crossref:
      member_id: 1387           # Crossref Member ID（必须）
      type: "journal-article"
    date_ranges:                # 分批采集的日期范围（用于 batch-mode）
      - ["1960-01-01", "1979-12-31"]
      - ["1980-01-01", "1999-12-31"]
      - ["2000-01-01", "2025-12-31"]

  # 方式二：使用 ISSN（采集单个期刊）
  jfm:
    name: "Journal of Fluid Mechanics"
    short_name: "JFM"
    crossref:
      issn:                     # ISSN 列表（必须）
        - "0022-1120"
        - "1469-7645"
      type: "journal-article"
    date_ranges:
      - ["2020-01-01", "2025-12-31"]

default_journal: aiaa
```

**关键参数说明**：
- `member_id` 或 `issn`：**必须二选一**，用于 Crossref API 过滤
- `date_ranges`：用于 `--batch-mode` 分批采集，避免 cursor 超时
- 其他字段（name、short_name 等）：自行定义，用于显示和文件命名

### 环境变量 (.env)

```
CONTACT_EMAIL=your@email.com    # API 请求必需
LOG_LEVEL=INFO                  # 日志级别
```

## 命令参考

```bash
# 查看所有可用期刊
python -m src.cli list-journals

# 初始化数据库
python -m src.cli init-db --journal aiaa

# 采集论文（推荐：批次模式 + 并行处理）
python -m src.cli collect --journal aiaa --batch-mode --parallel --workers 15

# 限量采集（测试用）
python -m src.cli collect --journal aiaa --limit 100

# 导出为 JSON
python -m src.cli export-json --journal aiaa

# 查看统计
python -m src.cli stats --journal aiaa
```

## 示例数据

项目包含 AIAA 期刊的示例数据：

- `data/aiaa_papers.db` - AIAA 论文数据库（40,282 篇，74.9% 有摘要）
- `data/export/aiaa/` - 导出的 JSON 文件（按年代分组）

## 项目结构

```
├── src/
│   ├── cli.py              # 命令行接口
│   ├── pipeline.py         # 采集管道
│   ├── collectors/         # 数据源采集器
│   │   ├── crossref.py     # Crossref API
│   │   ├── openalex.py     # OpenAlex API
│   │   └── semanticscholar.py  # Semantic Scholar API
│   ├── storage/            # 数据存储
│   │   ├── database.py     # SQLite 管理
│   │   └── models.py       # 数据模型
│   └── utils/              # 工具函数
│       ├── config.py       # 配置加载
│       └── rate_limiter.py # 速率限制
├── config/
│   └── journals.yaml       # 期刊配置
├── scripts/
│   └── export_to_json.py   # JSON 导出脚本
├── data/                   # 数据目录
│   ├── aiaa_papers.db      # 示例数据库
│   └── export/             # 导出文件
└── docs/
    └── QUICK_START.md      # 快速开始指南
```

## License

MIT
