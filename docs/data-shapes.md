# Data shapes

```python
Session = {
  "id": "journal.0123",            # journal file stem
  "journal_path": "...",
  "revit_version": "2025", "revit_build": "25.3.0.46",
  "user": "...", "machine": "...",
  "start": "2026-12-04T09:12:03", "end": "2026-12-04T10:32:11",
  "exit": "clean|crash|killed|unknown",
  "models": [{"path": "...", "workshared": True, "central": "..."}],
  "addins": [{"name": "...", "vendor": "...", "assembly": "..."}],
  "events": [{"t": "...", "kind": "command|save|sync|open|dialog|error|ram",
              "text": "...", "line": 1234}],
  "ram": [{"t": "...", "used_mb": 0, "avail_mb": 0}],
  "dump_files": ["..."],
  "last_lines": ["..."],            # last ~60 meaningful lines
}
Verdict = {
  "category": "addin|graphics|memory|corruption|sync|model_health|random|unknown",
  "confidence": "high|medium|low",
  "evidence": [{"line": 1234, "text": "..."}],
  "cause": "one sentence", "fix": "one sentence",
  "addin": None,                    # name if category == addin
}
Snapshot = {
  "model_key": "...",               # stable hash of the model path (central path if workshared)
  "path": "...", "source": "crashdetector|revit_backup",
  "taken": "...", "size": 0, "session_id": "journal.0123",
}
```


Added for failed cloud opens:

```python
Session["cloud_models"] = {
  "<model guid>": {"name": "Model.rvt", "project_guid": "...", "path": "CLD:\\\\EMEA\\..."},
}
Session["open_failures"] = [{
  "t": "...", "line": 6522, "message": "Some data in file ... (CArchiveException 105)",
  "requested": "Host.rvt", "requested_guid": "...",
  "suspect": "Link.rvt", "suspect_guid": "...", "suspect_is_link": True,
  "evidence": [{"line": 6413, "text": "..."}],
}]
```
