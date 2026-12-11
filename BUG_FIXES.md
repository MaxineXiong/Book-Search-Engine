# Bug Fix Report — Book Search Engine

This report documents the bugs identified in the Book Search Engine desktop
application, the fixes applied, and how each fix was verified. All changes are
confined to `main.py`, `sql_queries.py`, and `requirements.txt`.

**Verified on:** Python 3.14.10 (Windows ARM64) · customtkinter 5.2.2 ·
pandas 3.1.2 · numpy 2.5.5

---

## Summary

| # | Severity | Bug | Status |
|---|----------|-----|--------|
| 1 | Critical | Database writes were never committed (all changes lost) | Fixed |
| 2 | Critical | `reset()` wiped the database on every startup | Fixed |
| 3 | Functional | Rating search required an exact match | Fixed |
| 4 | Functional | Searching with empty fields showed nothing | Fixed |
| 5 | UX | List box became unusable (`DISABLED`) after each operation | Fixed |
| 6 | UX | Confirmation text/rows polluted the list box; index mismatch | Fixed |
| 7 | Robustness | Raw tuples inserted into the list box (ugly + version-fragile) | Fixed |
| 8 | Robustness | Inconsistent "no selection" guards between update/delete | Fixed |
| 9 | Setup | `requirements.txt` listed unused `pyspark` + stale pins | Fixed |
| 10 | Data | CSV trailing comma created an unused column | Fixed |
| 11 | Robustness | Fragile relative asset paths | Fixed |
| 12 | Robustness | No error handling for missing files / DB failures | Fixed |
| 13 | Style | `from tkinter import *` star import | Fixed |
| 14 | Robustness | DB connection not closed if the event loop raised | Fixed |

---

## Critical bugs

### 1. Database writes were never committed
**Problem:** No `commit()` was ever called after INSERT/UPDATE/DELETE. Python's
`sqlite3` opens an implicit transaction for data-modification statements and
**rolls it back** when the connection closes, so nothing was ever persisted.
**Evidence:** A second connection to the database saw `0` rows after the app
populated it; an added record disappeared after close + reopen.
**Fix:** `self.conn.commit()` now follows every write (and the schema create),
wrapped in `try/except` with `self.conn.rollback()` on failure.

### 2. `reset()` wiped the database on every startup
**Problem:** `engine.reset()` ran unconditionally at start, executing
`DELETE FROM books` and reloading from CSV — destroying all user changes on
every launch, even if #1 were fixed.
**Fix:** Replaced with `seed_if_empty()`, which loads the default records only
when the `books` table is empty (new `COUNT_RECORDS` query). User data now
survives restarts.

---

## Functional bugs

### 3. Rating search required an exact match
**Problem:** Used `rating = ?`, so `4.5`/`4` never matched a stored `4.56`,
contradicting the "partial match" documentation.
**Fix:** Now `CAST(rating AS TEXT) LIKE ?` with a `%…%` pattern, so partial
numeric matches work (e.g. `4.5` finds `4.56`).

### 4. Empty search showed nothing
**Problem:** With no criteria the query was skipped and the (already cleared)
list box stayed empty.
**Fix:** An empty search now falls back to displaying all records.

---

## UX / robustness bugs

### 5. List box disabled after operations
**Problem:** `add/update/delete` set the list box to `state=DISABLED`, so the
user could not select another row without pressing **Clear** first.
**Fix:** Removed all `DISABLED` state changes; the list stays interactive.

### 6. Confirmation rows polluted the list box
**Problem:** Confirmation strings and record tuples were inserted into the list
box, mixing non-database rows with real ones. `add_record` inserted a 4-field
tuple (no ID) while selection logic read index `[4]` → potential `IndexError`.
**Fix:** Confirmations now use `messagebox` dialogs; the list box only ever
contains real database rows.

### 7. Raw tuples in the list box
**Problem:** Records were inserted as Python tuples — displayed as ugly repr
text, and reading them back via `list_box.get()` is version-fragile (returns a
tuple on some Tkinter versions, a string on others).
**Fix:** Rows are rendered as readable strings (`Title | Author | Rating |
ISBN`), and selection is mapped back to the database record through a parallel
`current_records` list — no dependence on `get()`'s return type.

### 8. Inconsistent selection guards
**Problem:** `update_record` used `if self.selected_row is not None` while
`delete_record` used truthiness (`if self.selected_row`).
**Fix:** Both now use `is not None` and show a helpful warning when nothing is
selected. Delete also asks for confirmation before removing a record.

### 11. Fragile relative asset paths
**Problem:** Paths like `./assets/books.db` only worked when launched from the
project directory.
**Fix:** Paths are resolved from `__file__` via `pathlib`, so the app runs from
any working directory.

### 12. No error handling
**Problem:** Missing `books.csv` / `books.db` / `books.ico`, or a database
failure, would crash the app with a raw traceback.
**Fix:** `try/except` around the DB connection, CSV load, every write, and the
icon load — with friendly `messagebox` errors and rollback where relevant. The
icon is optional (skipped silently if unavailable).

### 14. Connection not closed on error
**Problem:** `self.conn.close()` ran only after `mainloop()` returned; an
exception during the loop skipped it.
**Fix:** `mainloop()` is wrapped in `try/finally` so the connection always
closes.

---

## Setup / data bugs

### 9. `requirements.txt` broken + unused dependency
**Problem:** Listed `pyspark==3.3.2` (never imported; requires Java) and stale
`numpy==1.26.4` / `pandas==2.2.2` pins with no wheels for Python 3.14 / ARM64,
so `pip install -r requirements.txt` failed on this platform.
**Fix:** Removed `pyspark`; updated to `customtkinter==5.2.2`, `numpy==2.5.5`,
`pandas==3.1.2` (prebuilt wheels available).

### 10. CSV trailing comma
**Problem:** `books.csv` has a trailing comma, so pandas created an unused
`Unnamed: 4` column. The file also contains 5 rows where an unquoted comma in
the author name pushed a non-numeric fragment into the rating field.
**Fix:** `read_csv(..., usecols=["title","author","rating","isbn"])` ignores the
extra column, and ratings are coerced with `pd.to_numeric(..., errors="coerce")`
so malformed values become `NULL` instead of polluting the `Rating` column.

### 13. Star import
**Problem:** `from tkinter import *`.
**Fix:** Replaced with explicit imports.

---

## Verification

- **Integration tests (25/25 passed)** against a temporary database covering:
  seeding + commit, persistence across restart, add/update/delete persistence,
  search (partial, case-insensitive, rating partial, empty→all), input
  validation, clear, formatted display, and selection→record mapping.
- **GUI smoke test:** `run()` builds the full interface; works with the real
  icon and degrades gracefully when the icon is missing.
- **Real launch:** `python main.py` started, seeded 13,719 records, and the data
  persisted after exit. The seeded database held 13,714 `real` ratings and the
  5 malformed ones as `NULL` (no text in the `Rating` column).

---

## Notes / follow-ups

- `assets/books.db` was **not** modified by these changes. It currently holds 0
  committed rows (a symptom of bug #1); it re-seeds automatically to 13,719
  default books on the first run of the fixed app.
- `requirements-safe.txt` is now redundant (its vetted versions live in
  `requirements.txt`) and can be removed.
- The 5 malformed rows in `assets/books.csv` are a source-data issue; they are
  handled safely at load time but could also be corrected in the CSV itself.
