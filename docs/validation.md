# MockPier 验收记录

## Library transfers

2026-12-26 · Linux · Python 3.12.16 · 本机回环地址 · 合成图书调拨

> 数量必须大于零。同一请求重试应拿到原单号，不能换数量。建两单，只发第一单，重复发货要被拒绝。查回两单核对目的馆、册数和状态。

**输入与步骤**　使用一份[HAR](../examples/transfers/transfer.har) 或[带响应的 Postman 集合](../examples/transfers/transfer.postman_collection.json)和上面一句话。旧版 `8d6316a` 不认 HAR，只给 POST 会产生临时 `mockpier_id`，按原请求下单返回 400。现在智能体写一份[规则和用例](../examples/transfers/rules.json)，运行一次 `design`。不改原文件，不填客户端编号，不抄查询模板，不手工复制回执。含额外请求的导出可在规则中指定序号。用合成材料试验，未向用户追问。已有常驻进程时只追加安装参数，首次启用需单独启动一次主机。

**尚需服务商确认**　样例能说明创建路径、202 回执、编号位置和一次 200 查询。三个输入字段都必填、册数为正整数、无效数量返回 422、相同 `Idempotency-Key` 的异参请求返回 409、发货接口是 `POST /v2/requests/{id}/send`、状态从 `queued` 变为 `sent` 和重复发货返回 409，均是本次合成合同的约定。实际发号格式、签名和回调协议未验证。应用到其他服务时把未知项写进 `questions`。

### 复跑与计时

```sh
python -m mockpier design examples/transfers/transfer.har --brief examples/transfers/rules.json --out .mockpier-books
python -m mockpier check --spec .mockpier-books/templates/books.json --case .mockpier-books/cases/01.json
python examples/measure_transfers.py
python -m unittest discover -s tests -v
node --check mockpier/static/app.js
```

首次试写时已准备合成报文并完成导入器开发。从开始编写规则到调用命令约 17.04 秒，到命令结束约 17.22 秒。首个业务断言发生在第 6 步，位于命令内部计时的 26.64 毫秒处。它用创建响应返回的编号查回第一单，核对重试和冲突后目的馆仍为 West、图书为 B-7、册数仍为 2。此前的状态码、编号回显、11 步冒烟和 4 步自动探测都不计为首个业务断言。以上是一次试写记录，未计入仓库获取、造报文或产品开发。

在新目录和不含 pip 的虚拟环境运行[复测脚本](../examples/measure_transfers.py)。5 次交替使用 HAR 和 Postman，首次安装、后四次重用原定义。每次都在设计进程结束后由标准库 HTTP 客户端另建新单，按新编号查回并逐字段比较。脚本自行启动常驻进程，测量不含主机预热和编写规则。

| 毫秒 | HAR | Postman | HAR | Postman | HAR | 中位数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 解析输入至首个业务断言 | 31.41 | 28.80 | 27.81 | 36.12 | 30.63 | 30.63 |
| 启动设计命令至独立客户端查回新单 | 156.91 | 151.71 | 145.39 | 171.19 | 172.58 | 156.91 |

### 失败对照与常驻复测

| 操作 | 实际结果 |
| --- | --- |
| 只给录制文件，不提供验收条件 | 两写两读成功，业务用例 0 条，首个断言为空，REVIEW。未打包或安装。 |
| 在旧用例里写错 `captures` 或给出不支持的 `capture` 对象 | 旧版仍会通过。现在在该步 FAIL。跨用例取号、重复命名也会失败。 |
| 让书号和目的馆在样例中恰好相同，再调换字段映射 | 自动探测仍通过。独立用例换不同值后第 6 步 FAIL。修复前只断言状态仍能交付，修复后缺少异名字段证据时 REVIEW。改对映射并换值验收后 PASS。 |
| 允许第二次发货 | 第 8 步期望 409，实际 200，FAIL。无 ZIP，未安装错误服务。 |
| 设计进程退出后直连，8 次并发重试最后一单 | 5 笔新单各有独立编号。重试只返回原编号，换册数得 409，查询录制样例的旧号得 404。 |
| 同端口同数据目录重启 | 记录、幂等响应、3 条延迟任务保留。快进后 3 次投递，模拟接收端写入 1 次，队列为空。另用本机独立接收程序核对 3 次 204，计数增量为 1。 |
| 回放与兼容性 | 新 ZIP 在外部空目录两次回放 10 步成功。上轮印刷工单 ZIP 自带程序和本版程序分别通过旧用例的 9 步。培训班和印刷工单的独立 HTTP 复测也通过。 |

本地全量回归由 53 项增至 64 项，含[录制与误报](../tests/test_recordings.py)和[常驻恢复](../tests/test_host.py)。覆盖 MCP 退出后直连、健康就绪、重启、并发空间隔离和过期清理。中英文控制台逻辑用 Node、模拟页面元素和本机 HTTP 验证，检查导入、切换语言、发货、快进。Postman 脚本用模拟对象核对成功取号和失败清空。未在真实浏览器和 Postman 客户端点击，未做跨机鉴权或长期负载试验。

**English summary**　One recorded creation and lookup plus an independent ten-step case now exercise issued IDs, retries, two records and rejected dispatches. Missing rename evidence gives REVIEW. Swapping two fields fails with distinct inputs. Five local runs reached the first business check in a median 30.63 ms and a separate HTTP readback in 156.91 ms. These measurements exclude agent authoring and host startup. Coverage is limited to synthetic local systems.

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
