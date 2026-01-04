# Quick Start - 快速开始指南

本指南将帮助你快速上手使用 Journal Abstract Collector 采集学术期刊的论文元数据和摘要。

## 1. 安装

### 1.1 克隆项目

```bash
git clone https://github.com/YOUR_USERNAME/journal-abstract-collector.git
cd journal-abstract-collector
```

### 1.2 创建 Conda 环境并安装依赖

```bash
# 创建 conda 环境
conda create -n kb python=3.10 -y

# 激活环境
conda activate kb

# 安装依赖
pip install -r requirements.txt
```

### 1.3 配置环境变量

```bash
# 复制环境变量模板
cp .env.example .env

# 编辑 .env 文件，设置你的邮箱
# CONTACT_EMAIL=your@email.com
```

**配置说明**：

| 变量 | 说明 |
|------|------|
| `CONTACT_EMAIL` |  Crossref、OpenAlex 等 API 要求提供联系邮箱。提供后可获得更高请求配额，出问题时 API 方会邮件通知而非直接封禁 IP |
| `CROSSREF_RATE` |  Crossref 请求速率（默认 10 次/秒）。多线程共享此限制，防止请求过快被封禁 |
| `OPENALEX_RATE` |  OpenAlex 请求速率（默认 15 次/秒） |


