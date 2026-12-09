# data/

The Atlas app reads its source workbooks from this folder (`DATA_FOLDER` in
`app/atlas_ppc_ai.py`). Put these files here before launching:

- `OVER ALL MEETING FILE.xlsx` (master: orders, designs, quantities, status, ex-factory)
- `YD fabrics status.xlsx` (Yarn / YD / YD-Wvg sheets)
- `JCR planning file.xlsx`
- `GREIGE FABRIC STATUS.xlsx`
- `FDFP STATUS.xlsx`

Workbooks are not committed to source control. Any `.xlsx` / `.xlsb` file in
this folder is also listed in the app's raw-data browser.
