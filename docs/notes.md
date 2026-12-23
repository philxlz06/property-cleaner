# Working notes

Written while building, in order, not cleaned up. The short versions are DECISION_LOG.md and AI_LOG.md.

Build started: Tue Dec 22 10:02:27 EST 2026

## Hosting and cost
- Render free plan (web server) + Neon free plan (Postgres). Cost: $0/month.
- The free server sleeps when nobody visits. The next visitor waits 50+ seconds.
- The free plan runs one small server and can't scale out to more.
- If 1,000 people came tomorrow: that one server breaks first. Pages slow down, then time out.
- First fix: move to a paid Render plan so it stays awake, then add more servers.
- Next limit: database connections, since every server opens its own.


## Decisions
- User: an operations manager, not an engineer. No login, so reviewers can click straight in.
- Same home = same address + unit + city + state. Never the incoming id: P081 is on 5 homes.
- Units: property type decides if a missing unit is safe to combine (my idea). Similar prices are never proof.
- Price conflict: suggest the newest valid price, a person confirms. Any gap over 1% goes to review.
- County wins beds, baths and sqft. This file never tests that rule, so it has its own test.
- Bad price or sqft: held back from export. Missing beds, baths or ZIP: exported with a warning.
- No address: set aside with a reason, never deleted.
- Dates: newest is used for price, oldest for "first listed" (my idea).
- days_listed: kept as the source sent it, because it never matches the listed dates.
- Clean homes get our own id. Original row numbers are kept so every home can be traced.
- Fixed rules, not an AI agent: same input gives the same answer, and it can be tested.
- Python csv module, not pandas: pandas guesses types and can break ZIP codes.
- uv instead of pip: the lockfile pins exact versions.

## Changed our minds
- Price limit $1,000 -> $10,000. The data had three $1,200 prices the old limit missed.
- Price gap 10% -> 1%. The three real conflicts are only 3-6% apart.
- ZIPs: planned to fix the format. The missing digit is the last one, so padding would invent a ZIP.
- Dates: AI first wanted to flag 39 unclear dates. Checking the file showed a clear pattern.
- Dates again: AI learned the pattern from the whole file. I asked what happens if each source
  writes dates differently, so it now learns per source.
- days_listed: I expected it to equal today minus the listed date. Checked: 0 of 187 rows match.

## Known limitations
- A source with no clear dates borrows the whole file's date pattern, which could be wrong for it.

## What broke
- See the notes below and the decision log.
- Limitation: "100 West End Ave" becomes "100 W End Ave". Copies still match.
- Decision: price per sqft must be $20 to $1,500. Catches a missing zero, like $14,400 for a 2,470 sqft home.
- Changed our minds: rent, ARV, repair and year built were cleaned but never checked. I noticed they were
  missing from the rules, so they now have loose limits. A bad estimate gives a warning, never blocks a home.
- Changed our minds: ZIPs were only checked for the 5 states in the sample. I asked about unseen data, so now
  every state is covered. Checking published tables also showed the AI had missed a Texas prefix (733).
- Changed our minds: a full state name like Texas was going to review. I said to fix it to TX first, since it
  only has one meaning. It also keeps Texas and TX rows of the same home matching.
- Changed our minds: I asked how a problem knows which row it came from. It didn't, so now every problem and
  change carries its row number.
- Decision: when unsure if two rows are the same home, keep them apart. An extra home is easy to spot, but a
  wrongly combined one disappears without anyone noticing.
- Checked: all 30 answer key homes match on 13 columns. 390 values, 0 wrong.
- Decision: county breaks ties on beds, baths, sqft, year built and lot size, because it keeps official building
  records. ZIP and everything else: newest wins. This is a judgment call. The sample has no case that tests it.
- Changed our minds: AI let county quietly win on beds, baths and sqft. I pointed out any source could be wrong,
  so a disagreement there now shows a warning.
- Changed our minds: AI said county was wrong on price every time. That was only 3 cases. I asked how the clean
  file was made, and the price changes turned out to be spread across county, partner feed and manual entry.
- Limitation: a wrong but believable value on a home with only one source can't be caught.
- Decision (my idea): two downloads, right after accepting a file. One has only trusted homes. The other has every
  home, with undecided values left blank and marked, so speed never puts a wrong price in the file.
- Decision: a line with the wrong number of values is reported, not guessed. One extra comma shifts every value.
- AI caught AI: Claude Code read the pipeline and found that one huge days_listed value crashed the whole upload.
  Its fix was to skip that value where it crashed. We fixed the cause instead: days listed and lot size now have
  believable limits like every other number, with tests.
- Asking the AI to flag conflicts before building paid off: it found that when price and sqft don't add up, my
  rule would have blanked the price but still exported the square footage, which might be the wrong one.
- Decision: approve = use the suggestion, edit = type a value, reject = leave the whole home out.
- Limitation: Excel drops the first zero of a ZIP like 02134 when you double-click a CSV. The file itself is right.
- Checked on the live site: decided a home, redeployed, and the decision was still there.
- Found by using it: after a second upload the page said 11 homes needed a decision but the button said 21, because
  Review mixed every file. I asked for a review of just the file I uploaded.
- Tested with a file from a separate AI session that never saw our rules: 60 rows, 42 homes, with traps. Two
  different homes were never combined, and no wrong price reached the ready file. 9 of 13 repeated homes fully matched.
- County rule got one wrong there: an old county sale from 2025 won on beds and baths. It did show a warning.
- Bug in our own fix: rent was judged against a price we already doubted, so a price missing a zero threw away a
  good rent. Claude Code caught it. My fix is an order: check the price first, and only use it to judge the rent if
  it looks right.
- Limitation: if a home arrives with a doubtful price, its rent isn't compared with the price, even after the
  manager corrects it. A yearly rent could then reach the ready download without a warning.
- One more week (my ideas): check prices against similar homes in the city, then an outside home price service. It
  would catch a wrong but believable price on a home with only one source. Flag only, a person decides. Also show
  "3 of 4 sources agree" in the review queue.
