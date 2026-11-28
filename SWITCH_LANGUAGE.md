# 一趟导览的离线换语

## 发行与装载

领班先按 README 登记、校对并发行两条单语轨。成对发行引用其中两份不同语言的冻结发行，并指定本趟先用的旧机和接续的新机。两台是不同的已配置设备，导览开始前各自装妥。本趟只配对一次。各发行内的展点号、录音修订、轨内段位及时窗沿用原稿。讲解单元号标记实际讲述的内容，由策展员为每个音段列出。一个音段可讲多个单元，两个语轨的段数和分组可不同。每段至少含一个单元，两轨须覆盖同一组单元，各单元在每轨恰好出现一次。

现场与中央继续各用自己的库。各机只持本站的普通装机及实播签验材料，试点可随同部署准备换语专用材料。调用方可以携带装机件、释放凭据和原执，但没有签验密钥。晚到的普通装机或领播请求不能绕开已装妥的本趟角色。装载配对件不能覆盖本机已经按其他安装开办的同号趟。

| 办理地点与入口 | 请求与答复 |
| --- | --- |
| 中央 `POST /paired-tracks` | 传 `visit_id`、`source`、`target`。`source` 和 `target` 各含 `device_id`、`edition_id`、`units`。`units` 按冻结音段顺序给出，每项是该段的单元号数组。成功返回 `pair_id` 和按设备号索引的 `manifests`。按原 `/device/install` 请求交付当台的装机件，读取 `install_id`。 |
| 旧机 `POST /device/release-language` | 传 `visit_id`、`pair_id`、`request_id`。成功答复含 `handoff`，供新机接续及中央验收。 |
| 新机 `POST /device/resume-language` | 传 `visit_id`、`handoff`、`request_id`。成功答复沿用 `/device/lead` 的结构，返回目标轨第一个尚待播放的整段及领单，或者返回 `finished`。 |
| 两机 `/device/lead` 与 `/device/played` | 请求沿用原接口。旧机在交出资格前照常领播。新机的首张领单通过接续取得，确认后可从 `/device/lead` 续领余段。重复答复仍指原领单或原执。 |
| 中央 `POST /receipts` | 逐笔传 `receipt`。目标机原执另附同一 `handoff`，以便目标机原执能够独立先到。源机原执沿用原请求。 |

本趟只能交出一次资格，新机也只能首办一次接续。旧机已经受理在办领单时，须等该段完整确认再办换语。在办段从完整确认起计入已听内容。若已听内容在目标轨没有完全相等的整段前缀，拒绝换语，旧机仍可领播。本趟已装妥但尚未领任何段时，空前缀可用于换语。听齐后接续到轨尾时返回 `finished`。若释放先成，尚未受理的旧机领单不能再首办。若旧机领单先成，则换语拒办，旧机可确认原领单。

中央停机不阻挡现场办理。旧机交出资格后可停机，新机用取得的凭据接续，无须向两处询问。旧机领单、实播确认、释放及新机接续的已办请求，重开后按操作原号原参返回原答复。已办请求改参、再次首办接续、凭据和安装或趟次不符、或未接续便在目标机首领，均返回 409。冲突不新增实播或领单。凭据是调用方原样携带的 JSON 值，内部表示由实现决定。其他请求格式和错误约定沿用 README。

## 核收与查件

仍用 `GET /visits/{visit_id}/collection`、`POST /listen-reports`、`GET /listen-reports/{report_id}`。换语后应收清单按旧轨实际前缀接目标轨实际后缀排列。被跳过的目标前缀不占应收位，也不产生原执。`received_positions`、`continuous_prefix`、`missing_positions` 沿用原核收含义，位次为该应收清单从 1 起的顺序。目标原执先到时，凭据可确定清单，旧机缺件仍待实收。精确重投不增收，有冲突的送件不改账。全程只在旧机听完时可按全部旧轨实播封件，即使后来取得没有实播后缀的换语凭据，原封件也可复领。

沿用原结案答复中的 `status`、`missing_positions` 和 `report`。配对趟的 `report` 含 `report_id`、`visit_id`、`entries`。逐段 `entries` 按实际听览顺序排列，沿用原条目的录音号、修订、语言、轨内段位、原始时窗及 `receipt`。每段另给 `play_position`、`edition_id`、`device_id`、`install_id`。`play_position` 是该段在结案件中的实际听览位次。按原趟结案或按件号读回时返回同一冻结件。

## 把样例从发行走到听览件

`samples/language-switch.json` 给出准备数据。每个对象的 `recordings` 已按其 `route_id` 内的段序排列。逐项去掉 `units`，加该对象的 `language`，送 `/recordings` 并校对。用录音的 `exhibit_id`、`recording_id`、`revision` 组装 `/editions` 的 `selections`。把取得的 `edition_id`、对象的 `device_id` 与逐项抄出的 `units` 传入配对请求。

1. 使用 `source` 和 `target` 预装东西两机，停中央。东机实播 A，再领 [B,C]。尝试换语返回 409，确认 [B,C] 仍可正常办理。此时西机尚未取得首播资格。
2. 提交东机释放，使成功回包丢失并重开东机。用原号复领同一 `handoff`，再送迟到的东机 D 领令，须拒办。停东机，中央仍停机，用凭据在西机取得 D，再按原入口确认实播。接续原号复领仍返回 D 的原领单。另用错趟，或让西机只有不同冻结版的装机件，均不得首领。
3. 恢复中央，先递西机 D 原执及凭据。已收位为 `[3]`，欠 `[1,2]`，不能封件。再递东机 [B,C] 与 A 的原执，封件顺序为 A、[B,C]、D，三笔原执须能核对原发行和录音。中央重开后查回同一件。
4. 换一个趟号，用 `short_target` 代替 `target`。仍在东机完整听完 [B,C] 后换语。D 在西机的轨内段位为 2，在听览件中的 `play_position` 为 3。先收 D 同样只欠两笔东机原执。

`tests.support.HarborHarness` 含可单独停开中央和各机的原有测试工具。`tests.switch_fixture.post_and_drop_reply` 可将某一次已从上游成功完成的 POST 回包对请求端丢弃。可用 `python3 -B -m tests.switch_fixture` 单独核验这个工具在原实播确认上的表现。把换语业务核验和可读演示接入现有 `.pointwise-runtime.json`，保持 `python3 -B check_project.py` 能运行完整原回归。核验有断言失败时退出非零。
