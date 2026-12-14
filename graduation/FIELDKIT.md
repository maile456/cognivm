# 真人评测｜分发、回收与撤回

这是两项独立的离线任务。盲标衡量隐私分级，多日体验衡量显示个人记忆的实际帮助。**发出试用包、自动化测试通过和收集到真人证据是三件不同的事。** 无人交回时没有可报告的人评结果。以下命令在项目根目录执行，使用 Python 3.10+ 标准库。请勿使用云同步目录。

## 先约定，再分发

组织者在邀请前确定研究用途、负责人与可用联系方式、招募条件、保留截止日期、匿名汇总发布与撤回期限，以及适用的审批程序。向自愿参与的成年人单独说明，逐一核实同意，允许拒绝、跳过任务或无理由退出。评审会看到合成的隐私与敏感话题。请勿把同意记录、联系名单与答卷放在一起，或要求参与者交回身份信息。**未完成这些步骤请勿招募。**

~~~sh
python -B -S -m graduation.fieldkit init --out build/next/fieldkit
~~~

每次 init 创建独立批次，要求新目录；不要重建已发出的批次。私存原始项目版本和完整目录（含 field-private.json），**不要整包群发**。分发对象：

| 文件 | 只发给谁 |
|---|---|
| review-a.zip | 第一位独立评审 |
| review-b.zip | 第二位独立评审 |
| participants.zip | 多日试用者，逐人解压到私有空文件夹 |

参与者与评审不应接触项目中的答案、模型预测或其他人的结果。三种 ZIP 不含任何人的答卷。回收文件保存在受限的本机目录，例如 build/inbox/，禁止提交到仓库。导出包含随机编号，并非匿名保证；通信渠道本身也可能泄露身份。

## A · 盲标 135 段三轮对话

1. 请两人各自解压，双击 review.html，确认同意后载入同目录 blind.csv。每段按完整语境选择一个等级并写理由。可导出草稿续填；只回收最终 CSV。不要用电子表格软件重存。每人收到不同顺序和编号。若不愿继续，关闭页面并联系组织者，不计入评分。
2. 组织者核实同意及独立评审后运行下列命令；命令行声明并不证明操作者身份。每次输出目录必须是新的。

~~~sh
python -B -S -m graduation.fieldkit review --kit build/next/fieldkit --first build/inbox/field-review-a.csv --second build/inbox/field-review-b.csv --confirm-independent --out build/review1
~~~

若 pending 为 0，直接看 report.json。否则仅把 build/review1/review-judge.zip 交给未看过双方答案的第三位独立仲裁者。仲裁者按同样流程只评争议题，不看原始分数和理由。收到完整仲裁后：

~~~sh
python -B -S -m graduation.fieldkit review --kit build/next/fieldkit --first build/inbox/field-review-a.csv --second build/inbox/field-review-b.csv --judge build/inbox/field-review-judge.csv --confirm-independent --out build/review2
python -B -S -m graduation.blind_trial --labels build/review2/consensus.jsonl
~~~

程序检查列数、完整性、编号、题文、等级和非空理由；仲裁版本绑定初次答卷的内容。不能把缺标按 S0 补齐，不能以模型预测代替仲裁。consensus.jsonl 包含两人原等级和最终等级，不含理由。report.json 给出仲裁前一致率、Cohen κ（分母零记 null）以及冻结五种方法对最终人评的结果。仅适用于该合成样本，不代表自然对话分布。分发前后的预测文件必须一致；各 ZIP 与答卷摘要仅检查误改，不认证身份。评审撤回后停用相应评分，删除相关输入、仲裁、汇总及副本，补招独立评审并重新仲裁。

## B · 八日记忆提示交叉体验

每人只参加一次。同一个人每天在同一私有目录中启动一个进程，使用同一台设备的本地日期。**不接入日常库、无云端调用，不生成大模型答案。** 解压 participants.zip 后运行：

~~~sh
python -B -S trial.py --check
python -B -S trial.py --open
~~~

首次同意才创建 fieldwork.sqlite3。向导允许自己输入普通偏好、检查后保存、随时删除。每天选择一个真实任务，事先判断是否需要参考偏好，自填问题；获取提示后按实际经历反馈完成情况、重复说明、无关提示和费力程度（1 最轻松，5 最费力）。无需保存任何个人偏好也可参与。每天只提交一次，错过不补；同日重启可续填反馈但不再次展示提示。遇到日期错误或试用目录损坏请联系组织者，不要重装刷记录。网页上的“退出”代表**撤回**，不是关机：每天结束可直接关网页、按 Ctrl+C 停止服务。

第八天结束时只发回下载的最终 field-return-*.json，切勿发送数据库。试用中的问题和记忆原文、绝对日期、域、联系方式均不导出。主动退出会清除试用库的活动卡片及日记，保留撤回状态以重新生成回执；若此前交回过文件，另发 field-withdrawn-*.json。组织者收到后立即停止使用该人的记录，确认撤回，清理原答卷和旧结果后重算。撤回回执即使与旧答卷同时输入也优先；同一人重复交回答卷时只选本人指定的最终文件。程序无法清除已发邮件、系统备份或已发表的匿名汇总，须事先解释限制和撤回截止日期。停服后参与者可自行清除整个试用目录和下载文件。

~~~sh
python -B -S -m graduation.fieldkit report --kit build/next/fieldkit --out build/paired1 build/inbox/field-return-XXXXXXXXXX.json build/inbox/field-withdrawn-YYYYYYYYYY.json
~~~

把示例路径替换为实际文件，可列出多份。报告仅给出汇总值，不含参与者编号。returned 是收到记录的不同编号数，非招募人数；withdrawn 为已撤回人数；incomplete 为未撤回但未达配对门槛的人数；unfinished_days 为未撤回者中已提交问题但未给反馈的天数，无提交的日期不补。每人按随机编号与批次散列确定 ABBABAAB 或 BAABABBA；A 开启本地私密记忆筛选，B 不注入。两种条件各至少 3 天有反馈才纳入配对；先求个人各条件均值，再跨人等权平均。报告给出 A、B、A−B 和个人差值正、负、零人数。

无有效配对、同一编号多份答卷、缺部分评分项、非布尔值、日序重复、混入额外字段或校验失败时，命令以非零状态退出，不生成效果报告。完全未填反馈的一天只计入未完成数；其他日期若仍满足每种条件至少 3 天的要求，保留该参与者。编号和校验值能发现误操作，不证明真人身份或防止同一人重新解压登记。参与者须独立使用，组织者须在本地另行管理招募与撤回。

预设主要指标 completed（完成比例，越高越好）；repeat（重复交代）、irrelevant（出现任一无关提示，未显示记为否）与 friction 越低越好。shown 只表示确实显示过记忆，不等于相关或正确；need 是事先自评的需求比例，用于检查任务差异。使用者可以察觉是否看到记忆，任务不同、顺序效应、漏填、平台时间与自选样本均可能造成偏差。这里只作描述性比较，不能声称因果提升、真人盲测、模型效果或长期留存。配对以外的参与者不纳入效果计算，不应隐藏流失人数。

## 自测与复核

~~~sh
python -B -X utf8 -m pytest -q tests/test_fieldkit.py
~~~

测试只在临时目录使用程序合成记录，不随参与者包分发，不计入任何真人指标。
开发者可选安装 Playwright 和 Chrome 后执行 `python -B -X utf8 -m graduation.fieldkit_browser`，真实检查 390 与 1280 像素宽窗口的 CSV 续填、专用库保存、问题与反馈、导出和撤回。参与者无需 Playwright。
