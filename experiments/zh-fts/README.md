# 中文全文检索方案实测（2026-12-01）

在本机 OrbStack 里跑 PG 18：`Dockerfile` 构建一个装了 pg_bigm、zhparser（SCWS）、pg_jieba、PGroonga 的镜像，ParadeDB 用官方 `paradedb/paradedb:latest`（PG 18.7，`content::pdb.jieba`）。`dataset.json` 有 76 条中英日混写记忆（36 条相关 + 40 条与查询共用字词的干扰项）和 40 个带标准答案的查询；`run.py` 对每个方案取前 5 条。

复现：`docker build --network host -t zhfts-pg18 .`，起 `zhfts-a`（本镜像）和 `zhfts-b`（ParadeDB）两个容器，再 `python3 -I run.py zhfts-a zhfts-b`。

## 结果

| 方案 | hit@5 | MRR | 分词边界类 | 备注 |
|---|---|---|---|---|
| simple（PG 自带） | 0.35 | 0.34 | 0.10 | 不切中文，只有英文能用 |
| zhparser | 0.93 | 0.93 | 1.00 | 日文假名被切成单字 |
| jieba（jiebacfg） | 0.88 | 0.88 | 0.90 | 粗粒度把"吃晚饭"切成一个词，查"晚饭"落空 |
| jieba（jiebaqry） | 0.93 | 0.93 | 1.00 | 细粒度模式修好了上面的问题 |
| pg_bigm | 0.93 | 0.67 | 1.00 | 召回够，但干扰项经常排在前面 |
| PGroonga（`&@*`） | 0.93 | 0.91 | 1.00 | |
| ParadeDB（jieba） | 0.90 | 0.76 | 0.90 | 排序被干扰项拉低 |

同义改写类（4 题）所有方案都只命中 1 题：全文检索只认字面，这部分要靠向量检索。

## 怎么读这些数

- 单次确定性运行，没有运行间方差；但只有 40 题，**一题约等于 0.025**。zhparser、jiebaqry、PGroonga 之间 0.02 的差距是噪声，pg_bigm 和 ParadeDB 在 MRR 上落后 0.15–0.25 是实打实的。
- 语料和干扰项都是我编的，可能偏向某种写法；没有测规模（76 行时索引大小没有意义，PGroonga 的索引存在单独的文件里，`pg_relation_size` 显示 0）。
- 测的是全文检索单独的效果。实际系统里它和向量检索用 RRF 融合，所以这里的差距在最终结果里会被稀释。

## 维护状况（`gh api`，2026-12-01）

| 项目 | 最近推送 | 获取方式 |
|---|---|---|
| PGroonga | 2026-12-01 | 官方 apt 包（packages.groonga.org） |
| zhparser / SCWS | 2026-11-05 / 2026-11-24 | 源码编译；SCWS 要用发布包，git 版的 autotools 在新 automake 下报错 |
| pg_jieba | 2023-10-18 | 源码编译，两年多没更新 |
| pg_bigm | 2026-11-17 | 源码编译 |
| ParadeDB | 2026-12-01 | 官方镜像或包；AGPL-3.0 |

## 向量检索与融合（`embed.py`，同一数据集）

在本机 Mac（Apple Silicon，MPS）上用一次性 uv 环境跑：`uv run --no-project --python 3.12 --with 'sentence-transformers>=5' --with 'transformers>=4.56' --with torch python -I embed.py`。向量取前 20，和 PGroonga 的前 5 做 RRF（k=60）。

| 配置 | hit@5 | MRR | 同义改写类 | 日文类 |
|---|---|---|---|---|
| PGroonga 单用 | 0.93 | 0.91 | 0.25 | 1.00 |
| Qwen3-Embedding-0.6B 单用 | 0.97 | 0.80 | 1.00 | 0.67 |
| Qwen3-Embedding-0.6B + PGroonga | **1.00** | 0.89 | 1.00 | 1.00 |
| bge-m3 单用 | 1.00 | 0.76 | 1.00 | 1.00 |
| bge-m3 + PGroonga | 1.00 | 0.87 | 1.00 | 1.00 |

- EmbeddingGemma 没测成：`google/embeddinggemma-300m` 是 gated 仓库，要用 HuggingFace 账号接受许可后登录才能下载（401）。
- 两个模型都是 1024 维；本机编码 116 条文本 Qwen3 约 2.9s、bge-m3 约 6.2s（含首次预热，仅供量级参考）。
- 读法：向量把同义改写类从 1/4 补到 4/4，融合后 hit@5 到 1.00；但 MRR 比 PGroonga 单用低 0.02–0.04，因为向量会把语义相近的干扰项排进来。Qwen3 和 bge-m3 的差距在一题（0.025）左右，属于噪声。
