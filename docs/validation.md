# MockPier 验收记录

## Print jobs

2026-12-20 · Linux · Python 3.12.16 · 合成印刷工单 · 本机回环网络

在干净目录解开当前代码，创建不含 pip 的虚拟环境。主分支基线 44 项回归全部通过。复跑上轮培训班案例，常驻地址、退订释放、重启和独立 ZIP 均通过。本轮使用另一项业务验证报文导入。

> 用一组印刷工单报文生成可查单的沙箱。份数为正整数，彩印选项是布尔值。相同编号不允许覆盖原单，排队中的工单只允许取消一次。

### 输入和人工步骤

| 交给智能体 | 结果 |
| --- | --- |
| 仅一组[请求和响应](../examples/print.sample.json) | 之前报错要求 OpenAPI 或接口清单。现在一条命令生成可运行草稿，自动替换输入值，写入两单再逐个查询。业务用例 0 条，首个业务断言为空，结果 REVIEW。 |
| 报文和上面一句话 | 智能体另写一份[规则与用例](../examples/print.rules.json)，原报文改动 0 次，运行一条设计命令，首次即通过。无需另写响应模板、准备第二组数据、手动选择临时端口或逐步操作控制台。 |
| 自动化长期使用 | 一次单独启动常驻服务，在设计命令中加入 `--install --room print-ci`。四次重用没有手改 Postman 地址。单独交给伙伴的 ZIP 仍按它自己的本机启动地址运行。 |

试验假设 `job_id` 是客户端指定的唯一字符串编号，同号请求不带幂等键，冲突返回 409。GET 使用创建路径加编号并返回相同结构。取消用 POST 和 `/cancel`，重复取消返回 409。字段不合法返回 422。以上为本次合成协议的取值。真实合作方需要确认，未确认项应放入 `questions`。没有从一条成功报文推定真实业务已通过。

### 复跑和计时

```sh
python -m unittest discover -s tests -v
node --check mockpier/static/app.js
python -m mockpier design examples/print.sample.json --brief examples/print.rules.json --out .mockpier-print
python examples/measure_print.py
```

首次试作时，输入报文和业务目标已就绪。单独记录智能体编写规则与调用工具约 15.51 秒，从开始写规则到命令完成约 15.75 秒。该次命令内部首个有效业务断言为 34.45 毫秒。仅此一次，使用已了解项目的智能体，未计入开发导入器、阅读仓库或整理报文的时间。

以下为[独立复测脚本](../examples/measure_print.py)另跑五次的结果。第一列时间从读取报文和规则开始，含自动检查。首个业务断言取自用户用例，在重复提交被拒后验证查回的编号、份数、彩印标志和状态。第二列时间从启动设计进程开始，另含生成 ZIP、安装或复用服务、进程退出、独立 HTTP 客户端创建、重复提交和查回原单。两列都不含智能体编写、环境准备或启动常驻主机。

| 次数 | 首个业务字段断言（毫秒） | 独立 HTTP 核对原单（毫秒） |
| --- | ---: | ---: |
| 1 | 26.09 | 162.82 |
| 2 | 47.14 | 178.66 |
| 3 | 34.83 | 165.75 |
| 4 | 30.87 | 160.24 |
| 5 | 84.41 | 242.29 |
| 中位数 | **34.83** | **165.75** |

### 故意写错，验证是否会放行

| 反例 | 本轮实测 |
| --- | --- |
| 嵌套字段返回 true，用数字 1 做预期 | 基线误判为 PASS 并打包。现在 FAIL，数组和嵌套对象一起检查类型。 |
| 整个对象中唯一的动态字段缺失，结果为 null | 基线误判为 PASS 并打包。现在 REVIEW，正常的 false 与 0 仍算有效。 |
| 用门店编号充当工单号 | 自动生成的字段检查通过。独立用例在提交工单时 FAIL，未打包。 |
| 将份数限制从正整数改成任意整数 | 零份工单期望 422，实际 202。FAIL，未打包，独立客户端核对错误服务没有安装。 |
| 允许已取消工单再次取消 | 第二次取消期望 409，实际 200。FAIL。 |
| 安装到有到期时间的隔离空间 | 基线报告已安装，1 秒租约结束后地址返回 410。现在拒绝该安装。 |
| 安装到自选端口和空间 | 基线的 Postman 文件仍指向默认的 7319 和 demo。本轮检查工作目录和在线导出的集合均指向实测地址。 |

[样例回归](../tests/test_samples.py)和[验收回归](../tests/test_design.py)覆盖以上问题。本机全量 53 项通过。独立客户端验证了两次取消、重启后原地址仍为已取消、离线包在空目录中复跑 9 步。工作台导入接口和 JavaScript 语法已检查。浏览器无法连接本轮本机预览，中英文界面点击待复测。未使用真实客户系统，未覆盖不同智能体、跨主机鉴权或长期压力测试。

### English summary

