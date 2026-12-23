# PR Impact Board

Shows a product manager which open pull requests to look at first, and why, in plain words.

Enter a public GitHub repo. The board reads its recent pull requests, asks Gemini to score each one
for **user impact** and **risk**, and sorts them into:

| Group | Rule |
|---|---|
| Look at these first | Impact or risk is 4 or 5 |
| Quick wins | Risk is 1 or 2, and the AI is confident |
| Review next | Everything else |
| Waiting on the author | Checks are failing, or there's a merge conflict |
| Not scored | The AI couldn't score it, with the reason |

## Run it

You need Python 3.9 or newer and a [Gemini API key](https://aistudio.google.com/apikey). There is
nothing else to install.

```bash
cp .env.example .env     # then add your key to .env
python3 app.py
```

Open http://localhost:8010. **See an example** works without a key.

## Product decisions

- **Who it's for:** a product manager who has more open pull requests than time, and doesn't read code all day.
- **The AI scores, fixed rules decide.** The groups come from the short rules above, so anyone can see why a pull request landed where it did.
- **It never runs the code.** That keeps it safe on a laptop, but it can't tell you a change works. The page says so.
- **Failures stay visible.** If the AI can't score a pull request, it stays on the board with the reason.
- **It says what it didn't read.** Long changes are cut to fit, and the card shows how much was read.
- **Left out:** private repos, commenting on or approving pull requests, and accounts.

## What I'd measure

- **Ranking quality:** how often a reviewer agrees with the group, on a set of pull requests they've sorted by hand first.
- **Costly misses:** pull requests called a quick win that later caused a bug or were reverted. This matters most.
- **Time saved:** minutes from opening the board to starting the first review.

None of these has been measured yet.

## Known limits

- Scores are an AI's judgement, and can change between models.
- It checks the 100 most recently updated open pull requests, and reviews up to 10 at a time.
- The AI doesn't know about recent products. An early version called a new model name suspicious because it didn't recognise it, so the instructions now tell it not to.
- A pull request's text could try to influence its own score. The instructions guard against this, but can't rule it out.
- Without a `GITHUB_TOKEN`, GitHub allows 60 requests an hour. Each review uses 1, plus 3 per pull request.
- Pull request text is sent to Google. On the free tier, Google may use it to improve its products.

## Tests

```bash
python3 -m unittest discover -s tests
```

They run offline, with GitHub and Gemini faked.

## Credits

Adapted in part from [ai_pr_review_agent_team](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/advanced_ai_agents/multi_agent_apps/agent_teams/ai_pr_review_agent_team)
in awesome-llm-apps. See [NOTICE](NOTICE). Apache License 2.0. Built with help from Claude.
