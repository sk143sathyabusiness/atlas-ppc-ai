# readme/

Drop-zone for the in-app assistant ("Read Me" folder). Files put here are
indexed and searchable from the chat:

- PDF, Word (.docx), PowerPoint (.pptx), text/markdown/JSON
- Excel/CSV (.xlsx/.xlsm/.xls/.csv/.tsv)
- Images (OCR when Tesseract is installed) and media (metadata only)

Excel templates placed here (for example `YD DASHBOARD TEMPLATE.xlsx`) can be
filled with PPC stage columns by `modules/readme_report.py`.

Uploaded files are saved into this folder by the app.
