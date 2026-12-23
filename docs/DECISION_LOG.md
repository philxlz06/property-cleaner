# Decision Log

## The user and the problem, in my own words
This is for people at a property company who get scrappy data from different places and want it clean and accurate. They don't have the tech or the time to go through every row, so they need a tool to do it. Success is that they upload a file, only look at what really needs a person, and trust what comes out.

## Five decisions I made
**1. Product: sources that disagree on price go to a person.**
Options: county always wins, majority vote, newest wins, ask a person.
Why: prices change over time, so the tool suggests the newest one. But the newest can be a typo, and three sources can copy the same mistake. So a person confirms any gap over 1%.

**2. Product: download without finishing the review.**
Options: make the manager finish first, export our best guess, leave unsure values blank.
Why: a busy manager may need a file now. A blank price makes someone ask. A wrong price gets used.

**3. Data: property type decides what a missing unit number means.**
Options: ignore units, always combine, always ask.
Why: in a single family home, a missing unit is harmless. In a duplex or townhouse it could be a different home, so a person checks. When unsure, homes stay apart, because a wrongly combined home disappears without anyone noticing.

**4. Technical: fixed rules, not an AI agent.**
Options: let an AI clean each row, or write rules.
Why: the problem is trust. Rules give the same answer every time, and I can test and explain them. AI helped me build and attack the rules instead.

**5. Hosting: Render and Neon.**
Options: Lightsail, Vercel, Render.
Why: Render runs a normal Python server and deploys on every push. Its free disk is wiped on redeploy, so the data lives in Neon. I put an empty app online first, so hosting problems would show up early.

## Assumptions
- The manager isn't an engineer, so the screens use plain words.
- County keeps building records, so it breaks ties on beds, baths and size, with a warning. The sample can't prove this, and my test file had a case where county was the outdated one. If that's common, those should go to a person too.
- I kept the sources' "days listed", because copies always agree on it and never on the dates. With dates I could trust, I'd calculate it.

## What I cut
Updating homes from later files, logins, AI matching and editable rules. The core flow was working, and I wanted time to test it and be able to explain it.

## What broke
- **One huge number crashed the whole upload.** Claude Code found it while planning the upload page. I fixed the cause, a missing limit, not just the crash.
- **The page said 11 homes needed a decision and the button said 21.** I saw it after uploading a second file. Review was mixing all files, so I added a review for one file.
- **A fix had its own bug.** Rent was judged against a price we already doubted, so good rents were thrown away. Now the price has to look right first.
- **Deployment:** nothing broke. I decided a home on the live site, redeployed, and it was still decided.

## Hosting and cost
Render free plan and Neon free plan, $0 a month. The free server sleeps and takes about a minute to wake up. If 1,000 people came tomorrow, that one small server breaks first. I'd move to a paid plan, then add servers, which works because all data is in Postgres. After that, database connections are the next limit.

## If I had one more week
1. **Update homes from later files and show each source's trend.** The manager needs this every week.
2. **Compare prices with similar homes, then with an outside price service.** It could catch a wrong but believable price.
3. **Show "3 of 4 sources agree" in the review queue.** It makes each decision faster.
