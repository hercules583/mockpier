# MockPier · 没有第三方测试环境，也能联调

**给智能体一句业务要求，让它在本机做出能下单、查状态、发通知的模拟接口。** 可以临时跑一次，也可以保留固定地址，供自动化脚本每天调用。Python 3.10+，核心功能无需安装依赖。

[看样例](examples/seats.design.json) · [智能体接入](skills/mockpier/SKILL.md) · [常驻与自动化](docs/guide.md#persistent-host) · [迭代计划](ROADMAP.md) · [English](README.md)

## 把这句话发给能读取代码、运行命令的智能体

> 使用 https://github.com/hercules583/mockpier ，读 AGENTS.md。做一个培训班报名沙箱，每班 6 人，开放前拒绝报名，订 4 个再订 3 个要失败。退订后应能一次订满 6 个，重试不能多扣名额。请直接跑验收，给我接口地址、失败反例和可以交给联调方的包。未确认规则单独列出。

智能体负责读需求和生成配置。MockPier 负责运行接口、检查预期和打包。给它的第三方文档、报文和用例请先脱敏。第一次试用也可以直接在仓库根目录运行以下命令。

```sh
python -m mockpier design examples/seats.design.json --out .mockpier-seats
```

工具会自己启动临时服务并在跑完后关闭。用一个新目录接收结果。Windows 可把 `python` 换为 `py -3`，macOS 或 Linux 可用 `python3`。

| 你需要的结果 | 到哪里看 |
| --- | --- |
| 哪条业务规则通过或失败 | `report.json` 里有首次业务断言、每步状态、失败位置和待确认项 |
| 给甲方复现 | 通过后生成 `seats.zip`，含本地服务、Postman 集合、合成测试数据和复跑说明 `REPLAY.txt` |
| 长期给自动化用 | 在新终端运行 `python -m mockpier host --templates .mockpier-seats/templates --data .mockpier-seats/state`。保持服务运行，固定地址为 `http://127.0.0.1:7319/s/demo/seats` |
| 已有常驻环境 | 生成时加入 `--install --room demo`。相同定义可复用，有冲突时保留原服务。需要先启动 `python -m mockpier host` |

**看清结果范围。** `PASS` 表示沙箱满足所写用例。只给接口文档、只检查状态码、仍有固定应答或未定规则时，`design` 返回 `REVIEW`，保留草稿，不自动安装或生成交付包。`FAIL` 会标出首个失败步骤。手动导出和 `pack` 不执行这套验收。外部系统要单独核对。

也可以试 [部分退款](examples/checkout.design.json) 和 [审批驳回重提](examples/approval.design.json)。运行 `python -m mockpier demo` 能看到同一条回调发三次，两个示例商户都返回成功，其中一个却多发了两份权益。[复跑和实测记录](docs/validation.md)

## 手里只有一组请求和响应

给智能体一份[脱敏报文](examples/print.sample.json)，再说一句业务要求。

> 用这份报文做印刷工单沙箱。按 job_id 查单，份数必须是正整数，彩印选项只能填布尔值。拒绝重复工单并保留原单，排队时可以取消一次。请验收并给我复跑包，列出自行假设的接口约定。

智能体可以把[规则和用例](examples/print.rules.json)从标准输入传给 `--brief -`。不用重抄响应模板、自己配两套测试数据或手动改 Postman 地址。用仓库里的例子，只需运行一条命令。

```sh
python -m mockpier design examples/print.sample.json --brief examples/print.rules.json --out .mockpier-print
```

- **只有报文**时省略 `--brief examples/print.rules.json`。工具会换两组数据创建和查询，写出可运行草稿和 `sample-probe.json`。`REVIEW`（退出码 2）表示业务规则还需核实。工作台的「制作交付包 → 填入印刷工单样例 → 生成草稿」也能预览字段对应关系。
- **要长期直连**时，先在独立进程运行 `python -m mockpier host`，在上面的生成命令后追加 `--install --room print-ci`。验收通过后，`.mockpier-print/postman.json` 指向 `http://127.0.0.1:7319/s/print-ci/press`。已有输出目录时换一个新目录。
- **想看失败怎么被拦住**，运行 `python examples/measure_print.py`。脚本用临时数据库独立查单，验证零份工单被错误接收时验收会失败，再检查重启和离线复跑。运行后自动清理。

单组样例支持带字符串编号、请求体字段为简单值的单个 JSON POST，响应可嵌套对象。查询路径、必填项和取消规则都需要独立依据。样例不会发给第三方。[输入限制](docs/guide.md#start-with-one-post-exchange) · [印刷工单实测](docs/validation.md#print-jobs)

## 编号由对方生成，怎么接着查单

把一份脱敏的[浏览器 HAR](examples/transfers/transfer.har) 或[保存了响应的 Postman 集合](examples/transfers/transfer.postman_collection.json)交给智能体。要有创建和按编号查询两条记录。

> 用这份图书调拨记录建沙箱。数量必须大于零。同一请求重试要拿到原单号，不能换数量。建两单，只发第一单，重复发货要拦住。查回两单核对目的馆、册数和状态。

MockPier 从创建回执取出 `receipt.transferId`，再按新编号查单。`to_branch` 对应查询结果的 `data.destination`。不必自己编单号、重写两份响应或手抄查询地址。智能体负责按需求写[规则和独立用例](examples/transfers/rules.json)。可以先用示例跑一遍。

```sh
python -m mockpier design examples/transfers/transfer.har --brief examples/transfers/rules.json --out .mockpier-books
```

- **临时验收**会跑 10 步，通过后生成 `books.zip`。只有记录时省略 `--brief` 和它的参数，得到待确认草稿。改名字段只对上样例值，或只检查状态，都会留下待核对项。
- **长期直连**先单独启动 `python -m mockpier host`，在生成命令后追加 `--install --room branch-west`，用一个新的输出目录。服务进程保留时，自动化直接访问 `http://127.0.0.1:7319/s/branch-west/books`。导出的 Postman 集合按创建、查询的顺序运行。
- **复测重启和错误规则**用 `python examples/measure_transfers.py`。脚本会启动独立的本机测试服务并在结束后清理。多余记录可用序号选择，无须手工拆文件。[输入范围与取号用法](docs/guide.md#recorded-creation-and-lookup) · [验证记录](docs/validation.md#library-transfers)

## 用浏览器操作

![同一个支付事件投递 3 次，示例客户端只写入 1 次](docs/console-zh.jpg)

## 第一次使用

电脑需要 Python 3.10 或以上版本。基础功能无需安装依赖，无需 Docker、账号或模型密钥。

1. [下载项目压缩包](https://github.com/hercules583/mockpier/archive/refs/heads/main.zip)，选择「全部解压」，进入 `mockpier-main` 文件夹。
2. Windows 双击 **`start.cmd`**。macOS 或 Linux 在该目录执行 `python3 start.py`。请保留启动窗口，浏览器会打开 [本地工作台](http://127.0.0.1:7319)。如果是英文，点右上角「中文」。
3. 选「支付与退款」，点击 **「一键试跑」**。看上方数字，1 次下单请求，3 次回调投递，示例客户只写入 1 次。右侧可以查看事件顺序。
4. 进入「异常演练」，运行「先退款后到支付通知」。点「快进时间」，确认 1800 秒。查看接收端有没有被迟到的通知改回“已支付”。

**双击打开的是启动脚本。** 项目里的 HTML 需要本地服务配合，单独打开无法联调。截图里是预览端口，实际地址以本机启动窗口为准。

## 甲方发现问题，怎么交给服务商复现

在工作台选一条通过接口创建、已切换过状态的记录，点 **「提取并复跑回归用例」**。工具会换成服务定义中的样例数据，在独立空间里按原先的状态变化、通知次数和延迟重新跑一遍，核对服务商状态与示例客户的最终状态。

点击「下载回归用例」，把 JSON 和同版本服务定义交给对方。对方启动同版本服务，把用例放到项目根目录，执行 `python -m mockpier check --case pay-case.json --junit report.xml`。示例命令对应支付服务。该功能复现业务状态和通知设置，不包含手动重发、操作间隔、接口故障或甲方系统的真实处理结果。

## 我是服务商，怎么交付

| 步骤 | 操作 |
| --- | --- |
| 1. 提供接口 | 进入「制作交付包」，选择解压目录中的 `examples/partner.json` 试用。也可以粘贴自己的 OpenAPI / Swagger JSON 或每行一个接口 |
| 2. 确认业务规则 | 点「生成草稿」。确认 `key` 唯一标识、`sample` 构造样例、`states` 允许的状态变化、`response` 响应字段，以及可选的 `webhook` 通知格式 |
| 3. 验证 | 点「添加为新服务」，在独立空间里「自检」。返回工作台，点「发送请求」创建一条记录，再修改状态、调用查询接口，确认与业务约定一致 |
| 4. 交付 | 点「下载独立运行包」。把这个 ZIP 发给甲方，里面有当前服务、启动脚本、控制台、Postman 请求集合、使用说明和校验值 |
| 5. 更新 | 再次导入已导出的服务定义，换一个代号，修改后自检并重新打包。旧版服务可以继续对照 |

想先看一份配置好的范例，可以把 [电子发票服务定义](examples/invoice/invoice.json) 导入工作台。它包含申请开票、查询、驳回、开票成功、申请红冲、红冲失败和重试等状态及操作。

交付包不含调试时的业务数据、事件日志或运行密钥。手工写入服务定义的样例会随包发出，请先检查。生成的草稿只提供接口骨架，真实状态和签名规则需要双方确认。

## 我是测试工程师，能直接做什么

| 想验证的事情 | 在哪里操作 | 看什么结果 |
| --- | --- | --- |
| 付款后漏通知 | 异常演练 → 丢失通知 → 示例客户查单同步 | 服务商已支付，示例客户先没收到，同步后状态一致 |
| 同一回调多次到达 | 工作台设置通知次数，或在「请求与回调」中重发 | 核对同一条记录的写入次数 |
| 客户服务短暂不可用 | 异常演练 → 接收端故障 | 首次返回 503，2 秒后重试。仍失败会再等 10 秒重试一次 |
| 第三方限流或超时 | 异常演练 → 设置方法、429 或延迟毫秒 | 检查自己的程序怎么提示、重试和恢复 |
| 一次准备 10 笔已支付订单 | 批量造数 → 输入「准备10笔已支付订单，3笔用优惠券，2笔用积分」→ 预览分组 | 先确认 3、2、5 的分组，再写入沙箱。这里是有限的本地语句规则 |
| 自动化执行中遇到扫码 | 异常演练 → 自动处理新请求 → paid | 用例创建沙箱订单后，自动进入指定状态并按设定通知 |
| 多条用例并行跑 | 右上角点 `demo`，给每次运行指定独立空间 | 不同空间可以使用相同订单号，时间、事件和故障互不影响 |

## 怎么接到我的系统

以本机支付测试为例。应用的**测试后端**需要能把第三方服务地址换成 `http://127.0.0.1:7319/s/demo/pay`，请求路径、字段和通知验签协议也需要匹配。测试后端若在另一台机器上，先让沙箱与它运行在同一台机器、同一网络命名空间。只控制浏览器无法替换后端发出的第三方请求。

- **只想试用**　先使用内置客户。它会展示如何处理重复通知、旧版本事件和主动同步。
- **要验证自己的程序**　按 [本机通知接入说明](docs/guide.md#signed-test-webhooks) 启动独立接收端。检查自己的订单、库存或会员权益。工具不会改写你的业务数据库。
- **想跑自动化**　在项目目录另开一个终端，依次执行下面的命令。最后一条会把退款后收到过期支付通知的案例跑一遍，生成证据文件。

```sh
python -m examples.automation
python -m mockpier check --junit checks.xml
python -m mockpier check --case examples/late-payment.json --json evidence.json
```

Windows 需要持续保留记录时可双击 `host.cmd`。保持该进程运行。使用 `python -m mockpier mcp --print-config` 生成临时沙箱配置，追加 `--port 7319` 可接入已启动的常驻环境。

## 使用范围

四套内置模板使用示例协议，不能直接替代微信、支付宝或某一家签约平台的官方 SDK。沙箱时间快进只影响内部任务，外部程序的定时器不变。请使用虚构数据和一次性测试密钥。真实支付通道、资金、真实身份认证和外部平台兼容性仍需独立验收。

[MIT 许可证](LICENSE) · [提交问题](https://github.com/hercules583/mockpier/issues)
