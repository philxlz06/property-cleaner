# AI Log

## Tools I used
- **Claude (chat, Opus 5.6 High):** planning, checking the data before building, and writing the cleaning rules with me one file at a time.
- **Claude Code:** the database, web pages, review queue and downloads. I had it list conflicts before building each part.
- **Claude Code, separate session:** made a messy test file without ever seeing my rules.

AI wrote almost all of the code. I decided how it should behave, questioned the rules and checked the results.

## Three prompts that mattered (shortened, spelling fixed)
1. **"Don't build anything yet"**, with both data files. I wanted to understand the problem first. Checking the data changed the plan: the $1,000 price limit would have missed three $1,200 homes, and 4-digit ZIPs were missing their last digit, not their first.
2. **"Each source could provide different ways, then we would have to check for each source."** I was reading the date code and saw it learned one date style for the whole file. Now it learns per source.
3. **"Make a messy CSV to test a data cleaning tool. You haven't seen the tool, and that's the point."** I wanted a fair test. It found five things my rules missed without saying so.

## Where the AI was wrong
**A fix that had its own bug.** The unseen file had a $26,400 monthly rent, which our limits allowed. The AI added a rule: rent over 5% of the price is wrong. A second AI session then found that if the *price* was the typo, the rule threw away a good rent. I said to do it in order: check the price first, and only use it to judge the rent if it looks right.

**A conclusion from too little data.** The AI said county was wrong on price every time. That was only three cases. I asked how the clean file was made, and the changed prices turned out to be spread across sources.

## How I verified the work
- **Answer key:** 30 homes, 390 values, 0 wrong.
- **Unseen file:** 60 rows full of traps. It never combined two different homes and never let a wrong price into the ready file. It fully matched 9 of 13 repeated homes. I fixed the five quiet misses and listed the rest as limitations.
- **By hand:** I picked homes in the spreadsheet, worked out the answer myself and compared it with the app: 2685 Juniper Ct, 3973 Cedar Ln, 4347 Ash Ave, 1238 Ash Dr and 923 Birch Ave. All five matched.
- **Reading:** I went through the cleaning, validation and matching code function by function. I reviewed the database and web code more lightly.
- **Tests** run on both files every time.

## What I did without AI
I checked the data by hand to look for inaccuracies. I set up Neon and Render, and suggested uv instead of pip. I used the app like a manager would, which is how I found the 11 vs 21 button and a confusing "days listed" label. Many of the rules came from my suggestions, though I worked them out while talking with AI, not alone.

**What I wouldn't trust AI to do on a team:** work without someone watching it. There were many times it missed small steps, and I had to make sure we actually covered the edge case. AI is like a really good mathematician. Give it a calculus question and it will use the right method, but there's a chance it misses a plus or minus sign somewhere and messes up the whole thing. As long as it's reviewed and guided, it's useful.

## Full history
- Claude chat: link sent with my submission
- Claude Code, building the app: [part 1](../ai-history/claude-code-build-1.md) and [part 2](../ai-history/claude-code-build-2.md)
- Claude Code, unseen test file: [ai-history/claude-code-unseen-file.md](../ai-history/claude-code-unseen-file.md)
- I also used an earlier Claude chat to pick the track and make a first plan. It covers my other job applications, so I left it out. The plan is the first message of the shared Claude chat.
