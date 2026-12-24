"""Redesign the District Monthly Sales page of a saved Power BI project.

Usage: python edit_report.py <folder containing the .Report and .SemanticModel folders>
"""
import json
import sys
import uuid
from pathlib import Path

PAGE = "ReportSection5a077c50c8d149e8746d"
BAR, LINE, TIP = "1deec7668b4e00593c8a", "7375a896ded24d63f20d", "486de69d6e4df5eb61d8"
CARD = "a1c0de5a1e55ca4d0001"
MEASURE = "Sales growth"
DAX = 'IF([Total Sales Var %] >= 0, "Up ", "Down ") & FORMAT(ABS([Total Sales Var %]), "0.0%") & " on last year"'


def lit(value):
    return {"expr": {"Literal": {"Value": value}}}


def colour(value):
    return {"solid": {"color": lit(f"'{value}'")}}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")


def add_measure(model):
    path = model / "definition" / "tables" / "Sales.tmdl"
    raw = path.read_bytes().decode("utf-8-sig")
    eol = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    if f"measure '{MEASURE}'" in text:
        return
    marker = "\tmeasure "
    at = text.index(marker)
    block = f"\tmeasure '{MEASURE}' = {DAX}\n\t\tlineageTag: {uuid.uuid4()}\n\n"
    path.write_bytes((text[:at] + block + text[at:]).replace("\n", eol).encode("utf-8"))


def redesign(report):
    visuals = report / "definition" / "pages" / PAGE / "visuals"

    line = load(visuals / LINE / "visual.json")
    line["position"].update(y=228, height=360)
    save(visuals / LINE / "visual.json", line)

    bar = load(visuals / BAR / "visual.json")
    bar["position"].update(y=612, height=388)
    title = bar["visual"].setdefault("visualContainerObjects", {}).setdefault("title", [{"properties": {}}])
    title[0]["properties"]["text"] = lit("'Which stores drive the change?'")
    title[0]["properties"]["fontColor"] = colour("#0B3954")
    save(visuals / BAR / "visual.json", bar)

    field = {"Measure": {"Expression": {"SourceRef": {"Entity": "Sales"}}, "Property": MEASURE}}
    container = {
        "title": [{"properties": {"show": lit("true"), "text": lit("'Headline'"), "fontColor": colour("#FFFFFF")}}],
        "background": [{"properties": {"show": lit("true"), "color": colour("#0B3954"), "transparency": lit("0D")}}],
    }
    save(visuals / CARD / "visual.json", {
        "$schema": line["$schema"],
        "name": CARD,
        "position": {"x": line["position"]["x"], "y": 100, "z": 9000, "height": 112,
                     "width": line["position"]["width"], "tabOrder": 9000},
        "visual": {
            "visualType": "card",
            "query": {"queryState": {"Values": {"projections": [
                {"field": field, "queryRef": f"Sales.{MEASURE}", "nativeQueryRef": MEASURE}]}}},
            "objects": {
                "labels": [{"properties": {"color": colour("#FFFFFF"), "fontSize": lit("30D")}}],
                "categoryLabels": [{"properties": {"show": lit("false")}}],
            },
            "visualContainerObjects": container,
            "drillFilterOtherVisuals": True,
        },
    })


def main():
    root = Path(sys.argv[1])
    model, report = next(root.glob("*.SemanticModel")), next(root.glob("*.Report"))
    add_measure(model)
    print(f"DAX       added measure '{MEASURE}'")
    redesign(report)
    print("Layout    charts moved, headline card added")
    print("Format    new title and colours")


if __name__ == "__main__":
    main()
