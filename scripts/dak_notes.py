"""TB DAK 본문 PDF의 과정별 설명("BUSINESS PROCESS NOTES AND ANNOTATIONS")을 활동마다 나눠 읽는다.

본문은 2단 편집이고 옆에 세로 색인이 있어, 줄의 위치(pdftotext -bbox-layout)로 단을 나누고 색인과 쪽 번호를 뺀다.
단의 왼쪽 끝에서 시작하는 "7. Evaluate the screening results" 같은 줄이 활동의 제목이고, 다음 제목까지가 그 활동의 설명이다.
하위 과정 안의 활동은 글머리표가 붙은 제목("– 16.1 …")으로 나오고, 다음 "»" 줄부터는 다시 하위 과정의 설명이다. 번호로 활동 ID를 만든다 (선별 7번 → TB.B7).
줄은 글머리표(», –, •)마다 하나로 잇고, 한 단계마다 두 칸씩 들여 쓴다. 글자는 고치지 않는다.

dak_workflow.py가 load와 check에서 쓴다. 직접 실행하면 읽은 내용을 보여 준다: python scripts/dak_notes.py [TB.B7]
"""

import html
import re
import subprocess
import sys

from dak_decision_table import DATA_DIR

PDF = DATA_DIR / "9789240086616-eng.pdf"
TITLES = {"REGISTRATION": "TB.A", "SCREENING": "TB.B", "DIAGNOSIS": "TB.C", "TB TREATMENT": "TB.D", "TPT": "TB.E",
          "REFERRAL": "TB.F", "AGGREGATE REPORTING AND DATA USE": "TB.G"}
HEADING = re.compile(r"(\d+)\.\s+(?=[A-Z])")
SUB_HEADING = re.compile(r"[»–] (\d+)\.(\d+)\.?\s+(?=[A-Z])")
MARKS = {"»": 0, "–": 1, "•": 2}
LINE = re.compile(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</line>', re.S)


def read_notes():
    """{활동 ID 또는 과정 ID: {"title": 본문의 제목, "text": 설명, "page": 책의 쪽 번호}}. 과정 ID에는 제목 앞의 일반 설명."""
    xml = subprocess.run(["pdftotext", "-bbox-layout", str(PDF), "-"], capture_output=True, text=True, check=True).stdout
    notes, process, entry, parent, top_number, in_title = {}, None, None, None, None, False

    def join(before, after):  # 줄 끝에서 끊긴 붙임표는 붙인다: "high-" + "risk"
        return before + ("" if re.search(r"\w-$", before) else " ") + after

    for number, page in enumerate(xml.split("<page ")[1:], 1):
        lines = []
        for x, top, bottom, words in LINE.findall(page):
            text = " ".join(html.unescape(w) for w in re.findall(r">([^<]+)</word>", words))
            if float(bottom) - float(top) <= 25 and float(top) < 560 and 30 < float(x) < 790:  # 세로 색인과 쪽 번호를 뺀다
                lines.append((float(x), float(top), text))
        joined = " ".join(t for *_, t in lines)
        head = re.search(r"([A-Z ]+?) BUSINESS PROCESS NOTES AND ANNOTATIONS", joined)
        if head and head[1].strip() in TITLES:
            process = TITLES[head[1].strip()]
            entry = notes[process] = {"title": None, "lines": [], "page": number - 8}
            parent = top_number = None
        elif not lines or "Objective:" in joined or "4.3 Additional considerations for adapting" in joined:
            process = None  # 다음 과정의 흐름도
        if not process:
            continue
        even = number % 2 == 0
        split, margins = (428, (54, 432)) if even else (411, (36, 414))
        for column in (0, 1):
            for x, _, text in sorted((l for l in lines if (l[0] >= split) == bool(column)), key=lambda l: (round(l[1]), l[0])):
                if "BUSINESS PROCESS NOTES" in text or text == "General notes":
                    continue
                found, sub = HEADING.match(text), SUB_HEADING.match(text)
                if found and x - margins[column] < 8:
                    entry = notes[f"{process}{found[1]}"] = {"title": text[found.end():], "lines": [], "page": number - 8}
                    parent, top_number, in_title = entry, found[1], True
                elif sub and sub[1] == top_number:  # 하위 과정 안의 활동. 제목은 늘 한 줄이다
                    entry = notes[f"{process}{sub[1]}.{sub[2]}"] = {"title": text[sub.end():], "lines": [], "page": number - 8}
                    in_title = False
                elif text[0] in MARKS:
                    if text[0] == "»" and parent:
                        entry = parent
                    entry["lines"].append("  " * MARKS[text[0]] + text)
                    in_title = False
                elif in_title:  # 제목이 두 줄인 경우
                    entry["title"] = join(entry["title"], text)
                elif entry["lines"]:
                    entry["lines"][-1] = join(entry["lines"][-1], text)
                else:
                    entry["lines"].append(text)
    return {k: {"title": v["title"], "text": "\n".join(v["lines"]), "page": v["page"]} for k, v in notes.items()}


if __name__ == "__main__":
    for key, note in read_notes().items():
        if not sys.argv[1:] or key in sys.argv[1:]:
            print(f"== {key} (p.{note['page']}) {note['title'] or ''}\n{note['text']}\n")
