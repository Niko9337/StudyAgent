"""毛概本地回归。只输出统计，默认不运行 HTML。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unicodedata

from environment import ROOT, chrome_path

CASE = ROOT / "inbox/20261228_毛泽东思想概论选择题库"
HTML = CASE / "00_毛概单选多选判断互动刷题.html"
TRUSTED = "f81839ab64b21304cdf7230b702ce0f5a31054f5a8ecb668437f8fcd9a78b1f4"

# 对原始文件只读。只在匹配已检查的历史版本时，对临时副本运行交互测试。
SMOKE = """
<script>
function check(b) { if (!b) throw new Error('smoke'); }
function click(s) { document.querySelector(s).click(); }
function tab(m) { click('.tab[data-mode="' + m + '"]'); }
check(state.order.length === 179);
tab('single');
const first = byUid(state.order[0]);
click('.opt-btn:not([data-key="' + first.answer + '"])');
check(state.records[first.id].correct === false);
click('#btnNext');
check(state.index === 1);
tab('wrong');
check(state.order.length === 1);
tab('multi');
const multi = byUid(state.order[0]);
for (const k of multi.answer) click('.opt-btn[data-key="' + k + '"]');
click('#btnSubmitMulti');
check(state.records[multi.id].correct);
tab('judge');
click('.opt-btn');
check(Object.keys(JSON.parse(localStorage.getItem(STORAGE_KEY)).records).length === 3);
tab('outline');
check(state.order.length === 56);
document.body.setAttribute('data-smoke','passed');
</script>
"""


def browser_smoke(raw):
    chrome = chrome_path()
    if not chrome or hashlib.sha256(raw).hexdigest() != TRUSTED:
        return False
    policy = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">"""
    html = raw.decode("utf8").replace("<head>", "<head>" + policy).replace("</body>", SMOKE + "</body>")
    with tempfile.TemporaryDirectory(prefix="studyagent_quiz_") as tmp:
        copy = Path(tmp) / "quiz.html"
        copy.write_text(html, encoding="utf8")
        result = subprocess.run([str(chrome), "--headless", "--disable-background-networking",
                                 "--no-first-run", "--no-default-browser-check", "--disable-sync",
                                 "--host-resolver-rules=MAP * ~NOTFOUND", "--disable-extensions",
                                 "--user-data-dir=" + str(Path(tmp) / "profile"), "--dump-dom", copy.as_uri()],
                                capture_output=True, timeout=45)
        return result.returncode == 0 and b'data-smoke="passed"' in result.stdout


def valid_answer(q):
    keys = [item["key"] for item in q["options"] if item["text"].strip()]
    ans = q["answer"]
    return bool(ans and len(keys) == len(set(keys)) == len(q["options"])
                and set(ans) <= set(keys) and len(set(ans)) == len(ans)
                and (len(ans) > 1 if q["type"] == "multi" else len(ans) == 1))


def evaluate(raw):
    html = raw.decode("utf-8-sig")
    questions, _ = json.JSONDecoder().raw_decode(html.split("const QUESTIONS = ", 1)[1])
    stems = [re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", q["question"]).casefold())
             for q in questions]
    answers = {q["id"]: q["answer"] for q in questions}
    pages, notes, subs = [], 0, Counter()
    for file in CASE.glob("xhs_*.md"):
        s = file.read_text(encoding="utf-8-sig")
        sections = re.findall(r"^### 图片 \d+\s*\n(.*?)(?=^##+ |\Z)", s, re.M | re.S)
        usable = [bool(v.strip() and "识别失败" not in v and "未识别到文字" not in v) for v in sections]
        pages.extend(usable)
        notes += int(any(usable))
    for file in CASE.glob("bili_*.md"):
        body = file.read_text(encoding="utf-8-sig").partition("## 视频字幕正文")[2].strip()
        if not body:
            subs["missing"] += 1
        elif body.startswith("无字幕已跳过"):
            subs["unavailable"] += 1
        elif "BGM" in body[:80] and "已跳过" in body[:80]:
            subs["bgm_skip"] += 1
        else:
            subs["present"] += 1
    return {
        "total": len(questions), "types": Counter(q["type"] for q in questions),
        "unique_id": len(answers), "unique_uid": len({q["uid"] for q in questions}),
        "outline": sum(q["outline"] for q in questions),
        "extra_duplicate_stems": len(stems) - len(set(stems)),
        "valid_answers": sum(valid_answer(q) for q in questions),
        "nonempty_explanations": sum(bool(q["explain"].strip()) for q in questions),
        "explicit_outline_locations": sum(bool(re.search(r"第\s*\d+\s*页(?:导论)?第\s*\d+\s*条", q["explain"]))
                                          for q in questions),
        "source_ids": sum(bool(q.get("source_id")) for q in questions),
        "sample_answers": {key: answers.get(key) for key in ("J18", "S74")},
        "one_script_no_optional_chain": html.count("</script>") == 1 and "?." not in html,
        "ocr_sections": len(pages), "nonempty_sections": sum(pages), "notes_with_ocr": notes,
        "subtitles": subs,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true", help="仅在已核验的原版 HTML 上执行隔离测试")
    args = parser.parse_args()
    start = time.monotonic()
    if not HTML.exists():
        print("未验证：未找到本地毛概案例")
        return 2
    raw = HTML.read_bytes()
    report = evaluate(raw)
    expected = dict(total=179, types=dict(single=91, multi=50, judge=38), unique_id=179, unique_uid=179,
                    outline=56, valid_answers=179, nonempty_explanations=179,
                    sample_answers={"J18": "错", "S74": "B"}, one_script_no_optional_chain=True,
                    ocr_sections=46, nonempty_sections=46, notes_with_ocr=7,
                    subtitles=dict(unavailable=3, bgm_skip=1, present=3))
    if args.browser:
        report["browser"] = browser_smoke(raw)
        expected["browser"] = True
    failed = [k for k in expected if report[k] != expected[k]]
    print(json.dumps(dict(report, failed=failed, check_seconds=round(time.monotonic()-start, 3)),
                     ensure_ascii=False, indent=2))
    return int(bool(failed))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    raise SystemExit(main())
