# Incident files

On Timeline, select or drop files. Ready files supplement manually pasted events. Analyze uploaded files opens the investigation form. A payment.log line and report.pdf page can both appear in one search. The preview shows extracted locations. Search citations use stable record IDs derived from the file ID and position.

POST /incidents/{id}/files accepts multipart fields named files. GET the collection or a file ID, append /status or /preview, POST /retry for failures or DELETE the file ID. Uploads require ingest permission. Deletion is restricted to the uploading principal or an organization administrator. The API validates the incident before accessing records.

The evidence_files table stores original bytes, tenant, hash, processing state and redacted records in PostgreSQL. Originals stay in the database volume. Deletion clears bytes, filename, digest and records while preserving daily usage. Existing frozen investigations and reports can retain excerpts. Duplicate detection is per incident. Future searches rebuild evidence from ready files and logs using the existing retrieval pipeline.

The parser runs in an isolated Python interpreter with a restricted environment, one concurrent worker, a 40 second timeout and a Linux address-space limit of 768 MiB. It is not a full security sandbox. Batches allow 10 files, 20 MiB each, 50 MiB combined. Nginx allows 51 MiB including multipart overhead. Archives allow 128 entries and 32 MiB expanded. Nested archives are rejected. Each file allows 2000 records and 500000 text characters. Large inputs can exceed graph snapshot limits.

Text, JSON, JSONL, CSV, safe YAML and defused XML accept UTF-8 and BOM-marked UTF-16. Office readers use openpyxl and python-docx. PDFs use pypdf with PDFium rendering for textless pages. PNG, JPEG and rendered pages need Tesseract on PATH. Docker and CI install it. Test with python -m pytest test_upload_formats.py test_personal.py from backend.

Limitations include pattern-based redaction, incomplete MIME verification, no durable job recovery after a process crash, no external object store, no complete timestamp or span normalization and no guaranteed removal from historical reports. Review sensitive material before submission. Avoid public exposure until parser isolation, redaction and retention have been validated.
