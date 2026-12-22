# Vera: a WhatsApp assistant for local shops

Vera tells a shop owner one useful thing at the right time, then does the writing for them. This bot is an entry for the [magicpin AI Challenge](https://magicpin.com/vera/ai-challenge/).

**Live bot:** https://merchant-context-engine.onrender.com ([check that it is running](https://merchant-context-engine.onrender.com/v1/healthz))

| It suggests, the owner says yes | It messages a customer | It stops when asked |
|---|---|---|
| ![Pizza shop owner gets a match-night post](docs/screenshots/merchant-chat.png) | ![Dental patient picks a slot](docs/screenshots/customer-chat.png) | ![Bot ends the chat after a stop request](docs/screenshots/stop-chat.png) |

These are the bot's real replies, shown in a simple chat page. The shops and people come from the challenge's sample data.

## How it works

```mermaid
flowchart LR
    A[1. Learn<br/>Facts arrive] --> B[2. Choose<br/>Pick what matters now]
    B --> C[3. Write<br/>One message, one question]
    C --> D[4. Reply<br/>Send the finished work, or stop]
```

1. **Learn.** The bot receives facts about the shop, its type of business, its customers and what just happened.
2. **Choose.** It skips anything old, repeated or not allowed, then picks the most urgent thing for each person.
3. **Write.** It writes one message using only the facts it received, and ends with one easy question.
4. **Reply.** "Yes" gets the finished work straight away. "Stop" ends the chat. If the facts change, the next reply uses the new ones.

**Example:** a dentist's calls fall by half. The bot sees that views fell too, so fewer people are finding the clinic. It also sees that the Google profile is not verified. So it suggests verifying the profile first, not running a discount.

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

## More detail

<details>
<summary><b>More screenshots</b></summary>

| It gives a plan, not just a warning | It spots an automatic reply and stops |
|---|---|
| ![Dentist gets a three-step plan](docs/screenshots/plan-chat.png) | ![Bot ends the chat after an automatic reply](docs/screenshots/autoreply-chat.png) |

Checks run against the live bot on 23 December 2026:

![All checks pass on the live bot](docs/screenshots/live-check.png)

</details>

<details>
<summary><b>What the bot can talk about</b></summary>

It covers dentists, salons, restaurants, gyms and pharmacies.

| To the shop owner | To the customer |
|---|---|
| Calls or views going up or down | Check-up due |
| Festivals, matches and seasons | Medicine refill due |
| New rules, research and product recalls | Appointment tomorrow |
| Reviews and milestones | Follow-up after a trial |
| A new competitor nearby | Wedding package follow-up |
| Plan renewal or an unverified Google profile | An invitation to come back |

For a new kind of event, it uses a general message built from the facts it received.

</details>

<details>
<summary><b>How it handles replies</b></summary>

| The person says | The bot does |
|---|---|
| "Yes" or "do it" | Sends the finished post, plan or message |
| "Not interested" or "stop" | Ends the chat without another message |
| An automatic reply | Ends the chat instead of talking to a machine |
| "Make it shorter", after seeing the draft | Shortens the draft |
| A question | Answers from the shop's latest facts, or says it does not know |
| A health question from a customer | Sends them to the doctor, pharmacist or trainer |
| "Later" | Waits |

It writes in English or a Hindi-English mix, depending on the languages listed for the shop or customer.

</details>

<details>
<summary><b>Web addresses the judge calls</b></summary>

| Address | Purpose |
|---|---|
| `POST /v1/context` | Receive a fact sheet. A newer version replaces the old one. |
| `POST /v1/tick` | "Is there anything to send now?" Returns up to 20 messages. |
| `POST /v1/reply` | Receive a person's reply and answer it |
| `GET /v1/healthz` | Show that the bot is running |
| `GET /v1/metadata` | Show who built it and how |
| `POST /v1/teardown` | Delete all stored data |

</details>

<details>
<summary><b>What is in each folder</b></summary>

| Path | Contents |
|---|---|
| `serve.py` | Starts the web server |
| `bot.py` | The `compose()` function the challenge asks for |
| `conversation_handlers.py` | The `respond()` function for replies |
| `vera/store.py` | Remembers the facts |
| `vera/engine.py` | Chooses who gets a message |
| `vera/messages.py` | Writes the messages |
| `vera/conversation.py` | Handles replies |
| `vera/answers.py` | Answers questions from the shop's data |
| `tests/` | Automatic tests |
| `scripts/` | Tools for testing and scoring |
| `reports/` | Test scores |
| `dataset/`, `judge_simulator.py` | Files supplied by the challenge |

</details>

<details>
<summary><b>Test it yourself</b></summary>

```
python -B -m unittest discover -s tests -p "test_[cghm]*.py"
python -B -m scripts.api_check
python -B -m scripts.demo_chats
```

The first runs the tests, the second checks every web address on your computer, and the third recreates the chats shown above. On Windows, run `$env:PYTHONUTF8='1'` first. Scoring needs a free Groq key; see the [development guide](docs/DEVELOPMENT.md).

</details>

<details>
<summary><b>Known limits</b></summary>

- It answers common questions about the shop's numbers, offers, reviews, customers and plan. For anything else, it says it does not know.
- Full messages are in English or a Hindi-English mix. Other Indian languages get only a short phrase.
- A restart clears the bot's memory, and free hosting can restart.
- There is no login, because the challenge does not use one. Do not send it real customer data.

</details>
