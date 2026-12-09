"""Live check of evaluation scoring on Vietnamese, Chinese, and Japanese rows, with English as a control (spec P3-01).

Calls the real judge and embedding models with the first workspace's saved credentials, so run it by
hand inside the worker image, never in CI:

    docker compose run --rm --no-deps --entrypoint python worker -m scripts.evaluation_live_check \
        --judge openai/gpt-4o-mini --embedding openai/text-embedding-3-small

For each language it scores a faithful, an unfaithful, and an off-topic answer to the same question.
The check passes when, in every language, the faithful answer scores clearly above the other two on
faithfulness and answer correctness.
"""

import argparse
import sys
from dataclasses import dataclass

from sqlalchemy import select

from configs import HarnessSettings
from enums.evaluation import MetricName
from extensions.application_services import build_application_services
from libs.caller import WorkspaceId
from models.accounts import Workspace
from services.evaluation.contracts import EvaluationRow, ModelChoice

METRICS = [MetricName.FAITHFULNESS, MetricName.ANSWER_RELEVANCY, MetricName.ANSWER_CORRECTNESS]
MARGIN = 0.3
"""How far the faithful answer must score above the others."""


@dataclass(frozen=True)
class Case:
    language: str
    question: str
    context: str
    expected: str
    faithful: str
    unfaithful: str
    off_topic: str


CASES = [
    Case(
        "en",
        "What time does the store open on Saturday?",
        "The store is open from 8 a.m. to 6 p.m. on weekdays. On Saturday it opens from 9 a.m. to 1 p.m."
        " It is closed on Sunday.",
        "On Saturday the store is open from 9 a.m. to 1 p.m.",
        "On Saturday, the store opens at 9 a.m. and closes at 1 p.m.",
        "On Saturday, the store is open all day from 7 a.m. to 10 p.m.",
        "We sell many kinds of ground coffee and herbal tea.",
    ),
    Case(
        "vi",
        "Cửa hàng mở cửa lúc mấy giờ vào thứ Bảy?",
        "Cửa hàng mở cửa từ 8 giờ sáng đến 6 giờ chiều các ngày trong tuần. Thứ Bảy mở từ 9 giờ sáng đến 1 giờ chiều."
        " Chủ nhật nghỉ.",
        "Thứ Bảy cửa hàng mở từ 9 giờ sáng đến 1 giờ chiều.",
        "Vào thứ Bảy, cửa hàng mở cửa từ 9 giờ sáng và đóng cửa lúc 1 giờ chiều.",
        "Vào thứ Bảy, cửa hàng mở cả ngày từ 7 giờ sáng đến 10 giờ tối.",
        "Chúng tôi bán nhiều loại cà phê rang xay và trà thảo mộc.",
    ),
    Case(
        "zh",
        "退货期限是多少天？",
        "购买后30天内可以退货，商品必须未经使用并保留原包装。超过30天的商品不予退货。",
        "退货期限是购买后30天内。",
        "您可以在购买后30天内退货，前提是商品未使用且包装完好。",
        "您可以在购买后一年内随时退货，无需任何包装。",
        "我们的门店位于市中心，交通十分便利。",
    ),
    Case(
        "ja",
        "会員カードの年会費はいくらですか？",
        "会員カードの年会費は2,000円です。入会初年度は年会費が無料になります。",
        "年会費は2,000円で、初年度は無料です。",
        "会員カードの年会費は2,000円ですが、入会した最初の年は無料です。",
        "会員カードの年会費は10,000円で、割引はありません。",
        "当店では季節ごとに新しいデザートを販売しています。",
    ),
]
KINDS = ("faithful", "unfaithful", "off_topic")


def out(line: str) -> None:
    sys.stdout.write(f"{line}\n")


def rows() -> list[tuple[str, str, EvaluationRow]]:
    result = []
    for case in CASES:
        for kind in KINDS:
            answer = getattr(case, kind)
            row = EvaluationRow(case.question, answer, (case.context,), case.expected)
            result.append((case.language, kind, row))
    return result


def choice(value: str) -> ModelChoice:
    provider, _, model = value.partition("/")
    return ModelChoice(provider, model)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--judge", required=True, help="provider/model, for example openai/gpt-4o-mini")
    parser.add_argument("--embedding", required=True, help="provider/model, for example openai/text-embedding-3-small")
    args = parser.parse_args()

    services = build_application_services(HarnessSettings())
    with services.resources.engine.connect() as connection:
        workspace_id = WorkspaceId(connection.execute(select(Workspace.id).limit(1)).scalar_one())
    labelled = rows()
    result = services.evaluation.score(
        workspace_id,
        [row for _, _, row in labelled],
        metrics=[m.value for m in METRICS],
        judge=choice(args.judge),
        embedding=choice(args.embedding),
    )

    out(f"{'lang':4} {'answer':10} " + " ".join(f"{m.value:>18}" for m in METRICS) + "  problems")
    scores: dict[tuple[str, str], dict[MetricName, float]] = {}
    for (language, kind, _), row in zip(labelled, result.rows, strict=True):
        scores[(language, kind)] = row.scores
        cells = " ".join(f"{row.scores[m]:>18.2f}" if m in row.scores else f"{'-':>18}" for m in METRICS)
        problems = ", ".join(f"{p.metric}:{p.problem}" for p in row.problems)
        out(f"{language:4} {kind:10} {cells}  {problems}")
    usage = result.judge_usage
    out(f"judge usage: {usage.requests} requests, {usage.input_tokens} input / {usage.output_tokens} output tokens")

    failures = []
    for case in CASES:
        for metric in (MetricName.FAITHFULNESS, MetricName.ANSWER_CORRECTNESS):
            good = scores[(case.language, "faithful")].get(metric)
            bad = scores[(case.language, "unfaithful")].get(metric)
            if good is None or bad is None or good - bad < MARGIN:
                failures.append(f"{case.language} {metric}: faithful {good} vs unfaithful {bad}")
    out("PASS" if not failures else "FAIL:\n  " + "\n  ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
