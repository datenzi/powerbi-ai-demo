# Power BI AI demo

A Microsoft sample report (`sample/Store_Sales.pbix`) redesigned as code, then opened, tested and
recorded in the real Power BI Desktop on a GitHub-hosted Windows machine.

- `scripts/edit_report.py` changes the DAX, formatting and layout of the saved project (PBIP)
- `scripts/record.py` opens Power BI Desktop, records the screen and checks the result
- `scripts/query.ps1` runs a DAX query against the open model
- `.github/workflows/demo.yml` runs it all; it starts only when triggered by hand

Every frame is a real screen capture. If a step fails, the run is marked failed and says which one.

The sample is Microsoft's, under the MIT licence in `sample/LICENSE-Microsoft.txt`
([source](https://github.com/microsoft/powerbi-desktop-samples)). This project is not affiliated with Microsoft.
