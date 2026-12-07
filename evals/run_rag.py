import json
from pathlib import Path
from urllib.request import Request, urlopen


def ask(question: str) -> str:
    """调用本地问答接口，返回回答文本。"""
    request = Request(
        "http://127.0.0.1:8001/ask",
        data=json.dumps({"question": question}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=90) as response:
        return json.load(response)["answer"]


def main() -> None:
    """逐条运行单轮 RAG 用例，输出回答和待核对的依据。"""
    dataset = Path(__file__).resolve().parent / "data" / "rag-dev.jsonl"

    for line in dataset.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue

        case = json.loads(line)
        answer = ask(case["question"])

        print(f"\n{case['case_id']} | {case['question']}")
        print("实际回答", answer)
        print("预期事实", case["expected_facts"])

        sources = case["expected_sources"]
        if sources:
            missing = [source for source in sources if source not in answer]
            print("缺失的预期引用", missing)
        else:
            print("无必需引用，按预期事实人工判定")


if __name__ == "__main__":
    main()