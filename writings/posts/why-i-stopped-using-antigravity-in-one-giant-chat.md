# Why I Stopped Using Antigravity in One Giant Chat

For a long time, I used Antigravity in a fairly straightforward way. I opened one chat, asked it to plan something, then asked it to write the code, and then asked it to check its own work. It worked fine for small tasks.

The problem showed up when a project had multiple files or needed careful changes. In one long chat, the context got messy. Sometimes it forgot an earlier rule, or it would say a fix worked without really checking edge cases. I am not a developer, and I don't know the deep technical details myself. When something breaks or behaves unexpectedly, I can't just look at the code and spot the bug on my own. That is why asking the same session to both build something and judge its own work didn't feel safe.

So I changed how I run it. Instead of one session doing everything, I split the work into four simple roles.

I only talk to the Director. For normal questions, brainstorming, or quick lookups, the Director handles it directly. There is no reason to spin up extra steps for simple things.

When a task is bigger, the Director passes it to a Planner first. The Planner is not allowed to edit any files. It only reads the problem, looks at the risks, and writes a clear step-by-step plan.

Before any code gets written, an Auditor reviews that plan in a separate context. If something is missing or risky, it blocks the plan and sends it back. Once the Auditor approves it, the Director shows me the summary. Nothing moves forward until I say yes.

Only after my approval does the Engineer step in. It follows the approved plan, makes the changes, and runs the tests. Then the Auditor checks the final result one more time before any changes are committed or pushed.

I also keep strict boundaries around privacy. Some of these are enforced by actual tool permissions: both the Planner and the Auditor run in read-only mode so they cannot modify files. Other boundaries rely on clear operating rules and checks, such as keeping public and private projects separate, giving each role only the minimum context it needs, and running a quick secret scan before anything is committed.

Setting it up took a little bit of discipline, but it already paid off. Recently, while working on a daily automation tool, the Auditor blocked the build because it caught missing retry logic and a risk of duplicate runs that I had completely missed. Catching that before deployment saved me hours of debugging later, and I always know what is about to happen before anything changes.
