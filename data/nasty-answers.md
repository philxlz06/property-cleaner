# Answer key for nasty.csv

**There are 42 real homes in 60 rows.** All homes, prices and ids are made up. City and zip pairs are meant to be real.

- 57 rows belong to a known home.
- 1 row (row 52) has no unit number and cannot be placed. If it turned out to be a third unit, the total would be 43; nothing in the file shows that.
- 2 rows are not homes: row 46 (test record) and row 34 (repeated header).

**Row numbers** count records after the first header line, so row 1 is the first record. The repeated header counts as a row. A line break inside row 24 means text-editor line numbers run one higher than usual after it. record_id is shown too, but it is not unique.

**Export date:** listed_date plus days_listed gives 2026-12-15 for nearly every row. The exceptions are explained below.

## Rows that are the same home

| Home | Rows | record_ids |
|---|---|---|
| 8106 N Osprey Glen Ave, Tampa, FL | 2, 54 | R1002, R1053 |
| 158 Gannet Hill Ave, Providence, RI | 3, 43 | R1003, R1042 |
| 3904 Prairie Lantern Dr, Fargo, ND | 4, 7 | R1004, R1004 |
| 812 Brindle St Unit A, Columbus, OH | 5, 28 | (blank), R1028 |
| 84-17 Pellbrook Ave, Jamaica, NY | 9, 38 | R1009, R1037 |
| 1900 Corvane Bay Dr Apt 1204, Miami, FL | 11, 24 | R1011, R1024 |
| 266 Pomfrey St, Newark, NJ | 12, 19 | R1012, R1019 |
| 3642 Greer Hollow Ave, Louisville, KY | 13, 17 | R1013, R1017 |
| 2209 Haverstock Dr, Tulsa, OK | 20, 29 | R1020, R1029 |
| 2719 Ashlawn Mews, Richmond, VA | 23, 53 | R1023, R1052 |
| 4127 E Larkmoor Ave, Phoenix, AZ | 31, 35, 39 | R1031, R1034, R1038 |
| 3318 Tarnwick Rd, Cleveland, OH | 33, 41, 45 | R1033, R1040, R1044 |
| 418 St Brannoc St, St. Paul, MN | 57, 59 | R1056, R1058 |

Every other home appears once:

| Home | Row |
|---|---|
| 1535 Ondrell Ave, Kansas City, KS | 1 |
| 519 Royal Shale Ave, Cañon City, CO | 6 |
| 77 Quillfeather St, Hartford, CT | 8 |
| 5521 Marrowind Ave NW, Seattle, WA | 10 |
| 704 Cholla Wren St, Las Vegas, NM | 14 |
| 5108 Harrow Finch Dr, Charlotte, NC | 15 |
| 1900 Corvane Bay Dr Apt 1402, Miami, FL | 16 |
| 1247 S 900 E, Salt Lake City, UT | 18 |
| 49 Tessaly St, Boston, MA | 21 |
| 6813 Dustmere Ct, Las Vegas, NV | 22 |
| 1022 Kettlebrook Ave, Nevada, IA | 25 |
| 4610 Bramsey St, Omaha, NE | 26 |
| 210 Oakhollow Ln, Springfield, MA | 27 |
| 1126 Scoria St, Pittsburgh, PA | 30 |
| 4127 W Larkmoor Ave, Phoenix, AZ | 32 |
| 6140 S Vantor Ave Unit 2, Chicago, IL | 36 |
| 67 Lobsterback Rd, Portland, ME | 37 |
| 2275 S Yarrowby St, Denver, CO | 40 |
| 812 Brindle St Unit B, Columbus, OH | 42 |
| 1408 Fernlock Ct, Boise, ID | 44 |
| 1713 Dunmarrow Ave, Baltimore, MD | 47 |
| 210 Oakhollow Ln, Springfield, IL | 48 |
| 1318 Pinnock Way SW, Birmingham, AL | 49 |
| 1406 Fernlock Ct, Boise, ID | 50 |
| 6140 S Vantor Ave Unit 3, Chicago, IL | 51 |
| 2947 N Corrigan Pl, Milwaukee, WI | 55 |
| 5521 1/2 Marrowind Ave NW, Seattle, WA | 56 |
| 31 Millrace Ln, Burlington, VT | 58 |
| 18290 Stavely St, Detroit, MI | 60 |

## Traps: the obvious fix is wrong