## 2. 基本使用
> **注意**：采集时`--journal` 参数指定的期刊必须在 `config/journals.yaml` 中配置。使用 `list-journals` 命令查看可用期刊。参考 [4. 添加自定义期刊](#4-添加自定义期刊) 自行添加新期刊。
### 2.1 查看可用期刊

```bash
python -m src.cli list-journals
```

输出示例：
```
┌──────────────────────────────────────────────────────────────────────┐
│                   Available Journal Configurations                    │
├─────────┬────────────┬──────────────────────────────────────┬────────┤
│ Key     │ Short Name │ Full Name                            │ Member │
├─────────┼────────────┼──────────────────────────────────────┼────────┤
│ aiaa    │ AIAA       │ American Institute of Aeronautics... │ 1387   │
│ nature  │ Nature     │ Nature Publishing Group              │ 339    │
│ ieee    │ IEEE       │ Institute of Electrical and Elec...  │ 263    │
└─────────┴────────────┴──────────────────────────────────────┴────────┘
```

### 2.2 初始化数据库

```bash
# 为 AIAA 期刊初始化数据库
python -m src.cli init-db --journal aiaa
```

这会创建 `data/aiaa_papers.db` 数据库文件。

### 2.3 采集论文



```bash
# 推荐：使用批次模式 + 并行处理（适合大规模采集）
python -m src.cli collect --journal aiaa --batch-mode --parallel --workers 10
```

**参数说明**：
- `--batch-mode`：按时间段分批采集，避免 Crossref cursor 超时问题
- `--parallel`：启用多线程并行处理，速度提升 5-10 倍
- `--workers`：并行工作线程数（默认 10，推荐 10-15）
- `--limit`：限制采集数量（不指定则采集全部）

**后台运行（推荐）**：

大规模采集可能需要数小时，建议使用 `nohup` 后台运行：

```bash
# 后台运行，日志输出到 collect.log
nohup python -m src.cli collect --journal aiaa --batch-mode --parallel --workers 10 > collect.log 2>&1 &

# 查看进度
tail -f collect.log

# 查看进程
ps aux | grep "src.cli"
```

### 2.4 查看统计

```bash
python -m src.cli stats --journal aiaa
```

输出示例：
```
┌────────────────────────────────────────────────────────────┐
│           Database Statistics: data/aiaa_papers.db         │
├──────────────────────────┬─────────────────────────────────┤
│ Metric                   │ Value                           │
├──────────────────────────┼─────────────────────────────────┤
│ Total Papers             │ 40282                           │
│ Papers with Abstract     │ 30170                           │
│ Abstract Coverage        │ 74.9%                           │
└──────────────────────────┴─────────────────────────────────┘

Abstract Source Distribution:
  openalex: 30099
  semanticscholar: 71
```

## 3. 查看和导出数据

### 3.1 方式一：VSCode SQLite 插件

1. 安装 VSCode 插件：[SQLite Viewer](https://marketplace.visualstudio.com/items?itemName=qwtel.sqlite-viewer)
2. 用 VSCode 打开 `data/aiaa_papers.db`
3. 可直接浏览和查询 papers 表

![SQLite Viewer 示例](../img/aiaa_kb.png)

### 3.2 方式二：导出为 JSON

```bash
# 使用 CLI 导出
python -m src.cli export-json --journal aiaa

# 或使用独立脚本（更多选项）
python scripts/export_to_json.py data/aiaa_papers.db --output data/export/aiaa

# 按年代分组导出
python scripts/export_to_json.py data/aiaa_papers.db --output data/export/aiaa --by-decade
```

导出的 JSON 文件位于 `data/export/aiaa/` 目录。

### 3.3 JSON 文件结构

```json
{
  "doi": "10.2514/1.a33291",
  "title": "Review of Formation Flying...",
  "abstract": "This paper reviews the state of...",
  "abstract_source": "openalex",
  "journal_title": "Journal of Spacecraft and Rockets",
  "issn": "0022-4650",
  "year": 2020,
  "volume": "57",
  "issue": "6",
  "pages": "1-20",
  "authors": ["Author One", "Author Two"],
  "publisher": "AIAA",
  "url_landing": "https://doi.org/10.2514/1.a33291"
}
```

## 4. 添加自定义期刊

### 4.1 Member ID vs ISSN：两种过滤方式

| 过滤方式 | 适用场景 | 示例 |
|----------|----------|------|
| `member_id` | 采集某出版商的**所有期刊** | AIAA 的全部期刊（约 10+ 种） |
| `issn` | 采集**单个特定期刊** | 只要 Journal of Fluid Mechanics |

- **Member ID**：Crossref 为每个出版商分配的唯一标识。使用它会获取该出版商下所有期刊的论文。
- **ISSN**：国际标准期刊编号，精确对应单个期刊。每个期刊通常有 Print ISSN 和 Online ISSN 两个。

### 4.2 方式一：使用 Member ID（采集出版商所有期刊）

**查找 Member ID**：访问 Crossref API 搜索出版商名称：
```
https://api.crossref.org/members?query=AIAA
```
返回 JSON 中的 `id` 字段即为 Member ID。

**配置示例**（采集 AIAA 所有期刊）：
```yaml
aiaa:
  name: "American Institute of Aeronautics and Astronautics"
  short_name: "AIAA"
  crossref:
    member_id: 1387
    type: "journal-article"
  date_ranges:
    - ["2020-01-01", "2025-12-31"]
```

### 4.3 方式二：使用 ISSN（采集单个期刊）

**查找 ISSN**：
- 期刊官网的 "About" 页面
- Google 搜索 `"期刊名" ISSN`
- Crossref API：`https://api.crossref.org/journals?query=fluid+mechanics`

**配置示例**（只采集 Journal of Fluid Mechanics）：
```yaml
jfm:
  name: "Journal of Fluid Mechanics"
  short_name: "JFM"
  description: "流体力学顶刊，Cambridge University Press 出版"
  crossref:
    issn:
      - "0022-1120"    # Print ISSN
      - "1469-7645"    # Online ISSN
    type: "journal-article"
  date_ranges:
    - ["2020-01-01", "2025-12-31"]
```

### 4.4 配置参数说明

| 参数 | 必填 | 说明 |
|------|------|------|
| `member_id` | 二选一 | Crossref 出版商 ID，采集该出版商所有期刊 |
| `issn` | 二选一 | ISSN 列表，精确采集单个期刊 |
| `date_ranges` | 推荐 | 分批采集的时间段，用于 `--batch-mode`，避免 cursor 超时 |
| `name` | 否 | 期刊/出版商全称，用于显示 |
| `short_name` | 否 | 简称，用于日志和文件命名 |
| `description` | 否 | 描述信息 |
| `type` | 否 | 文献类型，默认 `journal-article` |

> **注意**：`member_id` 和 `issn` 必须配置其中一个，这是 Crossref API 过滤的关键参数。

### 4.5 采集新期刊

```bash
# 初始化数据库
python -m src.cli init-db --journal jfm

# 采集论文
python -m src.cli collect --journal jfm --batch-mode --parallel --workers 10
```

## 5. 示例数据说明

项目包含 AIAA 期刊的示例数据，供参考：

| 文件/目录 | 说明 |
|-----------|------|
| `data/aiaa_papers.db` | AIAA 论文数据库（40,282 篇论文） |
| `data/export/aiaa/` | 导出的 JSON 文件（按年代分组） |
| `logs/` | 采集日志示例 |

## 6. 常见问题

### Q: 为什么有些论文没有摘要？

摘要覆盖率取决于数据源（OpenAlex、Semantic Scholar）的收录情况。早期论文（1960年代之前）摘要覆盖率较低。

### Q: 采集速度太慢怎么办？

使用并行模式：
```bash
python -m src.cli collect --journal aiaa --parallel --workers 15
```
也可以适当提高速率限制

### Q: 大量采集时出现 cursor 过期错误？

使用推荐的批次模式命令（默认应使用此命令）：
```bash
python -m src.cli collect --journal aiaa --batch-mode --parallel --workers 15
```

批次模式会按配置的时间段分批采集，每批使用独立的 cursor，避免长时间运行导致的 cursor 过期问题。

### Q: 如何采集单个特定期刊而非整个出版商？

使用 ISSN 过滤，详见 [4.3 方式二：使用 ISSN](#43-方式二使用-issn采集单个期刊)。

## 7. 下一步

- 查看 [技术文档.md](./TECHNICAL_DOCUMENTATION.md) 了解项目架构和数据流
- 查看 `config/journals.yaml` 了解完整的配置选项
- 查看 `data/export/aiaa/` 中的示例数据