Run `python examples/measure_print.py`. An independent client checks a rejected overwrite, a zero-copy order, cancellation, recovery at the original URL and replay in a fresh directory. The mapping probe is separate from business acceptance. A deliberately wrong ID passes that probe and fails an authored case. Across five local runs the medians were 34.83 ms to the first business observation and 165.75 ms through independent readback, excluding agent authoring and host startup. Browser interaction remains unverified for this change.

## Workshop booking

2026-12-19 · Linux · Python 3.12.16 · 合成数据 · 无生产连接

## 从干净目录复跑

在当前版本仓库根目录执行。Windows 可以把 `python` 换为 `py -3`。

```sh
python -m unittest discover -s tests -v
node --check mockpier/static/app.js
python examples/measure_seats.py
python -m mockpier demo
```

[独立验收脚本](../examples/measure_seats.py)只使用 Python 标准库。它启动常驻进程，另起命令从标准输入生成沙箱并安装。设计命令退出后，独立 HTTP 客户端直连同一地址，完成预约、超额拒绝、退订和重新预约。随后重启服务，检查同一条记录，并在另一个目录解压交付包复跑。测试结束会清理本次的临时服务和数据。

## 没有内置模板的业务

[培训班业务说明](../examples/seats.design.json)定义主资源和关联预约，独立于支付、签约、物流和文档处理模板。智能体将一句要求写成一份结构化说明，内含预期。用户不必手填端口、启动临时 HTTP 服务、逐笔造数、逐个发送请求或另找人打包。命令行验收从一份已经写好的说明开始。未对不同智能体理解中文、生成规则或实际用户的手工时间做测量。

| 业务动作 | 实测结果 |
| --- | --- |
| 开放前预约 | 409 |
| 开放容量为 6 的培训班 | 200，状态 open，容量 6 |
| 预订 4 人并重试 | 获得同一预约号 |
| 再订 3 人 | 409，查询被拒的预约号为 404 |
| 取消第一组，预订全部 6 人 | 取消返回 cancelled，新预约返回 201 |
| 再订 1 人 | 409 |
| 重启后用原地址查单 | 200，原预约仍为 reserved，人数 6 |

独立 HTTP 脚本在同一已启动的本机服务上运行 5 次，首轮安装，后 4 次复用同一份定义。计时包括读取结构化输入、建模、临时服务和自检。第二列从设计进程启动计时，另含打包、安装或复用、设计进程退出和独立客户端的创建及开放操作。两列均不包含模型写配置、下载仓库、环境准备或常驻服务启动时间。小样本仅供复测对照。

| 次数 | 首个有效业务字段断言（毫秒） | 启动设计命令至独立客户端核对结果（毫秒） |
| --- | ---: | ---: |
| 1 | 29.03 | 169.52 |
| 2 | 31.41 | 172.79 |
| 3 | 26.55 | 175.99 |
| 4 | 33.44 | 170.81 |
| 5 | 26.52 | 155.00 |
| 中位数 | **29.03** | **170.81** |

## 如何证明能识别错误

[设计回归](../tests/test_design.py)针对验收误报保留了以下反例。

| 输入 | 本轮修复前的开发草稿 | 当前行为 |
| --- | --- | --- |
| 把 `/bookings` 拼成 `/bokings`，期待 404 | 通过 | 路径未声明，FAIL |
| 只检查创建时的 201 | 通过 | REVIEW |
| 没有业务用例，或只导入静态接口 | 待确认但仍自动安装、打包 | REVIEW，保留草稿，禁止自动安装和打包 |
| 只断言响应里的固定文案 | 未单独测量 | REVIEW |
| 从规则中删掉“已取消不占席” | 未单独测量 | FAIL，重新预订 6 人时应为 201，实际为 409 |

[常驻测试](../tests/test_host.py)覆盖 MCP 进程退出、主服务重启、原地址和队列恢复、10 次同编号并行测试、租约过期、数据库写入锁和回调目标变更。 [接入测试](../tests/test_onboarding.py)验证接收端未写入、缺少观测字段、重试及独立运行。两个演示商户均回复三次 HTTP 204，实际发放次数分别为 3 和 1。

## 适用范围

本例假设预约立即占席、取消立即释放、名额以正整数计、同一个幂等键代表同一次申请。候补、跨班转移、外部审批和实际客户系统行为均未覆盖。`design` 检查指定的动态字段和保存状态，不能证明自然语言需求已经穷尽。`verify` 只观测指定时间点的单个计数。团队身份认证、远程服务、长时间负载和多机故障转移尚未验收。

## English summary

Run `python examples/measure_seats.py` to replay five builds against one temporary on-disk host. One installation and four reuses are followed by a direct capacity test, a same-port restart and an offline partner replay. All data is synthetic. The two columns above measure time to the first dynamic assertion and time from process start through an independent HTTP observation. Neither includes agent authoring or host startup. False-positive fixtures include an undeclared route returning 404, status-only assertions, a static response and a missing cancellation rule. See [the guide](guide.md) for commands and limitations.