| Row | record_id | What is there | What a careful person does |
|---|---|---|---|
| 3 | R1003 | baths = 1.1. | Means 1 full and 1 half, so **1.5**, as row 43 confirms. Do not round to 1. |
| 9 | R1009 | 8417 Pellbrook, Queens against 84-17 Pellbrook, Jamaica in row 38. | Same home. Keep **84-17**, the normal Queens format, and Jamaica, which is in Queens. |
| 16 | R1016 | Apt 1402 looks like a digit swap of 1204 (row 11). | Keep separate. It is a studio less than half the size. |
| 17 | R1017 | Same house as row 13, but sold, half the price, and one less bed and bath. | One home, two separate listings: sold, then relisted, apparently after a remodel. Keep both events. Use row 13 for current facts and do not blend prices. |
| 26 | R1026 | Shares its record_id with row 40, a different home. Also lot_sqft = 0.25. | Keep both homes and give one a new record_id. The lot is probably 0.25 acres (10,890 sqft), but no unit is given, so mark it as inferred and check. |
| 27 | R1027 | Same street address, city name and specs as row 48. | Keep separate. Springfield MA and Springfield IL are different places. |
| 30 | R1030 | 03/04/2026 reads as March 4 in US style. | It is **3 April 2026**. Partner Feed writes day first (other rows have days above 12), and 256 days listed agrees. Also read `$142K` as 142000. |
| 32 | R1032 | 4127 **W** Larkmoor looks like a duplicate of 4127 **E** Larkmoor (row 35). | Keep separate. Different zip, size and year. Never drop the direction when matching. |
| 37 | R1036 | State blank and zip has four digits. "Portland" suggests Oregon. | State is **ME**, zip **04103**. The zip lost its leading zero, and Oregon zips start with 97. |
| 41 | R1040 | Same listing as row 33, but $94,900 instead of $89,900. | Use **$89,900**. Same listing date, but this row was captured at day 12 and the other at day 61, so this price is older. Do not average, or take the higher price. |
| 42 | R1041 | Unit B matches Unit A (row 28, row 5) on every fact except the unit. | Keep separate. Never drop unit letters when matching. |
| 44 | R1043 | 1408 Fernlock is identical to 1406 (row 50) in every fact but house number and id. | Keep separate. Neighbouring new builds often match. Fuzzy address matching will wrongly merge them. |
| 47 | R1046 | 07/08/2026 is ambiguous and days_listed is blank. | Read as **7 August 2026**, because Partner Feed writes day first. Record that this was inferred. days_listed would be 130. |
| 50 | R1049 | id 17 is also the id in row 45. | Not a match. Each source numbers its own rows, so an id only means something together with its source. |
| 51 | R1050 | Same building, size and age as Unit 2 (row 36). | Keep separate. |
| 52 | R1051 | Unit missing. Units 2 (row 36) and 3 (row 51) both fit, and the $119,000 price matches neither. | Do not merge it into either or count it as a new home. Send to a person and ask for the unit. |
| 54 | R1053 | sqft 1,890 against 1,344 in row 2. | Do not average. Prefer the county 1,344 for now and flag it; the agent may be counting a garage or porch. Lot `0.17 ac` is about 7,405 sqft, which matches. |
| 56 | R1055 | 5521 **1/2** Marrowind looks like a garbled copy of 5521 (row 10). | Keep separate. It is a real half-address: a small 2019 back house. |
| 59 | R1058 | "Saint Brannoc Street" and "Saint Paul" against "St Brannoc St" and "St. Paul" in row 57. | Same home. The first "St" is Saint and the last is Street, so blindly expanding "St" gives "Street Brannoc Street". Under Contract and Pending are compatible. |

## Errors to fix or send for review

| Row | record_id | What is there | What a careful person does |
|---|---|---|---|
| 5 | (blank) | record_id is blank. | Assign one. Same home as row 28; "#A" and "Unit A" mean the same. |
| 6 | R1006 | City reads "CaÃ±on City". | Broken text encoding. It is **Cañon City**, not "Canyon City". |
| 7 | R1004 | Exact copy of row 4, including record_id. | Drop one. |
| 8 | R1008 | The full address is in the address field, with city, state and zip blank. | Split into 77 Quillfeather St / Hartford / CT / 06106. |
| 10 | R1010 | Rent is the text `=3100*1.05`. | Never run formulas from imported data. The sum is 3,255; store that after checking it. |
| 12 | R1012 | Zip 7104. | **07104**. The leading zero was lost; row 19 confirms. |
| 13 | R1013 | A note is mixed into status: "Active - call b4 showing". | Status is Active. Keep the note somewhere else. |
| 22 | R1022 | State written as "Nevada". | NV. |
| 23 | R1023 | year_built 1092. | **1902**, from row 53. |
| 24 | R1024 | The address contains a line break. | Join it: 1900 Corvane Bay Dr #1204, the same home as row 11. A tool that splits on lines will break this row. |
| 29 | R1029 | Street spelled "Haverstcok", and repair estimate is -15000. | Same home as row 20, so use Haverstock. The repair is probably 15000 with a wrong sign, but no other row gives a figure, so confirm. |
| 34 | record_id | The header line is repeated in the middle of the data. | Remove. Not a home. |
| 39 | R1038 | id is `4.10E+11`, and the date is `46287`. | The full id is lost, so blank it and recover it from the source. The date is a spreadsheet serial for **2026-09-22**, which matches the other two rows. |
| 40 | R1026 | Monthly rent 26,400 on a $415,000 house. | Probably a yearly figure (2,200 a month). Flag and confirm; do not use 26,400. |
| 42 | R1041 | `164,900` was not quoted, so the row has 21 fields and everything after the price shifts right. | Rejoin the price as 164900 and shift the rest back. Do not cut off the last field or accept a $164 price. |
| 45 | R1044 | No street type, zip, price or date; sqft is "~1100"; N/A and TBD appear as values. | Very likely the same home as row 33: number, name, city, beds, baths and year agree. Take 1,150 sqft from there. Treat N/A and TBD as blank, not zero. |
| 46 | R1045 | Test record: Testville, state ZZ, price 999999999. | Remove. Not a home. |
| 48 | R1047 | Listed 12/8/2025, but only 7 days listed. | They disagree. The year is probably a typo for 2026, which gives exactly 7 days. Flag and confirm. |
| 49 | R1048 | sqft 6500 and lot_sqft 1150. | Probably swapped: a 6,500 sqft house will not fit that lot at $84,900. Check county records before changing it. |
| 55 | R1054 | list_price = 1, status Auction. | A placeholder, not a price. Set to blank and keep the row. |

