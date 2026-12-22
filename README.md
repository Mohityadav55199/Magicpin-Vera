# Vera: a WhatsApp assistant for local shops

Vera tells a shop owner one useful thing at the right time, then does the writing for them. This bot is an entry for the [magicpin AI Challenge](https://magicpin.com/vera/ai-challenge/).

| It suggests, the owner says yes | It messages a customer | It stops when asked |
|---|---|---|
| ![Pizza shop owner gets a match-night post](docs/screenshots/merchant-chat.png) | ![Dental patient picks a slot](docs/screenshots/customer-chat.png) | ![Bot ends the chat after a stop request](docs/screenshots/stop-chat.png) |

These are the bot's real replies, shown in a simple chat page. The shops and people come from the challenge's sample data.

## How it works

1. **Learn.** The bot receives facts about the shop, its type of business, its customers and what just happened.
2. **Choose.** It skips anything old, repeated or not allowed, then picks the most urgent thing for each person.
3. **Write.** It writes one message using only the facts it received, and ends with one easy question.
4. **Reply.** "Yes" gets the finished work straight away. "Stop" ends the chat. If the facts change, the next reply uses the new ones.

## Model choice

**No AI model runs when the bot writes a message.** Python rules, one set for each kind of event, choose the facts and the words. We tried a free AI model (`gpt-oss-20b`) on three messages and it made all three worse. Rules also give the same answer every time and reply in milliseconds. An AI model is used only to score our test messages.

## Tradeoffs

- **Reliable, but less varied.** The wording changes less than an AI model's would.
- **Careful, but quieter.** Without a customer's permission, the bot sends them nothing.
- **Honest, but less flashy.** It never says it posted or booked something when it did not.
- **Simple, but forgetful.** Data is kept in memory, so a restart clears it.

## Test result

**79.6%** on the challenge's 25 sample events, up from 72.2% on the 19 we could score at the start. This is our own local test, not an official score. [Full results](reports/EVALUATION.md)

**What would help most:** knowing which past messages each owner answered, and live stock and booking slots.

## Run it

You need Python 3.12 or newer. There is nothing to install.

```
python serve.py
```

Then open http://127.0.0.1:8080/v1/healthz. To put it online, see the [deployment guide](docs/DEVELOPMENT.md#5-deployment).
