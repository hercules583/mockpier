# 验收记录 · Workshop booking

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
