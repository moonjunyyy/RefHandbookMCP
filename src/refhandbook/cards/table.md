# A table of data not seen before
WHEN: a data file (csv, tsv, xlsx, json lines) is given, and what it holds and how far it can be trusted is not known
KEYS: csv; spreadsheet; excel; dataset; first look; explore data; EDA; data quality; missing values; 엑셀; 표; 데이터 파일; 뭐가 들었는지; 결측; 데이터 살펴; 시트
GOAL: what a row is, what is missing or impossible, and what can be asked of it, before any number is averaged
TAGS: skill data

1. run(name='table-look', inputs={'table': '<file>'}): rows, columns, types, missing, repeated rows, constants, ranges, values far out, columns that say the same thing.
2. Say what one row is, what makes it unique and where the data come from. If the file does not tell, ask whoever made it: the rest hangs on it.
3. Look at some rows as they stand, from the middle and the end too.
4. Each oddity: a mistake, a habit of whoever entered it, or the finding? A missing value: by chance, or because of what it would have been?
5. Repair a copy, by a script that says each repair and how many cells it touched. The original stays.
6. Draw each column that matters before averaging it.
7. IF groups or methods are to be told apart by it: chance is weighed first >> sys-compare
