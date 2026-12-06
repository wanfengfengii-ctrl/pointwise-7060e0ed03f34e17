# 社区版画工坊校样台

版样员固定一件校样的版样依据，师傅通过网页领试条、录入实际读数并选择补压位，助教按样号核对和领取成样。系统使用 Python 3.11 标准库、SQLite 和服务端生成的 HTML。

## 运行

从项目根目录初始化样例并启动服务。

```sh
python3 -B -m studio.bench.http_server init --db workshop.sqlite3 --manifest samples/workday.json
python3 -B -m studio.bench.http_server serve --db workshop.sqlite3 --port 8000
```

在浏览器打开 `http://127.0.0.1:8000/`，输入 `river`。领取右试，在 E 实压，输入现场读数 A 或 B，再按页面给出的 P 或 Q 补压。签样页显示样号。通过导航打开助教复核页，查看签样出处并按样号领取。`blocked` 只有无共同补压位的左试，`single` 是普通单版工单。样例使用合成读数，现场操作由人完成。

重跑初始化时，清单中的同号同定义条目沿用原工单和办理记录，合法新条目会加入。任何非法条目或同号异定义都会回滚本批导入。已有工单保留固定定义，另建工单及其进度随数据库保留。

## 工单定义

初始化清单是一个 JSON 数组，每项使用与 `POST /jobs` 相同的单件对象格式。以下是一件单版工单。

```json
{
  "job_id": "garden",
  "design": "庭院版样",
  "layouts": ["甲"],
  "positions": ["E", "P"],
  "trials": [
    {
      "name": "边试",
      "positions": ["E"],
      "effects": {"甲": {"reading": "A", "finish_positions": ["P"]}}
    }
  ]
}
```

工单号、版样、装版、纸位、试条和读数使用非空、可打印的字符串，首尾不能含空白，匹配区分大小写。每个具名纸位代表一个实物位置。试条用位必须非空，候选集合必须非空。每张试条须给出每种候选的一个效果。`finish_positions: []` 表示该效果无补压位。清单顺序不影响定义比较，接口按名称的 Unicode 字符顺序列出具名集合。

## 本地 HTTP 接口

| 入口 | 请求 | 正常结果 |
| --- | --- | --- |
| `POST /jobs` | `application/json`，单件工单定义 | 200，标准化工单 JSON。原号同定义可重投 |
| `GET /job?job=river` | 工单号 | 工作台页面，按当前阶段显示全部合格试条、待实读、可补压或已签样 |
| `POST /issue` | `job`、`choice` | 正式试条页面。重投相同选择接回原条，之后用原条号办理 |
| `GET /trial?permit=1` | 正整数条号 | 该条当前现场操作页面。请求头 `Accept: application/json` 时返回正式试条、实读阶段、读数及登记时的补压资格 |
| `POST /reading` | `permit`、`reading` | 正式实读后的当前页面。同值重投接回原结果 |
| `POST /finish` | `permit`、`position` | 该条的固定签样，含样号、工单号、原条号、实读和实际补压位 |
| `GET /review` | 无参数 | 待交及已签列表 |
| `GET /review/job?job=river` | 工单号 | 办理阶段或签样及其出处 |
| `POST /collect` | `sample` 为正整数样号 | 原固定签样及出处，首次登记领取，复领返回同一内容 |

除了 `POST /jobs`，所有 POST 均使用 `application/x-www-form-urlencoded`。未找到工单、条号或样号返回 404。请求格式错误返回 400，不支持的请求媒体类型返回 415，超过 1 MiB 的请求返回 413，非法工单定义返回 422。固定定义冲突、无资格领条、不可产生或已登记的异值读数、未读补压和不合格补压位返回 409。已签样同位重投返回原签样，换位重投返回 409。错误的实读或补压表单会显示拒绝原因及原试条当前操作。所有已提交的正式结果可在重开服务后按原号读取。

对于试条的每一种可能读数，系统对相容装版的允许补压位取交集，扣除试压要使用和当前不可用的纸位。每组都有余位才可领条。试压位在领条时预占，首次有效实读时转为实耗。签样引用正式实读和实际选择的补压位置。领取不改写签样。系统办理一件工单的一次试压和一次最终补压。

## 验证和演示

正常完整回归入口由运行环境提供。

```sh
python3 -B check_project.py
```

演示使用项目样例，在独立临时数据库启动本地服务，执行网页流程并输出通过断言的业务结果。

```sh
python3 -B -m unittest tests.test_flow.TestFlow.test_workday
```
