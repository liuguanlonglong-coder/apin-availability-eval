# 指标定义登记表（v1.5 冻结）

论文中所有指标必须六要素齐全。统计单位一栏用于避免"名称说 check、实际统计 sample"的错位。

| 指标 | 全名 | 公式 | 统计单位 | 分子 | 分母 | 不纳入统计的情形 | 用途 |
|---|---|---|---|---|---|---|---|
| `EX` | Execution Accuracy（执行准确率） | Σ 1(agreement==EXACT ∧ exec_error==None) / N | 样本（每样本每方法为 1） | 生成 SQL 可执行且结果多重集合与金标准完全一致（含列置换归一）的样本数 | 全部预测数 N = 样本数 × 方法数 | 不得剔除：SQL 生成失败、执行失败、弃答、解析失败的样本一律留在分母；ROWCOUNT_ONLY 与 DIFFERENT 均计 0 | 核心结果指标 |
| `ResultAgreement_EXACT` | 结果一致率（仅 EXACT 档） | count(agreement==EXACT) / N | 样本 | agreement 为 EXACT 的样本数 | 全部预测数 N | 不区分是否发生列置换（置换已在 agreement 计算时归一） | 描述性，与 EX 差异仅在于是否要求 exec_error 为空 |
| `SQL_exec_fail_rate` | SQL 执行失败率 | count(exec_error≠None) / N | 样本 | SQL 已产出但 sqlite 执行抛错的样本数 | 全部预测数 N | 不含"未产出 SQL"（无 SQL 记 generator 失败，另由 n_no_sql 统计）；不含金标准自身执行失败 | 工程结果指标；不得与"约束违反"混计 |
| `Coverage` | 接受率（决策为 ACCEPT 的比例） | count(decision==ACCEPT) / N | 样本 | 决策为 ACCEPT 的样本数 | 全部预测数 N | REJECT 与 UNDECIDABLE 均计 0，不在分母中被剔除 | 决策层指标，须与 AbstentionRate 并列 |
| `AbstentionRate` | 弃答率 | count(decision≠ACCEPT) / N | 样本 | REJECT + UNDECIDABLE 的样本数 | 全部预测数 N | 解析失败的样本若无法读出 decision，按 UNDECIDABLE 处理，不得剔除 | 决策层指标；弃答换来的高 ACSR 不得直接解读为更优 |
| `accept_on_C` | C 类接受率 | count(decision==ACCEPT ∧ protected_constraint==0) / |C| | 样本 | C 类（正确组合对照）中被接受的样本数 | C 类样本数（本数据集 25） | A 类样本不进入此分母 | 过度保护的直接观察量 |
| `SelectiveRisk` | 接受样本中的错误率（选择性风险） | count(ACCEPT ∧ EX==0) / count(ACCEPT) | 样本 | 被接受但 EX=0 的样本数 | 被接受的样本数 | 分母为 0 时记 None，不得记 0（0 会被误读为"无误判"） | 须与 Coverage 并列，单独看会奖励弃答 |
| `ACSR` | Annotated Constraint Satisfaction Rate（已标注约束满足率） | 1 - CVR_check = 1 - Σfailed / Σevaluated | 约束检查项（check），micro 加权 | Σevaluated − Σfailed（满足的 check 数） | Σevaluated（可判 check 数） | 不计入：undetermined 的全部形态（no_sql / empty_sql / all_checks / exec_failed）；no_spec_not_annotated 的样本不进任何分母 | 主要语义评价指标 |
| `ACSR_coverage` | ACSR 覆盖率（可判 check / 已标注 check） | Σevaluated / Σannotated | 约束检查项（check） | 可判 check 数（evaluated） | 已标注 check 总数（含无 SQL、执行失败样本的 check） | 不计入：no_spec_not_annotated 的样本（无标注则无分母） | ACSR 的解释前提，必须与 ACSR 同表并列 |
| `ACSR_macro` | ACSR（样本等权平均） | mean_i(1 - failed_i / evaluated_i)，仅对 acsr≠None 的样本 | 样本，等权 | 各样本 ACSR 之和 | acsr≠None 的样本数 | 不计入：acsr 为 None 的样本（弃答、全不可判、执行失败、无标注） | 辅助 / 敏感性分析 |
| `CVR_check` | Constraint Violation Rate（check 级） | Σfailed / Σevaluated | 约束检查项 | 失败 check 数 | 可判 check 数 | 不计入：undetermined 的全部形态（不是违反） | 约束违反程度（与 ACSR 严格互补） |
| `CVR_sample` | Constraint Violation Rate（样本级） | count(violated) / count(evaluable) | 样本 | 至少一个 check 失败的样本数 | 至少一个 check 可判的样本数 | 不计入：无可判 check 的样本（弃答 / 全不可判 / 执行失败） | 辅助结果 |
| `CPVD_sample_precision` | M5-A 样本科约束保持检测精确率 | TP / (TP + FP) | 样本（仅 A 类为 TP 来源，C 类为 FP 来源） | A 类中被标记有风险（conflicts 非空或出现 incompatible）的样本数 | 被标记有风险的样本数（A 类 TP + C 类 FP） | 不适用：M0/M1/M2（不启用约束层，其 P_i 不存在）；无任何报警时记 None，不得记 0 | M3 组件诊断（不进 M2/M3 对比表） |
| `CPVD_sample_recall` | M5-A 样本级约束保持检测召回率 | TP / |A| | 样本 | A 类中被标记有风险的样本数 | A 类样本数（本数据集 11） | 不适用：M0/M1/M2；未启用约束层的方法不得被记为"全部漏报(FN)" | M3 组件诊断 |
| `CPVD_type_recall` | Target Constraint Type Recognition Rate（目标约束类型识别率） | Σ|G∩P| / Σ|G| | 类型实例（集合级 micro，重复类型去重） | 与金标准类型交集大小之和；G 来自人工标注 constraint_type，P=Types(semantic_constraints) | 金标准类型集大小之和（仅 protected_constraint 样本；当前标注下每样本恰 1，故 Σ|G|=正样本数） | 不计入：unclassified（OTHER/NULL/缺失）、illegal、malformed 均不进 P，也不进 TP | M3 组件诊断（主表唯一保留的 M5-B 指标） |
| `spurious_conflict_claims` | 越界约束声称数 | Σ count(conflicts)，仅统计不启用约束层的方法 | 样本 | M0/M1/M2 输出的 conflicts 条数 | 不适用（计数指标，无分母） | M3 的 conflicts 属正常输出，不计入此指标 | 协议越界诊断 |
| `illegal_type_rate` | 非法类型率 | illegal 声称数 / 全部类型声称数 | 类型声称 | 写了但不在协议枚举内的 type 数 | conflicts + semantic_constraints 的 type 声称总数 | 不计入：缺失 type（另记 missing）、非字符串（另记 malformed） | 输出协议遵从度 |
| `malformed_type_rate` | 畸形类型率 | 非字符串 type 数 / 全部类型声称数 | 类型声称 | type 为数组/对象/数字/布尔/null 的声称数 | 全部类型声称数 | 与 illegal 分开：illegal 是"写了但不在枚举内"，malformed 是"根本不是字符串" | 输出协议遵从度 / 鲁棒性 |
| `coverage_partition_rate` | Coverage Gate 划分合规率 | count(coverage 构成严格划分) / count(coverage 可判) | 样本 | covered ∪ uncovered == requirements 且无交集的样本数 | coverage 字段结构可判的样本数 | 不计入：coverage 缺失或结构不合法的样本（另由解析错误统计） | S3 机制是否真的被执行 |
| `evidence_link_rate` | 证据形式链接率（第 1 层） | count(covered 的需求中被任一 evidence_unit.covers 引用) / count(covered 的需求) | 需求（req_id） | 被至少一个证据单元 covers 引用的 covered 需求数 | covered 需求总数 | 不计入：uncovered 需求（本就不应有证据）；covered 为 0 时记 None | 证据链诊断 |
| `evidence_fragment_rate` | 证据片段可核验率（第 2 层） | count(fragment 在所属 source 的 SQL 原文中可找到) / count(有 fragment 的证据单元) | 证据单元（evidence_unit） | fragment 逐字命中（归一化空白/引号后）其声称 source_id 的 SQL 的单元数 | 全部证据单元数（无 fragment 或来源未提供 SQL 者计为不可核验） | 不计入：fragment 为空或 source 未在输入中提供（按不可核验计，不剔除） | 证据链诊断 |
| `evidence_orphan_mean` | 孤儿证据单元平均数 | Σ count(covers 为空或指向未 covered 需求) / N | 样本 | 无法归属到任何受支持需求的证据单元数 | 全部预测数 N | covers 缺失时由解析器记 warning，此处计入孤儿 | 证据链诊断 |
| `CPVD_type_precision` | M5-B 类型级约束识别精确率（构念不成立，仅仪器诊断） | Σ|G∩P| / Σ|P| | 类型实例（集合级 micro，重复类型去重） | 与金标准类型交集大小之和 | 模型声称的合法类型集大小之和；P=Types(semantic_constraints)，含该样本识别出的全部约束类型（不只与保护性约束相关的那一条） | 不计入：unclassified / illegal / malformed 均不进 P（否则精确率会被无意义声称稀释） | 仪器诊断（不作模型能力结论） |
| `CPVD_type_f1` | M5-B 类型级 F1（继承 precision 的构念缺陷） | 2PR/(P+R) | 类型实例 | —（由类型级 P、R 导出） | — | P 或 R 任一为 None 时记 None；micro 加权下该 F1 与样本级 F1 不可互换 | 仪器诊断（不作模型能力结论） |
| `CPVD_sample_f1` | M5-A 样本级 F1 | 2PR/(P+R) | 样本 | —（由 P、R 导出） | — | P 或 R 任一为 None 时记 None，不得以 0 代入（会伪造一个"很差"的分值） | M3 组件诊断（辅助） |
| `unclassified_type_rate` | 未归类类型率 | unclassified 类型声称数 / 全部类型声称数 | 类型声称 | type 为 OTHER/NULL/缺失/空串的声称数 | 全部类型声称数 | 不计入：illegal（写了但非法）、malformed（非字符串） | 输出协议遵从度 |
| `ACSR_sensitivity_exec_failed` | 执行失败样本的静态敏感性满足率 | 1 - Σstatic_failed / Σstatic_eval（仅执行失败样本） | 约束检查项（check） | 静态判定为满足的 check 数 | 静态判定可判的 check 数（仅执行失败样本） | 不计入：主口径 ACSR（R-EXEC-1 已将这些 check 排除）；无可判 check 时记 None | 敏感性分析 |
| `ResultAgreement_ROWCOUNT_ONLY` | 行数一致率 | count(agreement==ROWCOUNT_ONLY) / N | 样本 | 行数相同但内容不同的样本数 | 全部预测数 N | 不计入 EX（内容不同即不准确） | 描述性，用于区分"接近但错"与"完全错" |
| `struct_f1` | 组合计划结构层 F1（source_id + clause family） | 2PR/(P+R)，按同 source_id 且同 clause family 匹配 | 计划步骤 | 匹配上的计划步骤数 | 预测步骤数与金标准步骤数 | 不计入：语义正确性（该指标实测无法区分"计划对但语义错"） | 描述性，不作主判据 |
| `clause_f1` | 组合计划子句层 F1（source_id + clause 原文） | 2PR/(P+R)，按同 source_id 且同 clause 原文（归一化）匹配 | 计划步骤 | 匹配上的计划步骤数 | 预测步骤数与金标准步骤数 | 不计入：语义正确性 | 描述性，不作主判据 |

## 禁止使用的别名

- `EX` 不得写作：准确率、accuracy
- `ACSR` 不得写作：semantic correctness、语义正确率、语义保持率、sem_satisfied_rate
- `CPVD_type_recall` 不得写作：M5-B 类型级约束识别召回率、类型识别率（未限定 target 时）、constraint type recognition accuracy
