# Use the AI of another company for the news

Optional. Without it, the AI on your PC does everything. With it, another company's AI sums up the **AI news** articles that you open on the home page.
Your mail, messages, GitHub, calendar and questions never go there, and no setting changes that ([ADR 0021](decisions/0021-outside-ai-for-public-news-only.md)).

## Connect one
1. Open **Profile**, then **Outside AI, Connect**.
2. Choose a company and click its link to get an API key. You need an account there, and most want a payment method. Set a low spending limit if it offers one.
3. Paste the key on the page and click **Connect**. This sends only the key to that company, to check it. Never paste the key anywhere else, such as in a chat.

**Turn off and delete the key** on the same page ends it at once. Delete the key at the company too. "What was sent" lists the articles.

## What each company does with the text
Checked on 2026-12-25. Terms change, so look again before you rely on one.

| Company | What it says | Source |
| --- | --- | --- |
| Claude | No training. Deletes within 30 days | [terms](https://www.anthropic.com/legal/commercial-terms), [storage](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-commercial-api-data) |
| OpenAI | No training unless you allow it. Logs for up to 30 days | [your data](https://developers.openai.com/api/docs/guides/your-data) |
| Gemini | Free use: training, and people may read it. Paid use: no training, kept for 55 days | [terms](https://ai.google.dev/terms), [storage](https://ai.google.dev/gemini-api/docs/usage-policies) |
| Mistral | May train on it. Switch it off in the Admin panel under Privacy | [help](https://help.mistral.ai/en/) |
| Grok | No training without permission. Deletes after 30 days | [security](https://docs.grok.com/developers/faq/security) |
| DeepSeek | No promise about training in the terms for its API. Stores data in China | [privacy policy](https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html) |
| OpenRouter | Passes it on to another company. The app allows only those that do not collect it | [data collection](https://www.openrouter.ai/docs/guides/privacy/data-collection.md) |

## What this cannot protect
- The company sees which articles you open, your account and your internet address. What was sent cannot be taken back.
- A program that runs as your Windows user can read the key. A spending limit keeps the damage small.
- An article can try to steer the AI that reads it. That AI has no tools and sees nothing else, so the worst case is a wrong summary.

## If it does not work
The AI on your PC then writes the summary, and the page says why: the key was refused, the credit is used up, or the company could not be reached.
