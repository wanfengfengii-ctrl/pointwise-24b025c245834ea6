# 海港展馆语音导览服务

海港展馆用这套服务准备录音、发放单语导览、离线领播和闭馆核收。需要 Python 3.11，使用标准库。中央和每台现场机分别运行本地 JSON HTTP 服务，各持一份 SQLite 数据库。播放器以完整播放后的 HTTP 确认接入。

## 一天的导览工作

1. 开馆初始化从 `samples/routes.json` 补建缺失路线。已有路线整体保留，重复启动会保留现场调整过的名称和展点顺序。稳定展点号在本馆唯一，显示名可以重复。
2. 策展员按录音交接单登记录音号、修订、展点、语言和整数毫秒时长。可选标题省略时使用录音号。相同录音号和修订对应固定内容。
3. 校对员确认具体修订。发行员选择路线的逐展点录音。每个展点须恰好选一件已校对、展点和语言相符的修订。
4. 中央按路线顺序冻结发行，为配置中的每台设备签发独立装机件。两段样例的时长为 1300 和 700 毫秒，即使倒序提交，门楼和渡口仍分别占 `[0,1300)`、`[1300,2000)`，总时长 2000 毫秒。旧发行保留原音段、时窗和修订来源。值班员安装签发给本机的装机件。
5. 访客首次领段时，本机将趟号固定到该安装，记录唯一在办领单。中央停机期间仍可离线领播。在办段未完整播放时，新请求不能领下一段。
6. 播放器完整播放后提交确认。本机一次提交保存原执、推进实播前缀并解除在办状态。末段确认后本趟已听完。已提交的领段和确认按各自原号原参复领，同号改参返回 409。
7. 中央恢复后，闭馆员逐件交回原执。中央认证发出设备，核对签发装机件和冻结音段。首件通过后固定趟的设备、安装和发行。末段可先收，欠段和连续前缀据实际实收计算。精确重投回当前视图，原执身份或段位冲突退回。
8. 交班员办理结案。仅在原执收齐时封存，按冻结轨序记录真实原执、时间窗和录音出处。重开后按件号查回原件，可按稳定展点号检索。

## 运行

在项目根目录使用平台提供的正常回归入口。

```sh
python3 -B check_project.py
python3 -B -m tests.test_workday
```

第二条命令用临时目录启动真实中央和两台设备，复演发行、断联实播、末段先收、补齐封件和重开查件。业务断言完成后输出场景和最终听览件。样例请求在 `samples/requests.json`，校验材料在 `samples/trust.json`，仅供本地演示。单独启动时可在可写目录运行以下命令。两个服务分别打印实际监听端口，`--port 0` 由系统分配端口。现场机配置可以只含本机条目。

```sh
python3 -B -m release.http --db central.sqlite --seed samples/routes.json --trust samples/trust.json --port 8100
python3 -B -m device.http --db east.sqlite --device east --trust samples/trust.json --port 8101
```

## JSON 接口

POST 接收 JSON 对象。成功返回 200。字段或 JSON 格式错误返回 400。未知资源返回 404。业务冲突返回 409。错误对象包含 `error` 和 `message`，选段冲突额外给出 `details.exhibit_id`。录音时长需要正整数毫秒，缺失、空值、布尔值、浮点值、零和负数均为 400。

| 中央入口 | 请求和结果 |
| --- | --- |
| `GET /routes/{route_id}` | 返回路线和当前展点顺序。 |
| `POST /recordings` | 传 `recording_id`、`revision`、`exhibit_id`、`language`、`duration_ms`，可附 `title`。同身份原参登记保留当前校对结果，异参返回 409。 |
| `POST /recording-reviews` | 传 `recording_id`、`revision`。返回该修订的已校对结果，未知修订返回 404。 |
| `POST /editions` | 传 `route_id`、`language`、`selections`。每项含 `exhibit_id`、`recording_id`、`revision`。返回 `edition_id`、`timeline`、以设备号索引的 `manifests`。缺项、重复、来源不合或未校对返回 409。 |
| `GET /editions/{edition_id}` | 返回已冻结发行及其装机件。 |
| `POST /receipts` | 传 `receipt`，值为设备确认返回的完整原执。返回 `received_count`、升序 `received_positions`、`continuous_prefix`、升序 `missing_positions` 及趟绑定。 |
| `GET /visits/{visit_id}/collection` | 查询已建立的实收账，返回同一进度视图。 |
| `POST /listen-reports` | 传 `visit_id`。欠段为 `status: pending` 和 `missing_positions`，齐备为 `status: closed` 和 `report`。未知趟返回 404。 |
| `GET /listen-reports/{report_id}` | 返回原冻结件。附 `?exhibit_id=gate` 时返回该稳定展点号的条目，件存在但展点未匹配时返回空数组。 |

| 设备入口 | 请求和结果 |
| --- | --- |
| `POST /device/install` | 传 `device_id`、`manifest`。返回 `install_id`、`device_id`、`edition_id`、`timeline`。错投和校验失败返回 409。 |
| `GET /device/installations/{install_id}` | 返回本机安装及原冻结内容。 |
| `POST /device/lead` | 传 `visit_id`、`install_id`、`request_id`。返回 `status: playing` 和 `lead_id`、`segment`，或 `status: finished` 且领段号和段为空。趟号由上游按参观趟唯一分配。复领返回原领单。 |
| `POST /device/played` | 传 `visit_id`、`lead_id`、`confirmation_id`，表示对应在办段已完整播放。返回 `receipt` 和确认后当时的 `status`，分别为 `ready` 或 `finished`。非当前在办段和同号异参返回 409。 |
| `GET /device/visits/{visit_id}` | 返回趟状态、已播前缀、领单记录和实播原执记录。 |
