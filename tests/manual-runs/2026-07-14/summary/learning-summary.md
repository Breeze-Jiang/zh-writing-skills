# 学习总结：两阶段事件管道

## 整体概览

本次读取了 `README.md` 与 `src/pipeline.py` 两个文件。材料描述了一个事件处理管道：先处理事件，再把结果交给下游；代码实际提供了 `normalize` 与 `deliver` 两个阶段。

## 知识地图

`原始 event` → `normalize` → `标准化 event` → `deliver` → `交付结果`

- `normalize` 返回新字典，并把 `kind` 去除首尾空白、转成小写。
- `deliver` 不修改事件，只根据 `kind` 组成 `delivered:<kind>` 形式的字符串。

## 核心概念

这里的关键是“阶段返回新对象”。调用方可以单独测试每个阶段，而不会因为一个函数原地修改输入，影响另一个阶段的判断。

```python
def normalize(event: dict[str, str]) -> dict[str, str]:
    return {**event, "kind": event["kind"].strip().lower()}
```

`{**event, ...}` 先复制原事件，再覆盖 `kind`，因此输入字典保持不变。这种写法适合把处理流程拆成可组合、可定位的短步骤。

## 材料中的不一致与未知

- 材料事实：README 提到 `validate`、`enrich` 与 `sink`。
- 材料事实：当前源码仅实现 `normalize` 与 `deliver`，未找到前述三个函数。
- 合理推断：README 可能描述的是更完整的目标管道，而当前源码是缩减示例；该推断未获其他材料验证。
- 未知：输入事件缺少 `kind` 时的行为、异常处理和运行结果均未提供，运行未验证。

## 下一步

补充 `validate`、`enrich` 与 `sink` 的实现或测试，再确认 README 与代码采用同一套阶段命名；随后可为每个阶段添加独立测试，验证输入不被修改。