## Looks wrong but is fine: leave alone

| Row | record_id | What is there | What a careful person does |
|---|---|---|---|
| 1 | R1001 | Kansas City in KS. | Correct. Zip 66102 is in Kansas; do not change it to MO. |
| 11 | R1011 | lot_sqft = 0. | A condo has no lot of its own. Treat as not applicable. |
| 13 | R1013 | Repair estimate 0. | Fits a remodeled house. A real zero. |
| 14 | R1014 | Las Vegas in NM. | Correct. Zip 87701 is Las Vegas, New Mexico. |
| 15 | R1015 | Built 2027, listed in the future, repairs 0. | Correct for a new build marked Coming Soon. The 0 is a real zero. The date is 11 January 2027 (day first), not November 1. |
| 16 | R1016 | 0 beds and blank lot size. | Correct for a studio condo. Do not turn 0 beds into blank. |
| 17 | R1017 | 41 days listed does not run up to the export date. | Correct. The count stopped when it sold. |
| 18 | R1018 | 1247 S 900 E has no street name. | Correct. Salt Lake City uses grid addresses. |
| 21 | R1021 | 9 beds and 3 baths; nine-digit zip. | Correct for a three-family building. ZIP+4 is valid. |
| 25 | R1025 | City is "Nevada", state is IA. | Correct. Nevada, Iowa is a real city. |
| 47 | R1046 | After-repair value ($210,000) is below list price ($245,000). | Possible: it is just a bad deal. Do not swap the two. |
| 58 | R1057 | Built 1798. | Plausible in Vermont, and from county records. |
| 60 | R1059 | List price $18,500. | Plausible for a cheap house. Do not add a zero. |

## Harmless formatting differences

Standardize these without review.

| What | Rows | Do this |
|---|---|---|
| Day-first dates, all Partner Feed | 3, 4, 7, 15, 18, 21, 22, 27, 30, 31, 33, 36, 47, 51, 55, 57 | Read as DD/MM/YYYY |
| Month-first dates, all agent spreadsheet | 1, 10, 11, 12, 13, 16, 23, 25, 28, 32, 40, 41, 44, 48, 50, 54, 56, 59 | Read as M/D/YYYY |
| YYYYMMDD dates, LEGACY | 6, 9, 14, 24, 29, 49 | Read as a date, not a number |
| Written-out dates, manual entry | 5, 8, 26, 37, 42 | Read normally |
| $, commas, K or units in numbers | 30, 32, 39, 42, 54 | Convert to plain numbers |
| Property type spellings (SFR, house, single-family, townhome, capitals) | 1, 2, 6, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 20, 23, 24, 25, 26, 28, 29, 32, 35, 37, 38, 39, 40, 41, 43, 44, 45, 48, 49, 50, 53, 54, 56, 58, 59, 60 | Map to one list of types |
| City or status in odd capitals | 5, 9, 24, 39 | Fix the capitals |
| Trailing space in address | 59 | Trim |
| Street words spelled out or with a period | 5, 31, 39, 59 | Standardize for matching |
| County rows with no value, repair or rent estimates | 2, 17, 19, 20, 35, 38, 43, 53, 58, 60 | Leave blank. Never fill with 0 |
| Townhouse or condo units, or a back house, with a blank lot size | 5, 16, 24, 28, 36, 42, 51, 52, 56 | Leave blank |
| Blank source id, manual entry | 5, 8, 26, 37, 42, 52 | Leave blank |
| Blank days, date or status not covered above | 45, 47, 52 | Leave blank unless another row for the same home has it |
