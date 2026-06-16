import json
import re
from auto_pr import shell
from auto_pr.models import Issue, Repo, FixableItem, SkippedItem, Classification

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)

PROMPT_TEMPLATE = """你是一个严谨的工程分类助手。下面是某个 GitHub 仓库的若干开放 issue。

请挑出**描述清晰、范围明确、可安全自动修复**的 issue;跳过模糊、有争议、或需要大量重构的。
对挑出的 issue,按**技术执行顺序**排序(先做底层/被依赖的,再做依赖方),并标注依赖关系。

只输出一个 JSON 对象,不要任何额外文字,格式:
{{
  "fixable": [
    {{"number": <int>, "order": <int 从1起>, "depends_on": <int 或 null>, "reason": "为什么清晰可做"}}
  ],
  "skipped": [
    {{"number": <int>, "reason": "为什么跳过", "needs_clarification": "还需要明确什么"}}
  ]
}}

issue 列表:
{issues}
"""


def build_prompt(issues: list[Issue]) -> str:
    blocks = []
    for it in issues:
        body = (it.body or "").strip()
        if len(body) > 2000:
            body = body[:2000] + "…(截断)"
        blocks.append(f"### #{it.number} {it.title}\n{body}")
    return PROMPT_TEMPLATE.format(issues="\n\n".join(blocks))


def _extract_json(text: str) -> dict:
    m = _FENCE_RE.search(text)
    if m:
        return json.loads(m.group(1))
    m = _OBJ_RE.search(text)
    if m:
        return json.loads(m.group(0))
    raise ValueError(f"无法从 Claude 输出解析 JSON: {text[:200]!r}")


def parse_classification(text: str) -> Classification:
    data = _extract_json(text)
    fixable = [
        FixableItem(
            number=int(f["number"]),
            order=int(f.get("order", i + 1)),
            depends_on=(int(f["depends_on"]) if f.get("depends_on") is not None else None),
            reason=f.get("reason", ""),
        )
        for i, f in enumerate(data.get("fixable", []))
    ]
    fixable.sort(key=lambda x: x.order)
    skipped = [
        SkippedItem(
            number=int(s["number"]),
            reason=s.get("reason", ""),
            needs_clarification=s.get("needs_clarification", ""),
        )
        for s in data.get("skipped", [])
    ]
    return Classification(fixable=fixable, skipped=skipped)


def classify(repo: Repo, issues: list[Issue], model: str | None = None) -> Classification:
    cmd = ["claude", "-p", build_prompt(issues)]
    if model:
        cmd += ["--model", model]
    res = shell.run(cmd, cwd=repo.path, timeout=600)
    if res.returncode != 0:
        raise RuntimeError(f"claude 分类失败({repo.name}): {res.stderr.strip()}")
    return parse_classification(res.stdout)
