# RankWitness

**一道题超时，为什么排名反而上升了？** RankWitness 读取一段 Python / pandas 评分程序，自动构造能改变评测结论的小表，再运行原程序核实结果。无需模型、API 密钥或真实评测日志。

[项目报告](REPORT.md) · [PDF 阅读版](docs/RankWitness.pdf) · [六组实验记录](experiments/studies.json) · [离线演示](docs/demo.html) · [English](docs/EN.md)

![一次超时让 A 从 1 分升到 2 分，超过得分 1.5 的 B。下方显示实际执行的评分分支和参与聚合的行数。](docs/fallback.png)

## 一分钟复现

推荐 Python 3.12。在项目根目录的虚拟环境内运行下列命令。Windows 可用 `py -3.12 -m venv .venv` 创建环境，再运行 `.venv\Scripts\Activate.ps1`。Linux 和 macOS 可用 `python3.12 -m venv .venv` 和 `source .venv/bin/activate`。

```bash
python -m pip install -r requirements-lock.txt .
rankwitness analyze examples/fallback.py
python out/fallback/reproduce.py
```

第二条命令找到反例时返回 **1**。报告已经写入 `out/fallback/`。直接在浏览器中打开 `report.html`，选择一种性质，再切换「原始」与「变化后」查看得分、有效题集和路径。也可以从仓库下载 [离线演示](docs/demo.html)，保存成 HTML 后打开。

**只分析可信的本地脚本。** 回放会执行原始 Python 代码。报告与复现脚本都包含源码，分享前请检查内容。

## 试用自己的评分函数

将以下代码保存为 `evaluate.py`。

```python
def evaluate(df):
    return df.groupby("model")["score"].mean()
```

```bash
rankwitness analyze evaluate.py --tasks 3 --min-score 0 --max-score 100
rankwitness analyze examples/fastchat.py --failure -1 --min-score 1 --max-score 10
rankwitness analyze examples/complete.py --check failure --check duplicate
```

输入约定为两组模型 A、B，每组有相同的题号。工具生成 `model`、`task`、`score`、`status` 四列。正常记录状态为 `ok`，超时状态为 `timeout`，分数默认为 NaN。返回值是以模型为索引的分数 Series，或只含 `score` 列的同类 DataFrame。支持顶层 `scores = df.groupby("model")["score"].mean()` 写法。

| 检查 | 反例满足的条件 |
| --- | --- |
| `failure` | 一条记录超时后，发生超时的模型从严格落后变为严格领先 |
| `dominance` | 一方所有题的原始分数均更高，最终总分却更低 |
| `monotonicity` | 单题原始分数增加，模型自身的汇总分数下降 |
| `coverage` | 模型实际参与聚合的题号集合不同，哪怕两边数量相同 |
| `duplicate` | 追加一条已有记录的副本后，严格胜负互换 |

五项检查采用「分数越高越好」的约定。不同评测目标可以只选择相关性质。比如允许弃答的评测可采用成功样本均分，同时单列覆盖率。工具能展示这一选择的后果，无法替作者决定指标。

## 使用边界

- 支持变量别名、列投影、布尔筛选、`dropna`、常数 `fillna`、按模型和题号去重、仿射分数变换、单参数辅助函数和输入缺失值分支。按模型分组后可使用 `mean / sum / min / max / count`。见 [支持范围和具体语法](docs/language.md)。
- 每个模型默认最多 3 题，最多可设 8 题。只产生一处变动。`--timeout-ms` 默认给每项搜索 5000 毫秒。按题数递增求解，找到最少题数后尝试缩小分值，分值本身不保证全局最小。
- 每项单独返回 `CONFIRMED`、`NO_WITNESS`、`UNKNOWN`。退出码 0 表示所有选中项在范围内未发现反例，1 表示至少有一个已复现反例，2 表示无已复现反例但有未决项，3 表示文件或配置错误。命令行参数语法错误由 argparse 返回 2。CI 应检查 JSON 中每一项状态。

| 输出文件 | 用途 |
| --- | --- |
| `report.html` | 可离线交互的中文报告 |
| `result.json` | 逐项结论、限制、源代码、路径与反例 |
| `cases.csv` | 可直接查看的原始表和变动表 |
| `reproduce.py` | 只需 pandas 即可重新运行原评分逻辑并断言结果 |

## 验证与开发

```bash
python -m pytest -q
python experiments/benchmark.py
python experiments/case_studies.py
python examples/verify_sources.py
```

前三条命令在安装完成后可离线执行。最后一条联网核对两个公开项目的固定版本、哈希和评分表达式。[实验方法与原始结果](REPORT.md) 覆盖独立穷举、变异、随机测试、词法规则和优化消融。

- [前端](src/rankwitness/frontend.py) 分析表、列、分支和函数调用。
- [符号编码](src/rankwitness/symbolic.py) 将评分与排名关系转换为线性整数约束。
- [具体回放](src/rankwitness/runtime.py) 在 pandas 上运行原评分程序，核对分数和有效行。
- [独立穷举](experiments/oracle.py) 使用有理数计算小范围基准答案。

原创代码采用 [MIT 许可](LICENSE)。[上游案例](examples/SOURCES.md) 保留原项目的 Apache 2.0 许可。
