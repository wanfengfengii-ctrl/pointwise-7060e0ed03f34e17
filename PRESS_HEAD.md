# 压头换桌演练

沿用 README 的 Python 3.11、工单接口、样号和工位网页。补压纸沿用工单号作为纸号。两桌和中心各有自己的校样库。样例库预置相同的工单、试条和实读，甲桌的纸为 ink，乙桌的纸为 white。新库中 ink 的原条号为 1，实读 A，准补 P 或 Q。white 的原条号为 2，实读 A，准补 P。两张纸都已用 E 试压。样例中的这两张纸属于共用压头流程。

## 启动

在项目根目录的四个终端分别运行每行。用新库名开始一轮新演练，用相同库名重开工位或中心。正式复核在中心网页办理。

```sh
python3 -B -m studio.bench.press_head --port 8090
python3 -B -m studio.bench.press_station --port 8091 --db left.sqlite3 --role left --seed-papers
python3 -B -m studio.bench.press_station --port 8092 --db right.sqlite3 --role right --seed-papers
python3 -B -m studio.bench.press_station --port 8093 --db center.sqlite3 --role center --seed-papers
```

各端启动后打印页面地址。设备进程在一轮演练内持续运行，工位或中心可单独停止和重开。`--head-url` 可指定压头地址，默认使用当前演练的 8090 端口。启动壳在 HTTP server 上提供 `station_role`、`head_url` 和 `shared_papers`。普通样例可用 `--manifest samples/workday.json` 同时导入。

## 压头端口

| 请求 | 内容 | 结果 |
| --- | --- | --- |
| `GET /ready` | 无 | 200，`{"ready":true}` |
| `GET /last?desk=left` | `desk` 为 `left` 或 `right` | 200，`{"last":null}` 或含原据的 `last` |
| `POST /press` | JSON `{"desk":"left","marker":"报办标记"}` | 实压成功出新原据，替换设备槽 |
| `POST /fixture/move` | JSON `{}` | 从甲桌移到乙桌，整轮只能成功一次 |
| `POST /fixture/fault` | JSON `{"point":"before"}` 或 `{"point":"after"}` | 下一次接通的合法实压请求在指定时点断开连接且无 HTTP 响应 |

原据只有 `device_no` 和原样回读的 `marker`。标记接受任意非空可打印字符串，上限为 65,536 个 UTF-8 字节。每次落成都分配新的设备原号，相同标记也一样。压头初始接甲桌且设备槽为空。只有接通的桌可实压或回读，未接通返回 409。动作前失答时设备槽原样，动作后失答时设备槽已更新。夹具中的断答动作在连接关闭时已结束。用两个 `/fixture/` 入口安排演练事件，按先后逐笔操作实压。

## 样例校对

甲桌给 ink 报 P，压头在落成后失答。停甲桌和中心，移动压头。乙桌接续时能看到 ink、原条 1、P 及对应设备原号。white 在 P 补压后，设备只能回读 white 那笔。重开乙桌还能从网页查到 ink 的原据。另用一轮将甲桌实位选为 Q，乙桌看到的 ink 实位随现场改变。

中心重开后，助教可先点收 white 的原据。ink 欠据时，向中心 `POST /finish` 提交 `permit=1&position=P` 返回 202。点收归错原纸时返回 409。两份原据均实收后，各自凭原条和实位签样。原复核页和 `POST /collect` 可按原样号取到该纸的实际设备原号。

再用空槽分别演练甲桌实压前失答及无法匹配已落成原据。前者只有报办，甲纸仍欠实据。后者拒绝任何会覆盖该笔原据的实压，回读原号保持。已经压成的同号同参重复办理仍给原据，换位重报或换号重压返回 409。

`python3 -B check_press_fixture.py` 核对设备回读、故障注入及三个样例库。`python3 -B check_project.py` 运行原业务回归。
