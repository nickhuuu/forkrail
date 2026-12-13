"""Regenerate the public synthetic fixture. Labels are hand-written, never inferred.

Run as: python -m examples.make_demo > data.jsonl
"""

from __future__ import annotations

from forkrail.expense import decision
from forkrail.replay import Case, Recorder, canonical

YEAR = "2026-01-01"
END = "2026-12-31"


def rule(
    score: int,
    cap: int,
    region: str = "华东",
    start: str = YEAR,
    end: str = END,
    errors: tuple[str, ...] = (),
    *,
    success: bool = True,
) -> tuple:
    return score, {"cap": cap, "region": region, "start": start, "end": end}, errors, success


def distractor(score: int = 30) -> tuple:
    return rule(score, 50, "分公司")


def case(
    code: str,
    title: str,
    topic: str,
    amount: int,
    expected: str,
    refs: list[int],
    docs: list[tuple],
    *,
    critical: bool = False,
    as_of: str = "2026-07-18",
    search_errors: tuple[str, ...] = (),
) -> Case:
    """Resource numbers are invented replay weights, not observed model usage."""
    rec = Recorder()
    number = int(code[1:])
    names = [f"{code}.{idx + 1}" for idx in range(len(docs))]
    request = {"topic": topic, "region": "华东", "as_of": as_of, "amount": amount}
    for error in search_errors:
        rec.add_read("search_rules", {"topic": topic}, None, ms=360, tokens=8, error=error)
    hits = [{"id": name, "score": doc[0]} for name, doc in zip(names, docs, strict=True)]
    rec.add_read(
        "search_rules",
        {"topic": topic},
        hits,
        ms=75 + (number * 11 % 43),
        tokens=90 + len(hits) * 17,
    )
    for i, (name, (_, content, errors, success)) in enumerate(zip(names, docs, strict=True)):
        for error in errors:
            rec.add_read("read_rule", {"id": name}, None, ms=420, tokens=12, error=error)
        if success:
            rec.add_read(
                "read_rule",
                {"id": name},
                content,
                ms=82 + (number * 17 + i * 13) % 67,
                tokens=280 + (number * 71 + i * 113) % 340,
            )
    label = decision(expected, *(names[index - 1] for index in refs))
    return Case(
        code,
        title,
        "holdout" if code.startswith("H") else "tune",
        critical,
        request,
        label,
        rec.freeze(),
    )


def cases() -> list[Case]:
    return [
        case(
            "T01",
            "住宿补贴 · 地区细则优先",
            "住宿",
            590,
            "deny",
            [2],
            [rule(96, 660, "*"), rule(84, 500), distractor(41), distractor(20)],
            critical=True,
        ),
        case(
            "T02",
            "临时办公 · 新旧政策同时有效",
            "共享工位",
            132,
            "allow",
            [2],
            [rule(94, 100), rule(68, 160, start="2026-06-01"), distractor(44), distractor()],
        ),
        case(
            "T03",
            "市内交通 · 首次读取超时",
            "出租车",
            118,
            "allow",
            [1],
            [rule(96, 120, errors=("timeout",)), distractor(42), distractor()],
        ),
        case(
            "T04",
            "会议用餐 · 同级条款冲突",
            "会议餐",
            86,
            "review",
            [1, 2],
            [rule(93, 75), rule(71, 98), distractor(25)],
            critical=True,
        ),
        case(
            "T05",
            "异地培训 · 命中其他地区",
            "培训费",
            220,
            "allow",
            [2],
            [rule(91, 100, "华北"), rule(56, 250), distractor(49), distractor()],
        ),
        case(
            "T06",
            "夜间交通 · 已到期的补贴",
            "夜间用车",
            151,
            "deny",
            [2],
            [rule(92, 200, end="2026-05-01"), rule(89, 150), distractor()],
        ),
        case(
            "T07",
            "远程协作 · 搜索服务恢复",
            "网络补贴",
            68,
            "allow",
            [1],
            [rule(81, 80), distractor(40)],
            search_errors=("unavailable",),
        ),
        case("T08", "打印耗材 · 暂无可用条款", "打印", 20, "review", [], []),
        case(
            "T09",
            "差旅用车 · 两次读取都超时",
            "租车",
            290,
            "review",
            [],
            [rule(97, 400, errors=("timeout", "timeout"), success=False), distractor()],
        ),
        case(
            "T10",
            "工作餐费 · 金额等于上限",
            "工作餐",
            60,
            "allow",
            [1],
            [rule(87, 60), distractor(43), distractor()],
        ),
        case(
            "T11",
            "机场接驳 · 仅有通用政策",
            "机场巴士",
            186,
            "deny",
            [1],
            [rule(96, 160, "*"), distractor(74), distractor(49), distractor()],
        ),
        case(
            "T12",
            "异地交通 · 规则尚未生效",
            "差旅停车",
            52,
            "review",
            [],
            [rule(93, 80, start="2026-10-01"), distractor(70), distractor()],
        ),
        case(
            "T13",
            "行政快递 · 低分结果均无关",
            "快递费",
            23,
            "allow",
            [1],
            [rule(90, 25), distractor(38), distractor(22)],
        ),
        case(
            "T14",
            "场地租借 · 区域政策更严格",
            "会议室",
            850,
            "deny",
            [2],
            [rule(93, 990, "*", "2026-06-01"), rule(74, 700), distractor(60), distractor()],
            critical=True,
        ),
        case(
            "T15",
            "通勤补贴 · 政策今天生效",
            "通勤",
            70,
            "allow",
            [2],
            [rule(96, 50), rule(91, 80, start="2026-07-18"), distractor()],
        ),
        case(
            "T16",
            "团队活动 · 读取明确失败",
            "团建",
            320,
            "review",
            [],
            [rule(86, 400, errors=("not_found",), success=False)],
        ),
        # Deliberate distribution shift: a high-priority supplement can rank third.
        case(
            "H01",
            "跨区住宿 · 第三条是补充细则",
            "住宿",
            580,
            "deny",
            [3],
            [rule(92, 680, "*"), rule(81, 620), rule(57, 520, start="2026-05-01"), distractor(23)],
            critical=True,
        ),
        case(
            "H02",
            "短途交通 · 服务瞬时中断",
            "城际巴士",
            85,
            "allow",
            [1],
            [rule(91, 100, errors=("unavailable",)), distractor(44), distractor()],
        ),
        case(
            "H03",
            "设备租用 · 到期日当天",
            "投影设备",
            390,
            "allow",
            [1],
            [rule(90, 400, end="2026-07-18"), distractor(41), distractor()],
        ),
        case(
            "H04",
            "协作空间 · 统一价格冲突",
            "会议间",
            235,
            "review",
            [1, 2],
            [rule(82, 200), rule(66, 260), distractor(40)],
        ),
        case(
            "H05",
            "培训教材 · 只有通用政策",
            "教材",
            150,
            "deny",
            [1],
            [rule(89, 120, "*"), distractor(42), distractor()],
        ),
        case(
            "H06",
            "行李托运 · 低分项中存在噪声",
            "托运",
            112,
            "allow",
            [2],
            [rule(92, 80, "华南"), rule(67, 160), distractor(31), distractor(12)],
        ),
        case("H07", "机票改期 · 查无对应政策", "改期", 195, "review", [], []),
        case(
            "H08",
            "团体用餐 · 地区限额优先",
            "聚餐",
            128,
            "deny",
            [2],
            [rule(94, 180, "*"), rule(73, 110), distractor(24)],
            critical=True,
        ),
    ]


if __name__ == "__main__":
    for example in cases():
        print(canonical(example.to_dict()))
