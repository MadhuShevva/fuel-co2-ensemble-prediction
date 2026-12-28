# M8 message check (manual, open)

Give five readers who are not engineers the situation and the message and ask: *I know what to do next* (1 = no idea, 5 = completely clear). Gate: mean at least 4. Record each score and who read it; do not change a message and re-score the same readers.

| # | Situation (the file) | Code | Message shown to the user | R1 | R2 | R3 | R4 | R5 |
|---|---|---|---|---|---|---|---|---|
| 1 | empty file | `not_csv` | The file is empty. Upload a CSV file with one reading per row and column names on the first row. |  |  |  |  |  |
| 2 | header only | `too_few_rows` | The file has column names but no readings; at least 60 (one minute at one reading per second) are needed. |  |  |  |  |  |
| 3 | one row | `too_few_rows` | The file has 1 usable readings; at least 60 (one minute at one reading per second) are needed. |  |  |  |  |  |
| 4 | thirty rows | `too_few_rows` | The file has 30 usable readings; at least 60 (one minute at one reading per second) are needed. |  |  |  |  |  |
| 5 | png image | `not_csv` | This is not a text file. Export your log as CSV (comma, semicolon or tab separated) and upload that. |  |  |  |  |  |
| 6 | zip archive | `not_csv` | This is not a text file. Export your log as CSV (comma, semicolon or tab separated) and upload that. |  |  |  |  |  |
| 7 | prose text | `not_csv` | This does not look like a table of readings. Upload a CSV file (comma, semicolon or tab separated) with column names on the first row. |  |  |  |  |  |
| 8 | null bytes | `not_csv` | This is not a text file. Export your log as CSV (comma, semicolon or tab separated) and upload that. |  |  |  |  |  |
| 9 | one giant line | `not_csv` | A single line of this file is extremely long, so it is not a table of readings. Upload a CSV with one reading per row. |  |  |  |  |  |
| 10 | larger than 25 MB | `too_large` | The file is 26.2 MB; the limit is 25 MB. Upload one trip or one day at a time. |  |  |  |  |  |
| 11 | more than 200000 rows | `too_large` | The file has 200,001 rows; the limit is 200,000 (about 55 hours at one reading per second). Upload a shorter log or split it by trip. |  |  |  |  |  |
| 12 | no speed column | `missing_columns` | Your file has no 'vehicle speed' column (Vehicle Speed [km.h-1]). Add the missing columns with these exact names and upload again. |  |  |  |  |  |
| 13 | no engine speed column | `missing_columns` | Your file has no 'engine speed' column (Engine Speed [rpm]). Add the missing columns with these exact names and upload again. |  |  |  |  |  |
| 14 | no time information | `missing_columns` | Your file has no 'DateTime' column. Add the missing columns with these exact names and upload again. |  |  |  |  |  |
| 15 | unreadable dates | `missing_columns` | The 'DateTime' column could not be read as dates and times (for example 2022-01-31 08:15:02). |  |  |  |  |  |
| 16 | thousands separators | `bad_numbers` | The numbers in the 'Engine Speed [rpm]' column contain thousands separators (like 1,234.5). Export the file again without thousands separators, using a decimal point or a decimal comma. |  |  |  |  |  |
| 17 | speed is text | `bad_numbers` | The 'Vehicle Speed [km.h-1]' column should hold numbers, but only 0 % of its cells are numbers. |  |  |  |  |  |
| 18 | speed column empty | `bad_numbers` | The 'Vehicle Speed [km.h-1]' column should hold numbers, but it is empty. |  |  |  |  |  |
| 19 | one reading every 10 s | `bad_sampling_rate` | Your file records a reading every 10 seconds. This analysis needs one reading per second (it can repair files between 0.1 and 5 seconds apart). |  |  |  |  |  |
| 20 | twenty readings per second | `bad_sampling_rate` | Your file records a reading every 0.05 seconds. This analysis needs one reading per second (it can repair files between 0.1 and 5 seconds apart). |  |  |  |  |  |
| 21 | a third of speeds impossible | `too_many_out_of_range` | About 33 % of the vehicle speed values in your file are outside what a vehicle can do. Check the units and that the right column was exported. |  |  |  |  |  |
| 22 | never moves | `no_movement` | The vehicle never moves in this file (the speed is zero all the way through). Check that the speed column is the right one, or upload a log from a drive. |  |  |  |  |  |
| 23 | engine speed never changes | `constant_signal` | The engine speed never changes in this file, so it is probably a stuck or wrong column. |  |  |  |  |  |

Mean over all readers and messages: ____  (open until filled in)
